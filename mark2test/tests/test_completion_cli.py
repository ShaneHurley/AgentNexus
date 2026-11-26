"""Subprocess CLI tests for alignment packet and completion flows."""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path
import pytest

from mark2.state import Store
from mark2.runtime import Runtime
from mark2.tools import Gateway
from mark2.util import digest
from tests.gap1_helpers import exact_bundle, assert_no_execution
from tests.test_compact_controller import TrackingWorker
from tests.test_dispatch import route


def run_cli(project_root: Path, args: list[str]) -> subprocess.CompletedProcess:
    repo_src = str(Path(__file__).resolve().parents[1] / "src")
    env = dict(os.environ)
    env["PYTHONPATH"] = repo_src
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    return subprocess.run(
        [sys.executable, "-B", "-m", "mark2", *args],
        cwd=str(project_root),
        capture_output=True,
        text=True,
        env=env,
    )


def test_cli_package_location():
    """Assert imported package location belongs strictly to tested source and never mark 2."""
    repo_src = str(Path(__file__).resolve().parents[1] / "src")
    env = dict(os.environ)
    env["PYTHONPATH"] = repo_src
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    proc = subprocess.run(
        [sys.executable, "-B", "-c", "import mark2; print(mark2.__file__)"],
        capture_output=True,
        text=True,
        env=env,
    )
    assert proc.returncode == 0
    location = proc.stdout.strip()
    expected_pkg = str((Path(__file__).resolve().parents[1] / "src/mark2/__init__.py").resolve())
    assert Path(location).resolve() == Path(expected_pkg)
    assert "mark 2" not in location


def test_cli_alignment_packet_subcommand(project):
    store = Store(project)
    runtime = Runtime(store)
    started = runtime.start(
        "Update value.txt",
        [{"id": "AC-01", "statement": "value.txt is new"}],
        paths=["value.txt"],
        size="S",
        risk="low",
    )
    task_id = started["task_id"]
    from mark2.controller import make_compact_plan
    bundle = exact_bundle(path="value.txt", expected="new\n", criterion_id="AC-01")
    plan = make_compact_plan(store, started, paths=["value.txt"], verification=bundle)
    pin = runtime.submit_plan(plan)["plan_hash"]
    runtime.authorize(task_id, pin, source="test", execution_mode="local")

    gateway = Gateway(store, task_id)
    gateway.perform("w1", "implementer", "W-1", "patch.apply", {
        "path": "value.txt",
        "before_hash": digest(b"old\n"),
        "content": "new\n",
    })
    gateway.perform("c1", "test_executor", "verification", "tests.run", {"check_id": "C-01"})

    # State before CLI command
    before_task = store.task(task_id)

    # Run CLI command
    proc = run_cli(project, ["alignment-packet", "--project", str(project), "--task", task_id, "--json"])
    assert proc.returncode == 0, f"CLI error: {proc.stderr}"
    data = json.loads(proc.stdout)

    assert data["task_id"] == task_id
    assert data["packet_ref"].startswith("sha256:")
    assert data["packet"]["purpose"] == "intent_alignment"
    assert data["alignment_template"]["verdict"] == "BLOCKED"
    assert data["alignment_template"]["packet_ref"] == data["packet_ref"]

    # State after CLI command: strictly read-only
    after_task = store.task(task_id)
    assert after_task["status"] == before_task["status"]
    assert after_task["remaining"] == before_task["remaining"]
    assert after_task["revision"] == before_task["revision"]


def test_cli_case_a_needs_verification_zero_execution(project):
    """Case A: Run without verification and with command-only verification returns NEEDS_VERIFICATION; zero execution in DB."""
    store = Store(project)

    # 1. Run without any verification
    proc1 = run_cli(project, [
        "run",
        "--project", str(project),
        "--objective", "Change old to new in value.txt",
        "--criterion", "value.txt has new",
        "--path", "value.txt",
        "--json",
    ])
    assert proc1.returncode == 0, f"CLI error: {proc1.stderr}"
    data1 = json.loads(proc1.stdout)
    assert data1["status"] == "NEEDS_VERIFICATION"
    assert data1["completion_state"]["accepted"] is False
    assert "verification" in data1["next_action"]
    assert_no_execution(store, data1["task_id"])

    # 2. Run with command-only verification (--check-command without explicit bundle)
    proc2 = run_cli(project, [
        "run",
        "--project", str(project),
        "--objective", "Change old to new in value.txt",
        "--criterion", "value.txt has new",
        "--path", "value.txt",
        "--check-command", "pytest tests",
        "--json",
    ])
    assert proc2.returncode == 0, f"CLI error: {proc2.stderr}"
    data2 = json.loads(proc2.stdout)
    assert data2["status"] == "NEEDS_VERIFICATION"
    assert data2["completion_state"]["accepted"] is False
    assert_no_execution(store, data2["task_id"])


