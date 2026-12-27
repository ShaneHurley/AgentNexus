"""Gap 2: Automatic Continue tests and verification."""
import copy
import json
import os
from pathlib import Path
import subprocess
import sys
import pytest

from mark2.alignment import alignment_packet
from mark2.bootstrap import preview, apply
from mark2.controller import run, continue_task
from mark2.errors import Mark2Error
from mark2.runtime import Runtime
from mark2.state import Store
from mark2.util import canonical, digest
from tests.gap1_helpers import exact_bundle
from tests.test_compact_controller import TrackingWorker
from tests.test_dispatch import route


def make_project(tmp_path):
    f1 = tmp_path / "part1.txt"
    f2 = tmp_path / "part2.txt"
    f1.write_text("part 1 old\n")
    f2.write_text("part 2 old\n")
    tx = preview(tmp_path)
    apply(tmp_path, tx["transaction_id"], tx["expected_hash"])
    policy = tmp_path / ".mark2/policies.json"
    val = json.loads(policy.read_text())
    val["allow_local_checks"] = True
    policy.write_text(json.dumps(val))
    return tmp_path


def make_two_item_bundle():
    return {
        "schema": "compact-verification/v1",
        "checks": [
            {
                "id": "C-01",
                "argv": [sys.executable, "-B", "-c", "import sys; sys.exit(0)"],
                "cwd": ".",
                "timeout_seconds": 10,
                "expected_exit_code": 0,
                "method_refs": ["V-01"],
                "required_inputs": ["part1.txt"],
                "environment": {"kind": "local", "image": None},
                "expectations": [
                    {"kind": "file_equals", "path": "part1.txt", "value": "part 1 done\n"},
                ],
            },
            {
                "id": "C-02",
                "argv": [sys.executable, "-B", "-c", "import sys; sys.exit(0)"],
                "cwd": ".",
                "timeout_seconds": 10,
                "expected_exit_code": 0,
                "method_refs": ["V-02"],
                "required_inputs": ["part2.txt"],
                "environment": {"kind": "local", "image": None},
                "expectations": [
                    {"kind": "file_equals", "path": "part2.txt", "value": "part 2 done\n"},
                ],
            },
        ],
        "methods": [
            {
                "id": "V-01",
                "criterion_id": "AC-01",
                "behavior_under_test": "part 1 update",
                "method_kind": "exact_text",
                "oracle_source": {"kind": "user_requirement", "ref": "task:AC-01", "hash": digest(b"part1")},
                "required_inputs": ["part1.txt"],
                "fixture_or_environment": "disposable snapshot",
                "expected_observation": "part 1 updated",
                "counterexample_or_negative_control": "mismatch fails",
                "coverage_limits": [],
                "independence_level": "requirement_based",
            },
            {
                "id": "V-02",
                "criterion_id": "AC-02",
                "behavior_under_test": "part 2 update",
                "method_kind": "exact_text",
                "oracle_source": {"kind": "user_requirement", "ref": "task:AC-02", "hash": digest(b"part2")},
                "required_inputs": ["part2.txt"],
                "fixture_or_environment": "disposable snapshot",
                "expected_observation": "part 2 updated",
                "counterexample_or_negative_control": "mismatch fails",
                "coverage_limits": [],
                "independence_level": "requirement_based",
            },
        ],
    }


