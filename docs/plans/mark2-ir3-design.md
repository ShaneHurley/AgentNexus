# IR-3 Design and Acceptance Matrix: Durable Continuation and Active-Execution Budgets for Interrupted Mark 2 Tasks

**Date:** 2026-11-06  
**Status:** Design Phase (Pre-Implementation)  
**Workspace:** `/Users/shurley/Documents/AgentNexus/mark2test`  
**Reference Incident & Motivation:** Interrupted tasks due to quota limits, approval waits, sleep, or session gaps currently exhaust their execution allowance because `Runtime.start` establishes a wall-clock deadline (`entered + max_seconds`) at intake, and `Authority.records()` couples grant validity to a fixed UTC timestamp (`expires_at`).

---

## 1. Problem Statement & Root Cause Analysis

### The Wall-Clock Trap
1. **Intake Deadline Initialization**: `Runtime.start` writes `tasks.deadline = entered + max_seconds`. This deadline is a fixed absolute wall-clock epoch timestamp.
2. **Idle Clock Consumption**: Time spent awaiting operator plan approval, waiting for quota reset, paused in checkpoint, machine sleep, or returning in a new session days later elapses against `tasks.deadline` and `grant.expires_at`.
3. **Resumption Denial**: When attempting to resume settled, non-terminal work (`continuation.py:resume`, `continuation.py:_resume_pause`), the runtime enforces:
   ```python
   Authority(store, task_id).records()  # Fails with AUTHORIZATION_EXPIRED
   require(task["remaining"] > 0 and task["deadline"] > time.time(), "BUDGET_EXHAUSTED")  # Fails with BUDGET_EXHAUSTED
   ```
4. **Readiness Blockers**: `orchestration.py:ready_work()` derivatively appends `BUDGET_EXHAUSTED` and `AUTHORIZATION_EXPIRED` to `blockers`, transitioning the task to `BLOCKED`.
5. **No Useful Work Occurred**: The task did not consume operations, tokens, or CPU time while waiting, yet its entire execution allowance was extinguished.

---

## 2. Core Architectural Concepts

```mermaid
flowchart TD
    subgraph DurableTaskScope["Durable Task Scope & Spending Authority"]
        TS["Task Intent, Plan & Identity"]
        OPB["Remaining Operations Budget"]
        ASB["Active Seconds Budget (Monotonic)"]
        CB["Cash / Token Budget"]
        AD["Optional Absolute Deadline (Wall-Clock)"]
    end

    subgraph IdleWaits["Preserved Idle States (0 Active Allowance Consumed)"]
        WApp["WAITING_APPROVAL (Plan Review)"]
        WChk["CHECKPOINTED (Safe Halt)"]
        WPause["PAUSED (Scope Suspension)"]
        WQuota["QUOTA_LIMITED (Provider Wait)"]
        Sleep["Host Inactivity / Session Restart"]
    end

    subgraph ShortLivedSession["Short-Lived Execution Session"]
        Lease["Exclusive Leases (Task + Workspace)"]
        Fence["Fence Token Generation"]
        ActiveOp["Admitted Operation (invoke_role, Gateway.perform)"]
    end

    TS --> IdleWaits
    IdleWaits -->|Preserves Budgets| ShortLivedSession
    ShortLivedSession -->|Monotonic Elapsed Time Only| ASB
    ShortLivedSession -->|1 Op Settled| OPB
```

### A. Durable Task Scope vs. Short-Lived Execution Sessions
- **Durable Task Scope**: Represents the authorized work to be done. It carries bounded spending ceilings (operations, active seconds, tokens, dollars) and survives across pauses, restarts, quota limits, and days of host absence until completed, cancelled, or revoked.
- **Short-Lived Execution Sessions**: Acquired via leases (`leases` table in SQLite) under exclusive fencing. Leases are short-lived (e.g. 60–3600 seconds) and only active while a worker or gateway operation is currently executing. Resuming reacquires ownership under the durable task scope authority without needing grant re-authorization.

### B. Active Time vs. Idle Time
- **Active Execution Time**: Monotonically measured execution duration (`time.monotonic()`) during admitted operations (`Gateway.perform`, `dispatch.invoke_role`).
- **Idle Time**: Non-execution intervals, including:
  - Waiting for operator plan approval (`WAITING_APPROVAL`)
  - Settled continuation checkpoints (`CHECKPOINTED`)
  - Scope suspensions (`PAUSED`)
  - Known provider quota limits (`QUOTA_LIMITED`, `QUOTA_UNKNOWN`)
  - Laptop sleep, network absence, operator offline intervals
  *Idle time strictly consumes 0 seconds of active execution allowance.*