def test_cli_case_b_exact_bundle_and_manual_cli_acceptance(project, tmp_path):
    """Case B: Run with exact-file bundle reaches authorization; perform via CLI operation/check/complete-item/accept."""
    store = Store(project)
    v_file = tmp_path / "verification.json"
    v_file.write_text(json.dumps(exact_bundle("value.txt", "new\n")))

    # 1. Run with verification file reaches AWAITING_AUTHORIZATION
    proc_run = run_cli(project, [
        "run",
        "--project", str(project),
        "--objective", "Change old to new in value.txt",
        "--criterion", "value.txt has new",
        "--path", "value.txt",
        "--verification-file", str(v_file),
        "--json",
    ])
    assert proc_run.returncode == 0, f"CLI error: {proc_run.stderr}"
    data_run = json.loads(proc_run.stdout)
    assert data_run["status"] == "AWAITING_AUTHORIZATION"
    assert data_run["completion_state"]["accepted"] is False
    task_id = data_run["task_id"]
    plan_hash = data_run["plan_hash"]

    # 2. Authorize via CLI
    proc_auth = run_cli(project, [
        "authorize",
        "--project", str(project),
        "--task", task_id,
        "--plan-hash", plan_hash,
        "--source", "human:subprocess-test-operator",
        "--execution-mode", "local",
        "--json",
    ])
    assert proc_auth.returncode == 0, f"CLI error: {proc_auth.stderr}"
    data_auth = json.loads(proc_auth.stdout)
    assert "id" in data_auth
    assert store.task(task_id)["status"] == "READY_TO_BUILD"

    # 3. Apply patch via CLI operation
    patch_args = tmp_path / "patch_args.json"
    patch_args.write_text(json.dumps({
        "path": "value.txt",
        "before_hash": digest(b"old\n"),
        "content": "new\n",
    }))
    proc_op = run_cli(project, [
        "operation",
        "--project", str(project),
        "--task", task_id,
        "--key", "op-write-1",
        "--role", "implementer",
        "--item", "W-1",
        "--tool", "patch.apply",
        "--arguments-file", str(patch_args),
        "--json",
    ])
    assert proc_op.returncode == 0, f"CLI error: {proc_op.stderr}"

    # 4. Run check via CLI check
    proc_check = run_cli(project, [
        "check",
        "--project", str(project),
        "--task", task_id,
        "--key", "op-check-1",
        "--check-id", "C-01",
        "--json",
    ])
    assert proc_check.returncode == 0, f"CLI error: {proc_check.stderr}"
    data_check = json.loads(proc_check.stdout)
    assert data_check["details"]["verification"]["passed"] is True
    check_receipt = data_check["receipt"]

    # 5. Complete item via CLI complete-item
    proc_comp = run_cli(project, [
        "complete-item",
        "--project", str(project),
        "--task", task_id,
        "--item", "W-1",
        "--json",
    ])
    assert proc_comp.returncode == 0, f"CLI error: {proc_comp.stderr}"
    data_comp = json.loads(proc_comp.stdout)
    assert data_comp["status"] == "COMPLETE"

    # 6. Generate alignment packet via CLI
    proc_pkt = run_cli(project, [
        "alignment-packet",
        "--project", str(project),
        "--task", task_id,
        "--json",
    ])
    assert proc_pkt.returncode == 0, f"CLI error: {proc_pkt.stderr}"
    data_pkt = json.loads(proc_pkt.stdout)
    packet_ref = data_pkt["packet_ref"]
    packet = data_pkt["packet"]

    # 7. Author explicit v2 alignment file
    align_file = tmp_path / "alignment.json"
    align_doc = {
        "schema": "alignment/v2",
        "packet_ref": packet_ref,
        "original_request_hash": packet["original_request_hash"],
        "steering_version": packet["steering_version"],
        "verdict": "PASS",
        "unresolved_issues": [],
        "criterion_results": [
            {
                "id": "AC-01",
                "status": "satisfied",
                "evidence": [{"receipt_ref": check_receipt, "observation_indexes": [0]}],
                "rationale": "Exact match observation verified value.txt contains new",
                "source_refs": [packet["diff_ref"]],
                "limitations": [],
            }
        ],
    }
    align_file.write_text(json.dumps(align_doc))

    # 8. Accept via CLI accept
    proc_accept = run_cli(project, [
        "accept",
        "--project", str(project),
        "--task", task_id,
        "--alignment-file", str(align_file),
        "--json",
    ])
    assert proc_accept.returncode == 0, f"CLI error: {proc_accept.stderr}"
    data_accept = json.loads(proc_accept.stdout)
    assert data_accept["status"] == "ACCEPTED"
    assert data_accept["provider_live_certified"] is False
    assert (project / "value.txt").read_text() == "new\n"


