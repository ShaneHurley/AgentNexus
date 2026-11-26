# Mark 2 IR-2 Closeout Report: Preserving Delayed Closeout of Completed Work

**Date:** 2026-11-06  
**Status:** Completed, Corrected, and Independently Reviewed  
**Workspace:** `/Users/shurley/Documents/AgentNexus/mark2test`  
**Reference Incident:** Historical candidate review failure `/Users/shurley/Documents/AgentNexus/mark 2/dist/candidate-review-20261030-9bbc8767/` (7 provider calls, 26 operations, 62,895 tokens consumed; halted at `AWAITING_ALIGNMENT` after 30-minute execution deadline expired before operator alignment).

---

## 1. Executive Summary & Objective

**IR-2 Objective:** Completed implementation, passing verification checks, and valid independent reviews must remain usable for delayed local alignment and final acceptance after an execution session deadline and authority expire, without requiring repeated model calls or artificial timestamp rewrites.

### Critical Distinction: Completed Work vs. Unfinished Work
- **Completed Work (Scope of IR-2):** Implementation finished, required writes applied, checks passed on the final snapshot, independent review bound and approved, but the operator returns to align/accept after the grant or session deadline expired. This closes out deterministically offline with:
  - **Zero additional provider inference.**
  - **No project-source mutations.**
  - **Only required immutable closeout persistence** (the acceptance report artifact, task status transition, and acceptance event).
- **Interrupted Unfinished Work (Scope of IR-3/IR-4/IR-5):** Active mid-execution timeouts, transport drops during multi-turn coding, or route revalidation. Expired authority **strictly denies** new writes, check executions, provider calls, or route promotions.

---

## 2. Decoupled Contract Expiry Architecture & Behavioral Invariants

### Independent Contract Enforcement (Concrete Finding & Resolution)
During verification, an audit identified that `src/mark2/acceptance.py` previously called:
```python
frozen(store, body, allow_expired=(is_v2 or cand_v2))
```
This allowed a permissive task authorization grant (`authorization/v2`) to bypass candidate evaluation expiry even when the candidate used legacy `candidate-evaluation/v1` or explicitly selected `strict_execution_window`.

**Correction:**
Task authorization and candidate evaluation expiry policies are now strictly and independently enforced:
```python
is_v2 = (current_grant.get("schema") == "authorization/v2" and
         current_grant.get("closeout_policy", "preserve_delayed_closeout") != "strict_execution_window")
task, body, plan, grant = Authority(store, task_id).records(allow_expired=is_v2)

# Candidate evaluation expiration is evaluated solely against its own policy:
if body.get('candidate_evaluation_ref'):
    eval_record = json.loads(store.read_artifact(body['candidate_evaluation_ref']))
    cand_v2 = (eval_record.get('schema') == 'candidate-evaluation/v2' and
               eval_record.get('closeout_policy', 'preserve_delayed_closeout') != 'strict_execution_window')
    frozen(store, body, allow_expired=cand_v2)
```
Neither contract's closeout policy can override or bypass the other.

### Contract Versioning & Policies
1. **`authorization/v2` (`src/mark2/resources/schemas/authorization.v2.json`)**:
   - Supports `closeout_policy`: `preserve_delayed_closeout` (default) vs. `strict_execution_window`.
   - Exposed directly in the public `Runtime.authorize(..., closeout_policy=...)` API.
2. **`candidate-evaluation/v2` (`src/mark2/resources/schemas/candidate-evaluation.v2.json`)**:
   - Supports `closeout_policy`: `preserve_delayed_closeout` (default) vs. `strict_execution_window`.
   - Evaluated by `candidates.frozen(..., allow_expired=cand_v2)`.
3. **`mark2-acceptance/v2`**:
   - Gate version string emitted in acceptance reports when closed out under `authorization/v2`.

### Authority Separation Invariants
| Capability | Execution Authority Active | Execution Authority Expired (`authorization/v2`) | Execution Authority Expired (`authorization/v1` or strict v2) |
|---|---|---|---|
| Apply patches (`patch.apply`) | **Allowed** (if within budget/scope) | **DENIED** (`AUTHORIZATION_EXPIRED`) | **DENIED** (`AUTHORIZATION_EXPIRED`) |
| Run verification (`tests.run`) | **Allowed** | **DENIED** (`AUTHORIZATION_EXPIRED`) | **DENIED** (`AUTHORIZATION_EXPIRED`) |
| Provider inference (`invoke_role`) | **Allowed** | **DENIED** (`AUTHORIZATION_EXPIRED`) | **DENIED** (`AUTHORIZATION_EXPIRED`) |
| Route promotion (`candidate_report`) | **Allowed** (if within eval window) | **DENIED** (`CANDIDATE_EXPIRED`) | **DENIED** (`CANDIDATE_EXPIRED`) |
| Verify immutable receipts | **Allowed** | **Allowed** (deterministic offline) | **DENIED** (strict window) |
| Alignment & Final Acceptance | **Allowed** | **Allowed** (0 inference, 0 source writes) | **DENIED** (`AUTHORIZATION_EXPIRED`) |

