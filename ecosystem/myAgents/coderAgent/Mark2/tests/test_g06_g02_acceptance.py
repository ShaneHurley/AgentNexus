"""Regression and acceptance tests for G06 (run contract) and G02 (task-only continuation)."""
import copy
from datetime import datetime, timezone, timedelta
import json
import os
from pathlib import Path
import subprocess
import sys
import threading
import time
import pytest

from mark2.alignment import alignment_packet
from mark2.bootstrap import preview, apply
from mark2.controller import run, continue_task
from mark2.errors import Mark2Error
from mark2.state import Store
from mark2.util import canonical, digest
from tests.test_compact_controller import TrackingWorker
from tests.test_controller_continue import make_project, make_two_item_bundle
from tests.test_dispatch import route

PY_EXE = sys.executable
REPO_SRC = str(Path(__file__).resolve().parents[1] / "src")
TEST_DIR = str(Path(__file__).resolve().parents[1])
CLI_ENV = {**dict(os.environ), "PYTHONPATH": f"{REPO_SRC}:{TEST_DIR}", "PYTHONDONTWRITEBYTECODE": "1"}


def make_proj(path):
    path.mkdir(parents=True, exist_ok=True)
    return make_project(path)


def make_offline_route_and_config(tmp_path, patches=None):
    tmp_path.mkdir(parents=True, exist_ok=True)
    r_obj = {
        "id": "mock-route",
        "provider": "mock",
        "model": "mock-model",
        "authorized": True,
        "available": True,
        "billing": "subscription",
        "efforts": ["low", "medium", "high"],
        "context_tokens": 40000,
        "qualification": {
            "roles": ["implementer"],
            "sizes": ["S"],
            "risks": ["low", "medium", "high"],
            "expires_at": (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat(),
            "critical_failures": 0,
        },
        "observed_seconds_per_accepted": None,
    }
    routes_file = tmp_path / "routes.json"
    routes_file.write_text(json.dumps([r_obj]))

    cfgs_data = {
        "mock-route": {
            "provider": "mock",
            "model": "mock-model",
            "offline": True,
            "simulated": False,
            "patches": patches or {
                "part1.txt": "part 1 done\n",
                "part2.txt": "part 2 done\n",
            },
        }
    }
    cfgs_file = tmp_path / "provider-configs.json"
    cfgs_file.write_text(json.dumps(cfgs_data))
    return routes_file, cfgs_file


def test_ac01_cli_policy_forwarding_and_continuation_preservation(tmp_path):
    """AC-01: CLI run honors --closeout-policy and --execution-policy; continuation preserves grants."""
    proj = make_proj(tmp_path / "proj")
    store = Store(proj)
    v_file = tmp_path / "verification.json"
    v_file.write_text(json.dumps(make_two_item_bundle()))

    routes_file, cfgs_file = make_offline_route_and_config(tmp_path)

    # 1. Run with strict_execution_window for closeout and execution policy
    cmd_run = [
        PY_EXE, "-B", "-m", "mark2", "run",
        "--project", str(proj),
        "--objective", "Policy test",
        "--criterion", "part 1 done",
        "--criterion", "part 2 done",
        "--path", "part1.txt",
        "--path", "part2.txt",
        "--verification-file", str(v_file),
        "--routes-file", str(routes_file),
        "--provider-configs", str(cfgs_file),
        "--authority-source", "host:user",
        "--execution-mode", "local",
        "--execution-policy", "strict_execution_window",
        "--closeout-policy", "strict_execution_window",
        "--max-items", "1",
        "--json",
    ]
    proc = subprocess.run(cmd_run, capture_output=True, text=True, env=CLI_ENV)
    assert proc.returncode == 0, f"run error: {proc.stderr}\nstdout: {proc.stdout}"
    out = json.loads(proc.stdout)
    task_id = out["task_id"]

    # Verify task body
    task_rec = store.task(task_id)
    body = json.loads(task_rec["body"])
    assert body["closeout_policy"] == "strict_execution_window"
    assert body["execution_policy"] == "strict_execution_window"

    # Verify authorization record
    with store.connect() as db:
        auth_row = db.execute("SELECT body FROM authorizations WHERE id=?", (body["authorization_ref"],)).fetchone()
    assert auth_row is not None
    auth_data = json.loads(auth_row[0])
    assert auth_data["closeout_policy"] == "strict_execution_window"
    assert auth_data["execution_policy"] == "strict_execution_window"

    # 2. Continue with omitted policies -> verifies policies are preserved, not reset
    cmd_continue = [
        PY_EXE, "-B", "-m", "mark2", "continue",
        "--project", str(proj),
        "--task", task_id,
        "--json",
    ]
    proc_cont = subprocess.run(cmd_continue, capture_output=True, text=True, env=CLI_ENV)
    assert proc_cont.returncode == 0, f"continue error: {proc_cont.stderr}\nstdout: {proc_cont.stdout}"
    cont_out = json.loads(proc_cont.stdout)
    assert cont_out["closeout_policy"] == "strict_execution_window"
    assert cont_out["execution_policy"] == "strict_execution_window"


def test_ac02_host_proposal_and_existing_plan_identity(tmp_path):
    """AC-02: Host proposal binds to new task; bound plan on existing task; mismatched input fails before task creation."""
    proj = make_proj(tmp_path / "proj")
    store = Store(proj)
    v_bundle = make_two_item_bundle()
    v_file = tmp_path / "v.json"
    v_file.write_text(json.dumps(v_bundle))

    with store.connect() as db:
        initial_task_count = db.execute("SELECT count(*) FROM tasks").fetchone()[0]

    # Proposal without task_id
    host_proposal = {
        "schema": "change-plan/v2",
        "size": "S",
        "risk": "low",
        "scope": ["part1.txt", "part2.txt"],
        "required_writes": ["part1.txt", "part2.txt"],
        "criteria": [{"id": "AC-01", "statement": "part 1 done"}, {"id": "AC-02", "statement": "part 2 done"}],
        "decision": {
            "schema": "decision/v1",
            "question": "How to update part1?",
            "considered_options": [{"id": "direct", "benefits": ["simple"], "downside": [], "assumptions": []}],
            "choice": "direct",
            "rationale": "Direct update.",
            "invariants": [],
            "allowed_local_choices": [],
            "unresolved_decisions": [],
        },
        "methods": v_bundle["methods"],
        "checks": v_bundle["checks"],
        "tasks": [
            {"id": "W-1", "role": "implementer", "objective": "update part 1", "ownership": ["part1.txt"], "dependencies": [], "checks": ["C-01"]},
            {"id": "W-2", "role": "implementer", "objective": "update part 2", "ownership": ["part2.txt"], "dependencies": ["W-1"], "checks": ["C-02"]},
        ],
        "unresolved_decisions": [],
        "rollback": "revert",
    }
    proposal_file = tmp_path / "proposal.json"
    proposal_file.write_text(json.dumps(host_proposal))

    # Case A: Submitting unbound proposal creates exactly 1 task
    cmd_new = [
        PY_EXE, "-B", "-m", "mark2", "run",
        "--project", str(proj),
        "--objective", "Proposal test",
        "--criterion", "part 1 done",
        "--criterion", "part 2 done",
        "--path", "part1.txt",
        "--path", "part2.txt",
        "--plan-file", str(proposal_file),
        "--json",
    ]
    proc_new = subprocess.run(cmd_new, capture_output=True, text=True, env=CLI_ENV)
    assert proc_new.returncode == 0, f"new run error: {proc_new.stderr}\nstdout: {proc_new.stdout}"
    out_new = json.loads(proc_new.stdout)
    tid_1 = out_new["task_id"]

    with store.connect() as db:
        current_count = db.execute("SELECT count(*) FROM tasks").fetchone()[0]
    assert current_count == initial_task_count + 1, "Exactly one task was created"

    # Get the bound plan from task 1
    t1_rec = store.task(tid_1)
    t1_body = json.loads(t1_rec["body"])
    plan_hash = t1_body["plan_hash"]
    with store.connect() as db:
        bound_plan_raw = db.execute("SELECT body FROM plans WHERE hash=?", (plan_hash,)).fetchone()[0]
    bound_plan = json.loads(bound_plan_raw)
    assert bound_plan["task_id"] == tid_1

    bound_file = tmp_path / "bound_plan.json"
    bound_file.write_text(json.dumps(bound_plan))

    # Case B: Bound plan submitted without --task is rejected with PLAN_TASK_MISMATCH and creates NO orphan task
    cmd_mismatch = [
        PY_EXE, "-B", "-m", "mark2", "run",
        "--project", str(proj),
        "--objective", "Mismatch test",
        "--criterion", "part 1 done",
        "--criterion", "part 2 done",
        "--path", "part1.txt",
        "--path", "part2.txt",
        "--plan-file", str(bound_file),
        "--json",
    ]
    proc_mis = subprocess.run(cmd_mismatch, capture_output=True, text=True, env=CLI_ENV)
    assert proc_mis.returncode != 0
    err_mis = json.loads(proc_mis.stdout)
    assert err_mis["error"]["code"] == "PLAN_TASK_MISMATCH"

    with store.connect() as db:
        count_after_reject = db.execute("SELECT count(*) FROM tasks").fetchone()[0]
    assert count_after_reject == current_count, "No orphan task created on mismatch"

    # Case C: Bound plan with matching --task succeeds on existing task
    cmd_match = [
        PY_EXE, "-B", "-m", "mark2", "run",
        "--project", str(proj),
        "--task", tid_1,
        "--objective", "Proposal test",
        "--criterion", "part 1 done",
        "--criterion", "part 2 done",
        "--path", "part1.txt",
        "--path", "part2.txt",
        "--plan-file", str(bound_file),
        "--json",
    ]
    proc_match = subprocess.run(cmd_match, capture_output=True, text=True, env=CLI_ENV)
    assert proc_match.returncode == 0
    out_match = json.loads(proc_match.stdout)
    assert out_match["task_id"] == tid_1

    with store.connect() as db:
        count_after_match = db.execute("SELECT count(*) FROM tasks").fetchone()[0]
    assert count_after_match == current_count, "No new task created when reusing existing task"


def test_ac03_two_item_task_continue_other_cwd_and_alignment(tmp_path):
    """AC-03: Two-item task paused after item 1; restart in other cwd; task-only continue resumes item 2; alignment reaches ACCEPTED."""
    proj = make_proj(tmp_path / "proj")
    other_cwd = tmp_path / "other_cwd"
    other_cwd.mkdir()

    v_file = tmp_path / "v.json"
    v_file.write_text(json.dumps(make_two_item_bundle()))

    routes_file, cfgs_file = make_offline_route_and_config(tmp_path)

    # 1. Run with max-items=1 and custom operation key
    cmd_run = [
        PY_EXE, "-B", "-m", "mark2", "run",
        "--project", str(proj),
        "--objective", "Two part task",
        "--criterion", "part 1 done",
        "--criterion", "part 2 done",
        "--path", "part1.txt",
        "--path", "part2.txt",
        "--verification-file", str(v_file),
        "--routes-file", str(routes_file),
        "--provider-configs", str(cfgs_file),
        "--authority-source", "host:user",
        "--execution-mode", "local",
        "--operation-key", "custom-op-42",
        "--max-items", "1",
        "--max-turns", "5",
        "--max-attempts", "3",
        "--json",
    ]
    proc_run = subprocess.run(cmd_run, capture_output=True, text=True, env=CLI_ENV)
    assert proc_run.returncode == 0, f"run error: {proc_run.stderr}\nstdout: {proc_run.stdout}"
    out_run = json.loads(proc_run.stdout)
    task_id = out_run["task_id"]
    assert out_run["status"] in {"PAUSED", "CHECKPOINTED"}

    # Item 1 updated, item 2 untouched
    assert (proj / "part1.txt").read_text() == "part 1 done\n"
    assert (proj / "part2.txt").read_text() == "part 2 old\n"

    store = Store(proj)
    with store.connect() as db:
        patch_1 = db.execute("SELECT count(*) FROM tool_receipts WHERE json_extract(body, '$.tool')='patch.apply'").fetchone()[0]
    assert patch_1 == 1

    # 2. Continue from other_cwd with ONLY --project and --task
    cmd_cont = [
        PY_EXE, "-B", "-m", "mark2", "continue",
        "--project", str(proj),
        "--task", task_id,
        "--json",
    ]
    proc_cont = subprocess.run(cmd_cont, cwd=str(other_cwd), capture_output=True, text=True, env=CLI_ENV)
    assert proc_cont.returncode == 0, f"continue error: {proc_cont.stderr}\nstdout: {proc_cont.stdout}"
    out_cont = json.loads(proc_cont.stdout)
    assert out_cont["stage"] == "AWAITING_ALIGNMENT"

    # Both items updated now; item 1 was NOT repeated
    assert (proj / "part1.txt").read_text() == "part 1 done\n"
    assert (proj / "part2.txt").read_text() == "part 2 done\n"

    with store.connect() as db:
        patch_2 = db.execute("SELECT count(*) FROM tool_receipts WHERE json_extract(body, '$.tool')='patch.apply'").fetchone()[0]
        serial_keys = [r[0] for r in db.execute("SELECT key FROM metadata WHERE key LIKE 'serial-run:%'").fetchall()]
    assert patch_2 == 2, "Item 2 executed exactly once; item 1 was not replayed"
    assert serial_keys == [f"serial-run:{task_id}:custom-op-42"], "Custom operation key preserved"

    # 3. Supply substantive alignment to reach ACCEPTED
    info = alignment_packet(store, task_id, allow_expired=True)
    packet = info["packet"]
    align = {
        "schema": "alignment/v2",
        "packet_ref": info["packet_ref"],
        "original_request_hash": packet["original_request_hash"],
        "steering_version": packet["steering_version"],
        "verdict": "PASS",
        "unresolved_issues": [],
        "criterion_results": [
            {
                "id": "AC-01",
                "status": "satisfied",
                "evidence": [{"receipt_ref": out_cont["checks"]["C-01"]["receipt"], "observation_indexes": [0]}],
                "rationale": "Part 1 matches requirement.",
                "source_refs": [packet["diff_ref"]],
                "limitations": [],
            },
            {
                "id": "AC-02",
                "status": "satisfied",
                "evidence": [{"receipt_ref": out_cont["checks"]["C-02"]["receipt"], "observation_indexes": [0]}],
                "rationale": "Part 2 matches requirement.",
                "source_refs": [packet["diff_ref"]],
                "limitations": [],
            },
        ],
    }
    align_file = tmp_path / "alignment.json"
    align_file.write_text(json.dumps(align))

    cmd_align = [
        PY_EXE, "-B", "-m", "mark2", "continue",
        "--project", str(proj),
        "--task", task_id,
        "--alignment-file", str(align_file),
        "--json",
    ]
    proc_align = subprocess.run(cmd_align, cwd=str(other_cwd), capture_output=True, text=True, env=CLI_ENV)
    assert proc_align.returncode == 0, f"align error: {proc_align.stderr}\nstdout: {proc_align.stdout}"
    out_align = json.loads(proc_align.stdout)
    assert out_align["status"] == "ACCEPTED"
    assert out_align["completion_state"]["accepted"] is True
    assert out_align["completion_state"]["provider_live_certified"] is False


def test_ac04_revalidation_and_blocking_actions(tmp_path):
    """AC-04: Missing/changed config, cancellation, uncertain outcomes, and exhausted budgets block before effects."""
    proj = make_proj(tmp_path / "proj")
    store = Store(proj)
    v_file = tmp_path / "v.json"
    v_file.write_text(json.dumps(make_two_item_bundle()))
    routes_file, cfgs_file = make_offline_route_and_config(tmp_path)

    init_res = run(
        store,
        "Revalidation test",
        ["part1 is updated", "part2 is updated"],
        paths=["part1.txt", "part2.txt"],
        size="S",
        risk="low",
        authority_source="host:user",
        execution_mode="local",
        verification_file=v_file,
        routes_file=routes_file,
        provider_configs=cfgs_file,
        max_items=1,
    )
    task_id = init_res["task_id"]

    # 1. Missing routes file
    routes_backup = routes_file.read_text()
    routes_file.unlink()
    with pytest.raises(Mark2Error) as exc_r_miss:
        continue_task(store, task_id)
    assert exc_r_miss.value.code == "CONFIGURATION_MISSING"
    routes_file.write_text(routes_backup)

    # 2. Changed routes file
    routes_file.write_text(json.dumps([{"id": "tampered"}]))
    with pytest.raises(Mark2Error) as exc_r_chg:
        continue_task(store, task_id)
    assert exc_r_chg.value.code == "CONFIGURATION_CHANGED"
    routes_file.write_text(routes_backup)

    # 3. Missing provider configs file
    cfgs_backup = cfgs_file.read_text()
    cfgs_file.unlink()
    with pytest.raises(Mark2Error) as exc_c_miss:
        continue_task(store, task_id)
    assert exc_c_miss.value.code == "CONFIGURATION_MISSING"
    cfgs_file.write_text(cfgs_backup)

    # 4. Changed provider configs file
    cfgs_file.write_text(json.dumps({"tampered": True}))
    with pytest.raises(Mark2Error) as exc_c_chg:
        continue_task(store, task_id)
    assert exc_c_chg.value.code == "CONFIGURATION_CHANGED"
    cfgs_file.write_text(cfgs_backup)

    # 5. Changed verification file
    v_backup = v_file.read_text()
    v_file.write_text(json.dumps({"tampered": True}))
    with pytest.raises(Mark2Error) as exc_v_chg:
        continue_task(store, task_id)
    assert exc_v_chg.value.code == "CONFIGURATION_CHANGED"
    v_file.write_text(v_backup)

    # 6. Uncertain invocation requires reconciliation
    with store.transaction() as db:
        db.execute("INSERT INTO invocations VALUES('provider:dummy', ?, 'uncertain', 'args_hash', NULL, 1, 0, 1)", (task_id,))
    with pytest.raises(Mark2Error) as exc_reconcile:
        continue_task(store, task_id)
    assert exc_reconcile.value.code == "RECONCILIATION_REQUIRED"
    with store.transaction() as db:
        db.execute("DELETE FROM invocations WHERE key='provider:dummy'")

    # 7. Uncertain budget reservation requires reconciliation
    with store.transaction() as db:
        db.execute("INSERT INTO budget_reservations VALUES('op:dummy', ?, 1, 'uncertain')", (task_id,))
    with pytest.raises(Mark2Error) as exc_bres:
        continue_task(store, task_id)
    assert exc_bres.value.code == "RECONCILIATION_REQUIRED"
    with store.transaction() as db:
        db.execute("DELETE FROM budget_reservations WHERE operation_key='op:dummy'")

    # 8. Budget exhausted
    with store.transaction() as db:
        db.execute("UPDATE tasks SET remaining=0 WHERE id=?", (task_id,))
    with pytest.raises(Mark2Error) as exc_budget:
        continue_task(store, task_id)
    assert exc_budget.value.code == "BUDGET_EXHAUSTED"
    with store.transaction() as db:
        db.execute("UPDATE tasks SET remaining=10 WHERE id=?", (task_id,))

    # 9. Cancel requested
    t_row = store.task(task_id)
    t_body = json.loads(t_row["body"])
    t_body["cancel_requested"] = True
    with store.transaction() as db:
        db.execute("UPDATE tasks SET body=? WHERE id=?", (canonical(t_body), task_id))
    with pytest.raises(Mark2Error) as exc_cancel:
        continue_task(store, task_id)
    assert exc_cancel.value.code == "TASK_TERMINAL"


def test_ac05_process_death_and_concurrent_continue(tmp_path):
    """AC-05: Concurrent Continue raises LEASE_BUSY; process death safely resumes without duplicating effects."""
    proj = make_proj(tmp_path / "proj")
    store = Store(proj)
    v_file = tmp_path / "v.json"
    v_file.write_text(json.dumps(make_two_item_bundle()))
    routes_file, cfgs_file = make_offline_route_and_config(tmp_path)

    # 1. Start task and pause after item 1
    init_res = run(
        store,
        "Concurrency and crash test",
        ["part1 is updated", "part2 is updated"],
        paths=["part1.txt", "part2.txt"],
        size="S",
        risk="low",
        authority_source="host:user",
        execution_mode="local",
        verification_file=v_file,
        routes_file=routes_file,
        provider_configs=cfgs_file,
        max_items=1,
    )
    task_id = init_res["task_id"]

    # 2. Test concurrent Continue protection
    started_first = threading.Event()
    continue_barrier = threading.Event()

    from mark2.orchestration import run_serial as original_run_serial
    def slow_run_serial(*args, **kwargs):
        started_first.set()
        continue_barrier.wait(timeout=5)
        return original_run_serial(*args, **kwargs)

    outcomes = []
    errors = []

    def run_cont():
        s = Store(proj)
        try:
            r = continue_task(s, task_id)
            outcomes.append(r)
        except Exception as e:
            errors.append(e)

    with pytest.MonkeyPatch.context() as mp:
        mp.setattr("mark2.controller.run_serial", slow_run_serial)
        t1 = threading.Thread(target=run_cont)
        t1.start()
        assert started_first.wait(timeout=5), "Thread 1 did not start"

        # Thread 2 attempts to continue while Thread 1 holds the lease
        run_cont()
        continue_barrier.set()
        t1.join(timeout=5)

    assert len(outcomes) == 1, f"Expected 1 success, got {len(outcomes)}"
    assert len(errors) == 1, f"Expected 1 error, got {len(errors)}"
    assert isinstance(errors[0], Mark2Error)
    assert errors[0].code == "LEASE_BUSY"

    # 3. Real process death recovery via child process SIGKILL
    # Start a new 2-item task
    proj2 = make_proj(tmp_path / "proj2")
    store2 = Store(proj2)
    v2 = tmp_path / "v2.json"
    v2.write_text(json.dumps(make_two_item_bundle()))
    r2, c2 = make_offline_route_and_config(tmp_path / "sub2")

    init_res2 = run(
        store2,
        "Crash recovery test",
        ["part1 is updated", "part2 is updated"],
        paths=["part1.txt", "part2.txt"],
        size="S",
        risk="low",
        authority_source="host:user",
        execution_mode="local",
        verification_file=v2,
        routes_file=r2,
        provider_configs=c2,
        max_items=1,
    )
    task_id_2 = init_res2["task_id"]
    t_row_start = store2.task(task_id_2)
    initial_remaining = t_row_start["remaining"]

    with store2.connect() as db:
        initial_patches = db.execute("SELECT count(*) FROM tool_receipts WHERE json_extract(body, '$.tool')='patch.apply'").fetchone()[0]
        initial_inv = db.execute("SELECT count(*) FROM invocations WHERE key LIKE 'worker:%'").fetchone()[0]
    assert initial_patches == 1
    assert initial_inv == 1

    # Spawn child process to continue task with 2-second lease and explicit sync point
    sync_file = tmp_path / "sync.txt"
    child_env = {
        **CLI_ENV,
        "MARK2_SYNC_POINT_FILE": str(sync_file),
        "MARK2_PAUSE_AFTER_SYNC": "1",
        "MARK2_LEASE_SECONDS": "2",
    }
    child_cmd = [
        PY_EXE, "-B", "-m", "mark2", "continue",
        "--project", str(proj2),
        "--task", task_id_2,
        "--json",
    ]
    child_proc = subprocess.Popen(child_cmd, cwd=str(tmp_path), env=child_env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)

    # Wait for child to reach sync point after resume
    t0 = time.time()
    while not sync_file.exists() and time.time() - t0 < 8:
        time.sleep(0.05)
    assert sync_file.exists(), "Child process did not reach sync point after resume"

    # Terminate child process immediately with SIGKILL without allowing finally cleanup
    child_proc.kill()
    child_proc.wait()

    # Attempt to continue immediately in a fresh process: must fail with LEASE_BUSY
    # because the unexpired lease is still held in the database by the killed owner
    cmd_busy = [
        PY_EXE, "-B", "-m", "mark2", "continue",
        "--project", str(proj2),
        "--task", task_id_2,
        "--json",
    ]
    proc_busy = subprocess.run(cmd_busy, cwd=str(tmp_path), env=CLI_ENV, capture_output=True, text=True)
    assert proc_busy.returncode != 0
    assert "LEASE_BUSY" in (proc_busy.stderr + proc_busy.stdout), "Immediate restart while lease unexpired must fail with LEASE_BUSY"

    # Wait for the 2-second lease to naturally expire
    time.sleep(2.2)

    # Recover in fresh child process through supported lease expiration rules
    # (no leases or pending records deleted!)
    proc_recovered = subprocess.run(cmd_busy, cwd=str(tmp_path), env=CLI_ENV, capture_output=True, text=True)
    assert proc_recovered.returncode == 0, f"Recovery failed: {proc_recovered.stderr}\nstdout: {proc_recovered.stdout}"
    out_recov = json.loads(proc_recovered.stdout)
    assert out_recov["stage"] == "AWAITING_ALIGNMENT"
    assert (proj2 / "part1.txt").read_text() == "part 1 done\n"
    assert (proj2 / "part2.txt").read_text() == "part 2 done\n"

    # Assert exact effect and provider-call counts, operation identity, and budget accounting
    with store2.connect() as db:
        final_patches = db.execute("SELECT count(*) FROM tool_receipts WHERE json_extract(body, '$.tool')='patch.apply'").fetchone()[0]
        final_inv = db.execute("SELECT count(*) FROM invocations WHERE key LIKE 'worker:%'").fetchone()[0]
        serial_keys = [r[0] for r in db.execute("SELECT key FROM metadata WHERE key LIKE 'serial-run:%'").fetchall()]
    assert final_patches == 2, "Exact effect count preserved (item 1 not replayed, item 2 executed once)"
    assert final_inv == 2, "Exact provider call count preserved (no duplicated provider invocations)"
    assert serial_keys == [f"serial-run:{task_id_2}:serial-{task_id_2[:8]}"], "Operation identity preserved"

    t_row_end = store2.task(task_id_2)
    # Item 1 consumed 4 operations (100 -> 96), item 2 consumed exactly 5 operations (96 -> 91).
    # Crash and recovery did not burn or duplicate budget.
    assert t_row_end["remaining"] == initial_remaining - 5, "Budget accounted exactly for remaining work"


def test_sentinel_credential_not_persisted_in_artifacts_or_events(tmp_path):
    """Defect 1 regression: provider config credentials never enter task artifacts, events, descriptors, or logs."""
    proj = make_proj(tmp_path / "proj")
    store = Store(proj)
    sentinel = "SENTINEL_DISPOSABLE_SECRET_98765"
    cfg = {
        "mock-route": {
            "model": "mock-model",
            "provider": "mock",
            "api_key": sentinel,
            "secret_token": "OTHER_SECRET_12345",
        }
    }
    v_b = make_two_item_bundle()
    res = run(
        store,
        "Sentinel credential check",
        ["part 1 done", "part 2 done"],
        paths=["part1.txt", "part2.txt"],
        verification=v_b,
        provider_configs=cfg,
    )
    task_id = res["task_id"]

    # Verify sentinel string is NOT in artifacts
    for art_file in (proj / ".mark2" / "artifacts").glob("*"):
        content = art_file.read_text(errors="replace")
        assert sentinel not in content, f"Credential leaked in artifact {art_file}"
        assert "OTHER_SECRET_12345" not in content

    # Verify sentinel string is NOT in SQLite database (events, tasks, metadata)
    with store.connect() as db:
        for table in ("events", "tasks", "metadata", "tool_receipts", "invocations"):
            rows = db.execute(f"SELECT * FROM {table}").fetchall()
            for r in rows:
                row_str = " ".join(str(c) for c in r)
                assert sentinel not in row_str, f"Credential leaked in table {table}: {row_str}"
                assert "OTHER_SECRET_12345" not in row_str


def test_delayed_local_acceptance_with_zero_budget(tmp_path):
    """Defect 2 regression: delayed local evidence-only acceptance succeeds when budget remaining is zero."""
    proj = make_proj(tmp_path / "proj")
    store = Store(proj)
    v_b = make_two_item_bundle()
    r_f, c_f = make_offline_route_and_config(tmp_path / "cfg")

    res = run(
        store,
        "Zero budget acceptance test",
        ["part 1 done", "part 2 done"],
        paths=["part1.txt", "part2.txt"],
        verification=v_b,
        routes_file=r_f,
        provider_configs=c_f,
        authority_source="host:user",
        execution_mode="local",
        max_items=2,
    )
    task_id = res["task_id"]
    assert res.get("stage") == "AWAITING_ALIGNMENT"

    info = alignment_packet(store, task_id, allow_expired=True)
    packet = info["packet"]
    align = {
        "schema": "alignment/v2",
        "packet_ref": info["packet_ref"],
        "original_request_hash": packet["original_request_hash"],
        "steering_version": packet["steering_version"],
        "verdict": "PASS",
        "unresolved_issues": [],
        "criterion_results": [
            {
                "id": "AC-01",
                "status": "satisfied",
                "evidence": [{"receipt_ref": res["checks"]["C-01"]["receipt"], "observation_indexes": [0]}],
                "rationale": "Part 1 matches requirement.",
                "source_refs": [packet["diff_ref"]],
                "limitations": [],
            },
            {
                "id": "AC-02",
                "status": "satisfied",
                "evidence": [{"receipt_ref": res["checks"]["C-02"]["receipt"], "observation_indexes": [0]}],
                "rationale": "Part 2 matches requirement.",
                "source_refs": [packet["diff_ref"]],
                "limitations": [],
            },
        ],
    }

    # Set remaining operation budget to 0
    with store.transaction() as db:
        db.execute("UPDATE tasks SET remaining=0 WHERE id=?", (task_id,))

    # Continue with valid alignment: must reach ACCEPTED without BUDGET_EXHAUSTED
    cont_res = continue_task(store, task_id, alignment=align)
    assert cont_res.get("status") == "ACCEPTED"


def test_invalid_proposals_reject_without_orphan_tasks(tmp_path):
    """Defect 3 regression: invalid proposals reject without leaving orphan tasks."""
    proj = make_proj(tmp_path / "proj")
    store = Store(proj)

    with store.connect() as db:
        count_init = db.execute("SELECT count(*) FROM tasks").fetchone()[0]
    assert count_init == 0

    # 1. Malformed proposal (invalid schema)
    with pytest.raises(Mark2Error) as exc1:
        run(store, "Test 1", ["done"], paths=["f.txt"], plan={"schema": "invalid-schema"})
    assert exc1.value.code == "CONTRACT_INVALID"
    with store.connect() as db:
        assert db.execute("SELECT count(*) FROM tasks").fetchone()[0] == 0

    # 2. Conflicting project ID
    with pytest.raises(Mark2Error) as exc2:
        run(store, "Test 2", ["done"], paths=["f.txt"], plan={"schema": "change-plan/v2", "project_id": "conflicting-proj-id"})
    assert exc2.value.code == "INPUT_CONFLICT"
    with store.connect() as db:
        assert db.execute("SELECT count(*) FROM tasks").fetchone()[0] == 0

    # 3. Conflicting criteria
    with pytest.raises(Mark2Error) as exc3:
        run(store, "Test 3", ["done"], paths=["f.txt"], plan={"schema": "change-plan/v2", "criteria": [{"id": "AC-01", "statement": "conflicting"}]})
    assert exc3.value.code == "INPUT_CONFLICT"
    with store.connect() as db:
        assert db.execute("SELECT count(*) FROM tasks").fetchone()[0] == 0

    # 4. Malformed list fields
    with pytest.raises(Mark2Error) as exc4:
        run(store, "Test 4", ["done"], paths=["f.txt"], plan={"schema": "change-plan/v2", "tasks": "not-a-list"})
    assert exc4.value.code == "CONTRACT_INVALID"
    with store.connect() as db:
        assert db.execute("SELECT count(*) FROM tasks").fetchone()[0] == 0