def test_happy_path_pause_continue_by_task_id_to_terminal(tmp_path):
    """Happy path: pause -> continue by task ID only; runs to terminal outcome without duplicate work."""
    proj = make_project(tmp_path)
    store = Store(proj)
    worker = TrackingWorker(proj, {
        "part1.txt": "part 1 done\n",
        "part2.txt": "part 2 done\n",
    })
    routes = [route("implementer", risk="low", effort="low")]

    # Run stage 1 (max_items=1 pauses after first item)
    first_res = run(
        store,
        "Update two parts sequentially",
        ["part1 is updated", "part2 is updated"],
        paths=["part1.txt", "part2.txt"],
        size="S",
        risk="low",
        authority_source="human:operator",
        execution_mode="local",
        verification=make_two_item_bundle(),
        routes=routes,
        provider_factory=lambda _: worker,
        max_items=1,
    )
    assert first_res["status"] in {"PAUSED", "CHECKPOINTED"}
    assert first_res["checkpoint_ref"] is not None
    task_id = first_res["task_id"]
    calls_turn_1 = len(worker.calls)
    assert calls_turn_1 == 2  # implementer + verification check turns for item 1

    # Resume by task_id ONLY (no checkpoint_ref passed)
    resumed_res = continue_task(
        store,
        task_id,
        execution_mode="local",
        routes=routes,
        provider_factory=lambda _: worker,
    )
    assert resumed_res["stage"] == "AWAITING_ALIGNMENT"
    # Item 1 was NOT re-executed: exactly 2 new calls for item 2
    assert len(worker.calls) == 4
    assert (proj / "part1.txt").read_text() == "part 1 done\n"
    assert (proj / "part2.txt").read_text() == "part 2 done\n"

    # Close out with valid alignment packet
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
                "evidence": [{"receipt_ref": resumed_res["checks"]["C-01"]["receipt"], "observation_indexes": [0]}],
                "rationale": "Part 1 matches requirement.",
                "source_refs": [packet["diff_ref"]],
                "limitations": [],
            },
            {
                "id": "AC-02",
                "status": "satisfied",
                "evidence": [{"receipt_ref": resumed_res["checks"]["C-02"]["receipt"], "observation_indexes": [0]}],
                "rationale": "Part 2 matches requirement.",
                "source_refs": [packet["diff_ref"]],
                "limitations": [],
            },
        ],
    }
    final_res = continue_task(
        store,
        task_id,
        execution_mode="local",
        routes=routes,
        provider_factory=lambda _: worker,
        alignment=align,
    )
    assert final_res["status"] == "SIMULATED"
    assert final_res["completion_state"]["accepted"] is False
    assert final_res["completion_state"]["provider_live_certified"] is False
    # No extra worker provider calls during alignment closeout
    assert len(worker.calls) == 4


def test_error_checkpoint_not_found(tmp_path):
    """continue_task rejects with CHECKPOINT_NOT_FOUND when paused task has no continuations."""
    proj = make_project(tmp_path)
    store = Store(proj)
    runtime = Runtime(store)
    started = runtime.start("test", [{"id": "AC-01", "statement": "test"}], paths=["part1.txt"])
    task_id = started["task_id"]

    # Artificially set status to PAUSED without inserting any continuation
    with store.transaction() as db:
        db.execute("UPDATE tasks SET status='PAUSED' WHERE id=?", (task_id,))

    with pytest.raises(Mark2Error) as exc:
        continue_task(store, task_id)
    assert exc.value.code == "CHECKPOINT_NOT_FOUND"


def test_error_task_terminal(tmp_path):
    """continue_task rejects cancelled or terminal tasks with TASK_TERMINAL."""
    proj = make_project(tmp_path)
    store = Store(proj)
    runtime = Runtime(store)
    started = runtime.start("test", [{"id": "AC-01", "statement": "test"}], paths=["part1.txt"])
    task_id = started["task_id"]

    for term_status in ["ACCEPTED", "SIMULATED", "CANCELLED", "FAILED"]:
        with store.transaction() as db:
            db.execute("UPDATE tasks SET status=? WHERE id=?", (term_status, task_id))
        with pytest.raises(Mark2Error) as exc:
            continue_task(store, task_id)
        assert exc.value.code == "TASK_TERMINAL"