---

## 3. Parameterized Compatibility Matrix

The compatibility between task authorization and candidate evaluation contracts was evaluated across all 36 combinations of the 3 × 3 × 4 matrix:
- **Authorization Contract:** `v1` (strict), `v2_preserve` (`authorization/v2` + `preserve_delayed_closeout`), `v2_strict` (`authorization/v2` + `strict_execution_window`).
- **Candidate Evaluation Contract:** `v1` (strict), `v2_preserve` (`candidate-evaluation/v2` + `preserve_delayed_closeout`), `v2_strict` (`candidate-evaluation/v2` + `strict_execution_window`).
- **Clock Expiration State:** Neither expired, Auth only expired, Candidate only expired, Both expired.

### Candidate Fixture Compatibility Matrix (36 Cases)
| Auth Mode | Candidate Mode | Clock State | Expected & Verified Outcome | Post-Closeout Promotion & Execution Guard |
|---|---|---|---|---|
| `v1` | `v1` | Neither expired | **ACCEPTED** | Allowed if within eval window |
| `v1` | `v1` | Auth only expired | **REJECTED** (`AUTHORIZATION_EXPIRED`) | N/A |
| `v1` | `v1` | Cand only expired | **REJECTED** (`CANDIDATE_EXPIRED`) | N/A |
| `v1` | `v1` | Both expired | **REJECTED** (`AUTHORIZATION_EXPIRED`) | N/A |
| `v1` | `v2_preserve` | Neither expired | **ACCEPTED** | Allowed if within eval window |
| `v1` | `v2_preserve` | Auth only expired | **REJECTED** (`AUTHORIZATION_EXPIRED`) | N/A |
| `v1` | `v2_preserve` | Cand only expired | **ACCEPTED** | Promotion denied (`CANDIDATE_EXPIRED`) |
| `v1` | `v2_preserve` | Both expired | **REJECTED** (`AUTHORIZATION_EXPIRED`) | N/A |
| `v1` | `v2_strict` | Neither expired | **ACCEPTED** | Allowed if within eval window |
| `v1` | `v2_strict` | Auth only expired | **REJECTED** (`AUTHORIZATION_EXPIRED`) | N/A |
| `v1` | `v2_strict` | Cand only expired | **REJECTED** (`CANDIDATE_EXPIRED`) | N/A |
| `v1` | `v2_strict` | Both expired | **REJECTED** (`AUTHORIZATION_EXPIRED`) | N/A |
| `v2_preserve` | `v1` | Neither expired | **ACCEPTED** | Allowed if within eval window |
| `v2_preserve` | `v1` | Auth only expired | **ACCEPTED** | New execution denied (`AUTHORIZATION_EXPIRED`) |
| `v2_preserve` | `v1` | Cand only expired | **REJECTED** (`CANDIDATE_EXPIRED`) | N/A (Proves permissive auth cannot bypass cand v1) |
| `v2_preserve` | `v1` | Both expired | **REJECTED** (`CANDIDATE_EXPIRED`) | N/A |
| `v2_preserve` | `v2_preserve` | Neither expired | **ACCEPTED** | Allowed if within eval window |
| `v2_preserve` | `v2_preserve` | Auth only expired | **ACCEPTED** | New execution denied (`AUTHORIZATION_EXPIRED`) |
| `v2_preserve` | `v2_preserve` | Cand only expired | **ACCEPTED** | Promotion denied (`CANDIDATE_EXPIRED`) |
| `v2_preserve` | `v2_preserve` | Both expired | **ACCEPTED** | Promotion & new execution strictly denied |
| `v2_preserve` | `v2_strict` | Neither expired | **ACCEPTED** | Allowed if within eval window |
| `v2_preserve` | `v2_strict` | Auth only expired | **ACCEPTED** | New execution denied (`AUTHORIZATION_EXPIRED`) |
| `v2_preserve` | `v2_strict` | Cand only expired | **REJECTED** (`CANDIDATE_EXPIRED`) | N/A |
| `v2_preserve` | `v2_strict` | Both expired | **REJECTED** (`CANDIDATE_EXPIRED`) | N/A |
| `v2_strict` | `v1` | Neither expired | **ACCEPTED** | Allowed if within eval window |
| `v2_strict` | `v1` | Auth only expired | **REJECTED** (`AUTHORIZATION_EXPIRED`) | N/A |
| `v2_strict` | `v1` | Cand only expired | **REJECTED** (`CANDIDATE_EXPIRED`) | N/A |
| `v2_strict` | `v1` | Both expired | **REJECTED** (`AUTHORIZATION_EXPIRED`) | N/A |
| `v2_strict` | `v2_preserve` | Neither expired | **ACCEPTED** | Allowed if within eval window |
| `v2_strict` | `v2_preserve` | Auth only expired | **REJECTED** (`AUTHORIZATION_EXPIRED`) | N/A |
| `v2_strict` | `v2_preserve` | Cand only expired | **ACCEPTED** | Promotion denied (`CANDIDATE_EXPIRED`) |
| `v2_strict` | `v2_preserve` | Both expired | **REJECTED** (`AUTHORIZATION_EXPIRED`) | N/A |
| `v2_strict` | `v2_strict` | Neither expired | **ACCEPTED** | Allowed if within eval window |
| `v2_strict` | `v2_strict` | Auth only expired | **REJECTED** (`AUTHORIZATION_EXPIRED`) | N/A |
| `v2_strict` | `v2_strict` | Cand only expired | **REJECTED** (`CANDIDATE_EXPIRED`) | N/A |
| `v2_strict` | `v2_strict` | Both expired | **REJECTED** (`AUTHORIZATION_EXPIRED`) | N/A |

