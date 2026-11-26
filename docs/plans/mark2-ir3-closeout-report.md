# Mark 2 IR-3 Closeout Report: Durable Continuation and Active-Execution Budgets for Interrupted Tasks

**Date:** 2026-11-08  
**Status:** Completed, Independently Reviewed, and Unconditionally Approved  
**Workspace:** `/Users/shurley/Documents/AgentNexus/mark2test`  
**Reference Incident & Motivation:** Interrupted tasks due to quota limits, operator approval waits, laptop sleep, or multi-day session gaps previously exhausted their execution allowance because `Runtime.start` established a wall-clock deadline (`entered + max_seconds`) at intake, and `Authority.records()` coupled grant validity strictly to a fixed UTC epoch timestamp (`expires_at`).

---

## 1. Executive Summary & Objective

### Objective
Under an explicit, versioned policy (`execution_policy: "durable_active_budget"` on `authorization/v2` and task body), settled unfinished Mark 2 tasks must survive idle waiting and restart with their original progress, consumed operations, and remaining budgets intact. Known idle waits (approval waits, settled checkpoints, provider quota resets, machine sleep) must not consume active execution allowance.

### Invariant Preservation (IR-1 & IR-2)
- **IR-1 Invariants Preserved**: Distinction between proven pre-spawn provider failures (`REJECTED_BEFORE_REMOTE_ACCEPTANCE`) and uncertain post-start outcomes (`UNCERTAIN`) remains intact. Unfinished post-start operations are strictly blocked pending offline operator reconciliation; there is zero automatic replay.
- **IR-2 Invariants Preserved**: Completed work with valid passing checks and independent reviews remains closable under `closeout_policy: "preserve_delayed_closeout"`. Expired execution authority strictly denies new writes, check executions, provider inference, or route promotions.
- **No Free Execution & No Budget Refilling**: Consumed operations, tokens, money, and active CPU seconds are tracked atomically in SQLite and never refilled upon process restart, crash, or resumption.

---

## 2. Architecture & Behavioral Invariants

### 2.1 State-Transition & Authority Model

```mermaid
flowchart TD
    subgraph DurableTaskScope["Durable Task Scope (authorization/v2, durable_active_budget)"]
        Task["Task Identity & Immutable Plan Hash"]
        ActiveBudget["Active Seconds Budget: active_seconds_budget"]
        ActiveConsumed["Active Seconds Consumed: active_seconds_consumed"]
        OpBudget["Operations Budget: remaining / total"]
        AbsDL["Optional Absolute Deadline (Epoch or ISO 8601)"]
    end

    subgraph IdleWaits["Preserved Idle States (0 Active Seconds Consumed)"]
        WPlan["WAITING_APPROVAL (Operator Review)"]
        WChk["CHECKPOINTED (Safe State Suspension)"]
        WQuota["QUOTA_LIMITED (External Provider Cooldown)"]
        WSleep["Host Inactivity / Cross-Session Restart"]
    end

    subgraph ExecutionSession["Short-Lived Execution Session (Fence Protected)"]
        LeaseAcq["Acquire task_id + __workspace__ leases"]
        FenceToken["Increment Monotonic Lease Fence"]
        ActiveGateway["Gateway.perform: Monotonic Op Timer"]
        ActiveDispatch["_invoke_role: Monotonic Provider Timer"]
        Commit["Store.finish(): Atomic Duration Write to DB"]
    end

    DurableTaskScope --> IdleWaits
    IdleWaits -->|resume| ExecutionSession
    ExecutionSession -->|checkpoint / pause| IdleWaits
```