def test_error_stale_task_revision(tmp_path):
    """continue_task rejects with STALE_TASK_REVISION if task revision or steering version diverged."""
    proj = make_project(tmp_path)
    store = Store(proj)
    worker = TrackingWorker(proj, {"part1.txt": "part 1 done\n", "part2.txt": "part 2 done\n"})
    routes = [route("implementer", risk="low", effort="low")]

    first_res = run(
        store,
        "Update two parts sequentially",
        ["part1 is updated", "part2 is updated"],
        paths=["part1.txt", "part2.txt"],
        size="S",
        risk="low",
        authority_source="human:operator",
        execution_mode="local",
        verification=make_two_item_bundle(),
        routes=routes,
        provider_factory=lambda _: worker,
        max_items=1,
    )
    task_id = first_res["task_id"]

    # Diverge task revision in database
    with store.transaction() as db:
        db.execute("UPDATE tasks SET revision = revision + 5 WHERE id=?", (task_id,))

    with pytest.raises(Mark2Error) as exc:
        continue_task(store, task_id)
    assert exc.value.code == "STALE_TASK_REVISION"


def test_error_policy_invalid(tmp_path):
    """continue_task rejects unknown execution and closeout policies with POLICY_INVALID."""
    proj = make_project(tmp_path)
    store = Store(proj)
    runtime = Runtime(store)
    started = runtime.start("test", [{"id": "AC-01", "statement": "test"}], paths=["part1.txt"])
    task_id = started["task_id"]

    with pytest.raises(Mark2Error) as exc_exec:
        continue_task(store, task_id, execution_policy="unknown_policy")
    assert exc_exec.value.code == "POLICY_INVALID"

    with pytest.raises(Mark2Error) as exc_close:
        continue_task(store, task_id, closeout_policy="unknown_closeout")
    assert exc_close.value.code == "POLICY_INVALID"


def test_process_restart_preserves_run_config(tmp_path):
    """Simulate process restart: instantiate new Store/Runtime; continue by task ID only; verify preserved policies and verification."""
    proj = make_project(tmp_path)
    store = Store(proj)
    worker = TrackingWorker(proj, {
        "part1.txt": "part 1 done\n",
        "part2.txt": "part 2 done\n",
    })
    routes = [route("implementer", risk="low", effort="low")]
    v_bundle = make_two_item_bundle()
    v_file = tmp_path / "custom_verification.json"
    v_file.write_text(json.dumps(v_bundle))

    # Run with explicit non-default policies and verification file
    init_res = run(
        store,
        "Update two parts sequentially",
        ["part1 is updated", "part2 is updated"],
        paths=["part1.txt", "part2.txt"],
        size="S",
        risk="low",
        authority_source="human:operator",
        execution_mode="local",
        execution_policy="strict_execution_window",
        closeout_policy="preserve_delayed_closeout",
        verification_file=v_file,
        routes=routes,
        provider_factory=lambda _: worker,
        max_items=1,
    )
    assert init_res["status"] in {"PAUSED", "CHECKPOINTED"}
    task_id = init_res["task_id"]
    remaining_budget_after_stage_1 = init_res["budget"]
    assert remaining_budget_after_stage_1 < 100

    # Simulate process termination & restart by dropping old instances
    del store
    del worker

    # New Store and Runtime instances on the same directory
    new_store = Store(proj)
    new_runtime = Runtime(new_store)
    new_worker = TrackingWorker(proj, {
        "part1.txt": "part 1 done\n",
        "part2.txt": "part 2 done\n",
    })

    # Continue by task_id ONLY - no policies, budget, or verification supplied
    continued = continue_task(
        new_store,
        task_id,
        execution_mode="local",
        routes=routes,
        provider_factory=lambda _: new_worker,
    )

    # Verify that run config was preserved across restart
    assert continued["execution_policy"] == "strict_execution_window"
    assert continued["closeout_policy"] == "preserve_delayed_closeout"
    assert continued["verification_file"] == str(v_file)
    assert 0 < continued["budget"] <= remaining_budget_after_stage_1
    assert continued["stage"] == "AWAITING_ALIGNMENT"

    # Verify stored plan retained verification
    stored_task = new_store.task(task_id)
    task_body = json.loads(stored_task["body"])
    with new_store.connect() as db:
        p_row = db.execute("SELECT body FROM plans WHERE hash=?", (task_body["plan_hash"],)).fetchone()
    assert p_row is not None
    plan_data = json.loads(p_row[0])
    assert len(plan_data["methods"]) == 2
    assert len(plan_data["checks"]) == 2