### Standard Non-Candidate Compatibility Matrix (6 Cases)
| Auth Mode | Authority Clock State | Expected & Verified Outcome |
|---|---|---|
| `authorization/v1` | Not expired | **ACCEPTED** |
| `authorization/v1` | Expired | **REJECTED** (`AUTHORIZATION_EXPIRED`) |
| `authorization/v2` (`preserve_delayed_closeout`) | Not expired | **ACCEPTED** |
| `authorization/v2` (`preserve_delayed_closeout`) | Expired | **ACCEPTED** (0 inference, 0 source writes) |
| `authorization/v2` (`strict_execution_window`) | Not expired | **ACCEPTED** |
| `authorization/v2` (`strict_execution_window`) | Expired | **REJECTED** (`AUTHORIZATION_EXPIRED`) |

---

## 4. Test Results and Regression Evidence

### 1. Concrete Failing Regression (Demonstrated Before Repair)
Before decoupling contract expiry in `acceptance.py`:
```
FAILED tests/test_delayed_closeout.py::test_permissive_auth_v2_cannot_bypass_expired_candidate_v1_regression
> with pytest.raises(Mark2Error) as err:
E Failed: DID NOT RAISE Mark2Error
```
*Cause:* `acceptance.py` passed `allow_expired=(is_v2 or cand_v2)`, which evaluated to `True` because `is_v2` was `True`, erroneously bypassing candidate evaluation expiry.  
*Resolution:* Fixed by passing `allow_expired=cand_v2`. Now correctly raises `Mark2Error("CANDIDATE_EXPIRED")`.

### 2. Focused IR-2 Test Suite (`tests/test_delayed_closeout.py`)
Command:
```bash
cd /Users/shurley/Documents/AgentNexus/mark2test && PYTHONDONTWRITEBYTECODE=1 /Users/shurley/Documents/AgentNexus/.venv/bin/pytest tests/test_delayed_closeout.py -p no:cacheprovider --lane offline
```
Output:
```
============================= test session starts ==============================
platform darwin -- Python 3.10.8, pytest-9.1.1, pluggy-1.6.0
rootdir: /Users/shurley/Documents/AgentNexus/mark2test
configfile: pyproject.toml
plugins: hypothesis-6.168.5, cov-7.1.0, xdist-3.8.0
collecting ... collected 50 items                                                             

tests/test_delayed_closeout.py ......................................... [ 82%]
.........                                                                [100%]

= Mark 2 lane=offline collected=50 selected=50 excluded=0 outcomes={'passed': 50, 'failed': 0, 'skipped': 0, 'error': 0} =
============================= 50 passed in 44.57s ==============================
```

Detailed Breakdown of Tested Scenarios:
1. `test_motivating_delayed_closeout_after_execution_expiry`: Motivating incident closeout with **zero additional inference**, **no project-source mutations**, and only required immutable closeout persistence.
2. `test_public_closeout_path_run_serial_and_cli`: Real public coordinator path (`ready_work` and `run_serial`), verifying stage `AWAITING_ALIGNMENT` without re-running checks or reviews.
3. `test_review_provenance_survives_renewal_path`: Allowance renewal preserves `authorization_lineage`; bound review remains valid without repeating inference.
4. `test_expired_execution_authority_denies_new_work`: Expired execution authority strictly denies new writes (`patch.apply`), checks (`tests.run`), and inference (`invoke_role`).
5. `test_concurrent_closeout_independent_callers`: Two threads with independent `Store` instances calling `accept()` concurrently:
   - Exactly one executes primary acceptance (`already_complete: False`).
   - Exactly one returns idempotent completion (`already_complete: True`).
   - Exactly one `acceptance` event recorded in SQLite.
   - Identical acceptance report artifact digest.
   - Zero additional inference calls.