def test_cli_case_c_blocked_template_rejected_by_accept(project, tmp_path):
    """Case C: Feed the generated BLOCKED draft directly to accept; it must reject and preserve the nonterminal task."""
    store = Store(project)
    v_file = tmp_path / "verification.json"
    v_file.write_text(json.dumps(exact_bundle("value.txt", "new\n")))

    proc_run = run_cli(project, [
        "run",
        "--project", str(project),
        "--objective", "Change old to new in value.txt",
        "--criterion", "value.txt has new",
        "--path", "value.txt",
        "--verification-file", str(v_file),
        "--json",
    ])
    data_run = json.loads(proc_run.stdout)
    task_id = data_run["task_id"]

    run_cli(project, [
        "authorize",
        "--project", str(project),
        "--task", task_id,
        "--plan-hash", data_run["plan_hash"],
        "--source", "human:test-operator",
        "--execution-mode", "local",
        "--json",
    ])

    patch_args = tmp_path / "patch_args.json"
    patch_args.write_text(json.dumps({"path": "value.txt", "before_hash": digest(b"old\n"), "content": "new\n"}))
    run_cli(project, ["operation", "--project", str(project), "--task", task_id, "--key", "k1", "--role", "implementer", "--item", "W-1", "--tool", "patch.apply", "--arguments-file", str(patch_args), "--json"])
    run_cli(project, ["check", "--project", str(project), "--task", task_id, "--key", "k2", "--check-id", "C-01", "--json"])
    run_cli(project, ["complete-item", "--project", str(project), "--task", task_id, "--item", "W-1", "--json"])

    # Get alignment packet and template
    proc_pkt = run_cli(project, ["alignment-packet", "--project", str(project), "--task", task_id, "--json"])
    data_pkt = json.loads(proc_pkt.stdout)
    blocked_template = data_pkt["alignment_template"]
    assert blocked_template["verdict"] == "BLOCKED"

    blocked_file = tmp_path / "blocked.json"
    blocked_file.write_text(json.dumps(blocked_template))

    # Feeding BLOCKED draft directly to CLI accept fails
    proc_accept = run_cli(project, [
        "accept",
        "--project", str(project),
        "--task", task_id,
        "--alignment-file", str(blocked_file),
        "--json",
    ])
    assert proc_accept.returncode != 0
    data_err = json.loads(proc_accept.stdout)
    assert data_err["status"] == "BLOCKED"
    assert data_err["error"]["code"] == "ALIGNMENT_FAILED"

    # Task is preserved and remains nonterminal
    assert store.task(task_id)["status"] != "ACCEPTED"


def test_cli_case_d_simulated_result_via_continue(project, tmp_path):
    """Case D: Query a genuine simulated fixture result through Continue; accepted remains false and wording remains simulation-specific."""
    store = Store(project)
    worker = TrackingWorker(project, {"value.txt": "new\n"})
    worker_route = route("implementer", risk="low", effort="low")
    routes = [worker_route]
    bundle = exact_bundle("value.txt", "new\n")

    # Run in Python up to AWAITING_ALIGNMENT
    from mark2.controller import run
    result = run(
        store,
        "Change old to new in value.txt",
        ["value.txt contains new"],
        paths=["value.txt"],
        size="S",
        risk="low",
        authority_source="human:operator",
        execution_mode="local",
        verification=bundle,
        routes=routes,
        provider_factory=lambda _: worker,
        auto_align=True,
    )
    assert result["stage"] == "AWAITING_ALIGNMENT"
    task_id = result["task_id"]

    # Obtain alignment packet via CLI
    proc_pkt = run_cli(project, ["alignment-packet", "--project", str(project), "--task", task_id, "--json"])
    assert proc_pkt.returncode == 0
    data_pkt = json.loads(proc_pkt.stdout)

    # Build explicit v2 alignment
    check_receipt = result["checks"]["C-01"]["receipt"]
    align_file = tmp_path / "sim_alignment.json"
    align_file.write_text(json.dumps({
        "schema": "alignment/v2",
        "packet_ref": data_pkt["packet_ref"],
        "original_request_hash": data_pkt["packet"]["original_request_hash"],
        "steering_version": data_pkt["packet"]["steering_version"],
        "verdict": "PASS",
        "unresolved_issues": [],
        "criterion_results": [
            {
                "id": "AC-01",
                "status": "satisfied",
                "evidence": [{"receipt_ref": check_receipt, "observation_indexes": [0]}],
                "rationale": "Simulated run verified against exact content",
                "source_refs": [data_pkt["packet"]["diff_ref"]],
                "limitations": [],
            }
        ],
    }))

    # CLI continue with explicit alignment
    proc_cont = run_cli(project, [
        "continue",
        "--project", str(project),
        "--task", task_id,
        "--alignment-file", str(align_file),
        "--json",
    ])
    assert proc_cont.returncode == 0, f"CLI error: {proc_cont.stderr}\nSTDOUT: {proc_cont.stdout}"
    data_cont = json.loads(proc_cont.stdout)
    assert data_cont["status"] == "SIMULATED"
    assert data_cont["completion_state"]["accepted"] is False
    assert data_cont["completion_state"]["simulated"] is True
    assert "simulation" in data_cont["next_action"].lower()
    assert data_cont["report"]["status"] == "SIMULATED"
    assert data_cont["report"]["provider_live_certified"] is False
    assert any("Simulation finished" in lim for lim in data_cont["report"]["limitations"])
    # Verify task in store is SIMULATED, not ACCEPTED
    assert store.task(task_id)["status"] == "SIMULATED"