def test_cli_subprocess_continue_by_task_id_only(tmp_path):
    """CLI subprocess: run to paused state with max_items=1, then mark2 continue without --checkpoint."""
    proj = make_project(tmp_path)
    store = Store(proj)
    worker = TrackingWorker(proj, {
        "part1.txt": "part 1 done\n",
        "part2.txt": "part 2 done\n",
    })
    routes = [route("implementer", risk="low", effort="low")]
    v_bundle = make_two_item_bundle()

    # 1. Run to paused state with max_items=1
    first_res = run(
        store,
        "Update two parts sequentially",
        ["part1 is updated", "part2 is updated"],
        paths=["part1.txt", "part2.txt"],
        size="S",
        risk="low",
        authority_source="human:operator",
        execution_mode="local",
        verification=v_bundle,
        routes=routes,
        provider_factory=lambda _: worker,
        max_items=1,
    )
    assert first_res["status"] in {"PAUSED", "CHECKPOINTED"}
    task_id = first_res["task_id"]

    # 2. Run CLI subprocess: mark2 continue --project <proj> --task <task_id> WITHOUT --checkpoint
    repo_src = str(Path(__file__).resolve().parents[1] / "src")
    merged_env = {**dict(os.environ), "PYTHONPATH": repo_src, "PYTHONDONTWRITEBYTECODE": "1"}

    cmd_continue = [
        sys.executable, "-B", "-m", "mark2",
        "continue",
        "--project", str(proj),
        "--task", task_id,
        "--execution-mode", "local",
        "--json",
    ]
    proc_cont = subprocess.run(cmd_continue, capture_output=True, text=True, env=merged_env, cwd=str(proj))
    assert proc_cont.returncode == 0, f"continue error: {proc_cont.stderr}\nstdout: {proc_cont.stdout}"
    data_cont = json.loads(proc_cont.stdout)
    # The task was resumed from PAUSED/CHECKPOINTED to READY_TO_BUILD without requiring --checkpoint!
    assert data_cont["status"] == "READY_TO_BUILD"
    assert data_cont["stage"] == "BUILD"
    assert store.task(task_id)["status"] == "READY_TO_BUILD"


def test_error_checkpoint_corrupt(tmp_path):
    """Corrupt continuation record raises CHECKPOINT_CORRUPT."""
    proj = make_project(tmp_path)
    store = Store(proj)
    worker = TrackingWorker(proj, {"part1.txt": "part 1 done\n", "part2.txt": "part 2 done\n"})
    routes = [route("implementer", risk="low", effort="low")]

    first_res = run(
        store,
        "Update two parts sequentially",
        ["part1 is updated", "part2 is updated"],
        paths=["part1.txt", "part2.txt"],
        size="S",
        risk="low",
        authority_source="human:operator",
        execution_mode="local",
        verification=make_two_item_bundle(),
        routes=routes,
        provider_factory=lambda _: worker,
        max_items=1,
    )
    task_id = first_res["task_id"]

    # Corrupt the continuation record in the database
    with store.transaction() as db:
        db.execute("UPDATE continuations SET body='{corrupt-non-json' WHERE task_id=?", (task_id,))

    with pytest.raises(Mark2Error) as exc:
        continue_task(store, task_id)
    assert exc.value.code == "CHECKPOINT_CORRUPT"


