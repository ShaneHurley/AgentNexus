# Mark 2 interruption resilience: findings and next repair

## Objective

Quota exhaustion, disconnected networking, laptop sleep and a later return to the chat should pause progress without discarding completed work or consuming a task's useful execution allowance. Keep actual spending, mutation scope and concurrent ownership bounded. Treat provider uncertainty precisely; do not solve local inconvenience by duplicating an operation whose remote outcome is unknown.

This investigation follows the user's clarification that the concern includes runtime behavior, not merely dated handoff instructions. It proposes runtime changes; it has not applied them to source or installed candidates.

## Observed incidents

| Evidence | Actual observation | Interpretation |
|---|---|---|
| `mark 2/dist/candidate-review-20261030-9bbc8767/closeout.json` and `closeout-state.json` | `STOPPED_DEADLINE_AND_AUTHORITY_EXPIRED`; stage `AWAITING_ALIGNMENT`; seven provider calls complete, passing checks and a bound review present; 62,895 reported tokens; no acceptance or export | Completed expensive work could not reach closeout after the operator returned later. This is direct evidence of a workflow deadline problem. It does not prove why the operator was away. |
| `mark 2/dist/m2-readiness-20261028/evidence/live-attempt-002/process-result.json` | `Codex process deadline exceeded`, raised in the provider subprocess read loop with unknown remote acceptance | The local deadline fired. Evidence inspected does not distinguish Wi-Fi loss, slow remote processing or another stall. |
| `docs/research/mark2-review-2026-11-04/daily-blocker-repair-2026-11-05/LIVE_RESUME.md` | Primary quota exhausted; backend limit reported; execution stopped before inference | Correct account eligibility stop. The product should preserve and resume the work when current eligibility returns. |
| Same directory, `LIVE_QUALIFICATION_CLOSEOUT.md` | Candidate-4 reviewer citation rejected | Not a timeout. Changing clocks would not fix this; Candidate-5 repaired the citation contract separately. |
| Same directory, `CANDIDATE5_LIVE_QUALIFICATION_CLOSEOUT.md` | Accepted and promoted in four calls; completed within current bounds | Shows a successful bounded path, not proof of resilience after long interruptions. |

Historical review closeout: execution deadline `2026-10-30T21:05:54.465173Z`, candidate authority expiry `2026-10-30T22:35:45.874060Z`, closeout observation `2026-11-02T08:21:50.404230Z`. The timestamps explain the incident; they are not scheduling constraints for new work.

## Current code findings in mark2test

1. `runtime.py:Runtime.start` writes `deadline = entered + max_seconds` at intake. Time spent preparing, waiting for approval, quota or another session counts against the same wall-clock deadline.
2. `continuation.py:checkpoint` preserves state but does not suspend that deadline. `resume` loads non-expired authority and separately requires the saved task deadline still be in the future.
3. `authority.py:Authority.records` rejects expired grants. It is used by execution and acceptance paths; local completion bookkeeping is coupled to execution authority.
4. `allowances.py:renew` already preserves the task and appends an explicit grant. It is useful existing machinery, not a missing feature. However, it changes the active authorization reference, while `review.py:verify_bound_review` requires a bound review's authorization reference to match the current one. A renewal can therefore invalidate an otherwise relevant review. Existing renewal acceptance coverage uses a small task without mandatory independent review and does not establish the reviewed-task case.
5. `candidates.py:frozen` has an independent absolute evaluation expiry. `allowances.renew` does not renew it. `candidate-authorize` refuses a task already carrying candidate evaluation authority. Extending the generic task alone cannot solve every candidate-resumption failure.
6. `dispatch.py` limits an invocation deadline to the earlier of task expiry and 180 seconds. `providers/codex_subscription.py` also applies its configured timeout, capped at 180 seconds by constructor validation. That interval includes diagnostics/process setup and response collection; it is not an idle-progress watchdog.
7. Provider subprocess timing uses `time.time()` repeatedly. Wall-clock adjustments and system sleep need deliberate handling; swapping to a monotonic clock alone does not define a durable cross-process pause/resume budget.
8. `_run` catches `OSError` and reports remote acceptance as unknown whenever a provider key exists, including a failure of `subprocess.Popen` before process creation. An offline mock reproduced this: zero processes launched, `category=transport`, `remote_acceptance=unknown`. This is a concrete classification defect.
9. `recovery.py:reconcile_provider` preserves completed captured responses in quarantine without replay or effects. That is useful evidence recovery, but it is not an automatic continuation facility. Do not claim that the existing command resumes uncertain work.
10. Fresh account observations and same-identity refresh already exist in `provider_lifecycle.py`. Their short validity protects account eligibility; do not replace refresh with an indefinitely trusted old quota observation.

## Proposed behavior

### A. Durable task lifetime; execution budgets count active work

