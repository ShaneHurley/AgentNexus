"""Deterministic approval-to-acceptance exercise; no paid provider invocation."""
from __future__ import annotations

import json
import shutil
import subprocess
import pytest
from pathlib import Path

from agent_core.providers.base import InvocationResult, ToolCall
from daily_coder.context import project_tool_results
from daily_coder.orchestrator import Orchestrator
from daily_coder.policy import PolicyGateway
from daily_coder.providers.mock import MockProvider
from daily_coder.state_store import StateStore
from daily_coder.tool_broker import ToolBroker


SOURCE = Path(__file__).resolve().parents[1]
SCRIPT = 'print("Hello, World!")\n'


class ScriptedProvider(MockProvider):
    """Test fixture only: returns explicit role outputs and tool requests."""

    def __init__(self):
        self.calls=[]

    def invoke(self, request):
        self.calls.append((request.role,request.turn,request.idempotency_key))
        role=request.role
        if role=="master":
            output={"intent":"Create and run the exact Hello World script", "non_goals":["Other edits"],
                    "invariants":["Preserve existing files"],"chosen_approach":"Write one new Python file",
                    "rejected_alternatives":[],"scope":["hello_world.py"],"risk":"low",
                    "acceptance_criteria":["python3 hello_world.py exits zero and prints Hello, World!"],
                    "unresolved_questions":[]}
        elif role=="planner" and request.turn==0:
            self.planner_ref=request.idempotency_key+":tool:0"
            return InvocationResult(output=None,tool_calls=[ToolCall("filesystem.list",{"path":"."},"baseline-list")],
                                    input_tokens=10,output_tokens=10,model=request.model)
        elif role=="planner":
            output={"change_units":[{"id":"create-hello","file":"hello_world.py","operation":"create",
                     "summary":"Create exact one-line Python script; baseline operation_ref "+self.planner_ref,"verification":"python3 hello_world.py"}],
                    "file_allowlist":["hello_world.py"],"verification_commands":[["python3","hello_world.py"]],
                    "rollback":"Remove the new file.","unresolved_questions":[]}
        elif role=="plan_reviewer":
            output={"verdict":"pass","findings":[],"checked":["Exact path and command"]}
        elif role=="implementer" and request.turn==0:
            return InvocationResult(output=None,tool_calls=[ToolCall("filesystem.read",{"operation_ref":self.planner_ref},"read-planner-evidence")],
                                    input_tokens=10,output_tokens=10,model=request.model)
        elif role=="implementer" and request.turn==1:
            assert request.tool_results[-1]["ok"] is True,"approved-plan receipt reference was not granted"
            assert request.tool_results[-1]["result"]["historical_receipt"]
            return InvocationResult(output=None,tool_calls=[ToolCall("filesystem.write",
                   {"path":"hello_world.py","content":SCRIPT},"create-script")],
                   input_tokens=10,output_tokens=10,model=request.model)
        elif role=="implementer":
            output={"changed_files":["hello_world.py"],"commands":[],"observations":["Approved script created"]}
        elif role=="test_executor":
            output={"verdict":"pass","commands":[{"argv":["python3","hello_world.py"],"returncode":0}],
                    "evidence":["Recorded isolated tests.run returned zero"],"limitations":[]}
        elif role=="code_reviewer":
            output={"verdict":"pass","findings":[],"reviewed_diff_first":True,"limitations":[]}
        elif role=="alignment_checker":
            output={"verdict":"pass","checks":{"intent_to_decision":True,"decision_to_plan":True,
                    "plan_to_diff":True,"diff_to_tests":True,"diff_to_docs":True},"findings":[]}
        else:
            return super().invoke(request)
        return InvocationResult(output=output,input_tokens=10,output_tokens=10,model=request.model)


