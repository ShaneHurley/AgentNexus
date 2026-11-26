# IR-2 Design and Acceptance Matrix: Preserving Delayed Closeout of Completed Mark 2 Work

## Objective

Preserve delayed local alignment and acceptance of completed Mark 2 work after execution deadlines and authority grants expire, without requiring repeated provider calls, repeated reviews, or artificial date extensions.

Distinguish strictly:
- **Completed work can close out later**: Workers, checks, and independent reviews finished cleanly within their valid execution windows. Returning days later permits local evidence inspection and deterministic acceptance without model re-execution.
- **Interrupted unfinished work can resume**: Bounded active-work budgets, pause/resume, and transport recovery (IR-3, IR-4). This assignment (IR-2) addresses completed work closeout only.

---

## 1. Trace of Existing Runtime Paths

1. **Intake & Authorization Path (`runtime.py`, `authority.py`)**:
   - `runtime.authorize` creates an `authorization` record with `schema: "authorization/v1"`, `expires_at`, `max_seconds`, and assigns `body["authorization_ref"]` and `body["authorization_lineage"] = [grant["id"]]`.
   - `Authority.records(allow_expired=False)` validates that the grant is `authorization/v1`, matches task/project/plan, is unrevoked, and checks `expires_at > datetime.now(timezone.utc)`.
   - `Authority.authorize(role, tool, ...)` delegates to `self.records()`, denying tool calls if the grant expired.

2. **Execution & Check Path (`tools.py`, `dispatch.py`, `orchestration.py`)**:
   - Writes (`patch.apply`) and tests (`tests.run`) pass through `Gateway.perform`, which calls `Authority.authorize`. Each write receipt records `started_at` and `authorization_ref`.
   - Coordinator executes work items sequentially. For each item, `run_worker` executes provider calls and obtains completions.
   - Verification checks are executed via Gateway, recording `tests.run` tool receipts with `base_snapshot`, `result_snapshot`, and exit code.

3. **Independent Review Binding Path (`review.py`)**:
   - `review_packet` compiles the decisive sources, diff, decision, and check states.
   - Independent reviewer executes and returns `review-judgment/v1` (`verdict == "APPROVE"`, resolved findings).
   - `bind_review` wraps the raw judgment in a runtime-owned `bound-review/v1` artifact, recording `authorization_ref: body['authorization_ref']`, `plan_hash`, `snapshot`, etc.
   - `verify_bound_review` validates runtime provenance:
     - Calls `Authority.records(allow_expired=allow_expired)`.
     - Strictly requires `bound['authorization_ref'] == body['authorization_ref']`.

4. **Allowance Renewal Path (`allowances.py:renew`)**:
   - Appends a new grant with a new UUID `grant["id"]`, updates `body["authorization_ref"] = grant["id"]`, and updates `body["authorization_lineage"] = sorted(set(...) | {old["id"], grant["id"]})`.
   - Because `body["authorization_ref"]` changes, subsequent calls to `verify_bound_review` fail with `REVIEW_PROVENANCE` because `bound['authorization_ref'] != body['authorization_ref']`, even though the review was bound under a legitimate predecessor grant in the lineage.

5. **Readiness & Orchestration Closeout Path (`orchestration.py:ready_work`, `run_serial`)**:
   - When all work items and checks are finished and review is bound, the workflow reaches `AWAITING_ALIGNMENT`.
   - If time passes, `ready_work` checks `grant['expires_at'] <= now()` and `task['deadline'] <= time.time()`, appending `AUTHORIZATION_EXPIRED` and `BUDGET_EXHAUSTED` to `blockers`.
   - When `blockers` is non-empty, `stage` becomes `BLOCKED`.
   - `run_serial` rejects the task as `TASK_INELIGIBLE` due to `blockers`.

6. **Acceptance & Closeout Path (`acceptance.py:accept`, `_accept`)**:
   - `_accept` calls `Authority(store, task_id).records()` with default `allow_expired=False`.
   - Fails immediately with `AUTHORIZATION_EXPIRED` if the execution grant expired.
   - Calls `resolve_review`, which calls `verify_bound_review` with default `allow_expired=False`.
   - If candidate evaluation (`body.get('candidate_evaluation_ref')`), calls `candidates.frozen(store, body)` with default `allow_expired=False`, which fails with `CANDIDATE_EXPIRED`.
   - Prevents delayed closeout despite all execution receipts being fully verified and valid.

---

## 2. Checks and Operations Classification Matrix

Every check and operation in the Mark 2 lifecycle is strictly partitioned:

| Operation / Check | Phase | Category | Required Authority | IR-2 Behavior |
|---|---|---|---|---|
| `Gateway.perform('patch.apply')` | Execution | **Admit new effect** | Active, non-expired execution grant (`expires_at > now()`) | **Unchanged**: Denied if expired (`AUTHORIZATION_EXPIRED`). Expired authority NEVER mutates files. |
| `Gateway.perform('tests.run')` | Execution | **Admit new effect** | Active, non-expired execution grant (`expires_at > now()`) | **Unchanged**: Denied if expired (`AUTHORIZATION_EXPIRED`). Expired authority NEVER runs new commands. |
| `dispatch.invoke_role` / `run_worker` | Execution | **Admit new effect** | Active execution grant and available operation/spend budget | **Unchanged**: Denied if expired or budget exhausted. Expired authority NEVER calls models. |
| `candidates.report(..., source=...)` | Promotion | **Admit new effect** | Active candidate evaluation authority (`expires_at > now()`) | **Unchanged**: Denied if expired (`CANDIDATE_EXPIRED`). Expired authority NEVER promotes candidates. |
| Budget reservations | Execution | **Admit new effect** | Active allowance and budget | **Unchanged**: Denied if expired. |
| `orchestration.ready_work` | Assessment | **Derive status** | Inspection only | When work items are complete, checks passed on final snapshot, and review is approved, stage derives as `AWAITING_ALIGNMENT` (under versioned closeout policy). Blockers apply to execution stages. |
| `orchestration.run_serial(..., alignment)` | Closeout | **Public closeout path** | Inspection & acceptance | Allows closeout of completed work without rerunning checks or requiring new execution budget; delegates to `accept`. |
| `acceptance._accept`: authority identity & scope | Closeout | **Validate completed work** | Original grant in task lineage | Revalidates task/project/plan identity, scope, policies, revocation, and uncancelled state. Allows completed session grant to be expired under versioned closeout. |
| `acceptance._accept`: write receipts | Closeout | **Validate completed work** | Historical write receipts | **Preserved**: Every changed file has an immutable gateway receipt. Each receipt started before the admitting grant expired (`started_at < prior["expires_at"]`). |
| `acceptance._accept`: verification checks | Closeout | **Validate completed work** | Historical test receipts | **Preserved**: All plan checks passed exit 0 on `final_snapshot` after all writes. |
| `acceptance._accept`: review binding | Closeout | **Validate completed work** | Historical review binding | **Preserved & Repaired**: Review approved, resolved findings, bound to diff/snapshot/plan. Accepts authorization ref if in `authorization_lineage`. |
| `acceptance._accept`: candidate evaluation | Closeout | **Validate completed work** | Historical evaluation record | For `candidate-evaluation/v2`, permits fixture acceptance after window expires without promotion. |
| `acceptance._accept`: alignment judgment | Closeout | **Validate completed work** | Supplied alignment contract | **Preserved**: Matches original request hash, steering version, verdict PASS, cites passing check receipts. |
| `acceptance._accept`: idempotency / replay | Closeout | **State update** | Single transition | **Preserved**: Task status transitions atomically from `EXECUTING`/`READY_TO_BUILD` to `ACCEPTED`. Replay returns existing artifact (`already_complete: true`). |

---

## 3. Explicit, Versioned Closeout Semantics

### Version Contracts
1. **`authorization/v1` (Legacy)**:
   - Historical contract.
   - Enforces strict window: `Authority.records()` requires `expires_at > now()` during acceptance unless renewed.
   - Preserves exact legacy behavior for old tasks and tests.

2. **`authorization/v2` (Versioned Closeout)**:
   - Modern contract.
   - Adds explicit closeout semantics: `expires_at` bounds execution effects (writes, tests, provider calls).
   - Permits validating and accepting completed work after `expires_at` has passed, provided all substantive requirements (clean writes before expiry, passing checks on final snapshot, approved review, matching alignment) are met.

3. **`candidate-evaluation/v2`**:
   - Modern candidate contract.
   - `expires_at` bounds live candidate execution. Cleanly completed fixtures can close out / accept after `expires_at` without promoting.
   - `candidate-evaluation/v1` retains legacy strict window during acceptance.

4. **`mark2-acceptance/v2`**:
   - Output gate version for acceptance reports produced under versioned closeout semantics.

---

## 4. Lineage Preservation Across Renewals

- When `allowances.py:renew` runs, it records `body["authorization_ref"] = new_grant_id` and appends to `body["authorization_lineage"]`.
- `review.py:verify_bound_review` is updated:
  ```python
  valid_authorizations = set(body.get("authorization_lineage", [body["authorization_ref"]])) | {body["authorization_ref"]}
  require(bound["authorization_ref"] in valid_authorizations, "REVIEW_PROVENANCE", ...)
  ```
  In addition, it verifies from the database that the grant identified by `bound["authorization_ref"]` is associated with this task, matches the task's project and plan hash, and was not revoked.
- This ensures an otherwise valid review never needs to be re-run merely because an allowance renewal appended a new authorization reference.

---

## 5. Security & Boundary Guarantees

1. **No new inference**: Expired execution authority strictly prevents `invoke_role` and `run_worker`.
2. **No source mutations**: Gateway `patch.apply` strictly requires active non-expired execution authority.
3. **No automatic promotion**: `candidate-promote` / `report(..., source=...)` strictly requires active non-expired candidate authority.
4. **No blanket expiry bypass**: Expired authority does not permit resuming unfinished work or executing unperformed checks.
5. **No race condition**: Acceptance utilizes existing atomic transaction checks (`changes() == 1`). Concurrent closeout attempts return `already_complete: true` without duplicating records.