Default new interruption-resilient tasks to an operation/spend-bounded durable lifecycle. An optional user-requested absolute deadline remains a separate policy. Persist active execution segments and remaining active budget; pause accounting for known provider-unavailable waits, approval waits and host absence. Do not restore consumed tokens, operations or attempts on resume.

Define active segments precisely: local checks and admitted live provider work consume execution allowance. A provider request with unknown outcome does not become free paused work merely because the network disappears. Preserve its exposure and require reconciliation. On a crash, recover the last admitted operation and unresolved segment conservatively; do not silently refill elapsed-time allowance.

A durable scoped task authorization may remain valid until completion, cancellation, revocation or material scope/policy/account change. Execution sessions and leases remain short-lived and reacquired. Use a new explicit contract/policy version; do not reinterpret historical grants or patch their dates. Reuse the user's existing scope and spending authority instead of repeatedly asking only because they were offline.

### B. Completion evidence outlives the execution session

Persist an explicit ready-for-alignment/ready-for-closeout stage after workers, checks and review finish. Returning days later should permit local evidence inspection and alignment without restarting a model.

Separate authority to admit new effects from authority to validate and record completed effects. Revalidate original task/plan/install identity, source snapshot, immutable receipts, review independence, cancellation and revocation. Authorize closeout against the original completed session's provenance; do not rewrite its review binding to a renewed grant.

For new candidate contracts, allow separately recorded promotion authority over an already completed clean evaluation even after its execution-session window ends, provided exact evidence and pins remain valid. Partial/rejected/unknown attempts remain ineligible. This is a deliberate future contract change, not permission to promote the historical failed Candidate-4 task or rewrite old qualification records.

### C. Explicit interruption outcome classes

| Outcome | Behavior |
|---|---|
| Quota unavailable before inference | Persist waiting reason, remaining budget and next eligible action; no inference. Current reset estimate may schedule a metadata recheck but never proves eligibility. |
| Local spawn failure, provably no process created | Record not dispatched; allow bounded retry under existing authority when the local condition is fixed. Keep attempted-operation accounting explicit. |
| Provider explicitly proves rejection before remote acceptance | Preserve rejection and usage, use a bounded retry/resume policy; no silent model/account substitution. |
| Connection lost or timeout after process/request start, completion unproven | Preserve unknown outcome, journal and exposure. Query/retrieve only if the pinned adapter actually supports it. Do not infer idempotency from a local operation key. |
| Complete captured response but process hangs | Validate durable terminal completion, request binding and current epoch. A future recovery policy may ingest safe output separately; never automatically replay returned tool requests or retrofit a bound review from a quarantined response. |
| Cancelled, revoked, changed source/plan or owner replaced | Keep the stop; elapsed time does not restore authority. |

Automatic retries must require proof of no remote acceptance or supported remote idempotency, remain within the original operation/spend budget, and use durable attempt lineage. Unknown outcomes require reconciliation or an explicitly recorded new operation accounting for predecessor exposure. No current provider capability is assumed here.

### D. Separate timeout types

Use distinct bounded timeouts for metadata/connectivity setup, response inactivity, total active invocation and local process shutdown. Meaningful provider progress may refresh an idle watchdog; arbitrary stdout or heartbeat noise must not extend a call indefinitely. Retain a total active-work/spend cap and cancellation.

Before dispatch, ensure enough active allowance exists for the admitted call and closeout reserve; do not start an expensive request with only seconds left because the task spent hours awaiting quota. Record the effective timeout and which clock fired in diagnostics.

Use monotonic measurements within a process, UTC timestamps for audit, and persisted session accounting across restarts. Explicitly test wall-clock jumps and machine sleep; do not persist a monotonic value as a timestamp usable after reboot.

### E. Qualification expiry is separate from task recovery

Candidate-5's seven-day route expiry is already separated from its evaluation clock. It does not invalidate completed evidence or block offline development. For future route contracts, separate durable qualification evidence for exact pins from fresh eligibility checks for the current account/provider. Pin/catalog/model changes or revocation require appropriate requalification; metadata refresh alone cannot prove coding capability.

Prefer targeted revalidation over forcing a full expensive fixture merely because a calendar date passed. Specify this as a new qualification-policy version with migration tests, not an infinite timestamp inserted into the existing route.

## Repair packages and ordering

**IR-1 — Correct outcome classification and actionable status.** Touch provider transport, dispatch outcome persistence, diagnostics and focused tests. Distinguish pre-spawn failure from post-start uncertainty; report which clock fired, preserved work and whether inference may have been accepted. Freeze retry accounting before implementation. This is the smallest first repair and can be verified without live inference.

**IR-2 — Preserve delayed closeout.** Touch authority/continuation/allowances, review/acceptance and candidate completion contracts as needed. Reproduce the historical seven-call awaiting-alignment case with synthetic evidence, advance the clock, and prove local completion without a second model call. Preserve original grant/review lineage and maintain revocation/source/epoch checks. Introduce versioned behavior; old installations retain their old interpretation.

