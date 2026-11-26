# Q4-A-EXECUTION-COVERAGE task packet

Task ID: `Q4-A-EXECUTION-COVERAGE`

Objective: Prove selected-input authority propagates coherently through plans, worker packets, gateway receipts, checkpoints/resume, expansion invalidation, and crash recovery without full-inventory fallback.

Author seat: GPT-5.6 Sol orchestrator (required worker model is unavailable; this packet includes authority/recovery behavior and remains Sol-high).

Owned implementation paths:
- `mark 2/tests/test_selected_propagation.py`
- `mark 2/src/mark2/context.py`, `orchestration.py`, `execution.py`, `tools.py`, `continuation.py`, `recovery.py`, or `state.py` only for a demonstrated fail-open in the named behavior
- `mark 2/src/mark2/runtime.py` only for a demonstrated expansion transaction/recovery defect

Orchestrator-only generated outputs and records are outside the author diff: `src/mark2/resources/runtime-integrity.json`, `src/mark2/resources/manifest.json`, this packet, and `handoff/ORCHESTRATOR-LEDGER.md`.

Invariants:
- Selected plans/packets/receipts/checkpoints carry the exact current manifest and scoped snapshot; stale generations never become current authority or evidence.
- Full inventory is never called in selected mode. Large unselected surroundings remain unobserved and are not materialized into Docker verification.
- Expansion invalidates prior plan/grant/packet/checkpoint authority; immutable old records remain historical evidence only and cannot certify the expanded generation.
- A crash or exception before expansion commit leaves the old task body, revision, status, budget, epoch, work items, plans, grants, receipts, and continuations authoritative. Retrying from that state may create one valid expansion; orphan content-addressed artifacts confer no authority.
- Checkpoint/resume preserves budget, cancellation epoch, uncertain-effect restrictions, approval lineage, and exact selected scope. No automatic replay of unresolved effects.
- Selected verification remains pinned Docker only. Docker unavailability or skips do not pass.
- Do not mutate old schemas, historical receipts/plans/approvals/baselines, release evidence, compatibility tables, or unrelated dirty work.
- No skip/xfail/suppression/assertion weakening; no generated-file hand edits; no mock/simulated provider output as gateway evidence; no live/provider/account action.

Required source excerpts:
- `mark 2/src/mark2/inputs.py:104-178` — scoped inventory/snapshot/plan/envelope/receipt/checkpoint authority.
- `mark 2/src/mark2/context.py:12-100` — packet compilation and scoped navigation.
- `mark 2/src/mark2/orchestration.py:35-110` — readiness and worker-task/v3 construction.
- `mark 2/src/mark2/tools.py:70-187` and `state.py:147-201` — request/receipt stamping and durable effects.
- `mark 2/src/mark2/continuation.py:17-99` — checkpoint v3 and resume checks.
- `mark 2/src/mark2/runtime.py:92-134` — atomic expansion transition.
- `mark 2/tests/test_selected_inputs.py:20-37` — real selected plan fixtures.

Implementation contract:
1. Add integration tests using authoritative selected start, real v3 plan/Docker grant, actual packet construction/compilation, real gateway effects, and real checkpoint/resume. Direct helper checks may supplement but not replace these transitions.
2. After strict expansion and reapproval, prove new packets/receipts/checkpoints carry only the new manifest/snapshot; prior packet, plan, grant, receipt, and checkpoint fail current-scope checks without being deleted.
3. Inject one failure inside the expansion transaction after task/work-item updates but before commit; prove rollback is exact, then retry successfully once with one authoritative expansion event.
4. Create large unselected surroundings and replace reachable full-inventory bindings with failure sentinels; selected packet/checkpoint/effect paths must still succeed and scope must report surroundings unobserved.
5. Exercise selected source count/byte/path bounds through the closest real transition that can do so safely; do not allocate an unbounded fixture merely to hit a limit.
6. Change production only for observed behavior gaps and preserve full-mode semantics.

Acceptance checks:
- Focused propagation tests pass with real manifest/snapshot assertions and no skips.
- Old-generation packet/receipt/checkpoint/plan/grant are rejected after expansion and cannot become current evidence.
- Crash injection leaves state/table snapshots unchanged; retry advances exactly one generation and emits one committed expansion event.
- Large excluded surroundings are absent from selected inventories, packet navigation, receipt snapshot inputs, and checkpoint scope; no full inventory sentinel fires.
- Projection generation/check, Ruff E9/F63/F7/F82, resource validation, focused context/orchestration/reconciliation/continuation tests pass.

Return format:
- Changed paths and one summary per path.
- Commands with exit codes and verbatim tail output.
- Deviations, unavailable checks, and next action.
- Do not declare Q4 or the system complete.