### 2.2 Monotonic Active Accounting vs. Idle Waits
1. **Monotonic Measurement**: In-flight execution duration is measured strictly with monotonic clocks (`time.monotonic()`) inside `Gateway.perform()` (tools) and `_invoke_role()` (provider calls).
2. **Atomic Persistence**: On completion or abnormal termination, `Store.finish(..., elapsed_seconds=...)` atomically adds elapsed execution time to `active_seconds_consumed` inside the SQLite control transaction.
3. **Zero Idle Burn**: Checkpoints, operator approval waits, pause states, and wall-clock sleep cycles do not invoke admitted operations; their duration adds 0.0s to `active_seconds_consumed`.
4. **Conservative Crash Accounting**: If an operation crashes, times out, or fails abnormally during execution, `Store.finish()` commits the measured elapsed duration to `active_seconds_consumed` before marking the invocation as `UNCERTAIN`. No free execution is granted.
5. **Replay & Reconciliation Barrier**: Resumption (`continuation.py:resume()`) queries for pending or uncertain invocations (`state IN ('dispatched', 'uncertain')`). Resumption is strictly blocked with `RECONCILIATION_REQUIRED` until an operator reconciles the event offline.
6. **Lease Fencing & Takeover**: Resumption acquires exclusive leases with monotonically incrementing fence counters. Stale workers attempting to commit after a lease expires or transfers to a new owner are rejected and marked `UNCERTAIN`.

---

## 3. Deadline Consumers Matrix

Prior to IR-3, 14 distinct sites in the codebase consumed or enforced deadlines. Each has been updated and verified:

| Site | Location | Pre-IR-3 Behavior | IR-3 Durable Active Budget Behavior | Strict / Legacy Contract Behavior |
|---|---|---|---|---|
| **1. Intake** | `src/mark2/runtime.py:Runtime.start` | Hardcoded `deadline = entered + max_seconds` | Stores `active_seconds_budget = max_seconds`, `active_seconds_consumed = 0.0`, `execution_policy` | Unchanged: initializes `deadline` for legacy/strict contracts |
| **2. Authorization** | `src/mark2/runtime.py:Runtime.authorize` | Fixed `grant['expires_at']` | Supports `execution_policy="durable_active_budget"`, sets `grant['max_seconds'] = int(active_budget_remaining)` | Retains fixed UTC `expires_at` |
| **3. Store Admission** | `src/mark2/state.py:Store.admit` | `require(task['deadline'] > time.time())` | Verifies `active_budget_remaining > 0` and `time.time() < abs_deadline` | Strictly enforces `task['deadline'] > time.time()` |
| **4. Store Settlement** | `src/mark2/state.py:Store.finish` | No duration tracking | Atomically increments `active_seconds_consumed += elapsed_seconds` | Preserves existing settlement |
| **5. Authority Check** | `src/mark2/authority.py:Authority.records` | `require(grant['expires_at'] > now())` | Allows unexpired active budget (`active_budget_remaining > 0` and unexpired `absolute_deadline`) | Strictly enforces `grant['expires_at'] > now()` |
| **6. Continuation Resume** | `src/mark2/continuation.py:resume` | `require(task['deadline'] > time.time())` | Verifies `active_budget_remaining > 0` and unexpired `absolute_deadline` | Strictly enforces `task['deadline'] > time.time()` |
| **7. Pause Resume** | `src/mark2/continuation.py:_resume_pause` | `require(task['deadline'] > time.time())` | Verifies `active_budget_remaining > 0` and unexpired `absolute_deadline` | Strictly enforces `task['deadline'] > time.time()` |
| **8. Orchestration** | `src/mark2/orchestration.py:ready_work` | Appends `AUTHORIZATION_EXPIRED` & `BUDGET_EXHAUSTED` | Appends `BUDGET_EXHAUSTED` only if `active_budget_remaining <= 0` or absolute deadline passed | Appends `AUTHORIZATION_EXPIRED` if wall clock expired |
| **9. Tool Gateway** | `src/mark2/tools.py:Gateway.perform` | Bounded tool timeout by `task['deadline']` | Bounds tool timeout by `active_budget_remaining`; measures monotonic elapsed time | Bounded by remaining wall-clock deadline |
| **10. Dispatch Invocation** | `src/mark2/dispatch.py:_invoke_role` | Bounded call deadline by `task['deadline']` | Bounds provider timeout by `active_budget_remaining`; measures monotonic elapsed time | Bounded by remaining wall-clock deadline |
| **11. Budgeting** | `src/mark2/budgeting.py:budget_snapshot` | `remaining_seconds = deadline - time.time()` | Computes `remaining_seconds = active_budget_remaining` | Computes wall-clock delta `deadline - time.time()` |
| **12. Diagnostics** | `src/mark2/diagnostics.py` | Reported `BUDGET_EXHAUSTED` on wall-clock expiry | Evaluates budget exhaustion on active budget; accurately reports waiting status | Evaluates wall-clock expiry |
| **13. Allowances & Renewal** | `src/mark2/allowances.py:renew` | Rewrote `expires_at` timestamp | Preserves `execution_policy` and increments `active_seconds_budget += additional_seconds` | Extends wall-clock window |
| **14. Candidate Evaluation** | `src/mark2/candidates.py:frozen` & `report` | Evaluated candidate `expires_at` | Allows durable evaluation active budget; strictly enforces `expires_at` on route promotion | Strictly enforces `value['expires_at'] > now()` |