**IR-3 — Durable interruption-aware execution policy.** Add explicit session/budget state and versioned grants; integrate start, checkpoint, resume, readiness, admission and candidate sessions. Bound work by remaining operations/spend and active time rather than operator absence. Implement one shared policy so task, candidate and grant clocks cannot independently strand the same resumption.

**IR-4 — Transport recovery and progress-aware watchdogs.** Separate timing classes, retain journals, and implement only the recovery mechanisms supported by the actual pinned provider. Test the uncertainty boundary before adding automatic retry. Keep lease fencing and cancellation.

**IR-5 — Qualification revalidation policy.** Design durable qualification plus current-eligibility checks, explicit invalidation and migration. Do not make this prerequisite for IR-1/IR-2 or unrelated offline work.

Fix the already demonstrated R06 semantic omission independently. Prioritize IR-1/IR-2 before another live campaign; complete the needed interruption policy before the R04 controller automates continuation. R07 request admission remains its own work package. Do not implement all of this in one broad mutation.

## Required fault-injection acceptance tests

Use fake clocks, temporary stores, synthetic subprocesses and actual persistence. No real credit depletion, Wi-Fi disconnection, long sleeps or live model calls are needed for the regression suite.

1. Exhaust quota before dispatch, advance simulated time by days, restore eligibility: same task/source/plan and remaining budget, no duplicated work.
2. Crash/restart while waiting: no active-budget refill or loss; exactly one eligible resumption.
3. Lose connectivity before process creation: not-dispatched classification, zero remote calls, bounded retry policy.
4. Disconnect after possible remote acceptance: unknown exposure preserved; no automatic replay or refund.
5. Capture a complete response then hang: retained output/usage, no automatic tool execution, explicit recovery policy.
6. Complete worker/check/reviewer, delay alignment beyond execution expiry: local closeout uses valid original evidence, zero extra inference, with rejection on changed source, revocation or cancellation.
7. Renew continuation with an existing bound independent review: retain original provenance; avoid unnecessary re-review when the new policy permits closeout only.
8. Partially completed candidate waits beyond the former evaluation window: new session policy resumes only settled eligible work with intact remaining budgets; historical legacy candidate still rejects as specified.
9. Wall-clock forward/backward jump, laptop sleep and reboot: no premature time-budget exhaustion, no arbitrary allowance increase, no stale-owner result acceptance.
10. Lease expires and another owner takes over: old owner cannot write or commit its result; cancellation remains terminal.
11. Progressing response vs silent/hanging response vs noisy heartbeat: correct idle/total timeout behavior and bounded spend.
12. Fresh quota observation expires: refresh same identity transparently before a new call; changed identity/unknown eligibility still stops inference.
13. Concurrent resumes/retries: one durable attempt admitted, no duplicate reservations or effects.
14. Reject malformed model output or failing oracle: never relabel a semantic failure as an interruption to make promotion clean.

## Evidence and limitations

The research used local files and pure offline probes. The pre-spawn misclassification is reproduced; paused wall-clock exhaustion is visible in code and existing allowance tests. The historical awaiting-alignment expiry and subprocess deadline are recorded facts. Wi-Fi as the actual cause of the historical timeout is unproven. No production task, historical database, installed candidate, provider quota or runtime source was changed by this investigation.

Baseline verification completed: **79 passed, zero failures or skips, in 56.46 seconds** across `tests/test_allowances.py`, `tests/test_provider_lifecycle.py` and `tests/test_provider_journal.py`. Run from `mark2test` with the repository Python, `PYTHONDONTWRITEBYTECODE=1`, `--lane offline` and `-p no:cacheprovider`. Passing current tests establishes a baseline; it does not prove the proposed interruption-resilient behavior already exists.

## First-agent handoff

Read root AGENTS.md and this report. Work in `/Users/shurley/Documents/AgentNexus/mark2test` as ordinary repository maintenance. Implement only the first bounded IR-1 slice: distinguish proven subprocess creation failure from failures after a child may have started. Inspect existing provider error enums and dispatch settlement before choosing the representation; do not introduce automatic retries in this slice. Add a regression that fails against current `_run` when `Popen` raises before creating a child, and a paired regression proving errors after process start retain unknown remote acceptance. Verify operation/reservation accounting through the existing dispatch path, including that no unknown attempt is silently refunded or replayed. Preserve cancellation, journaling and lease fencing. Run the focused provider/dispatch tests and required offline checks, then report the actual diff and test evidence. Do not modify installed candidates, historical records or databases, route expiry, task authority contracts, or the independent R06 rendering work. Make no live provider calls. After review, hand off IR-2 as a separate versioned contract change with synthetic delayed-closeout and reviewed-task renewal tests before implementation.
