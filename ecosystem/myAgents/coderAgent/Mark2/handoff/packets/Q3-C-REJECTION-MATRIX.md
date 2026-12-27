# Q3-C-REJECTION-MATRIX task packet

Task ID: `Q3-C-REJECTION-MATRIX`

Objective: Prove and close the selected-input rejection matrix so missing/stale authority, undeclared inputs, unsafe sources, local verification, and every tested full-inventory fallback fail closed.

Author seat: GPT-5.6 Sol orchestrator (Sol-high authority/acceptance work).

Owned implementation paths:
- `mark 2/tests/test_selected_inputs.py`
- `mark 2/src/mark2/inputs.py` only if a demonstrated fail-open exists
- `mark 2/src/mark2/runtime.py` only if a demonstrated fail-open exists
- `mark 2/src/mark2/planning.py` only if a demonstrated fail-open exists

Orchestrator-only generated outputs and records are outside the author diff: `src/mark2/resources/runtime-integrity.json`, `src/mark2/resources/manifest.json`, this packet, and `handoff/ORCHESTRATOR-LEDGER.md`.

Invariants:
- Full mode keeps its existing inventory, v2 plan, local-verification option, and snapshot meaning.
- Selected mode never substitutes full inventory when manifest, selection, approval, policy, intent, or scoped observations are missing/stale/corrupt.
- Selected plans require the exact current v3 manifest and every scope, write, method input, check input, non-root check working directory, and non-denied profile convention source must be declared.
- Selected verification is Docker-only with the existing exact pinned-image planning rules; an unavailable Docker lane never counts as a pass.
- Unsafe, protected, denied, escaping, directory, or otherwise invalid selected sources fail before effect authority. Owner declaration never proves dependency closure.
- Rejections must leave authoritative task state, budget, epoch, plan/grant rows, and receipts unchanged except for ordinary immutable failure telemetry explicitly produced by an existing phase wrapper.
- Do not mutate old schemas, historical receipts/plans/approvals/baselines, release evidence, compatibility tables, or unrelated dirty work.
- No skip/xfail/suppression/assertion weakening; no generated-file hand edits; no simulated result as gateway evidence; no live/provider/account action.

Required source excerpts:
- `mark 2/src/mark2/inputs.py:14-69` — mode, manifest/selection, exact path observation, profile-source requirement.
- `mark 2/src/mark2/inputs.py:104-154` — task inventory, approval loading, plan-input and Docker enforcement.
- `mark 2/src/mark2/runtime.py:35-134` — authoritative start/expansion.
- `mark 2/src/mark2/runtime.py:137-212` — plan submission and authorization.
- `mark 2/src/mark2/planning.py:29-55` — structural/method/environment validation.
- `mark 2/tests/test_selected_inputs.py` — accepted Q3-A/Q3-B real construction helpers and denial tests.

Implementation contract:
1. Build invalid cases from a real authoritative selected start and real `Runtime.submit_plan`/`authorize` paths; do not call enforcement helpers directly as the sole proof.
2. Cover missing/corrupt/stale manifest and selection references, stale intent/policy/generation, undeclared plan scope/write/check/method/cwd inputs, missing profile convention input, local selected verification, and representative unsafe source classes.
3. Add an explicit selected-mode no-fallback test that replaces every reachable full-inventory binding in the tested lifecycle with a failure sentinel and still completes valid selected start/plan/authorization while invalid missing-manifest access raises the manifest error rather than touching the sentinel.
4. Demonstrate full mode still accepts its existing v2/local path under unchanged policy.
5. Change production code only for an observed fail-open. Preserve versioned contracts and error specificity.

Acceptance checks:
- Each invalid case reaches the real production transition, returns the expected fail-closed code, and does not create or advance effect authority.
- Valid selected start → v3 plan → Docker authorization succeeds while full inventory functions are forbidden; full mode v2/local authorization still succeeds separately.
- Missing manifest never calls any supplied full-inventory fallback; an unselected surrounding file remains absent from selected task observations and reported scope stays `unobserved_and_not_gateway_accessible`.
- Projection generation/check, Ruff E9/F63/F7/F82, and resource validation pass.
- `MARK2_DOCKER_IMAGE=... pytest ... tests/test_selected_inputs.py -q -p no:cacheprovider` plus focused planning/runtime tests pass with zero skips.

Return format:
- Changed paths and one summary per path.
- Commands with exit codes and verbatim tail output.
- Deviations, unavailable checks, and next action.
- Do not declare Q3 or the system complete.
