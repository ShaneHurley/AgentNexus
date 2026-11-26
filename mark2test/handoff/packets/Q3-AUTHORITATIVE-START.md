# Q3-AUTHORITATIVE-START task packet

Task ID: `Q3-AUTHORITATIVE-START`

Objective: Add an authoritative selected-mode task-start API that captures only exact reviewed inputs, records task/root/intent/policy-bound approval, and leaves full mode unchanged.

Author seat: GPT-5.6 Sol orchestrator (Sol-high authority/state work).

Owned implementation paths:
- `mark 2/src/mark2/runtime.py`
- `mark 2/src/mark2/inputs.py`
- `mark 2/src/mark2/resources/schemas/input-approval.v1.json`
- `mark 2/tests/test_selected_inputs.py`

Orchestrator-only generated outputs and records are outside the author diff: `src/mark2/resources/runtime-integrity.json`, `src/mark2/resources/manifest.json`, this packet, and `handoff/ORCHESTRATOR-LEDGER.md`.

Invariants:
- Existing full mode retains its exact `inventory(root)`, v2 plan, snapshot, and state meaning.
- Selected start must never call the full project inventory or report unselected paths as observed.
- Exact paths must be owner-reviewed, have no unresolved inputs, obey protected/denied/path/size rules, and include required profile sources.
- Selection approval must bind exact paths to project, task, root, original intent, steering, current policy, manifest generation, and an explicit nonempty authority source.
- Owner review is a declaration, not proof of semantic dependency closure.
- Missing authority, provisional/unresolved selection, unsafe paths, or path/route inconsistency must fail before a task row is created.
- Do not mutate historical plans, receipts, baselines, old schema versions, release reports, compatibility tables, or unrelated dirty work.
- No skip/xfail/suppression/assertion weakening; no generated-file hand edits; no full-inventory fallback.

Required source excerpts:
- `mark 2/src/mark2/runtime.py:34-72` — current full-only intake.
- `mark 2/src/mark2/inputs.py:14-110` — mode, manifest, exact observation, capture, snapshot/scope.
- `mark 2/src/mark2/resources/schemas/input-selection.v1.json:1-67`
- `mark 2/src/mark2/resources/schemas/task-inputs.v1.json:1-101`
- `mark 2/tests/conftest.py:10-31` — disposable initialized project and existing start fixture.

Implementation contract:
1. Extend `Runtime.start` with optional selected-input proposal and explicit authority source; default arguments must preserve full mode.
2. In selected mode, validate owner-reviewed/resolved proposal, capture exact inputs before any full inventory call, record a versioned approval artifact, store selected mode/manifest/approval lineage, pin a selected project profile, return the scoped snapshot, and direct the caller to plan v3.
3. Bind route blast-radius paths to selected coverage without requiring dependencies to be writable.
4. Add only the new approval schema; do not alter old contracts.

Acceptance checks:
- A selected start with a monkeypatched-to-fail full inventory succeeds and stores only selected observations; outside paths are explicitly unobserved.
- Full start still observes the ordinary full supported inventory and advertises plan v2.
- Approval artifact validates and exactly matches task/root/intent/policy/manifest/path/source pins.
- Missing source, provisional/unresolved proposal, unsafe source, and explicit blast-radius outside selected coverage fail without creating a task.
- Projection generation/check, Ruff E9/F63/F7/F82, and resource validation pass.
- `MARK2_DOCKER_IMAGE=... pytest ... tests/test_selected_inputs.py -q -p no:cacheprovider` passes with zero skips.

Return format:
- Changed paths and one summary per path.
- Commands with exit codes and verbatim tail output.
- Deviations, unavailable checks, and next action.
- Do not declare Q3 or the system complete.
