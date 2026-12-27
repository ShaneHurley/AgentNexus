# Q4-B2-REVIEW-TELEMETRY-MILESTONES task packet

Task ID: `Q4-B2-REVIEW-TELEMETRY-MILESTONES`

Objective: Complete selected-authority propagation through review, acceptance historical writes, telemetry, milestones, and accepted history.

Author seat: GPT-5.6 Sol orchestrator (Sol-high acceptance/evidence/contract work).

Owned implementation paths:
- `mark 2/src/mark2/acceptance.py`
- `mark 2/src/mark2/inputs.py`
- `mark 2/src/mark2/telemetry.py`
- `mark 2/src/mark2/milestones.py`
- `mark 2/src/mark2/review.py` only for a demonstrated gap
- additive schemas under `mark 2/src/mark2/resources/schemas/`
- `mark 2/tests/test_selected_evidence_propagation.py`

Orchestrator-only generated resource files, this packet, and the ledger are outside the author diff.

Invariants:
- Current selected checks/review/acceptance require the current manifest and scoped snapshot.
- Historical selected writes remain eligible only when their immutable receipt names a manifest in the task's exact approved input-manifest lineage and retains its original exact plan/grant role/tool/scope authority. Expansion never promotes an unrelated old receipt.
- Selected acceptance history uses additive exact selected authority; full history remains v2.
- Selected telemetry and milestones use additive versions carrying exact manifest/generation/snapshot/outside-unobserved scope. Old versions remain readable and immutable.
- No full-inventory fallback, unselected observed path, schema mutation, historical receipt rewrite, test weakening, generated hand edit, or live call.

Implementation contract:
1. Add a reusable lineage validator for historical selected receipts based on immutable input approvals, then strengthen acceptance's historical-write branch without invalidating legitimate pre-expansion writes.
2. Persist selected acceptance history as history-fact/v3 through the accepted Q4-B1 API.
3. Add additive selected telemetry and milestone schema versions and emit them only for selected tasks.
4. Prove review packets, phase observations, milestone records, final acceptance reports/history, and historical writes across one expansion all carry or validate the correct authority.

Acceptance checks:
- A real pre-expansion gateway write remains accepted after strict expansion, replan, current Docker verification, and final acceptance only when its original selected manifest is in approval lineage.
- A forged/unapproved-manifest historical receipt cannot satisfy write evidence.
- Review, telemetry, milestone, acceptance, and accepted history artifacts carry current selected manifest/snapshot/outside semantics; full focused regressions pass.
- Projections/resources/Ruff and focused evidence/acceptance/review tests pass with zero skips.

Return format:
- Changed paths and one summary per path.
- Commands with exit codes and verbatim tail output.
- Deviations, unavailable checks, and next action.
- Do not declare Q4 or the system complete.