### C. Conservative Crash Accounting
- Process-local monotonic clocks cannot be persisted or compared across reboots.
- Normal operation: `t0 = time.monotonic()` measured at dispatch; `elapsed = time.monotonic() - t0` atomically added to `active_seconds_consumed` at `finish()`.
- Crash / Interruption mid-operation: If the process crashes while an operation was in state `dispatched`:
  - Recovery does not refund the admitted operation.
  - The allocated operation timeout (e.g. 180s for provider, or `check.timeout_seconds` for checks) is conservatively charged against `active_seconds_consumed` to prevent infinite free execution loops.
  - Post-start uncertain operations remain in state `uncertain` pending explicit reconciliation.

### D. Optional Absolute Deadlines
- If the user/operator explicitly sets `absolute_deadline` (a UTC timestamp), it represents a hard wall-clock cutoff.
- When `now() >= absolute_deadline`, further execution is denied with `BUDGET_EXHAUSTED` / `DEADLINE_EXCEEDED`.
- If not requested (`absolute_deadline is None`), no wall-clock expiry applies to durable continuation.

---

## 3. Deadline Consumers Matrix

Every location checking deadlines across the Mark 2 codebase was traced:

| # | Location | Component | Legacy Wall-Clock Semantics | IR-3 Durable Execution Semantics |
|---|---|---|---|---|
| 1 | `state.py:167` | `Store.admit()` | Requires `task['deadline'] > time.time()` | Under durable policy: requires `remaining_operations > 0`, `remaining_active_seconds > 0`, and `time.time() < absolute_deadline` (if set). Legacy: checks `task['deadline'] > time.time()`. |
| 2 | `state.py:178` | `Store.finish()` | Records receipt and settles reservation | Atomically updates `active_seconds_consumed += elapsed_seconds` in task body. |
| 3 | `continuation.py:91` | `resume()` | Requires `task['deadline'] > time.time()` | Verifies remaining active seconds > 0 and absolute deadline (if set) unexpired. Does not reject on wall-clock elapsed intake deadline. |
| 4 | `continuation.py:120` | `_resume_pause()` | Requires `task['deadline'] > time.time()` | Same: checks active budget remaining and uncancelled state. |
| 5 | `authority.py:41` | `Authority.records()` | Rejects if `grant['expires_at'] <= now()` | Under `durable_active_budget` policy, durable spending authority does not expire on wall-clock `expires_at`. Legacy grants enforce strict `expires_at`. |
| 6 | `tools.py:81, 147` | `Gateway.perform()` | Clamps check deadline to `task['deadline']` | Bounds check duration by `min(check['timeout_seconds'], remaining_active_seconds)`. Requires `remaining_active_seconds > 0`. |
| 7 | `dispatch.py:200` | `invoke_role()` | Invocation deadline `min(task['deadline'], now + 180)` | Sets invocation deadline to `time.time() + min(180, remaining_active_seconds)`. |
| 8 | `orchestration.py:54` | `ready_work()` | Appends `BUDGET_EXHAUSTED` if `task['deadline'] <= time.time()` | Under durable policy, blocks only if `remaining_operations <= 0` or `remaining_active_seconds <= 0` or `time.time() >= absolute_deadline`. |
| 9 | `handoff.py:29` | `validate_handoff()` | Requires `task['deadline'] > time.time()` | Under durable policy, verifies active budget intact and task eligible. |
| 10 | `submission.py:23, 109` | `evidence()`, `verify()` | Requires `task['deadline'] > time.time()` | Under durable policy, verifies active budget intact and task eligible. |
| 11 | `diagnostics.py:68` | `actionable_status()` | Reports `BUDGET_EXHAUSTED` on wall-clock expiry | Reports `BUDGET_EXHAUSTED` only when active budget or operations exhausted; reports accurate waiting reason and preserved budget during pauses. |
| 12 | `budgeting.py:40` | `assess()` | Computes `remaining = max(0, task['deadline'] - time.time())` | Computes `remaining_seconds = remaining_active_seconds`. |
| 13 | `runtime.py:204` | `authorize()` | Sets `grant['max_seconds'] = max(1, int(task['deadline'] - time.time()))` | Under durable policy, sets `grant['max_seconds'] = int(remaining_active_seconds)`. |
| 14 | `provider_lifecycle.py:226` | `refresh_for_resume()` | Sets grant `max_seconds` from wall clock difference | Preserves exact remaining active seconds. |

