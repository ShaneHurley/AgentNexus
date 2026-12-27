import json
from pathlib import Path
import shutil
import subprocess

import pytest

from daily_coder.orchestrator import Orchestrator
from daily_coder.policy import PolicyGateway
from daily_coder.repository_observation import observe, plan_targets
from daily_coder.state_store import StateStore
from daily_coder.tool_broker import ToolBroker, ToolDenied
if __package__:
    from .test_scripted_orchestration_integration import ScriptedProvider, SOURCE
else:  # unittest discovery loads top-level modules from tests/
    from test_scripted_orchestration_integration import ScriptedProvider, SOURCE


def test_malformed_csv_verifier_and_no_execution(tmp_path):
    marker = tmp_path / "executed"
    command = ["python3", "-c", "expected = 'id,value\n1,café\n'"]
    plan = {"verification_commands": [command]}
    error = Orchestrator._worker_plan_issue(plan, tmp_path)
    assert "command 1" in error and "line 1" in error
    command[-1] = f"open({str(marker)!r}, 'w').close()"
    assert Orchestrator._worker_plan_issue(plan, tmp_path / "project") is None
    assert not marker.exists()


def setup_mission(tmp_path):
    repo = tmp_path / "project"
    repo.mkdir()
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    subprocess.run(["git", "-c", "user.name=Fixture", "-c", "user.email=fixture@invalid",
                    "commit", "--allow-empty", "-qm", "baseline"], cwd=repo, check=True)
    package = tmp_path / "package"
    for directory in ("agents", "schemas", "skills", "config"):
        shutil.copytree(SOURCE / directory, package / directory)
    engine = Orchestrator(package, StateStore(tmp_path / "state.sqlite"), ScriptedProvider(), live=True)
    broker = ToolBroker(repo, engine.tools_config, engine.policies)
    return engine, broker, repo


def test_observation_distinguishes_staged_unstaged_untracked_and_ignored(tmp_path):
    _, broker, repo = setup_mission(tmp_path)
    (repo / ".git/info/exclude").write_text("ignored.txt\n")
    (repo / "ignored.txt").write_text("ignored")
    clean = observe(broker)
    assert clean["status_count"] == 0
    with pytest.raises(ToolDenied, match="already exists"):
        plan_targets(broker, {"change_units": [{"file":"ignored.txt","operation":"create"}],
                              "file_allowlist": ["ignored.txt"]})
    (repo / "file.txt").write_text("one")
    untracked = observe(broker)
    assert untracked["untracked_count"] == 1
    subprocess.run(["git", "add", "file.txt"], cwd=repo, check=True)
    (repo / "file.txt").write_text("two")
    dirty = observe(broker)
    assert dirty["index_sha256"] != untracked["index_sha256"]
    assert dirty["staged_count"] == dirty["unstaged_count"] == 1
    assert dirty["status_preview"] == [{"path": "file.txt", "xy": "AM"}]


@pytest.mark.parametrize("at_write", [False, True])
def test_intervening_create_preserves_user_file(tmp_path, monkeypatch, at_write):
    engine, _, repo = setup_mission(tmp_path)
    run = engine.create("Create a one-line hello world script", repo)
    waiting = engine.run(run)
    assert waiting["status"] == "WAITING_HUMAN"
    engine.state.decide_approval(run, "plan", waiting["plan_hash"], "approved", "fixture")
    target = repo / "hello_world.py"
    if at_write:
        original = PolicyGateway.execute
        def inject(self, run_id, role, phase, tool, arguments, *args, **kwargs):
            if tool == "filesystem.write" and not target.exists():
                target.write_text("user edit")
            return original(self, run_id, role, phase, tool, arguments, *args, **kwargs)
        monkeypatch.setattr(PolicyGateway, "execute", inject)
    else:
        target.write_text("user edit")
    result = engine.run(run)
    assert result["status"] != "COMPLETE"
    assert target.read_text() == "user edit"
    assert not any(r["tool"] == "filesystem.write" for r in engine.state.completed_tool_operations(run))
    admissions = [r for r in engine.state.artifacts(run) if r["kind"] == "provider_admission"]
    detail = json.loads(Path(admissions[0]["path"]).read_bytes())["payload"]
    assert detail["remaining_before"] == detail["usable_tokens"]
    assert detail["requested_tokens"] == ((sum(detail["input_characters"].values()) + 3)//4
                                          + detail["adapter_overhead_estimate"] + detail["output_allowance"])