def test_error_checkpoint_consumed_on_duplicate_continuation(tmp_path):
    """Continuing twice from the same checkpoint raises CHECKPOINT_CONSUMED."""
    proj = make_project(tmp_path)
    store = Store(proj)
    worker = TrackingWorker(proj, {"part1.txt": "part 1 done\n", "part2.txt": "part 2 done\n"})
    routes = [route("implementer", risk="low", effort="low")]

    first_res = run(
        store,
        "Update two parts sequentially",
        ["part1 is updated", "part2 is updated"],
        paths=["part1.txt", "part2.txt"],
        size="S",
        risk="low",
        authority_source="human:operator",
        execution_mode="local",
        verification=make_two_item_bundle(),
        routes=routes,
        provider_factory=lambda _: worker,
        max_items=1,
    )
    task_id = first_res["task_id"]
    checkpoint_ref = first_res["checkpoint_ref"]

    # First continue succeeds and consumes checkpoint
    res = continue_task(
        store,
        task_id,
        execution_mode="local",
        routes=routes,
        provider_factory=lambda _: worker,
    )
    assert res["stage"] == "AWAITING_ALIGNMENT"

    # Second continue with the same explicit checkpoint_ref fails with CHECKPOINT_CONSUMED
    with pytest.raises(Mark2Error) as exc:
        continue_task(
            store,
            task_id,
            checkpoint_ref=checkpoint_ref,
            execution_mode="local",
            routes=routes,
            provider_factory=lambda _: worker,
        )
    assert exc.value.code == "CHECKPOINT_CONSUMED"

    # Also: if task is in PAUSED and continue_task is called by task_id only, latest continuation is consumed -> CHECKPOINT_CONSUMED
    with store.transaction() as db:
        db.execute("UPDATE tasks SET status='PAUSED' WHERE id=?", (task_id,))
    with pytest.raises(Mark2Error) as exc2:
        continue_task(
            store,
            task_id,
            execution_mode="local",
            routes=routes,
            provider_factory=lambda _: worker,
        )
    assert exc2.value.code == "CHECKPOINT_CONSUMED"


def test_legacy_task_without_gap2_body_keys_can_continue(tmp_path):
    """Tasks created before Gap 2 (without closeout_policy/verification_file/verification in body) continue cleanly without hash mismatch."""
    proj = make_project(tmp_path)
    store = Store(proj)
    worker = TrackingWorker(proj, {"part1.txt": "part 1 done\n", "part2.txt": "part 2 done\n"})
    routes = [route("implementer", risk="low", effort="low")]

    first_res = run(
        store,
        "Update two parts sequentially",
        ["part1 is updated", "part2 is updated"],
        paths=["part1.txt", "part2.txt"],
        size="S",
        risk="low",
        authority_source="human:operator",
        execution_mode="local",
        verification=make_two_item_bundle(),
        routes=routes,
        provider_factory=lambda _: worker,
        max_items=1,
    )
    task_id = first_res["task_id"]

    # Strip any Gap 2 added keys from tasks.body in SQLite to simulate a legacy pre-Gap 2 task record
    with store.transaction() as db:
        t_row = store.task(task_id)
        t_body = json.loads(t_row["body"])
        t_body.pop("closeout_policy", None)
        t_body.pop("verification_file", None)
        t_body.pop("verification", None)
        db.execute("UPDATE tasks SET body=? WHERE id=?", (canonical(t_body), task_id))

    # Verify that continuing this legacy task succeeds without original_request_hash or plan_hash error
    res = continue_task(
        store,
        task_id,
        execution_mode="local",
        routes=routes,
        provider_factory=lambda _: worker,
    )
    assert res["stage"] == "AWAITING_ALIGNMENT"