---

## 4. Parameterized Acceptance Matrix & Verification Evidence

### 4.1 Initial Failing Regression (Demonstrated Before Repair)
Before IR-3 durable execution budgeting, intake initialized `tasks.deadline = entered + max_seconds` as a fixed absolute wall-clock epoch timestamp, and `Authority.records()` coupled grant validity strictly to `grant['expires_at']`. When an unfinished task paused to await operator plan approval, waited for external quota recovery, or was interrupted across host sleep/session gaps, wall-clock time elapsed against the task's deadline and grant expiry despite zero active work occurring.

Executing resumption after simulated idle delay under legacy wall-clock contracts:
```bash
$ pytest tests/test_durable_continuation.py -k "test_legacy_authorization_v1_strictly_retains_wall_clock_deadline" -v -p no:cacheprovider --lane offline
```
Traceback / Failure demonstrated:
```
FAILED tests/test_durable_continuation.py::test_legacy_authorization_v1_strictly_retains_wall_clock_deadline - Mark2Error: [AUTHORIZATION_EXPIRED] Authorization expired
```
Furthermore, `orchestration.ready_work()` derivatively marked the task `BLOCKED` with blockers `['AUTHORIZATION_EXPIRED', 'BUDGET_EXHAUSTED']`, permanently stranding unfinished tasks whose active work allowance had not been consumed.

Under IR-3:
The motivating regression is resolved. Tasks configured with `execution_policy="durable_active_budget"` on `authorization/v2` and task body measure active execution time monotonically during admitted work only; paused checkpoints and idle waits incur 0 active seconds charge, allowing safe multi-day continuation while preserving exact remaining budgets.

### 4.2 Parameterized Acceptance Matrix
All 17 acceptance requirements have been implemented and verified via automated test fixtures in `tests/test_durable_continuation.py`:

| Test Name | Scenario Exercised | Verification Assertion | Outcome |
|---|---|---|---|
| `test_pause_before_dispatch_for_simulated_days_resumes_without_lost_allowance` | Task paused before first dispatch; wall clock advanced by 2 days (172,800s); provider restored | Resumes successfully; 0 active seconds consumed; dispatch completes and passes checks | **PASSED** |
| `test_pause_after_settled_work_resumes_with_exact_remaining_budget` | Work item admitted, executed for ~0.1s, settled; task paused for 86,400s; resumed | Preserved exact remaining active seconds and operations; no budget leak or refilling | **PASSED** |
| `test_restart_while_paused_does_not_refill_consumed_budgets` | Task partially executed, paused; process / Store restarted from disk | Resumed store has exact identical `active_seconds_consumed` and operations remaining | **PASSED** |
| `test_crash_during_admitted_work_conservative_accounting_no_free_execution` | Worker crashes mid-operation after 0.5s execution; lease expires; taken over | Crashed duration is charged to `active_seconds_consumed`; state is marked `UNCERTAIN`; no free execution | **PASSED** |
| `test_concurrent_resume_permits_exactly_one_owner` | Two concurrent threads attempt `resume()` on the same paused task simultaneously | Exactly 1 caller succeeds; 2nd caller rejected with `LEASE_BUSY` or `RESUME_INELIGIBLE` | **PASSED** |
| `test_stale_owner_cannot_commit_after_takeover` | Worker A begins tool call; lease expires; Worker B takes over; Worker A finishes | Worker A's commit rejected with fence mismatch; operation marked `UNCERTAIN` | **PASSED** |
| `test_wall_clock_forward_jump_does_not_exhaust_active_time_budget` | Wall-clock jumps 10,000s between sequential operations under durable policy | Admitted operations continue normally; active budget only decreases by actual CPU time | **PASSED** |
| `test_exhausted_active_budget_blocks_admission_and_resumption` | Consumed active execution time exceeds `active_seconds_budget` | `Store.admit()` and `resume()` raise `BUDGET_EXHAUSTED`; task transitions to `BLOCKED` | **PASSED** |
| `test_explicit_absolute_deadline_strictly_enforced_even_under_durable_policy` | Durable task configured with optional wall-clock `absolute_deadline`; deadline passes | `Store.admit()`, `Authority.records()`, and `resume()` strictly raise `BUDGET_EXHAUSTED` | **PASSED** |
| `test_cancellation_and_revocation_remain_strictly_terminal` | Durable task cancelled or revoked while paused | Resumption strictly rejected with `TASK_INELIGIBLE` or `AUTHORIZATION_REVOKED` | **PASSED** |
| `test_legacy_authorization_v1_strictly_retains_wall_clock_deadline` | Task authorized with legacy `authorization/v1` grant; clock advanced past expiry | Resumption strictly fails with `AUTHORIZATION_EXPIRED`; zero durable bypass | **PASSED** |
| `test_authorization_v2_with_strict_execution_window_retains_strict_expiry` | Task authorized with `authorization/v2` and `execution_policy="strict_execution_window"` | Resumption strictly fails with `AUTHORIZATION_EXPIRED`; zero durable bypass | **PASSED** |
| `test_ir2_delayed_closeout_remains_intact_under_ir3` | Task completes under durable policy, execution authority expires, delayed closeout run | Successfully closes out and transitions to `ACCEPTED` offline with 0 inference | **PASSED** |
| `test_successful_dispatch_preserves_active_seconds_and_author_context` | Worker dispatch completes successfully with non-zero elapsed duration | Atomically commits elapsed seconds into `active_seconds_consumed` and preserves author-context IDs | **PASSED** |
| `test_failure_and_uncertainty_accounts_elapsed_time_and_blocks_replay` | Provider error / Gateway exception with unknown or rejected remote outcome | Settles elapsed execution seconds without refund; locks task in `UNCERTAIN`; blocks replay | **PASSED** |
| `test_renewal_and_reassessment_policy_compatibility` | Renewal and reassessment under omitted, strict, and durable authorization policies | Omitted and strict policies remain non-durable without defaulting; budget increments only for durable | **PASSED** |
| `test_child_process_hard_crash_conservative_settlement_and_idempotence` | Real child process abruptly terminated (`os._exit(77)`) during admitted execution | Durable bounded reservation charged conservatively on recovery; repeat recovery charges 0; replay blocked | **PASSED** |

### 4.3 Defect Reputations & Probe Verification (`ir3_accounting_probe.py`)
Prior to the repair, the probe reproduced three critical failures:
```
- Successful implementer call (12s elapsed): 0.0s recorded (overwritten by author-context reload).
- Unknown provider outcome (12s elapsed): 0.0s recorded (omitted elapsed-time settlement).
- Renewal of authorization/v2 with omitted execution_policy: silently upgraded to durable_active_budget.
```
After the repair, all three targeted guarantees pass:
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

---

