"""Exercise supervised delivery linking and retry through the bridge CLI."""
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
from pathlib import Path
import shlex
import subprocess
import sys

from agent_core.supervisor import Supervisor


ROOT = (Path(__file__).resolve().parents[3] / "AgentNexus")
BRIDGE = [sys.executable, "-m", "ide_bridge.cli"]


def test_delivery_bridge_readonly_observation_and_create_recovery(tmp_path):
    supervisor = Supervisor(tmp_path / "supervisor")
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    session = supervisor.new_session(project=workspace)["session_id"]
    options = ["--supervisor-dir", str(supervisor.directory), "--session-id", session,
               "--workspace", str(workspace), "--mode", "simulated", "--engine", "research-forge"]
    request = json.dumps({"topic": "bounded research"})
    prepare = [*BRIDGE, "prepare-run", *options, "--operation-key", "fixture", "--request", request]

    def invoke(*argv):
        return subprocess.run(argv, capture_output=True, text=True, timeout=20)

    # The operator has no identifier until a returned response is captured.
    assert not supervisor.runs()
    dropped = invoke(*prepare)
    assert dropped.returncode == 0, dropped.stderr
    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(lambda _: invoke(*prepare), range(2)))
    assert all(response.returncode == 0 for response in responses), [response.stderr for response in responses]
    known = [json.loads(response.stdout)["run_id"] for response in responses]
    assert known[0] == known[1] == json.loads(dropped.stdout)["run_id"]
    assert len(supervisor.runs()) == 1
    conflict = invoke(*prepare[:-1], '{"topic":"Other","objective":"Changed"}')
    assert conflict.returncode == 2 and "conflicting" in conflict.stderr

    waiting = supervisor.execute(known[0])
    assert waiting["status"] == "WAITING_HUMAN"
    clarified = invoke(*BRIDGE, "observe-run", known[0], *options)
    assert clarified.returncode == 0, clarified.stderr
    assert json.loads(clarified.stdout)["pending_clarification"]["result_type"] == "questions"

    completed = supervisor.execute(known[0], answers={"CLQ-001": "Internal planning only", "CLQ-002": "brief"})
    assert completed["status"] == "SIMULATED"
    again = invoke(*prepare)
    assert again.returncode == 0, again.stderr
    assert json.loads(again.stdout)["status"] == "SIMULATED"
    before = hashlib.sha256(supervisor.store.path.read_bytes()).hexdigest()
    observed = invoke(*BRIDGE, "observe-run", known[0], *options)
    assert observed.returncode == 0, observed.stderr
    assert json.loads(observed.stdout)["mode"] == "simulated"
    unknown = invoke(*BRIDGE, "observe-run", "unknown", *options)
    assert unknown.returncode == 2 and "cannot observe run" in unknown.stderr
    mismatch = invoke(*BRIDGE, "observe-run", known[0], *options, "--mode", "live")
    assert mismatch.returncode == 2 and "does not match" in mismatch.stderr
    assert hashlib.sha256(supervisor.store.path.read_bytes()).hexdigest() == before


def test_installed_delivery_recovers_lost_reply_and_imports_once(tmp_path):
    workspace = tmp_path / "installed workspace"
    workspace.mkdir()
    supervisor = Supervisor(tmp_path / "supervisor")
    session = supervisor.new_session(project=workspace)["session_id"]
    env = dict(os.environ, SIMPLEIDE_PROJECT=str(workspace), SIMPLEIDE_HOME=str(tmp_path / "shared"))
    for key in ("SIMPLEIDE_STORE", "SIMPLEIDE_TASK"):
        env.pop(key, None)
    install = [sys.executable, str((ROOT.parent / "myAgents/coderAgent/simpleIDE/install.py" if (ROOT.parent / "myAgents/coderAgent/simpleIDE").is_dir() else ROOT / "simpleIDE/install.py")), "--target", str(workspace), "--tools", "codex"]
    subprocess.run(install, cwd=workspace, env=env, check=True, capture_output=True)
    path = workspace / ".simpleide/config.json"
    path.write_text('{"confirmed":true,"checks":{"python":"true"}}')
    bridge = tmp_path / "bridge"
    bridge.write_text("#!/bin/sh\nexec " + shlex.join(BRIDGE) + ' "$@"\n')
    bridge.chmod(0o700)
    lost = tmp_path / "lost-reply"
    lost.write_text("#!/bin/sh\n" + shlex.quote(str(bridge)) + ' "$@" >/dev/null || exit $?\nexit 75\n')
    lost.chmod(0o700)

    def sx(*argv, code=0):
        proc = subprocess.run([sys.executable, str(workspace / ".simpleide/sx.py"), *argv],
                              cwd=workspace, env=env, capture_output=True, text=True, timeout=20)
        assert proc.returncode == code, proc.stdout + proc.stderr
        return proc.stdout.strip() if code == 0 else proc.stderr.strip()

    plan = sx("task", "start", "observe", "--mode", "checks_required", "--size", "SMALL",
              "--goal", "Observe known run", "--criteria", "No execution")
    options = ["--plan", plan, "--supervisor-dir", str(supervisor.directory), "--session-id", session,
               "--engine", "research-forge", "--mode", "simulated"]
    prepare = ("task", "prepare-nexus", "observe", "wave-one", *options,
               "--request", '{"topic":"example","objective":"observe only"}')
    unavailable = tmp_path / "unavailable"
    assert "pending reconciliation" in sx(*prepare, "--bridge", str(unavailable), code=2)
    assert not supervisor.runs()
    assert "pending reconciliation" in sx(*prepare, "--bridge", str(lost), code=2)
    intents = json.loads(sx("task", "status", "observe"))["nexus_intents"]
    assert len(intents) == 1 and intents[0]["run_id"] is None
    remote, = supervisor.runs()
    assert remote["status"] == "QUEUED" and not remote["execution_started"]
    run_id = sx(*prepare, "--bridge", str(bridge))
    assert run_id == remote["run_id"] == sx(*prepare, "--bridge", str(bridge))

    observed = ("task", "import-nexus", "observe", run_id, *options, "--bridge", str(bridge))
    assert sx(*observed) == sx(*observed)
    status = json.loads(sx("task", "status", "observe"))
    imported, = status["nexus"]
    assert imported["engine_observation"]["run_id"] == run_id
    assert imported["engine_observation"]["mode"] == "simulated"
    assert status["outcome"] == "" and status["verdicts"] == []
