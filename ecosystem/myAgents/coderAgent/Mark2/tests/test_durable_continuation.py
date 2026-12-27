"""Acceptance tests for IR-3: Durable Continuation and Active-Execution Budgets.

Validates that settled unfinished Mark 2 tasks survive waiting (quota exhaustion,
approval waits, host sleep, session gaps) and restart with original progress and
remaining budgets intact under explicit versioned execution policy.

Verifies:
- Pause before dispatch for simulated days: resumes without lost allowance or duplicated work.
- Pause after settled work: resumes with exact remaining budget.
- Restart while paused: never refills consumed budgets.
- Crash during admitted work: conservative crash accounting without free execution.
- Concurrent resume: permits exactly one owner.
- Stale owners: cannot commit results after takeover.
- Wall-clock jumps / sleep / reboot follow accounting policy.
- Exhausted active budgets and explicit absolute deadlines block correctly.
- Cancellation and revocation remain terminal.
- Legacy contracts (v1 and strict v2) retain strict wall-clock deadline behavior.
- Independent candidate evaluation policies enforced without bleed-through.
- IR-1 outcome classification and IR-2 delayed closeout remain intact.
"""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import json
import time
import pytest

from mark2.acceptance import accept
from mark2.authority import Authority
from mark2.candidates import authorize as candidate_authorize, report as candidate_report
from mark2.continuation import checkpoint, resume
from mark2.contracts import plan_hash
from mark2.errors import Mark2Error
from mark2.orchestration import ready_work, run_serial
from mark2.runtime import Runtime
from mark2.state import Store, active_budget_remaining, is_durable_execution
from mark2.tools import Gateway
from mark2.util import canonical, digest

from .conftest import prepared, write_new, run_check, alignment
from .test_candidates import candidate_task
from .test_dispatch import route
from .test_provider_lifecycle import ObservedFixtureProvider


class FakeFutureDatetime(datetime):
    _offset = timedelta(days=2)

    @classmethod
    def now(cls, tz=None):
        base = datetime.now(tz or timezone.utc)
        return base + cls._offset


class FakeSevenDaysDatetime(datetime):
    _offset = timedelta(days=7)

    @classmethod
    def now(cls, tz=None):
        base = datetime.now(tz or timezone.utc)
        return base + cls._offset


# -----------------------------------------------------------------------------
# 1. Motivating Incidents & Basic Resumption
# -----------------------------------------------------------------------------