def test_crash_after_resume_before_next_checkpoint_allows_continue_recovery(tmp_path):
    """Crash after resume but before next checkpoint must allow recovery without re-running completed work."""
    proj = make_project(tmp_path)
    store = Store(proj)
    worker = TrackingWorker(proj, {"part1.txt": "part 1 done\n", "part2.txt": "part 2 done\n"})
    routes = [route("implementer", risk="low", effort="low")]

    # 1. Start task and pause after item 1
    first_res = run(
        store,
        "Update two parts sequentially",
        ["part1 is updated", "part2 is updated"],
        paths=["part1.txt", "part2.txt"],
        size="S",
        risk="low",
        authority_source="human:operator",
        execution_mode="local",
        verification=make_two_item_bundle(),
        routes=routes,
        provider_factory=lambda _: worker,
        max_items=1,
    )
    task_id = first_res["task_id"]
    assert len(worker.calls) == 2, "Item 1 executed with 2 calls"

    # 2. Simulate crash during continue_task: resume succeeds, then a crash occurs before work completes
    def crash_during_serial(*args, **kwargs):
        raise RuntimeError("Simulated process crash after resume before next checkpoint")

    with pytest.MonkeyPatch.context() as mp:
        mp.setattr("mark2.controller.run_serial", crash_during_serial)
        with pytest.raises(RuntimeError) as exc_info:
            continue_task(
                store,
                task_id,
                execution_mode="local",
                routes=routes,
                provider_factory=lambda _: worker,
            )
        assert "Simulated process crash" in str(exc_info.value)

    # Note: resume() transitioned the task to READY_TO_BUILD and consumed the continuation in the same transaction
    task_after_crash = store.task(task_id)
    assert task_after_crash["status"] == "READY_TO_BUILD"
    assert json.loads(task_after_crash["body"]).get("resumed_from") == first_res["checkpoint_ref"]

    # 3. Fresh Store/Runtime: continue_task by task ID must succeed and reach AWAITING_ALIGNMENT
    fresh_store = Store(proj)
    fresh_worker = TrackingWorker(proj, {"part1.txt": "part 1 done\n", "part2.txt": "part 2 done\n"})
    res = continue_task(
        fresh_store,
        task_id,
        execution_mode="local",
        routes=routes,
        provider_factory=lambda _: fresh_worker,
    )
    assert res["stage"] == "AWAITING_ALIGNMENT"
    # Item 1 was NOT re-run: fresh_worker only executed item 2 (2 calls)!
    assert len(fresh_worker.calls) == 2


def test_concurrent_double_resume_rejects_second_caller(tmp_path):
    """Two concurrent continue_task calls on the same paused task -> exactly one proceeds, second raises LEASE_BUSY."""
    import threading
    from mark2.orchestration import run_serial as original_run_serial
    proj = make_project(tmp_path)
    store = Store(proj)
    worker = TrackingWorker(proj, {"part1.txt": "part 1 done\n", "part2.txt": "part 2 done\n"})
    routes = [route("implementer", risk="low", effort="low")]

    first_res = run(
        store,
        "Update two parts sequentially",
        ["part1 is updated", "part2 is updated"],
        paths=["part1.txt", "part2.txt"],
        size="S",
        risk="low",
        authority_source="human:operator",
        execution_mode="local",
        verification=make_two_item_bundle(),
        routes=routes,
        provider_factory=lambda _: worker,
        max_items=1,
    )
    task_id = first_res["task_id"]

    started_first = threading.Event()
    continue_barrier = threading.Event()

    def slow_run_serial(*args, **kwargs):
        started_first.set()
        continue_barrier.wait(timeout=5)
        return original_run_serial(*args, **kwargs)

    outcomes = []
    errors = []

    def run_continue():
        s = Store(proj)
        w = TrackingWorker(proj, {"part1.txt": "part 1 done\n", "part2.txt": "part 2 done\n"})
        try:
            r = continue_task(s, task_id, execution_mode="local", routes=routes, provider_factory=lambda _: w)
            outcomes.append(r)
        except Exception as e:
            errors.append(e)

    with pytest.MonkeyPatch.context() as mp:
        mp.setattr("mark2.controller.run_serial", slow_run_serial)
        t1 = threading.Thread(target=run_continue)
        t1.start()
        assert started_first.wait(timeout=5), "Thread 1 did not start"

        # Thread 2 attempts to continue while Thread 1 holds the lease
        run_continue()
        continue_barrier.set()
        t1.join(timeout=5)

    assert len(outcomes) == 1, f"Expected exactly 1 successful continue, got {len(outcomes)}"
    assert len(errors) == 1, f"Expected exactly 1 error, got {len(errors)}"
    assert isinstance(errors[0], Mark2Error)
    assert errors[0].code == "LEASE_BUSY"