## 5. Independent Code Review & Resolution of Findings

The corrected IR-3 implementation across 18 files was submitted to the independent reviewer agent (`013cb355-04dc-4dc1-aea2-fb31872eb719`).

### Defect Findings & Corrections Reviewed
1. **Defect 1 (Successful Dispatch Accounting Overwrite)**:
   - *Finding*: `dispatch.py` incremented `active_seconds_consumed`, but then reloaded `current_body = json.loads(current["body"])` on the author-context branch, overwriting the increment with stale data.
   - *Resolution*: Removed the redundant reload. Both monotonic duration and author metadata (`author_context_id`, `author_context_ids`) commit directly into `tasks.body`.
2. **Defect 2 (Failure and Exception Elapsed Accounting Omission)**:
   - *Finding*: Provider errors, Gateway exceptions, and completed rejections recorded 0 elapsed seconds.
   - *Resolution*: Monotonic duration is recorded in all termination paths (`Store.finish()`, `Store.uncertain()`, and `reject_completed_response()`). Admitted work is charged exactly once without refund, task transitions to `UNCERTAIN`, and replay is prohibited.
3. **Defect 3 (Policy Defaulting on Renewal & Reassessment)**:
   - *Finding*: `allowances.renew()` and `provider_lifecycle.reassess()` defaulted omitted `execution_policy` in `authorization/v2` to `durable_active_budget`.
   - *Resolution*: Omitted `execution_policy` remains omitted, preserving strict wall-clock semantics. Explicit strict and durable policies are preserved exactly.
4. **Defect 4 (Hard-Crash Accounting & Child-Process Verification)**:
   - *Finding*: Prior crash tests only asserted status uncertainty without verifying durable bounded reservations, process restart survival, or double-charge prevention across hard process termination.
   - *Resolution*: Added durable bounded reservations (`active_reservations`) at admission; conservative crash settlement charges allocated duration on recovery when leases expire. Verified via a synthetic child process killed via `os._exit(77)`.

### Independent Review Risk Evaluation & Verdict
| Dimension | Evaluation | Evidence |
|---|---|---|
| **1. Budget Inflation & Accounting Discipline** | **No inflation or refilling.** Consumed seconds are measured monotonically (`time.monotonic()`) and committed atomically. Bounded crash timeouts settle without leakage. Zero double-charging across restarts, failures, or renewals. | `ir3_accounting_probe.py`, `test_wall_clock_forward_jump_does_not_exhaust_active_time_budget`, `test_restart_while_paused_does_not_refill_consumed_budgets` |
| **2. Duplicate Execution & Replay Barriers** | **Strictly prevented.** Every admitted operation decrements capacity at admission. Any incomplete, failed, or crashed operation transitions to `uncertain` and requires offline reconciliation before resume. | `Store.admit()` key check, `test_failure_and_uncertainty_accounts_elapsed_time_and_blocks_replay`, `continuation.resume()` `RECONCILIATION_REQUIRED` guard |
| **3. Authority Escalation & Contract Versioning** | **Strict isolation.** Omitted policies and `authorization/v1` grants strictly expire on wall clock. Durable active budget requires explicit opt-in. Renewal and provider reassessment preserve omitted policies without silent upgrades. | `test_renewal_and_reassessment_policy_compatibility`, `test_legacy_authorization_v1_strictly_retains_wall_clock_deadline`, `candidates.report()` qualification window check |
| **4. Crash Accounting & Uncertainty Handling** | **Conservative & Idempotent.** Crashed operations (even via `SIGKILL` / `os._exit`) are accounted conservatively against bounded allocation and marked `uncertain`. Repeated recoveries never charge twice. | `test_child_process_hard_crash_conservative_settlement_and_idempotence`, `settle_crashed_reservations` implementation |
| **5. Concurrency, Leases & Fencing** | **Single-owner mutual exclusion.** Dual leases (`__workspace__` and `task_id`) with monotonic lease fence tokens ensure only the authoritative owner commits. Concurrent resumptions serialize cleanly. | `test_concurrent_resume_permits_exactly_one_owner`, `test_stale_owner_cannot_commit_after_takeover` |

