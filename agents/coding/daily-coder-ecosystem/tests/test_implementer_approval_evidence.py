"""Later roles see durable approval and command evidence, not only hashes."""
import json
from types import SimpleNamespace

import pytest

from agent_core.contracts import ContractDenied
from daily_coder.orchestrator import Orchestrator


class ApprovalState:
    def __init__(self, decided=20, state="approved"):
        self.decision={"run_id":"run","kind":"plan","subject_hash":"hash",
                       "state":state,"actor":"operator","created":10,"decided":decided}

    def approval_record(self, run_id, kind, subject_hash):
        assert (run_id,kind,subject_hash)==("run","plan","hash")
        return self.decision

    def artifacts(self, run_id):
        assert run_id=="run"
        return [{"kind":"plan_review","hash":"review-hash","created":15}]


def test_implementer_gets_ordered_review_and_human_decision():
    engine=SimpleNamespace(state=ApprovalState())
    evidence=Orchestrator._implementer_approval_evidence(engine,"run","hash",{"plan_review":{"verdict":"pass"}})
    assert evidence["plan_review"]["artifact_hash"]=="review-hash"
    assert evidence["approval"]["actor"]=="operator"
    assert evidence["approval"]["decided"]>evidence["plan_review"]["created"]


@pytest.mark.parametrize("decided,state,verdict",[(14,"approved","pass"),(20,"pending","pass"),(20,"approved","revise")])
def test_implementer_denied_without_valid_ordered_decision(decided,state,verdict):
    engine=SimpleNamespace(state=ApprovalState(decided,state))
    with pytest.raises(ContractDenied,match="durable passed plan review"):
        Orchestrator._implementer_approval_evidence(engine,"run","hash",{"plan_review":{"verdict":verdict}})


def test_worker_plan_rejects_host_paths_and_git_before_approval():
    repo="/tmp/example-repo"
    issue=Orchestrator._worker_plan_issue({"verification_commands":[["python3","-c",f"open('{repo}/hello_world.py')"]]},repo)
    assert "host repository path" in issue
    issue=Orchestrator._worker_plan_issue({"verification_commands":[["git","status","--porcelain"]]},repo)
    assert "omits .git" in issue
    assert Orchestrator._worker_plan_issue({"verification_commands":[["python3","hello_world.py"]]},repo) is None


def test_test_executor_receives_chronological_worker_stdout_without_reexecution():
    class Receipts:
        def completed_tool_operations(self,run_id,*,limit=None):
            assert run_id=="run" and limit is None
            return [
                {"operation_id":"baseline","role":"implementer","tool":"repository.status","created":10,"updated":11,
                 "result":json.dumps({"returncode":0,"stdout":"## HEAD\n"})},
                {"operation_id":"write","role":"implementer","tool":"filesystem.write","created":21,"updated":22,
                 "result":json.dumps({"path":"hello_world.py","sha256":"abc"})},
                {"operation_id":"worker","role":"test_executor","tool":"tests.run","created":23,"updated":24,
                 "result":json.dumps({"argv":["python3","hello_world.py"],"returncode":0,"stdout":"Hello, World!\n","stderr":"","timeout":False})},
            ]
    evidence=Orchestrator._audited_execution_evidence(SimpleNamespace(state=Receipts(),artifacts=SimpleNamespace(load=lambda *args:{})),"run")
    assert [item["operation_id"] for item in evidence["records"]]==["baseline","write","worker"]
    assert evidence["records"][-1]["stdout"]=="Hello, World!\n"
    assert not evidence["records_truncated"]