---

## 4. Contract Schema & Versioning

### Task State Schema Extensions (`tasks.body`)
New fields in `tasks.body` (fully backward compatible):
- `execution_policy`: `"durable_active_budget"` (or `"strict_wall_clock"` for legacy).
- `active_seconds_budget`: total allotted active execution seconds (float, initialized from `max_seconds`).
- `active_seconds_consumed`: cumulative active seconds elapsed in settled execution (float, defaults to 0.0).
- `absolute_deadline`: optional UTC timestamp (ISO 8601 string or float epoch) for hard user-requested outer limit, or `None`.

### Contract Versioning & Policies
1. **`authorization/v2`**:
   - Schema updated to permit `execution_policy`: `enum: ["durable_active_budget", "strict_execution_window"]`.
   - Defaults to `"durable_active_budget"` when created via modern `Runtime.authorize` API.
2. **`authorization/v1`**:
   - Preserves strict historical wall-clock deadline behavior (`expires_at > now()` strictly required).
3. **`candidate-evaluation/v2`**:
   - Supports `execution_policy: "durable_active_budget"` while preserving independent evaluation constraints.

---

## 5. Invariants & Security Guarantees

1. **No Free Execution Loops**: Monotonic measurement within process; conservative operation-timeout deduction on recovery from abnormal process crashes.
2. **Replay Protection**: Resuming does not refill consumed operations, tokens, or time. Consumed operations remain decremented.
3. **No Inferred Idempotency**: Uncertain remote operations (`invocations.state == 'uncertain'`) remain locked and blocked from automatic replay.
4. **Ownership Fencing**: Resumption reacquires exclusive leases (`leases` table) with incremented fence tokens; stale owners cannot commit results.
5. **Fresh Eligibility Witness**: Account quota refresh checks current backend eligibility; an estimated reset timestamp is never treated as proof of eligibility.
6. **Provenance Integrity**: Task plan, base snapshot, inputs manifest, and review lineage (`authorization_lineage`) are preserved across all pauses and resumptions.

---

## 6. Hard-Crash Accounting & Process Termination Recovery Model

A `finally` block or process-local signal handler is insufficient for crash safety because sudden host termination (`SIGKILL`, OOM killer, power failure, or `os._exit`) terminates the execution process without running Python cleanup code.

### 6.1 Bounded Durable Reservation at Admission
At operation admission (`Store.admit()`):
1. An active reservation is durably recorded in `tasks.body["active_reservations"][key]` containing:
   - `allocated_seconds`: the bounded timeout allocated to this operation (e.g. `min(180.0, remaining_active_seconds)` for provider invocations, or `timeout_seconds` for tool checks).
   - `admitted_at`: timestamp of admission.
2. The initial invocation state is recorded in `invocations` table as `state = 'dispatched'` with result object containing `allocated_seconds`.
3. An active budget reservation is recorded in `budget_reservations` table with `status = 'reserved'`.
4. This reservation is committed atomically in SQLite before any external network socket or subprocess is spawned.

### 6.2 Conservative Settlement on Crash Recovery
When a process dies during admitted execution, orphan leases naturally expire (`leases.expires <= time.time()`). When task coordination is re-entered (via `checkpoint()`, `resume()`, or `_resume_pause()` in `continuation.py`):
1. `Store.settle_crashed_reservations(task_id)` detects incomplete dispatched invocations where the lease is expired or not held.
2. For each orphaned dispatched operation:
   - The bounded allocated timeout (`allocated_seconds`) is charged to `tasks.body["active_seconds_consumed"]`.
   - The invocation state is transitioned from `'dispatched'` to `'uncertain'`.
   - The budget reservation status is transitioned from `'reserved'` to `'uncertain'`.
   - The entry is removed from `tasks.body["active_reservations"]`.
3. The task status is transitioned to `'UNCERTAIN'`.
4. Idempotency guarantee: Any subsequent call to recovery or settlement detects no remaining dispatched invocations (`dispatched == []`), charging 0 additional seconds and preventing double-charging or budget inflation.
5. Automatic replay is strictly blocked: The task remains locked in `UNCERTAIN` state, requiring explicit operator reconciliation before any future continuation.

---

## 7. Defect Corrections & Verification Evidence

Four defects were independently reproduced, resolved, and verified:

