# Q3-B-EXPANSION task packet

Task ID: `Q3-B-EXPANSION`

Objective: Add an atomic strict-superset selected-input expansion API with fresh approval while preserving prior baselines, settled evidence, consumed budget, cancellation fencing, and uncertain-effect restrictions.

Author seat: GPT-5.6 Sol orchestrator (Sol-high authority/state work).

Owned implementation paths:
- `mark 2/src/mark2/runtime.py`
- `mark 2/src/mark2/inputs.py`
- `mark 2/tests/test_selected_inputs.py`
- `mark 2/tests/conftest.py` only if a reusable real selected-plan fixture is necessary

Orchestrator-only generated outputs and records are outside the author diff: `src/mark2/resources/runtime-integrity.json`, `src/mark2/resources/manifest.json`, this packet, and `handoff/ORCHESTRATOR-LEDGER.md`.

Invariants:
- Expansion is selected-mode only, requires an owner-reviewed resolved proposal and explicit authority source, and must add at least one exact path while retaining every earlier path.
- Expansion must never call full project inventory or report an unselected path as observed.
- The new manifest must point to the previous manifest, increment generation, preserve every earlier first-observation baseline byte-for-byte, and add first observations only for new paths.
- The new approval must bind the exact strict superset, exact added paths, task/root/intent/steering/policy/new and previous manifests, generation, and authority source; append rather than replace approval lineage.
- No cancelled, terminal, paused/checkpointed, or uncertain task may expand. Any unresolved invocation or uncertain budget reservation blocks expansion before authoritative state changes.
- Expansion preserves task epoch, remaining operation budget, deadline, immutable plans, grants, receipts, invocations, reservations, events, artifacts, and earlier baseline contents. It may invalidate the current plan/authorization and supersede old work items because those authorities name the old manifest.
- A successful expansion commits task body/status/revision and its event atomically. Artifacts written before a failed transaction are unreferenced, never substituted into task state.
- Full-mode meaning remains unchanged. Do not mutate old schemas, receipts, plans, approvals, baselines, historical/release evidence, compatibility tables, or unrelated dirty work.
- No skip/xfail/suppression/assertion weakening; no generated-file hand edits; no full-inventory fallback; no simulated evidence standing in for gateway evidence.

Required source excerpts:
- `mark 2/src/mark2/runtime.py:92-169` — plan admission/authorization state transitions.
- `mark 2/src/mark2/runtime.py:171-184` — cancellation epoch and uncertain status.
- `mark 2/src/mark2/inputs.py:24-101` — manifest, exact observation, capture lineage, and approval.
- `mark 2/src/mark2/state.py:147-208` — invocation, budget reservation, receipt, and uncertain-effect fencing.
- `mark 2/src/mark2/continuation.py:19-99` — paused/checkpointed and unresolved-operation restrictions.
- `mark 2/src/mark2/evidence.py:12-51` and `acceptance.py:42-66` — retained receipt/evidence consumers.
- `mark 2/tests/test_selected_inputs.py` and `tests/conftest.py:10-42` — current authoritative-start and real gateway fixtures.

Implementation contract:
1. Add `Runtime.expand_inputs(task_id, input_selection, *, source)` under runtime control. Validate eligibility and unresolved-effect/budget state before capture, then revalidate revision/epoch/status and restrictions inside the committing transaction.
2. Load and validate the current selected manifest/selection, require current intent and policy pins, capture only the proposed exact superset using the prior manifest, and create an `expand` approval.
3. Extend `base_inventory` from immutable first observations without replacing earlier entries; set `current_inventory` to the fresh exact selected observation; advance manifest/current approval/approval lineage.
4. Invalidate current plan and authorization, preserve their immutable rows and historical lineages/evidence, supersede current work items, and return the task to `READY`. Do not change remaining budget, deadline, cancellation epoch, completed invocation/reservation rows, or receipts.
5. Emit one expansion event containing old/new manifest, approval, and exact added paths in the same state transaction.

Acceptance checks:
- Real selected start expands from one file to two while both runtime and project full-inventory functions are monkeypatched to fail.
- New manifest generation/previous reference and approval exact added-path/source bindings validate; old baseline observations are byte-identical and new baseline is recorded once.
- Prior plan/grant/real gateway receipt, consumed remaining budget, settled reservation/invocation, epoch, deadline, baseline contents, and existing artifact/event records remain; old work becomes superseded and old plan/authorization cannot be reused.
- Identical selection, contraction/replacement, missing source, provisional/unresolved proposal, unsafe/out-of-policy new path, stale policy/intent/manifest, full-mode task, cancelled task, paused/checkpointed task, and unresolved/uncertain effects are rejected without changing the task's authoritative manifest/revision/budget.
- Projection generation/check, Ruff E9/F63/F7/F82, and resource validation pass.
- `MARK2_DOCKER_IMAGE=... pytest ... tests/test_selected_inputs.py -q -p no:cacheprovider` and focused runtime/continuation/evidence tests pass with zero skips.

Return format:
- Changed paths and one summary per path.
- Commands with exit codes and verbatim tail output.
- Deviations, unavailable checks, and next action.
- Do not declare Q3 or the system complete.