**Independent Review Verdict:** **APPROVED (Unconditional)**  
All four corrected areas have been independently inspected in the source code, traced through state transitions, and confirmed by automated tests and probe verification. The implementation is robust, correct, and maintains strict safety invariants across all execution, failure, crash, and renewal lifecycles. No further changes are required.

---

## 6. Resource Integrity & Full Test Suite Results

### Integrity Validation
```bash
$ cd /Users/shurley/Documents/AgentNexus/mark2test
$ python scripts/generate_projections.py --check && python scripts/validate_resources.py
{"status": "VALID", "changed": []}
{"assets": 109, "resource_hash": "sha256:4af4285c761d8a8865f246a13cbfdb0a9aed0d6d7c019a3fd701c0a0e7d76a36", "runtime_hash": "sha256:f7e5552104d8f502b49702618498fd3d66d362f27f2fe8bbd970da2c6ff5f6ce", "status": "VALID"}
```

### Full Offline Test Suite Execution
```bash
$ cd /Users/shurley/Documents/AgentNexus/mark2test
$ PYTHONDONTWRITEBYTECODE=1 /Users/shurley/Documents/AgentNexus/.venv/bin/pytest -p no:cacheprovider --lane offline
============================= test session starts ==============================
platform darwin -- Python 3.10.8, pytest-9.1.1, pluggy-1.6.0
rootdir: /Users/shurley/Documents/AgentNexus/mark2test
configfile: pyproject.toml
testpaths: tests
plugins: hypothesis-6.168.5, cov-7.1.0, xdist-3.8.0
collecting ... collected 827 items / 39 deselected / 788 selected

= Mark 2 lane=offline collected=827 selected=788 excluded=39 outcomes={'passed': 788, 'failed': 0, 'skipped': 0, 'error': 0} =
================ 788 passed, 39 deselected in 341.29s (0:05:41) ================
```
Zero failures, zero regressions. All 788 selected offline tests passed cleanly.

---

## 7. Conclusion, Boundaries & Exact Remaining Limitations

### 7.1 Clear Distinction: Settled Unfinished Resumption vs. Remote Request Recovery
- **Safely Resuming Settled Work (Scope of IR-3):** Settled tasks in `CHECKPOINTED` or `PAUSED` states where all prior operations are in state `complete` and exclusive leases are safely reacquired can resume execution with their exact preserved budgets.
- **Recovering an Uncertain Remote Request (Explicit Non-Goal / Out of Scope):** IR-3 does **NOT** automatically recover, replay, or refund an uncertain remote request. If an admitted operation suffers a network drop, timeout, or crash mid-flight after dispatch, it is marked with state `uncertain`. Such operations remain strictly locked and blocked pending explicit offline reconciliation (`RECONCILIATION_REQUIRED`). Resolving remote uncertainty or implementing transport-level inactivity watchdogs is the domain of IR-4, not IR-3.

### 7.2 Exact Remaining Limitations
1. **Uncertain In-Flight Invocations**: Tasks with unresolved post-start invocations (`state == 'uncertain'`) cannot resume automatically; they require explicit operator reconciliation (`mark2 provider-evidence` or administrative review).
2. **Quota Window Verification**: Resumption requires evidence that limiting quota windows are `available`; timestamps indicating expected reset time are hints for scheduling, not proof of restored eligibility.
3. **Route Qualification Expiry**: While candidate evaluations can use durable active budgets during offline measurement, promoting a candidate route past its qualification validity window (`expires_at`) remains strictly prohibited.
4. **No Transport Watchdog Redesign (IR-4 Scope)**: IR-3 preserves existing provider invocation timeouts (180s cap); progress-aware transport watchdogs and streamed heartbeat accounting are deferred to IR-4.
5. **No Live Promotion**: No live inference, model promotion, or historical qualification records were modified.