@pytest.mark.parametrize("interrupt",["none","after_provider","after_write"])
def test_scripted_hello_world_reaches_real_acceptance(tmp_path,monkeypatch,interrupt):
    package=tmp_path/"package"
    for folder in ("agents","schemas","skills","config"):
        shutil.copytree(SOURCE/folder,package/folder)
    repo=tmp_path/"workspace";repo.mkdir()
    (repo/"README.md").write_text("This is saved evidence.\n")
    for command in (["git","init"],["git","add","README.md"],
                    ["git","-c","user.name=Nexus Test","-c","user.email=nexus@example.invalid","commit","-m","fixture"]):
        subprocess.run(command,cwd=repo,check=True,capture_output=True)
    state=StateStore(tmp_path/"state.sqlite")
    provider=ScriptedProvider()
    engine=Orchestrator(package,state,provider,live=True)
    run=engine.create("Make a one-line Hello World Python file named hello_world.py; run python3 hello_world.py",repo)
    gateway=PolicyGateway(ToolBroker(repo,engine.tools_config,engine.policies),state,engine.policies,True)

    missing=gateway.safe_execute(run,"master","DECIDE","filesystem.read",{"path":"hello_world.py"},operation_id="missing-read")
    replay=gateway.safe_execute(run,"master","DECIDE","filesystem.read",{"path":"hello_world.py"},operation_id="missing-read")
    assert missing["error"]=="file_not_found" and replay["error"]=="file_not_found"
    assert state.tool_operation("missing-read")["state"]=="failed"
    assert not state.pending_tool_operations(run)
    saved=gateway.safe_execute(run,"master","DECIDE","filesystem.read",{"path":"README.md"},operation_id="saved-read")
    assert saved["ok"]
    projected=project_tool_results([{"call_id":"saved","tool":"filesystem.read","operation_ref":"saved-read",
                                      "arguments":{"path":"README.md"},**saved}]*5,recent=1)
    assert projected[0]["evidence"][0]["expand_receipt"]["arguments"]["operation_ref"]=="saved-read"
    expanded=gateway.safe_execute(run,"master","DECIDE","filesystem.read",
                                  {"operation_ref":"saved-read","offset":0,"limit":2000},operation_id="expanded-read")
    assert expanded["ok"] and expanded["result"]["historical_receipt"]

    waiting=engine.run(run)
    assert waiting["status"]=="WAITING_HUMAN" and waiting["plan_hash"]
    denied=gateway.safe_execute(run,"implementer","IMPLEMENT","filesystem.write",
                                {"path":"hello_world.py","content":SCRIPT},["hello_world.py"],waiting["plan_hash"])
    assert denied["error"]=="approval_required" and not (repo/"hello_world.py").exists()
    assert state.decide_approval(run,"plan",waiting["plan_hash"],"approved","test-fixture")
    if interrupt!="none":
        original=PolicyGateway.safe_execute
        def crash(service,*args,**kwargs):
            if args[3]=="filesystem.write":
                if interrupt=="after_provider":raise KeyboardInterrupt("saved response before write")
                result=original(service,*args,**kwargs)
                raise KeyboardInterrupt("durable write receipt before next inference")
            return original(service,*args,**kwargs)
        monkeypatch.setattr(PolicyGateway,"safe_execute",crash)
        with pytest.raises(KeyboardInterrupt):engine.run(run)
        monkeypatch.setattr(PolicyGateway,"safe_execute",original)
    completed=engine.run(run)
    assert completed["status"]=="COMPLETE",engine.artifacts.load(run,"acceptance")
    assert (repo/"hello_world.py").read_text()==SCRIPT
    assert engine.artifacts.load(run,"acceptance")["verdict"]=="pass"
    test_calls=[c for c in state.tool_calls(run) if c["tool"]=="tests.run"]
    assert test_calls and json.loads(test_calls[0]["result_summary"])["returncode"]==0
    with state._connect() as connection:
        worker_receipt=connection.execute("SELECT result FROM tool_operations WHERE run_id=? AND tool='tests.run'",(run,)).fetchone()
    assert worker_receipt is not None
    worker_result=json.loads(worker_receipt["result"])
    assert worker_result["stdout"]=="Hello, World!\n"
    assert worker_result["returncode"]==0
    assert len([call for call in provider.calls if call[0]=="implementer" and call[1]==0])==1
    writes=[op for op in state.completed_tool_operations(run) if op['tool']=='filesystem.write']
    assert len(writes)==1
    assert engine.artifacts.load(run,"acceptance")["gate_version"]==2


def test_failure_diagnosis_sees_saved_denial_and_actual_human_approval(tmp_path):
    class DiagnosticProvider(ScriptedProvider):
        def invoke(self,request):
            if request.role=='failure_diagnostician':
                evidence=request.input_packet['evidence']
                assert isinstance(evidence,dict)
                assert any(call['decision']=='deny' and 'receipt' in call['reason'] for call in evidence['recent_tool_calls'])
                assert request.input_packet['approval_evidence']['approval']['actor']=='test-fixture'
            return super().invoke(request)
    package=tmp_path/'package'
    for directory in ('agents','schemas','skills','config'):shutil.copytree(SOURCE/directory,package/directory)
    repo=tmp_path/'workspace';repo.mkdir()
    subprocess.run(['git','init'],cwd=repo,check=True,capture_output=True)
    subprocess.run(['git','-c','user.name=Nexus Test','-c','user.email=nexus@example.invalid','commit','--allow-empty','-m','fixture'],cwd=repo,check=True,capture_output=True)
    state=StateStore(tmp_path/'state.sqlite')
    engine=Orchestrator(package,state,DiagnosticProvider(),live=True)
    run=engine.create('Create hello_world.py',repo)
    waiting=engine.run(run)
    assert waiting['status']=='WAITING_HUMAN'
    state.decide_approval(run,'plan',waiting['plan_hash'],'approved','test-fixture')
    packet=engine.artifacts.load_all(run)
    packet['ORIGINAL_REQUEST']='Create hello_world.py'
    assert engine._ready_to_build(run,packet)=='ok'
    gateway=PolicyGateway(ToolBroker(repo,engine.tools_config,engine.policies),state,engine.policies,True)
    denied=gateway.safe_execute(run,'implementer','IMPLEMENT','filesystem.read',{'operation_ref':'not-a-receipt'})
    assert denied['error']=='denied'
    result=engine._repair(run,'IMPLEMENT','saved receipt denied',packet,0)
    assert result['status']=='FAILED'
    assert engine.artifacts.load(run,'diagnosis')['recommended_action']=='stop'