6. `test_permissive_auth_v2_cannot_bypass_expired_candidate_v1_regression`: Regression proving independent expiry enforcement.
7. `test_parameterized_compatibility_matrix`: Exhaustive 36-case parameterized candidate matrix.
8. `test_non_candidate_compatibility_matrix`: 6-case non-candidate matrix.
9. `test_delayed_closeout_rejects_substantive_integrity_failures`: Substantive integrity suite proving delayed closeout strictly rejects:
   - Changed plan hash -> `PLAN_STALE`
   - Mismatched installation reference -> `REVIEW_PROVENANCE` / `ACTIVATION_INACTIVE`
   - Corrupted evidence receipt artifact -> `RECEIPT_CORRUPT`
   - Rejected review verdict -> `REVIEW_FAILED`
   - Unresolved remote uncertainty in invocations -> `RECONCILIATION_REQUIRED`
   - Incomplete work item status -> `WORK_ITEM_INCOMPLETE`
   - Workspace modifications outside approved plan scope -> `WORKSPACE_STALE`
   - Restores invariants and proves clean acceptance succeeds.
10. `test_repeated_closeout_is_idempotent_no_replay`: Idempotent return without duplicating events or state.

### 3. Full Offline Test Suite Run
Command:
```bash
cd /Users/shurley/Documents/AgentNexus/mark2test && PYTHONDONTWRITEBYTECODE=1 /Users/shurley/Documents/AgentNexus/.venv/bin/pytest -p no:cacheprovider --lane offline
```
Output:
```
================ 771 passed, 39 deselected in 289.00s (0:04:49) ================
```
All 771 tests passed with 0 failures and 0 errors, preserving IR-1 and all existing repository functionality.

---

## 5. Independent Review Findings & Resolutions

Two rounds of independent review were conducted by subagent `601407ef-5764-46a5-a994-aa52ceae7151`:

### Round 1 Audit Resolutions
1. **Redundant review caching branch** in `orchestration.py:351`: Dead branch removed; `cached['packet_ref'] == digest(actual)` now strictly required to reuse cached flow reviews.
2. **`closeout_policy` declared in schemas but uninspected at runtime**: Runtime checks added to `acceptance.py` and `orchestration.py` checking `closeout_policy != "strict_execution_window"`.
3. **Legacy lineage check in `handoff.py:validate_bindings`**: Updated to check `output['authorization_ref'] in valid_auths` (`authorization_lineage`).
4. **Subprocess timeout flakiness**: Raised test provider timeout in `fake_reviewer` from 1.5s to 5.0s.

### Round 2 Audit (Focused Correction Pass)
1. **Coupled contract expiry**: Confirmed that `acceptance.py` decouples task authorization from candidate evaluation expiry. Neither contract can override the other.
2. **Public API usage**: Confirmed `runtime.authorize(..., closeout_policy=...)` was added with schema validation, eliminating raw SQL test surgery from normal test fixtures.
3. **Concurrency and Idempotency**: Verified `test_concurrent_closeout_independent_callers` guarantees single-event persistence and identical artifact emission across threads.
4. **Substantive Invariant Rejection**: Verified all 7 failure modes in `test_delayed_closeout_rejects_substantive_integrity_failures` fail with exact expected error codes.
5. **Final Review Verdict**: Verified and approved for production readiness.

---

## 6. Remaining Limitations & Next Bounded Repair

### Scope Boundaries of IR-2
- **Completed work only:** IR-2 does not resume an *unfinished* task whose execution authority or token budget expired without renewing that authority.
- **No retroactive modification:** Historical contracts (`authorization/v1`) are never silently upgraded or retroactively rewritten.
- **No automatic promotion:** Candidate evaluations that close out late remain unpromoted fixtures; promotion requires fresh unexpired candidate evaluation authority.

### Next Bounded Repair: IR-3 (Active-Time Budgeting)
- **Problem:** Tasks currently measure execution deadlines as wall-clock time from admission (`created_at + max_seconds`). If a task waits idle on an operator for 30 minutes, its execution budget is exhausted even if 0 seconds of actual worker/check time elapsed.
- **Repair:** Introduce active-execution-time accounting (`active_seconds_consumed`) separate from wall-clock operator timeout, ensuring idle time between steps does not consume model execution budgets.