1. **Successful Dispatch Accounting (`src/mark2/dispatch.py`)**:
   - *Problem*: In `dispatch.py`, `active_seconds_consumed` was incremented, but the subsequent author-context recording branch reloaded `current_body = json.loads(current["body"])`, discarding the increment and committing 0 elapsed seconds.
   - *Fix*: Removed the redundant body reload; author-context updates are applied directly to `current_body`, committing both monotonic elapsed execution duration and author metadata atomically.
2. **Failure Accounting Across Provider and Tool Exceptions (`src/mark2/dispatch.py`, `src/mark2/tools.py`, `src/mark2/provider_outcomes.py`, `src/mark2/state.py`)**:
   - *Problem*: `ProviderError`, `Gateway.perform` exceptions, and completed rejections omitted elapsed-time settlement, resulting in 0 seconds recorded for failed or uncertain attempts.
   - *Fix*: Monotonic elapsed duration is accounted across success, rejection, uncertainty, and abnormal exception paths. Invocations are marked `uncertain` without refund, and automatic replay is prohibited.
3. **Policy Compatibility on Renewal & Reassessment (`src/mark2/allowances.py`, `src/mark2/provider_lifecycle.py`)**:
   - *Problem*: `allowances.renew()` defaulted omitted `execution_policy` in `authorization/v2` grants to `durable_active_budget`. Reassessment contained a similar defaulting defect.
   - *Fix*: When `execution_policy` is absent from the prior grant, it remains omitted (enforcing strict wall-clock expiration) upon renewal and reassessment. Explicit strict and durable policies are preserved exactly, and `active_seconds_budget` only increments for explicit durable grants.
4. **Hard-Crash Accounting & Child-Process Termination (`src/mark2/state.py`, `tests/test_durable_continuation.py`)**:
   - *Problem*: Crash testing only verified uncertainty status without validating durable bounded reservations, restart survival, or double-charge prevention across hard process death.
   - *Fix*: Implemented bounded reservation persistence at admission and conservative settlement on recovery. Added synthetic child-process hard exit test (`os._exit(77)`) in `tests/test_durable_continuation.py` demonstrating accounting survives hard crashes, budgets cannot refill, and repeated recovery is strictly idempotent.

### 7.1 Reproducer Probe Verification (`docs/plans/evidence/ir3_accounting_probe.py`)
```bash
$ env PYTHONDONTWRITEBYTECODE=1 .venv/bin/python docs/plans/evidence/ir3_accounting_probe.py
{
  "live_provider_calls": 0,
  "results": [
    {
      "case": "success",
      "synthetic_elapsed_seconds": 12.0,
      "recorded_consumed_seconds": 12.0,
      "task_status": "EXECUTING",
      "passed": true
    },
    {
      "case": "unknown",
      "synthetic_elapsed_seconds": 12.0,
      "recorded_consumed_seconds": 12.0,
      "task_status": "UNCERTAIN",
      "passed": true
    },
    {
      "case": "renewal",
      "old_policy": null,
      "new_policy": null,
      "passed": true
    }
  ]
}
```

### 7.2 Full Offline Test Suite Results
```bash
$ cd mark2test && env PYTHONDONTWRITEBYTECODE=1 ../.venv/bin/python -m pytest -p no:cacheprovider --lane offline
= Mark 2 lane=offline collected=827 selected=788 excluded=39 outcomes={'passed': 788, 'failed': 0, 'skipped': 0, 'error': 0} =
================ 788 passed, 39 deselected in 341.29s (0:05:41) ================
```
Zero failures, zero regressions across all 788 selected offline tests.

---

## 8. Exact Remaining Limitations

1. **Uncertain In-Flight Invocations**: Tasks with unresolved post-start invocations (`state == 'uncertain'`) cannot resume automatically; they require explicit operator reconciliation (`mark2 provider-evidence` or administrative review).
2. **Quota Window Verification**: Resumption requires evidence that limiting quota windows are `available`; timestamps indicating expected reset time are hints for scheduling, not proof of restored eligibility.
3. **Route Qualification Expiry**: While candidate evaluations can use durable active budgets during offline measurement, promoting a candidate route past its qualification validity window (`expires_at`) remains strictly prohibited.
4. **No Transport Watchdog Redesign (IR-4 Scope)**: IR-3 preserves existing provider invocation timeouts (180s cap); progress-aware transport watchdogs and streamed heartbeat accounting are deferred to IR-4.
5. **No Live Promotion**: No live inference, model promotion, or historical qualification records were modified.