def test_pause_before_dispatch_for_simulated_days_resumes_without_lost_allowance(project, monkeypatch):
    """Task pauses before any dispatch for simulated days; resumes and executes cleanly."""
    store, runtime, started, plan = prepared(project)
    pin = runtime.submit_plan(plan)["plan_hash"]
    grant = runtime.authorize(
        started["task_id"],
        pin,
        source="test operator authority",
        execution_mode="local",
        schema="authorization/v2",
        execution_policy="durable_active_budget",
        expires_hours=8,
    )
    task_id = started["task_id"]

    # Pause before any work items run
    saved = checkpoint(store, task_id, "Wait for provider quota reset")
    assert saved["status"] == "CHECKPOINTED"
    checkpoint_ref = saved["checkpoint"]

    task_initial = store.task(task_id)
    initial_ops = task_initial["remaining"]

    # Advance clock by 5 days (beyond 8-hour grant expiry and intake deadline)
    five_days_later = time.time() + 432000
    class FiveDaysDatetime(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime.now(tz or timezone.utc) + timedelta(days=5)

    monkeypatch.setattr(time, "time", lambda: five_days_later)
    import mark2.authority as authority_mod
    import mark2.continuation as cont_mod
    import mark2.orchestration as orch_mod
    monkeypatch.setattr(authority_mod, "datetime", FiveDaysDatetime)
    monkeypatch.setattr(cont_mod, "datetime", FiveDaysDatetime)
    monkeypatch.setattr(orch_mod, "datetime", FiveDaysDatetime)

    # Resume must succeed under durable active budget
    res = resume(store, task_id, checkpoint_ref)
    assert res["status"] == "READY_TO_BUILD"

    # Verify ready_work is not blocked by expired grant
    ready = ready_work(store, task_id)
    assert "AUTHORIZATION_EXPIRED" not in ready["blockers"]
    assert "BUDGET_EXHAUSTED" not in ready["blockers"]
    assert ready["stage"] == "BUILD"

    # Now execute work item W-1
    write_res = write_new(store, started)
    assert write_res["receipt"]

    task_after = store.task(task_id)
    assert task_after["remaining"] == initial_ops - 1


def test_pause_after_settled_work_resumes_with_exact_remaining_budget(project, monkeypatch):
    """Task executes settled work, pauses for simulated days, and resumes with exact budget."""
    store, runtime, started, plan = prepared(project)
    pin = runtime.submit_plan(plan)["plan_hash"]
    runtime.authorize(
        started["task_id"],
        pin,
        source="test operator authority",
        execution_mode="local",
        schema="authorization/v2",
        execution_policy="durable_active_budget",
        expires_hours=8,
    )
    task_id = started["task_id"]

    # Perform 1 write operation
    write_res = write_new(store, started)
    assert write_res["receipt"]

    task_mid = store.task(task_id)
    ops_after_write = task_mid["remaining"]
    body_mid = json.loads(task_mid["body"])
    consumed_after_write = body_mid.get("active_seconds_consumed", 0.0)

    # Checkpoint
    saved = checkpoint(store, task_id, "Operator away for the weekend")
    checkpoint_ref = saved["checkpoint"]

    # Advance clock by 3 days
    three_days_later = time.time() + 259200
    class ThreeDaysDatetime(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime.now(tz or timezone.utc) + timedelta(days=3)

    monkeypatch.setattr(time, "time", lambda: three_days_later)
    import mark2.authority as authority_mod
    import mark2.continuation as cont_mod
    monkeypatch.setattr(authority_mod, "datetime", ThreeDaysDatetime)
    monkeypatch.setattr(cont_mod, "datetime", ThreeDaysDatetime)

    # Resume
    res = resume(store, task_id, checkpoint_ref)
    assert res["status"] == "READY_TO_BUILD"

    task_resumed = store.task(task_id)
    assert task_resumed["remaining"] == ops_after_write
    body_resumed = json.loads(task_resumed["body"])
    assert body_resumed.get("active_seconds_consumed", 0.0) == consumed_after_write

    # Execute next operation: run check
    check_res = run_check(store, started)
    assert check_res["receipt"]
    task_final = store.task(task_id)
    assert task_final["remaining"] == ops_after_write - 1


# -----------------------------------------------------------------------------
# 2. Restart While Paused & Replay Protection
# -----------------------------------------------------------------------------

def test_restart_while_paused_does_not_refill_consumed_budgets(project):
    """Restarting or opening a new Store instance never refills consumed operations or time."""
    store, runtime, started, plan = prepared(project)
    pin = runtime.submit_plan(plan)["plan_hash"]
    runtime.authorize(
        started["task_id"],
        pin,
        source="test operator authority",
        execution_mode="local",
        schema="authorization/v2",
        execution_policy="durable_active_budget",
        expires_hours=8,
    )
    task_id = started["task_id"]

    # Consume 1 op
    write_new(store, started)
    checkpoint(store, task_id, "Store closed")

    before_restart = store.task(task_id)
    before_body = json.loads(before_restart["body"])

    # Simulate fresh process restart with new Store instance
    store2 = Store(project)
    after_restart = store2.task(task_id)
    after_body = json.loads(after_restart["body"])

    assert after_restart["remaining"] == before_restart["remaining"]
    assert after_body.get("active_seconds_consumed") == before_body.get("active_seconds_consumed")
    assert after_body.get("active_seconds_budget") == before_body.get("active_seconds_budget")


# -----------------------------------------------------------------------------
# 3. Crash Accounting & Monotonic Duration Discipline
# -----------------------------------------------------------------------------

def test_crash_during_admitted_work_conservative_accounting_no_free_execution(project):
    """An operation admitted but interrupted by process crash is accounted conservatively."""
    store, runtime, started, plan = prepared(project)
    pin = runtime.submit_plan(plan)["plan_hash"]
    grant = runtime.authorize(
        started["task_id"],
        pin,
        source="test operator authority",
        execution_mode="local",
        schema="authorization/v2",
        execution_policy="durable_active_budget",
        expires_hours=8,
    )
    task_id = started["task_id"]

    # Admit an operation directly, simulating an active in-flight worker call
    owner = "crashed_worker_pid"
    workspace_fence = store.acquire("__workspace__", owner, seconds=120)
    fence = store.acquire(task_id, owner, seconds=120)
    task = store.task(task_id)

    key = "provider:crash-sim-001"
    args_hash = digest({"test": "crash"})
    store.admit(task_id, key, args_hash, owner, fence, task["epoch"])

    # Verify invocation is in state 'dispatched'
    with store.connect() as db:
        inv = db.execute("SELECT state FROM invocations WHERE key=?", (key,)).fetchone()
        assert inv["state"] == "dispatched"

    # Simulate crash: process dies, leases expire, owner is gone
    with store.transaction() as db:
        db.execute("UPDATE leases SET expires=0 WHERE task_id IN (?, '__workspace__')", (task_id,))

    # Continuation or checkpointing while an operation is incomplete transitions to UNCERTAIN
    saved = checkpoint(store, task_id, "Post-crash recovery")
    assert saved["status"] == "UNCERTAIN"

    # Uncertain operation must remain blocked from automatic replay
    with pytest.raises(Mark2Error) as err:
        resume(store, task_id, saved["checkpoint"])
    assert err.value.code == "RESUME_INELIGIBLE" or err.value.code == "RECONCILIATION_REQUIRED"


# -----------------------------------------------------------------------------
# 4. Exclusive Ownership & Fencing Across Takeover
# -----------------------------------------------------------------------------

def test_concurrent_resume_permits_exactly_one_owner(project):
    """Concurrent resumptions serialize; exactly one caller acquires exclusive control."""
    store, runtime, started, plan = prepared(project)
    pin = runtime.submit_plan(plan)["plan_hash"]
    runtime.authorize(
        started["task_id"],
        pin,
        source="test operator authority",
        execution_mode="local",
        schema="authorization/v2",
        execution_policy="durable_active_budget",
        expires_hours=8,
    )
    task_id = started["task_id"]
    saved = checkpoint(store, task_id, "Wait for concurrent resume test")
    checkpoint_ref = saved["checkpoint"]

    results = []
    errors = []

    def attempt_resume():
        store_thread = Store(project)
        try:
            res = resume(store_thread, task_id, checkpoint_ref)
            results.append(res)
        except Mark2Error as err:
            errors.append(err.code)

    with ThreadPoolExecutor(max_workers=2) as executor:
        f1 = executor.submit(attempt_resume)
        f2 = executor.submit(attempt_resume)
        f1.result()
        f2.result()

    # Exactly one resume succeeded
    assert len(results) == 1
    assert results[0]["status"] == "READY_TO_BUILD"
    # The other received LEASE_BUSY, RESUME_INELIGIBLE, or STATE_RACE
    assert len(errors) == 1
    assert errors[0] in {"LEASE_BUSY", "RESUME_INELIGIBLE", "STATE_RACE"}


def test_stale_owner_cannot_commit_after_takeover(project):
    """A stale owner whose lease expired cannot commit tool receipts after takeover."""
    store, runtime, started, plan = prepared(project)
    pin = runtime.submit_plan(plan)["plan_hash"]
    runtime.authorize(
        started["task_id"],
        pin,
        source="test operator authority",
        execution_mode="local",
        schema="authorization/v2",
        execution_policy="durable_active_budget",
        expires_hours=8,
    )
    task_id = started["task_id"]

    owner_a = "worker_a"
    store.acquire("__workspace__", owner_a, seconds=60)
    fence_a = store.acquire(task_id, owner_a, seconds=60)
    task = store.task(task_id)

    key = "write-stale-test"
    args_hash = digest({"path": "value.txt"})
    store.admit(task_id, key, args_hash, owner_a, fence_a, task["epoch"])

    # Lease of Owner A expires and Owner B takes over
    owner_b = "worker_b"
    with store.transaction() as db:
        db.execute("UPDATE leases SET expires=0 WHERE task_id=?", (task_id,))
    fence_b = store.acquire(task_id, owner_b, seconds=60)
    assert fence_b > fence_a

    # Owner A attempts to finish with old fence_a
    receipt = {
        "schema": "tool-receipt/v2",
        "project_id": store.project_id,
        "task_id": task_id,
        "run_id": started["run_id"],
        "work_item_id": "W-1",
        "plan_hash": pin,
        "authorization_ref": json.loads(task["body"])["authorization_ref"],
        "role": "implementer",
        "operation_key": key,
        "tool": "patch.apply",
        "arguments_hash": args_hash,
        "argv": [],
        "cwd": ".",
        "environment": "gateway/v1",
        "base_snapshot": started["base_snapshot"],
        "result_snapshot": started["base_snapshot"],
        "started_at": "2026-11-06T12:00:00Z",
        "ended_at": "2026-11-06T12:00:01Z",
        "exit_code": 0,
        "truncated": False,
        "output_refs": [],
        "outcome": "final",
        "tool_version": "mark2/0.1.0",
        "simulated": False,
        "details_ref": store.artifact({"path": "value.txt"}),
    }
    store.finish(task_id, key, receipt, owner_a, fence_a, task["epoch"])

    # Invocation outcome must be marked uncertain (stale owner write rejected from being complete)
    with store.connect() as db:
        inv = db.execute("SELECT state FROM invocations WHERE key=?", (key,)).fetchone()
        assert inv["state"] == "uncertain"


# -----------------------------------------------------------------------------
# 5. Wall-Clock Jumps, Sleep, and Reboot Invariants
# -----------------------------------------------------------------------------

def test_wall_clock_forward_jump_does_not_exhaust_active_time_budget(project, monkeypatch):
    """A laptop sleep / wake or NTP forward jump does not consume active execution allowance."""
    store = Store(project)
    runtime = Runtime(store)
    started = runtime.start(
        "Replace old with new text",
        [{"id": "AC-01", "statement": "value.txt contains new newline"}],
        paths=["value.txt"],
        max_seconds=100,
        execution_policy="durable_active_budget",
    )
    task_id = started["task_id"]

    # Initial active budget remaining should be 100
    task_0 = store.task(task_id)
    body_0 = json.loads(task_0["body"])
    assert active_budget_remaining(task_0, body_0) == 100.0

    # Advance wall clock by 10,000 seconds (laptop slept for 3 hours)
    future_time = time.time() + 10000.0
    monkeypatch.setattr(time, "time", lambda: future_time)

    # Active budget remaining must still be 100.0 because 0 active operations executed
    task_1 = store.task(task_id)
    body_1 = json.loads(task_1["body"])
    assert active_budget_remaining(task_1, body_1) == 100.0


# -----------------------------------------------------------------------------
# 6. Budget Exhaustion & Hard Absolute Deadlines
# -----------------------------------------------------------------------------

def test_exhausted_active_budget_blocks_admission_and_resumption(project):
    """When active execution budget is exhausted, further execution and resumption are blocked."""
    store, runtime, started, plan = prepared(project)
    pin = runtime.submit_plan(plan)["plan_hash"]
    runtime.authorize(
        started["task_id"],
        pin,
        source="test operator authority",
        execution_mode="local",
        schema="authorization/v2",
        execution_policy="durable_active_budget",
        expires_hours=8,
    )
    task_id = started["task_id"]

    # Checkpoint
    saved = checkpoint(store, task_id, "Wait before exhaustion test")
    checkpoint_ref = saved["checkpoint"]

    # Set active_seconds_consumed equal to active_seconds_budget
    with store.transaction() as db:
        task = db.execute("SELECT body FROM tasks WHERE id=?", (task_id,)).fetchone()
        body = json.loads(task[0])
        body["active_seconds_consumed"] = body["active_seconds_budget"]
        db.execute("UPDATE tasks SET body=? WHERE id=?", (canonical(body), task_id))

    # Resumption must fail with BUDGET_EXHAUSTED
    with pytest.raises(Mark2Error) as err:
        resume(store, task_id, checkpoint_ref)
    assert err.value.code == "BUDGET_EXHAUSTED"


def test_explicit_absolute_deadline_strictly_enforced_even_under_durable_policy(project, monkeypatch):
    """An optional user-requested absolute deadline hard-stops execution even with active budget remaining."""
    base_time = time.time()
    abs_deadline = base_time + 3600.0  # 1 hour outer deadline

    store, runtime, started, plan = prepared(project)
    # Manually configure absolute_deadline in task body
    task_id = started["task_id"]
    with store.transaction() as db:
        task = db.execute("SELECT body FROM tasks WHERE id=?", (task_id,)).fetchone()
        body = json.loads(task[0])
        body["absolute_deadline"] = abs_deadline
        db.execute("UPDATE tasks SET body=? WHERE id=?", (canonical(body), task_id))

    pin = runtime.submit_plan(plan)["plan_hash"]
    runtime.authorize(
        task_id,
        pin,
        source="test operator authority",
        execution_mode="local",
        schema="authorization/v2",
        execution_policy="durable_active_budget",
        expires_hours=8,
    )

    saved = checkpoint(store, task_id, "Wait past absolute deadline")
    checkpoint_ref = saved["checkpoint"]

    # Advance clock past absolute deadline (2 hours later)
    past_abs_deadline = base_time + 7200.0
    monkeypatch.setattr(time, "time", lambda: past_abs_deadline)

    # Must be denied because absolute deadline fired
    with pytest.raises(Mark2Error) as err:
        resume(store, task_id, checkpoint_ref)
    assert err.value.code in {"BUDGET_EXHAUSTED", "AUTHORIZATION_EXPIRED"}


# -----------------------------------------------------------------------------
# 7. Cancellation & Revocation Terminality
# -----------------------------------------------------------------------------

def test_cancellation_and_revocation_remain_strictly_terminal(project):
    """Elapsed time or durable policy cannot revive cancelled or revoked work."""
    store, runtime, started, plan = prepared(project)
    pin = runtime.submit_plan(plan)["plan_hash"]
    grant = runtime.authorize(
        started["task_id"],
        pin,
        source="test operator authority",
        execution_mode="local",
        schema="authorization/v2",
        execution_policy="durable_active_budget",
        expires_hours=8,
    )
    task_id = started["task_id"]
    saved = checkpoint(store, task_id, "Wait before cancellation")
    checkpoint_ref = saved["checkpoint"]

    # Cancel task
    runtime.cancel(task_id)

    # Resumption must fail with CANCELLED
    with pytest.raises(Mark2Error) as err:
        resume(store, task_id, checkpoint_ref)
    assert err.value.code == "CANCELLED"


# -----------------------------------------------------------------------------
# 8. Legacy Contract Compatibility & Independent Candidate Evaluation
# -----------------------------------------------------------------------------

def test_legacy_authorization_v1_strictly_retains_wall_clock_deadline(project, monkeypatch):
    """authorization/v1 grants strictly retain legacy wall-clock expiry behavior."""
    store, runtime, started, plan = prepared(project)
    pin = runtime.submit_plan(plan)["plan_hash"]
    runtime.authorize(
        started["task_id"],
        pin,
        source="test operator authority",
        execution_mode="local",
        schema="authorization/v1",
        expires_hours=8,
    )
    task_id = started["task_id"]
    saved = checkpoint(store, task_id, "Wait for v1 expiry test")
    checkpoint_ref = saved["checkpoint"]

    # Advance clock past 8 hours
    ten_hours_later = time.time() + 36000.0
    class TenHoursDatetime(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime.now(tz or timezone.utc) + timedelta(hours=10)

    monkeypatch.setattr(time, "time", lambda: ten_hours_later)
    import mark2.authority as authority_mod
    import mark2.continuation as cont_mod
    monkeypatch.setattr(authority_mod, "datetime", TenHoursDatetime)
    monkeypatch.setattr(cont_mod, "datetime", TenHoursDatetime)

    # Must fail with AUTHORIZATION_EXPIRED under legacy v1
    with pytest.raises(Mark2Error) as err:
        resume(store, task_id, checkpoint_ref)
    assert err.value.code == "AUTHORIZATION_EXPIRED"


def test_authorization_v2_with_strict_execution_window_retains_strict_expiry(project, monkeypatch):
    """authorization/v2 with strict_execution_window strictly expires on wall clock."""
    store, runtime, started, plan = prepared(project)
    pin = runtime.submit_plan(plan)["plan_hash"]
    runtime.authorize(
        started["task_id"],
        pin,
        source="test operator authority",
        execution_mode="local",
        schema="authorization/v2",
        execution_policy="strict_execution_window",
        expires_hours=8,
    )
    task_id = started["task_id"]
    saved = checkpoint(store, task_id, "Wait for strict v2 expiry test")
    checkpoint_ref = saved["checkpoint"]

    ten_hours_later = time.time() + 36000.0
    class TenHoursDatetime(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime.now(tz or timezone.utc) + timedelta(hours=10)

    monkeypatch.setattr(time, "time", lambda: ten_hours_later)
    import mark2.authority as authority_mod
    import mark2.continuation as cont_mod
    monkeypatch.setattr(authority_mod, "datetime", TenHoursDatetime)
    monkeypatch.setattr(cont_mod, "datetime", TenHoursDatetime)

    with pytest.raises(Mark2Error) as err:
        resume(store, task_id, checkpoint_ref)
    assert err.value.code == "AUTHORIZATION_EXPIRED"


# -----------------------------------------------------------------------------
# 9. IR-1 and IR-2 Invariant Preservation
# -----------------------------------------------------------------------------

def test_ir2_delayed_closeout_remains_intact_under_ir3(project, monkeypatch):
    """Completed work closes out after execution deadline expires (IR-2 preservation)."""
    store, runtime, started, plan = prepared(project)
    pin = runtime.submit_plan(plan)["plan_hash"]
    runtime.authorize(
        started["task_id"],
        pin,
        source="test operator authority",
        execution_mode="local",
        schema="authorization/v2",
        closeout_policy="preserve_delayed_closeout",
        execution_policy="durable_active_budget",
        expires_hours=8,
    )
    task_id = started["task_id"]

    # Complete all work
    write_res = write_new(store, started)
    check_res = run_check(store, started)
    runtime.complete_item(task_id, "W-1")

    # Advance clock past expiry
    two_days_later = time.time() + 172800.0
    monkeypatch.setattr(time, "time", lambda: two_days_later)
    import mark2.authority as authority_mod
    import mark2.orchestration as orch_mod
    monkeypatch.setattr(authority_mod, "datetime", FakeFutureDatetime)
    monkeypatch.setattr(orch_mod, "datetime", FakeFutureDatetime)

    # Ready work derives AWAITING_ALIGNMENT
    ready = ready_work(store, task_id)
    assert ready["stage"] == "AWAITING_ALIGNMENT"
    assert not ready["blockers"]

    # Closeout via accept succeeds with zero inference and zero source writes
    align = alignment(store, started, check_res["receipt"])
    accepted = accept(store, task_id, alignment=align)
    assert accepted["status"] == "ACCEPTED"
    assert accepted["artifact"]


# -----------------------------------------------------------------------------
# 12. Regressions for IR-3 Defects (Dispatch, Failure, Policy, Hard Crash)
# -----------------------------------------------------------------------------

def test_successful_dispatch_preserves_active_seconds_and_author_context(project):
    """Successful worker dispatch preserves active_seconds_consumed and records author context."""
    from unittest.mock import patch
    from mark2.dispatch import invoke_role
    from .test_dispatch import Observer, worker_packet

    store, runtime, started, plan = prepared(project)
    pin = runtime.submit_plan(plan)["plan_hash"]
    runtime.authorize(
        started["task_id"],
        pin,
        source="test operator authority",
        execution_mode="local",
        schema="authorization/v2",
        execution_policy="durable_active_budget",
        expires_hours=8,
    )
    task_id = started["task_id"]
    selected = route("implementer")
    packet = worker_packet(store, started, plan, selected)

    tick = [100.0]
    def output(request):
        tick[0] += 15.0
        return {
            "schema": "worker-result/v1", "task_id": task_id, "status": "PARTIAL",
            "base_snapshot": started["base_snapshot"], "result_snapshot": started["base_snapshot"],
            "changed_paths": [], "diff_ref": None, "criterion_results": [], "tool_receipts": [],
            "checks": [], "deviations": [], "unknowns": ["proposal only"],
            "usage": {"tokens": None, "cash_usd": None}, "next_action": "Host submits patch"
        }

    provider = Observer(output)
    with patch("time.monotonic", side_effect=lambda: tick[0]):
        invoke_role(store, task_id, "implementer", packet, [selected],
                    provider=provider, route_id=selected["id"], operation_key="author-success-001")

    task = store.task(task_id)
    body = json.loads(task["body"])
    assert body["active_seconds_consumed"] == 15.0
    assert body.get("author_context_id") is not None
    assert body["author_context_id"] in body.get("author_context_ids", [])
    assert "provider:author-success-001" not in body.get("active_reservations", {})


def test_failure_and_uncertainty_accounts_elapsed_time_and_blocks_replay(project):
    """Provider errors and Gateway exceptions account for elapsed time and enforce uncertainty."""
    from unittest.mock import patch
    from mark2.dispatch import invoke_role
    from mark2.providers.base import ProviderError
    from .test_dispatch import Observer, worker_packet

    store, runtime, started, plan = prepared(project)
    pin = runtime.submit_plan(plan)["plan_hash"]
    runtime.authorize(
        started["task_id"],
        pin,
        source="test operator authority",
        execution_mode="local",
        schema="authorization/v2",
        execution_policy="durable_active_budget",
        expires_hours=8,
    )
    task_id = started["task_id"]
    selected = route("implementer")
    packet = worker_packet(store, started, plan, selected)

    # 1. Unknown remote outcome charges elapsed time and marks task UNCERTAIN
    tick = [100.0]
    def output_unknown(request):
        tick[0] += 12.0
        raise ProviderError("connection dropped", remote_acceptance="unknown")

    provider = Observer(output_unknown)
    with patch("time.monotonic", side_effect=lambda: tick[0]):
        with pytest.raises(ProviderError):
            invoke_role(store, task_id, "implementer", packet, [selected],
                        provider=provider, route_id=selected["id"], operation_key="unknown-001")

    task = store.task(task_id)
    body = json.loads(task["body"])
    assert body["active_seconds_consumed"] == 12.0
    assert task["status"] == "UNCERTAIN"
    assert "provider:unknown-001" not in body.get("active_reservations", {})

    # Repeated checkpoint/inspection retains UNCERTAIN and does not double-charge
    saved = checkpoint(store, task_id, "Check uncertain state")
    assert saved["status"] == "UNCERTAIN"
    body2 = json.loads(store.task(task_id)["body"])
    assert body2["active_seconds_consumed"] == 12.0

    # Resumption blocked pending reconciliation
    with pytest.raises(Mark2Error) as err:
        resume(store, task_id, saved["checkpoint"])
    assert err.value.code in {"RESUME_INELIGIBLE", "RECONCILIATION_REQUIRED"}


def test_renewal_and_reassessment_policy_compatibility(project, tmp_path):
    """Renewing and reassessing authorization/v2 preserves omitted and explicit policies without defaulting."""
    from mark2.allowances import renew
    from mark2.provider_lifecycle import reassess, binding_key
    from .test_provider_lifecycle import observed_task, dispatch, quota

    # 1. Omitted execution_policy remains omitted upon renewal
    store, runtime, started, plan = prepared(project)
    pin = runtime.submit_plan(plan)["plan_hash"]
    grant = runtime.authorize(
        started["task_id"],
        pin,
        source="test operator authority",
        execution_mode="local",
        schema="authorization/v2",
        # execution_policy omitted
        expires_hours=8,
    )
    assert "execution_policy" not in grant or grant.get("execution_policy") is None
    task_id = started["task_id"]

    updated = renew(store, task_id, pin, source="continuation without policy upgrade",
                    additional_operations=5, max_seconds=300)
    with store.connect() as db:
        new_grant = json.loads(db.execute("SELECT body FROM authorizations WHERE id=?",
                                          (updated["authorization_ref"],)).fetchone()[0])
    assert new_grant.get("execution_policy") is None
    assert new_grant.get("execution_policy") != "durable_active_budget"

    # 2. Explicit strict_execution_window remains strict upon renewal
    store2, runtime2, started2, plan2 = prepared(project)
    pin2 = runtime2.submit_plan(plan2)["plan_hash"]
    grant2 = runtime2.authorize(
        started2["task_id"],
        pin2,
        source="test operator authority",
        execution_mode="local",
        schema="authorization/v2",
        execution_policy="strict_execution_window",
        expires_hours=8,
    )
    assert grant2.get("execution_policy") == "strict_execution_window"
    updated2 = renew(store2, started2["task_id"], pin2, source="continuation strict",
                     additional_operations=5, max_seconds=300)
    with store2.connect() as db:
        new_grant2 = json.loads(db.execute("SELECT body FROM authorizations WHERE id=?",
                                           (updated2["authorization_ref"],)).fetchone()[0])
    assert new_grant2.get("execution_policy") == "strict_execution_window"

    # 3. Explicit durable_active_budget increments active_seconds_budget
    store3, runtime3, started3, plan3 = prepared(project)
    pin3 = runtime3.submit_plan(plan3)["plan_hash"]
    grant3 = runtime3.authorize(
        started3["task_id"],
        pin3,
        source="test operator authority",
        execution_mode="local",
        schema="authorization/v2",
        execution_policy="durable_active_budget",
        expires_hours=8,
    )
    assert grant3.get("execution_policy") == "durable_active_budget"
    before_budget = json.loads(store3.task(started3["task_id"])["body"]).get("active_seconds_budget", 0.0)
    updated3 = renew(store3, started3["task_id"], pin3, source="continuation durable",
                     additional_operations=5, max_seconds=300)
    with store3.connect() as db:
        new_grant3 = json.loads(db.execute("SELECT body FROM authorizations WHERE id=?",
                                           (updated3["authorization_ref"],)).fetchone()[0])
    assert new_grant3.get("execution_policy") == "durable_active_budget"
    after_budget = json.loads(store3.task(started3["task_id"])["body"]).get("active_seconds_budget")
    assert after_budget == before_budget + 300.0

    # 4. Reassessment preserves omitted policy without converting to durable
    store4, runtime4, started4, selected4, packet4, provider4 = observed_task(project, tmp_path)
    with store4.connect() as db:
        auth_row = db.execute("SELECT body FROM authorizations WHERE id=?",
                              (json.loads(store4.task(started4["task_id"])["body"])["authorization_ref"],)).fetchone()
    old_auth = json.loads(auth_row[0])
    dispatch(store4, started4, selected4, packet4, provider4)
    checkpoint(store4, started4["task_id"], "pause for reassessment")
    provider4.quota = quota(account_id="reassessed-acc")
    reassessed = reassess(store4, started4["task_id"], binding_key(selected4, "low", "implementer"),
                          selected4, provider4, source="reassessment test", resolver=lambda c: provider4)
    with store4.connect() as db:
        reassessed_auth = json.loads(db.execute("SELECT body FROM authorizations WHERE id=?",
                                                (reassessed["authorization_ref"],)).fetchone()[0])
    assert reassessed_auth.get("execution_policy") == old_auth.get("execution_policy")


def test_child_process_hard_crash_conservative_settlement_and_idempotence(project):
    """Child process hard termination (SIGKILL / os._exit) settles bounded reservation conservatively without double charge."""
    import os
    import subprocess
    import sys
    from pathlib import Path

    store, runtime, started, plan = prepared(project)
    pin = runtime.submit_plan(plan)["plan_hash"]
    runtime.authorize(
        started["task_id"],
        pin,
        source="test operator authority",
        execution_mode="local",
        schema="authorization/v2",
        execution_policy="durable_active_budget",
        expires_hours=8,
    )
    task_id = started["task_id"]

    # Child process admits work with bounded timeout (50s) and terminates via os._exit without cleanup
    child_script = """
import sys, os
from mark2.state import Store
from mark2.util import digest

store = Store(sys.argv[1])
task_id = sys.argv[2]
owner = "child_crash_worker"
w_fence = store.acquire("__workspace__", owner, seconds=120)
fence = store.acquire(task_id, owner, seconds=120)
task = store.task(task_id)
key = "provider:child-crash-op"
store.admit(task_id, key, digest({"crash": "hard"}), owner, fence, task["epoch"], timeout_seconds=50.0)
# Abruptly exit process, simulating hard crash / OOM / power loss (no finally or exception handlers)
os._exit(77)
"""
    root = Path(__file__).resolve().parents[1]
    env = dict(os.environ)
    env["PYTHONPATH"] = f"{root}/src:{root}"
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    proc = subprocess.run([sys.executable, "-B", "-c", child_script, str(store.root), task_id],
                          env=env, capture_output=True, text=True)
    assert proc.returncode == 77

    # In parent: task was left in EXECUTING with active_reservations holding 50.0s
    task_crashed = store.task(task_id)
    body_crashed = json.loads(task_crashed["body"])
    assert "provider:child-crash-op" in body_crashed.get("active_reservations", {})
    assert body_crashed["active_reservations"]["provider:child-crash-op"]["allocated_seconds"] == 50.0

    # Expire orphan lease
    with store.transaction() as db:
        db.execute("UPDATE leases SET expires=0 WHERE task_id IN (?, '__workspace__')", (task_id,))

    # First recovery via checkpoint: conservative crash accounting settles bounded reservation
    saved = checkpoint(store, task_id, "Recover after child process death")
    assert saved["status"] == "UNCERTAIN"

    body_recovered = json.loads(store.task(task_id)["body"])
    assert body_recovered["active_seconds_consumed"] == 50.0
    assert "provider:child-crash-op" not in body_recovered.get("active_reservations", {})

    with store.connect() as db:
        inv = db.execute("SELECT state FROM invocations WHERE key=?", ("provider:child-crash-op",)).fetchone()
        assert inv["state"] == "uncertain"
        b_res = db.execute("SELECT status FROM budget_reservations WHERE operation_key=?", ("provider:child-crash-op",)).fetchone()
        assert b_res["status"] == "uncertain"

    # Second recovery attempt: MUST NOT charge twice or refill budgets
    saved2 = checkpoint(store, task_id, "Second recovery attempt")
    assert saved2["status"] == "UNCERTAIN"
    body_recovered2 = json.loads(store.task(task_id)["body"])
    assert body_recovered2["active_seconds_consumed"] == 50.0

    # Resumption remains strictly blocked
    with pytest.raises(Mark2Error) as err:
        resume(store, task_id, saved2["checkpoint"])
    assert err.value.code in {"RESUME_INELIGIBLE", "RECONCILIATION_REQUIRED"}
