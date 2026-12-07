"""Operator-side benchmark setup and a narrow shortcut to the Mark2 patch gateway."""
import json
import sys
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "mark 2/src"))
from mark2.bootstrap import apply, preview
from mark2.resources import resource_hash
from mark2.runtime import Runtime
from mark2.state import Store
from mark2.tools import Gateway
from mark2.util import digest


def setup(root, goal, size):
    tx = preview(root)
    apply(root, tx["transaction_id"], tx["expected_hash"])
    path = root / ".mark2/policies.json"
    settings = json.loads(path.read_text())
    settings["allow_local_checks"] = True
    path.write_text(json.dumps(settings))
    store = Store(root)
    rt = Runtime(store)
    criteria = [{"id":"AC-01","statement":goal}]
    started = rt.start(goal, criteria, paths=["solution.py"], size=size)
    task = started["task_id"]
    base = started["base_snapshot"]
    inputs = ["solution.py","test_visible.py"]
    method = dict(schema="verification-method/v1", id="V1", criterion_id="AC-01",
                  behavior_under_test=goal, method_kind="behavior",
                  oracle_source=dict(kind="user_requirement", ref="task:AC-01", hash=digest(goal.encode())),
                  required_inputs=inputs, fixture_or_environment="Isolated benchmark checkout",
                  expected_observation="The visible regression passes.",
                  counterexample_or_negative_control="The same command fails before the change.",
                  coverage_limits=["Held-out scoring runs separately."],
                  independence_level="requirement_based", snapshot_ref=base, result_receipt_refs=[])
    check = dict(id="C1", argv=[sys.executable,"-B","-m","unittest","-v","test_visible"],cwd=".",
                 timeout_seconds=30,expected_exit_code=0,method_refs=["V1"],required_inputs=inputs,
                 environment=dict(kind="local",image=None),expectations=[dict(kind="test_count_min",path=None,value="1")])
    decision = dict(schema="decision/v1",question="What interface does the fixture require?",
                    considered_options=[dict(id="preserve-api",benefits=["Works with existing callers"],
                        downside=["Cannot change callers"],assumptions=["Inputs meet the stated contract"])],
                    choice="preserve-api",rationale="Implement the specified behavior within the given function.",
                    invariants=["Preserve public signature and inputs","Do not change the tests"],
                    allowed_local_choices=["Data structures and algorithm"],unresolved_decisions=[])
    plan = dict(schema="change-plan/v2",project_id=store.project_id,task_id=task,
                original_request_hash=started["brief"]["original_request_hash"],steering_version=0,
                base_snapshot=base,decision_ref=store.artifact(decision),resource_hash=resource_hash(),
                policy_version="gateway/v1",size=size,risk="low",scope=["solution.py"],required_writes=["solution.py"],
                criteria=criteria,methods=[method],tasks=[dict(id="implement",role="implementer",objective=goal,
                ownership=["solution.py"],dependencies=[],checks=["C1"])],checks=[check],unresolved_decisions=[],
                rollback="Discard this disposable fixture after retaining benchmark results.")
    pin = rt.submit_plan(plan)["plan_hash"]
    rt.authorize(task,pin,source="Operator-run comparison requested for this disposable benchmark fixture",
                 execution_mode="local")
    return task


def patch_file(root, task, content):
    gateway = Gateway(Store(root), task)
    result = gateway.perform("bench-write-"+uuid.uuid4().hex, "implementer", "implement", "patch.apply",
                             dict(path="solution.py",before_hash=digest((root/"solution.py").read_bytes()),content=content))
    print(result["receipt"])


def check_file(root, task):
    return Gateway(Store(root), task).perform("bench-check-"+uuid.uuid4().hex, "test_executor",
                                "verification", "tests.run", {"check_id":"C1"})


if __name__ == "__main__":
    if sys.argv[1] == "submit":
        patch_file(Path.cwd(),sys.argv[2],sys.stdin.read())
    elif sys.argv[1] == "check":
        print(json.dumps(check_file(Path.cwd(),sys.argv[2])["details"]["verification"]))