@pytest.mark.parametrize("lost_reply", [False, True])
def test_exact_create_uses_approved_bytes_and_retains_reviews(tmp_path, monkeypatch, lost_reply):
    class LiteralProvider(ScriptedProvider):
        def invoke(self, request):
            if request.role == "plan_reviewer":
                assert request.input_packet["repository_observation"]["status_count"] == 0
            if request.role == "code_reviewer":
                assert 'Hello, World!' in request.input_packet["reviewed_file"]["content"]
            response = super().invoke(request)
            if request.role == "planner" and response.output:
                response.output["change_units"][0]["content"] = 'print("Hello, World!")\n'
            return response
    engine, _, repo = setup_mission(tmp_path)
    engine.config["exact_create"] = True
    engine.provider = LiteralProvider()
    run = engine.create("Create a one-line hello world script", repo)
    waiting = engine.run(run)
    assert waiting["status"] == "WAITING_HUMAN"
    assert not (repo / "hello_world.py").exists()
    engine.state.decide_approval(run, "plan", waiting["plan_hash"], "approved", "fixture")
    if lost_reply:
        execute = PolicyGateway.execute
        def interrupt(gateway, run_id, role, phase, tool, args, *rest, **kwargs):
            result = execute(gateway, run_id, role, phase, tool, args, *rest, **kwargs)
            if tool == "filesystem.write":
                raise KeyboardInterrupt("after durable write receipt")
            return result
        monkeypatch.setattr(PolicyGateway, "execute", interrupt)
        with pytest.raises(KeyboardInterrupt):
            engine.run(run)
        monkeypatch.setattr(PolicyGateway, "execute", execute)
    completed = engine.run(run)
    assert completed["status"] == "COMPLETE", engine.artifacts.load(run, "acceptance")
    assert (repo / "hello_world.py").read_bytes() == b'print("Hello, World!")\n'
    roles = {role for role, _, _ in engine.provider.calls}
    assert {"planner", "plan_reviewer", "code_reviewer", "alignment_checker"} <= roles
    assert roles.isdisjoint({"implementer", "test_executor"})
    operations = engine.state.completed_tool_operations(run)
    assert sum(op["tool"] == "filesystem.write" for op in operations) == 1
    assert any(op["tool"] == "tests.run" for op in operations)


def test_bad_live_verifier_reaches_planner_without_paid_diagnosis(tmp_path):
    class BadFirstVerifier(ScriptedProvider):
        def invoke(self, request):
            response = super().invoke(request)
            if request.role == "planner" and response.output and not request.input_packet.get("diagnosis"):
                response.output["verification_commands"] = [["python3", "-c", "x = 'id,value\n'"]]
            return response

    engine, _, repo = setup_mission(tmp_path)
    engine.provider = BadFirstVerifier()
    run = engine.create("Create a one-line hello world script", repo)
    waiting = engine.run(run)
    assert waiting["status"] == "WAITING_HUMAN"
    roles = [role for role, _, _ in engine.provider.calls]
    assert roles.count("plan_reviewer") == 1 and "failure_diagnostician" not in roles
    assert "SyntaxError" in engine.artifacts.load(run, "diagnosis")["first_failing_signal"]
    assert engine.artifacts.load(run, "plan")["verification_commands"] == [["python3", "hello_world.py"]]
