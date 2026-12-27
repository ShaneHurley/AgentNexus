# Mark 2 orchestrator ledger

Append-only execution record for the current working tree.

## 2026-10-28T00:20:22Z · CYCLE-0 · BASELINE
Objective: Establish the current interpreter, Docker image, generated-resource state, dirty-tree shadow history, Nexus fingerprint, and honest full-suite baseline before edits.
Seat/model: GPT-5.6 Sol orchestrator · Reviewer: not applicable
Changed: `mark 2/handoff/ORCHESTRATOR-LEDGER.md` only; shadow history initialized outside the workspace.
Checks: `.venv/bin/python --version` → 0, `Python 3.10.8`; `docker image inspect 'python@sha256:a6e34c598f2467ed0e9a8d349809fcd8b5c603269512df273a0bb1784edc11b1' --format '{{.Id}}'` → 0, `sha256:ce9a404c2c0138e747a43e6ea022d2f7e670ed868df35d627a663ba7fb940ea9`; `.venv/bin/python 'mark 2/scripts/generate_projections.py' --check` → 0, VALID with no changed projections; `.venv/bin/python -m ruff check --no-cache --select E9,F63,F7,F82 'mark 2/src' 'mark 2/scripts' 'mark 2/tests'` → 1, one F823 at `src/mark2/orchestration.py:84`; `.venv/bin/python 'mark 2/scripts/validate_resources.py'` → 0, VALID with 86 assets; full pytest baseline → 1, 284 passed / 14 failed / 0 skipped / 298 collected in 76.39s.
Scope audit: cycle-0 shadow baseline committed before this ledger entry; Nexus dirty-file fingerprint captured; NEXUS_UNCHANGED not yet applicable.
Still unverified: Current source full-suite pass; selected-input authority and propagation; distribution verification; live provider qualification; second-host qualification.
Next: Q1-F823.

## 2026-10-28T00:21:00Z · Q1-F823 · BLOCKED
Objective: Rename the shadowing local route variables and add full/selected real-path worker-packet regression coverage.
Seat/model: Required worker `gpt-5.6-sol-medium` unavailable in this session · Reviewer: not dispatched
Changed: `mark 2/handoff/ORCHESTRATOR-LEDGER.md`
Checks: No Q1 implementation checks run; cycle-0 evidence remains 284 passed / 14 failed / 0 skipped / 298 collected with one Ruff F823.
Scope audit: No Q1 worker dispatched; shadow diff contains only this orchestrator ledger append; NEXUS_UNCHANGED remains protected by the cycle-0 fingerprint.
Still unverified: Q1 implementation and independent review.
Next: User decision on an available worker model or alternate authorship.

## 2026-10-28T00:22:00Z · Q1-F823 · REVISE-1
Objective: Resume Q1 with an explicitly authorized alternate author while preserving the required independent reviewer.
Seat/model: GPT-5.6 Sol orchestrator, authorized directly by the user · Reviewer: pending Claude Opus 5.5 medium
Changed: `mark 2/handoff/packets/Q1-F823.md`, `mark 2/handoff/ORCHESTRATOR-LEDGER.md`
Checks: No implementation checks run in this entry.
Scope audit: Packet and authorization record only; no implementation path changed; NEXUS_UNCHANGED expected.
Still unverified: Q1 implementation, focused checks, scope audit, and independent review.
Next: Author Q1-F823 from the recorded packet.

## 2026-10-28T00:27:01Z · Q1-F823 · ACCEPTED
Objective: Remove the `selected` helper shadowing and prove real full/selected worker-packet construction and refs.
Seat/model: GPT-5.6 Sol orchestrator, user-authorized roster exception · Reviewer: Claude Opus 5.5 medium, verdict ACCEPT
Changed: `mark 2/src/mark2/orchestration.py`, `mark 2/tests/test_orchestration.py`, generated `mark 2/src/mark2/resources/runtime-integrity.json`, generated `mark 2/src/mark2/resources/manifest.json`
Checks: projection generation → 0, only the two expected generated files changed; projection `--check` → 0, VALID; Ruff E9/F63/F7/F82 → 0; resource validation → 0, 86 assets VALID; packet mode regression → 0, 2 passed / 0 failed / 0 skipped / 2 collected; focused orchestration tests → 0, 15 passed / 0 failed / 0 skipped / 15 collected; IDE diagnostics → no errors.
Scope audit: shadow author diff limited to owned paths yes; generated outputs changed only by the generator; NEXUS_UNCHANGED yes; reviewer made no changes.
Still unverified: Current full-suite pass after Q1; all Q2–Q7 capabilities; live and second-host qualification.
Next: Q2-CONSUMER-INVENTORY.

## 2026-10-28T00:34:00Z · Q2-CONSUMER-INVENTORY · REVISE-1
Objective: Inventory and verify every current selected-input consumer before designing authoritative selection and propagation.
Seat/model: GPT-5.6 Sol orchestrator with read-only Composer 2.5 Fast scout · Reviewer: pending Claude Opus 5.5 medium
Changed: `mark 2/handoff/ORCHESTRATOR-LEDGER.md`
Checks: Exhaustive production Python searches for `selected(`, `input_manifest_ref`, `input_snapshot_ref`, `task_inventory`, and named v3 contracts completed; matching production functions and schema required fields opened and confirmed; no behavior test was run because this task is read-only inventory.
Scope audit: scout made no edits; candidate shadow diff limited to the ledger yes; NEXUS_UNCHANGED yes.
Still unverified: Independent completeness review of this table; behavior of gaps is not treated as implemented.
Next: Independent Q2 inventory review.

### Q2 selected-input consumer table

`full` below means the pre-existing full supported inventory semantics. `selected` means `selected_exact_paths`; owner review remains a declaration, not proof of semantic dependency closure.

| File | Function(s) | Current full-mode behavior | Current selected-mode behavior | Gap |
|---|---|---|---|---|
| `src/mark2/inputs.py` | `selected` | Defaults missing `input_mode` to `full`; rejects a selected manifest attached to full mode. | Recognizes only `selected_exact_paths`. | No production transition creates selected mode. |
| `src/mark2/inputs.py` | `manifest`, `selection` | Not applicable; callers must be selected. | Loads and validates task/root/original-intent/resource pins and exact path proposal. | Steering freshness is optional unless caller requests `intent=True`; expansion authority is absent. |
| `src/mark2/inputs.py` | `observe_paths`, `require_profile_inputs` | Not used by full inventory. | Reads only exact declared files, enforces bounds/denials/exclusions, and requires convention sources. | Does not itself prove dependency closure; no production caller supplies initial/expanded selections. |
| `src/mark2/inputs.py` | `capture` | Not used. | Creates generation-linked manifest/baseline artifacts and prevents contraction. | Called only by the Q1 test; no task-bound selection/approval/expansion API. |
| `src/mark2/inputs.py` | `task_inventory` | Calls the full project inventory. | Resolves manifest paths and observes only those paths. | Correct branch exists, but `Runtime.start()` has already captured full inventory before a selected body can exist. |
| `src/mark2/inputs.py` | `snapshot_descriptor`, `snapshot_hash` | Hashes the full inventory map directly. | Hashes a scoped descriptor with manifest/generation and marks outside paths unobserved. | Descriptor is not carried by every downstream artifact; some carry only its digest. |
| `src/mark2/inputs.py` | `scope_info` | Reports full supported inventory observed. | Reports manifest, generation, limits, unresolved inputs, outside paths unobserved, and declaration caveat. | Only consumers that explicitly embed `scope_info` expose this authority. |
| `src/mark2/inputs.py` | `require_plan_inputs` | Requires unchanged `change-plan/v2`. | Requires matching v3 manifest, current policy, owner-reviewed/no-unresolved proposal, selected plan/check/method/profile inputs, and Docker checks. | No expansion approval lineage or preservation checks for budget/cancellation/uncertain effects. |
| `src/mark2/inputs.py` | `envelope_scope`, `receipt_version` | Emits no scope fields and selects receipt v2. | Emits manifest/coverage for receipts/checkpoints; worker kind omits coverage; selects receipt v3. | Narrow helper coverage leaves several artifact families without explicit scope. |
| `src/mark2/inputs.py` | `validate_receipt`, `receipt_scope_matches`, `checkpoint_scope` | Accepts v2 receipt/current full body and rejects selected manifest on checkpoint. | Requires v3 receipt or checkpoint manifest and selected coverage. | Validates current equality, but has no approved expansion ancestry semantics. |
| `src/mark2/runtime.py` | `Runtime.start` | Captures `inventory(root)`, profiles it, stores full base/current maps, and advertises plan v2. | No selected branch or parameter. | Critical Q3 gap: selected mode cannot start authoritatively and full inventory is always read. |
| `src/mark2/runtime.py` | `Runtime.submit_plan`, `Runtime.authorize` | Recomputes full inventory/snapshot and accepts v2 through `require_plan_inputs`. | Recomputes only manifest paths through `task_inventory`, checks scoped snapshot, and requires v3/Docker inputs. | Selected state currently must be injected outside production; expansion/reapproval is absent. |
| `src/mark2/runtime.py` | `Runtime.record_answer` | Validates source bytes named by an answer and writes source-bound history. | Has no selected-mode or manifest check and can read any confined answer source. | Q4 gap: read-only answers can observe unselected paths. |
| `src/mark2/authority.py` | `Authority.records`, `Authority.authorize` | Validates v2 plan/grant and full workspace freshness. | Revalidates v3 manifest/plan and selected workspace freshness before each effect. | Relies on body/manifest creation authority that does not yet exist. |
| `src/mark2/orchestration.py` | `ready_work`, `build_packet` | Full freshness; emits worker-task/v2 with no selected refs. | Selected freshness; emits worker-task/v3 with exact manifest/current scoped snapshot refs. | Packet path is covered after Q1; expansion invalidation behavior is untested. |
| `src/mark2/context.py` | `compile_packet`, `profile_context` | Uses full task inventory and v1/v2 packet; navigation is bounded by approved readable paths. | Requires v3 exact refs, uses selected inventory, embeds `scope_info`, and limits navigation to readable selected plan/check paths. | Pinned project profile was produced from full intake; authoritative selected start is missing. |
| `src/mark2/context.py` | `fresh_context` | Intentionally builds a policy-filtered full inventory/map/history context. | Has no task/body/manifest parameter and still builds full inventory. | Q4 critical gap: CLI context/history has a full-inventory fallback for selected tasks. |
| `src/mark2/symbols.py` | `repository_map` | Inventories the root when no observed map is supplied. | Safe only when caller supplies selected `observed` and allowed paths. | Generic fallback is reachable from `fresh_context`; selected task callers must never omit scoped observations. |
| `src/mark2/history.py` | `History.add`, `lookup_facts` | Stores/revalidates source hashes and filesystem absence under project policy. | No manifest/generation fields; behavior depends entirely on caller-supplied hashes and may directly test absent paths. | Q4 gap: history facts cannot prove selected authority and absence checks may observe outside a selected set. |
| `src/mark2/dispatch.py` | `invoke_role`, `compose_input` | Accepts supported worker packets and embeds full `scope_info` plus full snapshot. | Compiles v3 packet and embeds selected scope plus scoped snapshot for workers/reviewer. | No direct gap after authoritative body exists; saved invocation expansion invalidation needs tests. |
| `src/mark2/execution.py` | `run_worker` | Refreshes v1/v2 packet workspace hashes. | Refreshes v3 workspace and `input_snapshot_ref` after each admitted effect. | Must be tested across expansion/crash; does not itself approve new coverage. |
| `src/mark2/tools.py` | `Gateway.perform` | Captures full before/after inventories; emits receipt v2; checks may materialize full policy-allowed `before` map subject to required-input materialization. | Adds manifest to admitted request, captures selected before/after maps, materializes only selected entries, and emits v3 receipt with scope. | Selected Docker-only rule is plan-time; explicit runtime denial of local selected verification should be confirmed by behavior tests. |
| `src/mark2/recovery.py` | `reconcile_patch` | Reconciles exact full-snapshot patch and v2 receipt. | Requires admitted manifest equality, selected after-map, and v3 receipt scope. | Expansion mid-uncertain effect has no explicit generation/ancestry recovery contract. |
| `src/mark2/state.py` | `Store.finish` | Current effect requires receipt v2 scope match. | Current effect requires v3 manifest/coverage match before inventory update. | Current-manifest equality alone does not define safe expansion transition. |
| `src/mark2/evidence.py` | `check_states` | Filters v2 receipts on current full snapshot. | Filters v3 receipts on current selected manifest/snapshot. | Earlier valid evidence cannot survive an approved strict-superset expansion yet. |
| `src/mark2/acceptance.py` | `_accept` | Uses full current inventory and reports full scope. | Uses selected inventory, requires v3 receipts, reports selected scope and outside/dependency limitations. | Historical writes/evidence preservation across expansion is undefined; selected-source history facts lack manifest lineage. |
| `src/mark2/review.py` | `review_packet` | Diffs and loads decisive sources from full task state within plan scope. | Uses selected inventory/snapshot and embeds selected `scope_info`. | Must reject plan/review sources introduced without approved expansion; crash/expansion freshness untested. |
| `src/mark2/continuation.py` | `checkpoint`, `resume`, `_resume_pause` | Emits/reads checkpoint v2 or pause v1 and validates full snapshot. | Emits/reads checkpoint v3 or pause v2 with manifest/coverage and selected snapshot. | Checkpoint cannot represent an in-progress expansion or preserve prior manifest/evidence across it. |
| `src/mark2/activation.py` | `finalize_pause_checkpoint` | Captures full snapshot in pause-checkpoint/v1. | Captures selected snapshot and scope fields in pause-checkpoint/v2. | Same expansion crash-recovery gap as continuation. |
| `src/mark2/budgeting.py` | `assess` | Reports workspace freshness from full inventory. | Freshness uses selected inventory and snapshot digest. | Assessment output has no explicit manifest/scope field; expansion budget preservation is not encoded. |
| `src/mark2/allowances.py` | `renew` | Renews exact authority only after full workspace freshness. | Freshness is selected and renewal snapshot is scoped. | Renewal artifact lacks manifest/generation; expansion must not reset or hide consumed allowance. |
| `src/mark2/milestones.py` | `boundary` | Binds milestone to full snapshot. | Binds to scoped snapshot through `task_inventory`. | Milestone schema carries no manifest/scope; cannot independently communicate outside paths unobserved. |
| `src/mark2/probes.py` | `run_probe` | Validates probe against full current inventory/snapshot. | Validates against selected inventory/snapshot; Gateway result receipt carries selected scope. | Probe result itself lacks manifest/scope and expansion eligibility semantics. |
| `src/mark2/provider_lifecycle.py` | `reassess` | Requires full workspace freshness before account/route reassessment. | Freshness uses selected inventory. | Provider bindings do not carry selected manifest; expansion must preserve route/account uncertainty. |
| `src/mark2/telemetry.py` | `record`, `observe_call` | Stores phase observations with full snapshot digest. | Snapshot digest is scoped because the body is selected. | `task_inventory` import is unused and phase observations do not carry manifest/scope, so the digest is not self-describing. |
| `src/mark2/contracts.py` | `validate`, `plan_hash` | Validates worker v1/v2 and plan v2. | Validates worker v3 and hashes plan v3. | Generic version acceptance does not enforce mode; enforcement depends on `require_plan_inputs`/`compile_packet`. |
| `src/mark2/planning.py` | `validate_plan` | Accepts and structurally validates plan v2. | Structurally accepts v3 but has no selected-specific branch. | Must continue to rely on runtime manifest enforcement; external plan creation path is absent. |
| `src/mark2/cli.py` | command dispatcher (`answer`, `context/history`, plan/packet/checkpoint/resume paths) | Exposes existing full-mode lifecycle and full `fresh_context`. | Can operate on an already-selected body through downstream functions. | No select/expand commands; `context/history` and `answer` are not selected-authority aware. |
| `resources/schemas/change-plan.v3.json` | contract required fields | Not used; v2 remains full contract. | Requires `input_manifest_ref`. | No expansion/manifest-generation lineage fields. |
| `resources/schemas/worker-task.v3.json` | contract required fields | Not used; v2 remains full contract. | Requires `input_manifest_ref` and `input_snapshot_ref`. | Correct for current manifest only; expansion ancestry absent. |
| `resources/schemas/tool-receipt.v3.json` | contract required fields | Not used; v2 remains full contract. | Requires manifest and `selected_exact_paths` coverage. | No capture generation/previous-manifest field. |
| `resources/schemas/checkpoint.v3.json`, `pause-checkpoint.v2.json` | contract required fields | Full uses checkpoint v2/pause v1. | Require manifest and selected coverage. | Cannot encode expansion transaction state or preserved predecessor manifest. |

Confirmed critical findings:
1. `Runtime.start()` always reads the full inventory and no production code calls `inputs.capture`.
2. There is no selection or expansion command/API; Q1's test-only setup is the sole `capture()` caller.
3. Core mutation/packet/receipt/checkpoint paths mostly branch correctly once a selected body already exists.
4. CLI context/history and read-only answer paths can still observe unselected files.
5. Budget, telemetry, milestone, probe, history, and allowance outputs generally carry only a scoped hash, not explicit selected authority.
6. No current contract defines strict-superset expansion, new approval, crash recovery mid-expansion, or preservation of earlier baselines/evidence/budget/cancellation/uncertain effects.

## 2026-10-28T00:34:29Z · Q2-CONSUMER-INVENTORY · REVISE-2
Objective: Correct the candidate consumer inventory after independent adversarial review without rewriting the earlier ledger entry.
Seat/model: GPT-5.6 Sol orchestrator · Reviewer: Claude Opus 5.5 medium, verdict REVISE
Changed: `mark 2/handoff/ORCHESTRATOR-LEDGER.md`; Q2 packet creation was separately shadow-snapshotted before scouting.
Checks: Reviewer repeated the named-symbol search and found all direct production callers represented; corrections below resolve five factual overstatements and add omitted baseline/schema consumers.
Scope audit: Reviewer made no edits; ledger remains the only candidate Q2 change; NEXUS_UNCHANGED previously confirmed.
Still unverified: Second-round independent review of the corrected inventory.
Next: Second and final Q2 inventory review.

### Q2 append-only corrections

These corrections supersede only the specified cells/findings in the preceding table; all other rows remain current.

| File | Function(s) | Corrected full-mode behavior | Corrected selected-mode behavior | Corrected or newly identified gap |
|---|---|---|---|---|
| `src/mark2/runtime.py`, `review.py`, `budgeting.py`, `acceptance.py` | `Runtime.start`, `Runtime.submit_plan`, `review_packet`, `assess`, `_accept` (`base_inventory` readers) | Intake stores the full inventory as `base_inventory`; change/review/budget/acceptance compare against it. | No production selected start replaces it with a selected baseline; only the Q1 fixture does so manually. | Critical omitted gap: a selected task created from current production intake would compare a full baseline to a selected current map. `baseline_observations_ref` is read only by `capture` during expansion, not by these consumers. |
| `src/mark2/context.py` | `fresh_context` | Explicitly reads a project-wide policy-filtered full inventory before calling `repository_map` and history. | Takes no task/body/manifest argument, so selected authority is ignored rather than “fallen back” from. | Project-wide context/history can observe paths outside any selected task. |
| `src/mark2/symbols.py` | `repository_map` | Can inventory when `observed` is omitted, but every current production caller supplies `observed`. | `compile_packet` supplies selected observations and allowed paths. | No current production caller reaches this function's internal inventory fallback; the actual unscoped read is `fresh_context` itself. |
| `src/mark2/history.py` | `History.add`, `lookup_facts` | `add` stores facts; the sole production lookup path rechecks source hashes and absence. | Neither function carries manifest/generation; lookup directly tests recorded absent paths. | Source/absence authority depends on its caller; project-wide `fresh_context` is currently the only lookup caller. |
| `src/mark2/execution.py` | `run_worker` | Refreshes packet workspace hashes at the start of each worker turn. | Also refreshes `input_snapshot_ref` from the stored selected task at each turn. | Per-turn refresh is not expansion approval and needs crash/expansion behavior tests. |
| `src/mark2/tools.py` | `Gateway.perform` | Revalidates authority/plan before every effect and captures full before/after maps. | Revalidation reaches `require_plan_inputs`, so Docker-only selected checks are enforced again at runtime; selected maps/receipt scope are then used. | Behavior tests still need to prove local selected verification is rejected, but enforcement is not plan-time-only. |
| `src/mark2/acceptance.py` | `_accept` receipt loops | Current check evidence is scope-filtered; historical write evidence is retained under its original exact grant. | Current selected checks require matching v3 scope, but historical patch receipts are not filtered by `receipt_scope_matches`. | Expansion design must explicitly preserve and bind historical write evidence; the prior statement that all selected receipts must be v3 was too broad. |
| `src/mark2/continuation.py` | `resume` | Accepts legacy checkpoint v1 in addition to current full checkpoint v2. | Accepts selected checkpoint v3 and selected pause v2 with scope validation. | Version compatibility is broader than the preceding row stated; expansion transaction state remains absent. |
| `src/mark2/evidence.py`, `dispatch.py`, `telemetry.py` | module imports | `task_inventory` is imported but unused in all three modules. | Selected behavior there comes from other helpers/callers, not those imports. | Remove or use only as ordinary cleanup in an owned implementation packet; no behavior claim follows from the imports. |
| `resources/schemas/task-inputs.v1.json` | selected manifest contract | Not used in full mode. | Requires capture generation, previous manifest ref, selected mode, project/task/root/intent/resource/policy pins, selection/baseline refs, count, and outside-path declaration. | Provides lineage fields, but no production transition, approval, crash recovery, or preservation protocol consumes them. |
| `resources/schemas/scoped-snapshot.v1.json` | selected snapshot descriptor | Not used in full mode. | Requires manifest ref, capture generation, entries hash/count, and outside paths unobserved. | The descriptor is validated and hashed but not stored as a separately retrievable artifact by `snapshot_hash`. |

Corrected critical finding 6: the current manifest contract and `capture()` already model generations, previous-manifest lineage, and a no-contraction strict-superset check. What is missing is the production selection/expansion transition, explicit new approval, crash recovery mid-transition, and proven preservation of prior baseline/evidence/budget/cancellation/uncertain-effect state.

## 2026-10-28T00:35:58Z · Q2-CONSUMER-INVENTORY · ACCEPTED
Objective: Establish the verified current consumer/gap map for authoritative selected inputs.
Seat/model: GPT-5.6 Sol orchestrator with Composer 2.5 Fast scout · Reviewer: Claude Opus 5.5 medium, verdict ACCEPT on round 2
Changed: `mark 2/handoff/ORCHESTRATOR-LEDGER.md`
Checks: Independent reviewer repeated the symbol/schema search and confirmed every direct production caller is represented; scope status after review remained ledger-only; no runtime behavior check was claimed for this read-only inventory.
Scope audit: shadow diff limited to owned ledger path yes; NEXUS_UNCHANGED yes; both scout and reviewer made no changes.
Still unverified: Every gap listed above remains implementation work; current full suite after Q1; live provider and second-host qualification.
Next: Q3-AUTHORITATIVE-START.

Final wording clarifications for Q3: `capture()` currently enforces a non-contracting superset, not a strict expansion, because an identical path set is accepted; production expansion must require genuinely new coverage when invoking the expansion transition. Historical write acceptance currently checks only original grant plan/project, final outcome, and expiry in that loop—not full role/tool/scope equality—so Q3/Q4 must not describe that evidence as bound to an “exact grant” until the lineage is strengthened.

## 2026-10-28T00:43:58Z · Q3-AUTHORITATIVE-START · REVISE-1
Objective: Add authoritative selected-mode task start without reading full inventory while preserving full-mode behavior.
Seat/model: GPT-5.6 Sol orchestrator · Reviewer: Claude Opus 5.5 medium, verdict REVISE
Changed: `src/mark2/inputs.py`, `src/mark2/runtime.py`, `src/mark2/resources/schemas/input-approval.v1.json`, `tests/test_selected_inputs.py`, generated `src/mark2/resources/manifest.json`, generated `src/mark2/resources/runtime-integrity.json`
Checks: projection check → 0, VALID; Ruff E9/F63/F7/F82 → 0; resource validation → 0, 87 assets; selected-input tests → 0, 7 passed; runtime tests → 0, 62 passed; orchestration and CLI tests → 0, 17 passed
Scope audit: shadow diff limited to owned implementation/generated paths plus this append-only ledger entry yes; NEXUS_UNCHANGED yes
Still unverified: Reviewer requires stronger behavioral proof that indirect `project.inventory` cannot be called, an independent policy-file digest assertion, and explicit steering-version and selection-artifact binding assertions.
Next: Q3-AUTHORITATIVE-START revision round 1.

## 2026-10-28T00:45:10Z · Q3-AUTHORITATIVE-START · ACCEPTED
Objective: Add authoritative selected-mode task start without reading full inventory while preserving full-mode behavior.
Seat/model: GPT-5.6 Sol orchestrator · Reviewer: Claude Opus 5.5 medium, verdict ACCEPT on revision round 1
Changed: `src/mark2/inputs.py`, `src/mark2/runtime.py`, `src/mark2/resources/schemas/input-approval.v1.json`, `tests/test_selected_inputs.py`, generated `src/mark2/resources/manifest.json`, generated `src/mark2/resources/runtime-integrity.json`, append-only `handoff/ORCHESTRATOR-LEDGER.md`
Checks: projection check → 0, VALID; Ruff E9/F63/F7/F82 → 0; resource validation → 0, 87 assets; selected-input tests → 0, 7 passed; runtime tests → 0, 62 passed; orchestration and CLI tests → 0, 17 passed
Scope audit: shadow diff limited to owned implementation/generated paths and append-only ledger yes; NEXUS_UNCHANGED yes; reviewer made no repository changes
Still unverified: Strict-superset expansion/state preservation, crash recovery during expansion, the Q3 rejection/no-fallback behavior matrix, Q3 full gates, and every Q4 consumer gap.
Next: Q3-B-EXPANSION.

## 2026-10-28T00:55:01Z · Q3-B-EXPANSION · REVISE-1
Objective: Add atomic strict-superset selected-input expansion with new approval and preserved state/evidence restrictions.
Seat/model: GPT-5.6 Sol orchestrator · Reviewer: Claude Opus 5.5 medium, verdict REVISE
Changed: `src/mark2/inputs.py`, `src/mark2/runtime.py`, `tests/test_selected_inputs.py`, generated `src/mark2/resources/manifest.json`, generated `src/mark2/resources/runtime-integrity.json`
Checks: projection check → 0, VALID; Ruff E9/F63/F7/F82 → 0; resource validation → 0, 87 assets; selected-input tests → 0, 17 passed; runtime tests → 0, 62 passed; reconciliation/activation/allowance/budget tests → 0, 45 passed
Scope audit: shadow diff limited to owned implementation/generated paths plus this append-only ledger entry yes; NEXUS_UNCHANGED yes
Still unverified: Reviewer found that expansion could absorb an out-of-band edit to an earlier selected path into `current_inventory`; it also requires real uncertain-effect, project-denied-path, and old-authority-reuse denial tests.
Next: Q3-B-EXPANSION revision round 1.

## 2026-10-28T00:57:31Z · Q3-B-EXPANSION · ACCEPTED
Objective: Add atomic strict-superset selected-input expansion with new approval and preserved state/evidence restrictions.
Seat/model: GPT-5.6 Sol orchestrator · Reviewer: Claude Opus 5.5 medium, verdict ACCEPT on revision round 1
Changed: `src/mark2/inputs.py`, `src/mark2/runtime.py`, `tests/test_selected_inputs.py`, generated `src/mark2/resources/manifest.json`, generated `src/mark2/resources/runtime-integrity.json`, append-only `handoff/ORCHESTRATOR-LEDGER.md`
Checks: projection check → 0, VALID; Ruff E9/F63/F7/F82 → 0; resource validation → 0, 87 assets; selected-input tests → 0, 19 passed; runtime tests → 0, 62 passed; reconciliation/activation/allowance/budget tests → 0, 45 passed before the final expansion-only drift hardening
Scope audit: shadow diff limited to owned implementation/generated paths and append-only ledger yes; NEXUS_UNCHANGED yes; reviewer made no repository changes
Still unverified: Crash injection during expansion, the complete Q3 stale/missing-manifest and no-fallback matrix, Q3 full gates, and every Q4 consumer propagation gap.
Next: Q3-C-REJECTION-MATRIX.

## 2026-10-28T01:04:38Z · Q3-C-REJECTION-MATRIX · REVISE-1
Objective: Prove and close selected-input fail-closed behavior for stale/missing authority, undeclared inputs, unsafe sources, local verification, and full-inventory fallback.
Seat/model: GPT-5.6 Sol orchestrator · Reviewer: Claude Opus 5.5 medium, verdict REVISE
Changed: `tests/test_selected_inputs.py`, `src/mark2/inputs.py`, generated `src/mark2/resources/manifest.json`, generated `src/mark2/resources/runtime-integrity.json`
Checks: projection check → 0, VALID; Ruff E9/F63/F7/F82 → 0; resource validation → 0, 87 assets; selected-input tests → 0, 43 passed; runtime tests → 0, 62 passed; orchestration and CLI tests → 0, 17 passed
Scope audit: shadow diff limited to owned implementation/generated paths plus this append-only ledger entry yes; NEXUS_UNCHANGED yes
Still unverified: Reviewer reproduced a real approval fail-open: selected plan submission and authorization accept missing/corrupt current input approval. Reviewer also found the `selection()` error wrapper changed only error naming, not fail-closed behavior, contrary to the packet's production-edit rule.
Next: Q3-C-REJECTION-MATRIX revision round 1; enforce approval at plan/authorization, add real transition matrix, revert nonessential error normalization, and update the legacy manual selected fixture to authoritative approval.

## 2026-10-28T01:10:36Z · Q3-C-REJECTION-MATRIX · ACCEPTED
Objective: Prove and close selected-input fail-closed behavior for stale/missing authority, undeclared inputs, unsafe sources, local verification, and full-inventory fallback.
Seat/model: GPT-5.6 Sol orchestrator · Reviewer: Claude Opus 5.5 medium, verdict ACCEPT on revision round 1
Changed: `src/mark2/inputs.py`, `tests/test_selected_inputs.py`, `tests/test_orchestration.py`, generated `src/mark2/resources/manifest.json`, generated `src/mark2/resources/runtime-integrity.json`, append-only `handoff/ORCHESTRATOR-LEDGER.md`
Checks: projection check → 0, VALID; Ruff E9/F63/F7/F82 → 0; resource validation → 0, 87 assets; selected-input tests → 0, 47 passed; runtime tests → 0, 62 passed; orchestration and CLI tests → 0, 17 passed
Scope audit: shadow diff limited to owned implementation/test/generated paths and append-only ledger yes; NEXUS_UNCHANGED yes; reviewer made no repository changes
Still unverified: Q3 full gates; Q4 consumer propagation and crash-mid-expansion behavior. Reviewer also reproduced an order-dependent test-isolation leak already present at the accepted Q3-B shadow baseline when selected-input tests run before orchestration tests; default repository order passes, but the isolation defect remains explicit backlog rather than acceptance evidence.
Next: Q3-FULL-GATES.

## 2026-10-28T01:13:37Z · Q3-FULL-GATES · ACCEPTED
Objective: Accept authoritative selected-input start, strict-superset expansion, and fail-closed rejection behavior on the complete current revision.
Seat/model: GPT-5.6 Sol orchestrator · Reviewer: Claude Opus 5.5 medium, verdict ACCEPT for Q3-A, Q3-B, and Q3-C after one revision each
Changed: Q3 accepted snapshots under `src/mark2/inputs.py`, `src/mark2/runtime.py`, `src/mark2/resources/schemas/input-approval.v1.json`, `tests/test_selected_inputs.py`, `tests/test_orchestration.py`, generated resource manifests, packets, and this append-only ledger
Checks: full pytest gate with pinned Docker image and `-rs` → 0, 347 collected, 347 passed, 0 failed, 0 errors, 0 skipped in 132.41s; distribution verification → 0, `DISTRIBUTION_VERIFIED`, wheel verified, 87 assets, 196 archive files, no source checkout on import path
Scope audit: shadow worktree clean before this ledger append yes; NEXUS_UNCHANGED yes
Still unverified: Q4 propagation across context/history, answers, telemetry, milestones, checkpoints/resume and expansion crash recovery; the recorded order-dependent test-isolation backlog; any live provider/CLI qualification; second-host/repository milestones.
Next: Q4 consumer-group packet 1, preserving the strict queue order.

## 2026-10-28T01:23:13Z · Q4-A-EXECUTION-COVERAGE · REVISE-1
Objective: Prove selected authority propagation through packets, receipts, checkpoints/resume, expansion invalidation, and crash recovery.
Seat/model: GPT-5.6 Sol orchestrator (required medium worker unavailable; authority/recovery packet retained by Sol-high seat) · Reviewer: Claude Opus 5.5 medium, verdict REVISE
Changed: `tests/test_selected_propagation.py`
Checks: selected propagation tests → 0, 3 passed with real pinned-Docker verification; packet/context tests → 0, 23 passed; continuation/recovery tests → 0, 65 passed; projections/Ruff/resources → 0, VALID/clean/87 assets
Scope audit: shadow diff limited to the owned new test path plus this append-only ledger entry yes; NEXUS_UNCHANGED yes
Still unverified: Reviewer requires assertions for the actual Docker result, old grant denial and immutable-row retention, expanded receipt/checkpoint snapshots and successful expanded resume, both approval lineages, and rollback comparison of every authoritative table except leases.
Next: Q4-A-EXECUTION-COVERAGE revision round 1.

## 2026-10-28T01:24:53Z · Q4-A-EXECUTION-COVERAGE · ACCEPTED
Objective: Prove selected authority propagation through packets, receipts, checkpoints/resume, expansion invalidation, and crash recovery.
Seat/model: GPT-5.6 Sol orchestrator (required medium worker unavailable; authority/recovery packet retained by Sol-high seat) · Reviewer: Claude Opus 5.5 medium, verdict ACCEPT on revision round 1
Changed: `tests/test_selected_propagation.py`, append-only `handoff/ORCHESTRATOR-LEDGER.md`
Checks: selected propagation tests → 0, 3 passed with asserted real pinned-Docker success; packet/context tests → 0, 23 passed; continuation/recovery tests → 0, 65 passed; projections/Ruff/resources → 0, VALID/clean/87 assets
Scope audit: shadow diff limited to the owned new test path and append-only ledger yes; NEXUS_UNCHANGED yes; reviewer made no repository changes
Still unverified: Q4 context/history/answer/telemetry/milestone propagation, Q4 full gates, and the recorded shared selected fixture's host-only Docker executable if another test executes that fixture's check without the portable Q4 override.
Next: Q4-B-CONTEXT-HISTORY-COVERAGE.

## 2026-10-28T01:31:01Z · Q4-B1-CONTEXT-HISTORY-ANSWERS · REVISE-1
Objective: Bind selected CLI context/history and read-only answers to exact current input authority without unselected probes.
Seat/model: GPT-5.6 Sol orchestrator · Reviewer: Claude Opus 5.5 medium, verdict REVISE
Changed: `src/mark2/context.py`, `history.py`, `runtime.py`, `cli.py`, additive answer/history schemas, `tests/test_selected_context_history.py`, generated resource files
Checks: selected context tests → 0, 3 passed; existing history/CLI → 0, 10 passed; runtime → 0, 62 passed; projections/Ruff/resources → 0, VALID/clean/89 assets
Scope audit: shadow diff limited to owned implementation/schema/test/generated paths plus this append-only ledger entry yes; NEXUS_UNCHANGED yes
Still unverified: Reviewer confirmed production behavior but requires test sentinels proving no unselected absence/read probe, explicit old/new v3 history behavior after expansion, exact selected repository-map entries, and a selected context snapshot ref.
Next: Q4-B1-CONTEXT-HISTORY-ANSWERS revision round 1.

## 2026-10-28T01:32:40Z · Q4-B1-CONTEXT-HISTORY-ANSWERS · ACCEPTED
Objective: Bind selected CLI context/history and read-only answers to exact current input authority without unselected probes.
Seat/model: GPT-5.6 Sol orchestrator · Reviewer: Claude Opus 5.5 medium, verdict ACCEPT on revision round 1
Changed: `src/mark2/context.py`, `history.py`, `runtime.py`, `cli.py`, additive `answer.v2.json` and `history-fact.v3.json`, `tests/test_selected_context_history.py`, generated resource files, append-only ledger
Checks: selected context tests → 0, 3 passed; reviewer reran selected/history/CLI/runtime focus → 0, 75 passed (one sandbox-only Git-hook permission failure passed unrestricted); projections/Ruff/resources → 0, VALID/clean/89 assets
Scope audit: shadow diff limited to owned implementation/schema/test/generated paths and append-only ledger yes; NEXUS_UNCHANGED yes; reviewer made no repository changes
Still unverified: Q4 review/acceptance historical-write lineage, telemetry and milestones; Q4 full gates; live provider and portability milestones.
Next: Q4-B2-REVIEW-TELEMETRY-MILESTONES.

## 2026-10-28T01:39:00Z · Q4-B2-REVIEW-TELEMETRY-MILESTONES · REVISE-1
Objective: Complete selected authority propagation through review, acceptance historical writes, telemetry, milestones, and accepted history.
Seat/model: GPT-5.6 Sol orchestrator · Reviewer: Claude Opus 5.5 medium, verdict REVISE
Changed: `src/mark2/acceptance.py`, `inputs.py`, `telemetry.py`, `milestones.py`, additive milestone/phase schemas, `tests/test_selected_evidence_propagation.py`, generated resource files
Checks: projections → 0, VALID; Ruff E9/F63/F7/F82 → 0; resources → 0, VALID/91 assets; focused Q4-B2 and regressions → 0, 96 passed, 0 failed, 0 skipped
Scope audit: shadow diff limited to owned implementation/schema/test/generated paths plus this append-only ledger entry yes; NEXUS_UNCHANGED yes; reviewer made no repository changes
Still unverified: Reviewer requires each historical receipt to match its own v3 plan manifest and written-path scope, plus acceptance-level negative tests for unapproved/mismatched manifests and broken approval lineage; Q4 full gates remain pending.
Next: Q4-B2-REVIEW-TELEMETRY-MILESTONES revision round 1.

## 2026-10-28T01:43:00Z · Q4-B2-REVIEW-TELEMETRY-MILESTONES · ACCEPTED
Objective: Complete selected authority propagation through review, acceptance historical writes, telemetry, milestones, and accepted history.
Seat/model: GPT-5.6 Sol orchestrator · Reviewer: Claude Opus 5.5 medium, verdict ACCEPT on revision round 1
Changed: `src/mark2/acceptance.py`, `inputs.py`, `telemetry.py`, `milestones.py`, additive `milestone.v2.json` and `phase-observation.v2.json`, `tests/test_selected_evidence_propagation.py`, generated resource files, append-only ledger
Checks: projections → 0, generated then `--check` clean; Ruff E9/F63/F7/F82 → 0; resources → 0, VALID/91 assets; adversarial selected-evidence tests → 0, 5 passed; complete focused Q4-B2 regression suite → 0, 100 passed, 0 failed, 0 skipped
Scope audit: shadow diff limited to owned implementation/schema/test/generated paths and append-only ledger yes; NEXUS_UNCHANGED yes; integrity-pattern audit clean; reviewer made no repository changes
Still unverified: Q4 full gates and distribution gate on the complete current revision; live provider/CLI qualification; M2+ portability and release milestones. Reviewer noted non-blocking malformed telemetry records without `schema` raise `KeyError` rather than `PHASE_VERSION`.
Next: Q4-FULL-GATES.

## 2026-10-28T01:45:00Z · Q4-FULL-GATES · ACCEPTED
Objective: Accept selected-input authority propagation across every Q4 consumer group on the complete current revision.
Seat/model: GPT-5.6 Sol orchestrator · Reviewer: Claude Opus 5.5 medium, verdict ACCEPT for Q4-A, Q4-B1, and Q4-B2 after one revision each
Changed: Q4 accepted snapshots across selected propagation, context/history/answers, review/acceptance, telemetry/milestones, additive schemas/tests, generated resources, packets, and this append-only ledger
Checks: full pytest gate with pinned Docker image and `-rs` → 0, 358 collected, 358 passed, 0 failed, 0 errors, 0 skipped in 94.26s; distribution verification → 0, `DISTRIBUTION_VERIFIED`, wheel verified, 91 assets, 203 archive files, no source checkout on import path
Scope audit: shadow worktree clean before this ledger append yes; NEXUS_UNCHANGED yes
Still unverified: Q5 release-evidence regeneration and internal `dist/` rebuild on this accepted revision; live provider/Codex CLI qualification; M2+ portability, recovery, migration, and release milestones.
Next: Q5-RELEASE-EVIDENCE.

## 2026-10-28T01:49:00Z · Q5-RELEASE-EVIDENCE · REVISE-1
Objective: Refresh internal release evidence from the accepted Q4 revision and rebuild the non-public distribution without overstating offline proof.
Seat/model: GPT-5.6 Sol orchestrator · Reviewer: Claude Opus 5.5 medium, verdict REVISE
Changed: `docs/implementation-status.md`, `docs/validation-report.json`, `docs/requirement-audit.json`, internal `dist/`, Q5 packet
Checks: evidence JSON/count validation → 0, 48 scenarios/59 contracts/91 resources/358 passed/0 skipped; projections/Ruff/resources → 0; internal build → 0; post-build distribution verification → 0, 91 assets/203 archive files/no source checkout/live claim
Scope audit: shadow diff limited to owned documentation and packet paths; internal `dist/` excluded by design; NEXUS_UNCHANGED yes; reviewer made no repository changes
Still unverified: Reviewer requires an unambiguous current-evidence pointer, historical labels for stale top-level fixtures, explicit Q5 check/build entries, UTC date wording, synthetic-surroundings wording, and one final internal rebuild/verification.
Next: Q5-RELEASE-EVIDENCE revision round 1.

## 2026-10-28T01:52:00Z · Q5-RELEASE-EVIDENCE · ACCEPTED
Objective: Refresh internal release evidence from the accepted Q4 revision and rebuild the non-public distribution without overstating offline proof.
Seat/model: GPT-5.6 Sol orchestrator · Reviewer: Claude Opus 5.5 medium, verdict ACCEPT on revision round 1
Changed: `docs/implementation-status.md`, `docs/validation-report.json`, `docs/requirement-audit.json`, internal `dist/`, Q5 packet, append-only ledger
Checks: current-evidence validation → 0, 48 unique scenarios and one current full-suite entry; projections/Ruff/resources → 0, VALID/clean/91 assets; internal build → 0; post-build distribution verification → 0, `DISTRIBUTION_VERIFIED`, 203 archive files, no source checkout, no live-provider claim; archive/working-tree comparison by reviewer found zero differing members
Scope audit: shadow diff limited to owned documentation/packet/ledger paths; internal `dist/` excluded by design; diff check clean; NEXUS_UNCHANGED yes; reviewer made no repository changes
Still unverified: Q6 live Codex qualification remains a human gate; second-host execution, public licensing, representative medium/large live acceptance, semantic dependency closure beyond owner review, and held-out optimization evidence remain unverified. Non-blocking: disposable fixture IDs cite the recorded 01:47 verification rather than the final 01:51 rerun, and the requirement-audit timestamp records the gate basis rather than its final wording-edit time.
Next: Q6-M1-LIVE-QUALIFICATION-PLAN; stop for user approval before any live/provider/account/quota action.

## 2026-10-28T01:56:00Z · Q6-M1-LIVE-QUALIFICATION · BLOCKED
Objective: Qualify the installed Codex CLI account source and inference protocol, then complete one fresh real small task for the M1 exit gate.
Seat/model: GPT-5.6 Sol orchestrator · Reviewer: not dispatched; human approval gate precedes every live/account/quota action
Changed: append-only ledger only
Checks: current first-party Codex documentation reviewed read-only; no CLI, login, account, quota, provider, or paid route command executed
Scope audit: no implementation or Nexus path changed; NEXUS_UNCHANGED remained true at Q5 acceptance
Still unverified: installed `codex-cli 0.164.0-alpha.11.1` protocol/tool-denial behavior; metadata-versus-inference account-source equivalence; real ChatGPT subscription inference; fresh installation gateway effects; Docker verification; M1 acceptance
Next: Await explicit user approval for the bounded non-destructive qualification plan; never use an API key/fallback, login/logout, credit reset, credential inspection, or compatibility-only allowlist edit.

## 2026-10-28T03:36:00Z · Q6-M1-LIVE-QUALIFICATION-PREFLIGHT · BLOCKED
Objective: Qualify the exact installed Codex subscription transport and complete one real accepted small task from a fresh standalone installation.
Seat/model: GPT-5.6 Sol orchestrator · Reviewer: Claude Opus 5.5 medium, verdict BLOCKED by current quota rather than a defect
Changed: `handoff/packets/Q6-M1-LIVE-QUALIFICATION.md`, four sanitized qualification JSON files under `handoff/qualification/`, append-only ledger
Checks: installed executable/version/hash and supported login-status read → 0; exact app-server schema generation → 0; bounded production metadata read → 0, ChatGPT/subscription confirmed, ordinary usage available, primary 23%, required secondary 100%, spend control available; evidence JSON validation → 0; model requests 0; NEXUS_UNCHANGED yes
Scope audit: no source/test/schema/baseline/compatibility/allowlist or Nexus path changed; raw account payload, email and credentials not retained; no login/logout, account switch, API fallback/spend, reset-credit action, gateway effect or inference
Still unverified: metadata-versus-inference source equivalence, installed 0.164 inference/tool denial, fresh standalone install, real gateway task, Docker verification, deterministic M1 acceptance
Next: Earliest observed reset is 2026-11-02T06:13:38Z, but this is not permission or guaranteed availability. The candidate route expires first; review/renew it and repeat every required-window observation before any model request.

## 2026-10-28T04:47:03Z · Q6-M1-LIVE-QUALIFICATION-REREAD · BLOCKED
Objective: Resume after the observed weekly quota reset: re-pin Codex, renew the route if expired, re-read every required window, then continue live M1 qualification.
Seat/model: GPT-5.6 Sol orchestrator · Reviewer: not dispatched; quota still limits inference
Changed: `handoff/qualification/m1-preflight-2026-10-28-reread.json`, append-only ledger
Checks: UTC clock → `2026-10-28T04:46:45Z`; installed executable/version/hash → 0, still `codex-cli 0.164.0-alpha.11.1` / `50ab38ba21d0d9f8346f32f41848382f15b556190f3c7a07e885a4fb73e379c8`; catalog pin unchanged; supported `login status` → 0, `Logged in using ChatGPT`; pinned Docker inspect → 0, `sha256:ce9a404c2c0138e747a43e6ea022d2f7e670ed868df35d627a663ba7fb940ea9`; bounded production metadata read → 0, ChatGPT/subscription confirmed, ordinary usage available, primary 0%, required secondary 100% until `2026-11-02T06:13:38+00:00`, spend control available; model requests 0
Scope audit: no source/test/schema/baseline/compatibility/allowlist or Nexus path changed; route declaration not renewed because it is still inside `2026-10-29T01:45:00+00:00` and the weekly window is not available; raw account payload, email and credentials not retained; no login/logout, account switch, API fallback/spend, reset-credit action, gateway effect or inference
Still unverified: every required window available; then-current pin after 2026-11-02; expired-route renewal; metadata-versus-inference source equivalence; installed 0.164 inference/tool denial; fresh standalone install; real gateway task; Docker verification of that live task; deterministic M1 acceptance
Next: Do not wait inside this session. After `2026-11-02T06:13:38Z`, re-pin the then-current Codex executable/version/hash, review/renew the candidate route, repeat every required-window observation, and only then make at most one live model task. The reset timestamp is not permission.

## 2026-10-28T15:10:00Z · Q6-M1-LIVE-QUALIFICATION · ACCEPTED
Objective: Qualify the exact installed Codex subscription transport and complete one real accepted small task from a fresh standalone installation.
Seat/model: GPT-5.6 Sol orchestrator · Reviewer: Claude Opus 5.5 medium quota-unavailable; same-family Grok substitute was not accepted as independent review
Changed: 0.164 allowlist with packaged account-source evidence; catalog display_name plus ChatGPT `gpt-5.6-sol` slug after `gpt-5.6` `model_not_found`; `provider_live_certified` predicates; qualification tests; renewed low-effort route; live evidence under `handoff/qualification/`; post-gate docs and internal `dist/`
Checks: available-quota metadata read → 0, every required window available, ChatGPT/subscription; focused qualification tests → 0, 137 then 97 passed; live fresh-wheel task → 0, `ACCEPTED`, `provider_live_certified` true, Docker `ISOLATED_EXECUTION_VERIFIED`, 18151 reported tokens, requested model `gpt-5.6-sol`; full suite → 0, 363 passed / 0 failed / 0 skipped; `verify_distribution.py` → 0, `DISTRIBUTION_VERIFIED`, 92 assets, 205 archive files, smoke fixtures remain `provider_live_certified` false
Scope audit: owned Mark 2 qualification/runtime/test/docs/dist paths only; NEXUS_UNCHANGED yes; no credential inspection, login/logout, API fallback, or allowlist-only compatibility edit
Still unverified: independent Claude Opus 5.5 medium review of this live slice; second-host execution; public licensing; representative medium/large live acceptance; semantic dependency closure beyond owner review; held-out optimization evidence; confirmed_model remains null (`requested_only`)
Next: Stop at M1 boundary. Do not start M2/T13 until the user confirms.

## 2026-10-28T15:40:00Z · Q6-INDEPENDENT-REVIEW · ACCEPTED
Objective: Close independent review of the final Q6 provider qualification and acceptance changes; refresh stale next-agent instructions; make the validation-report source-tree hash reproducible.
Seat/model: Cursor Grok 4.6 orchestrator · Reviewer: Composer 2.5, verdict ACCEPT. Claude Opus 5.5 medium, Claude Sonnet 5.5, and Gemini 4 Argon launches hit Other Models quota and auto-switched to Grok; those runs were discarded and not used as independent review.
Changed: `scripts/source_tree_hash.py`; `scripts/smoke_change.py` reports `accept()` live-certified field; `handoff/START-HERE.md`; `handoff/NEXT-AGENT-PROMPT.md`; this packet; FILE-INDEX; live-acceptance catalog-pin note; validation-report current hash/formula; implementation-status and CHANGELOG review/hash wording; append-only ledger
Checks: Ruff E9/F63/F7/F82 → 0; `source_tree_hash.py` current `sha256:9cb4f7bb6088806160cf31646d037f9da8cce3750d1e8bd58999b2288c1f41e2` matches `validation-report.json`; same script on shadow `391240a` archive → `sha256:0a31b9ad999aefa4c4d3fc15a358404d28a15fefa5932b867921ae1f07973183` (Q5 historical); focused tests `test_codex_qualification.py` plus `test_small_real_gateway_result_and_preserved_dirty_file` → 0, 6 passed
Scope audit: owned Mark 2 docs/handoff/script paths only; historical preflight JSON not rewritten; NEXUS_UNCHANGED yes; reviewer made no repository changes
Still unverified: A01 fresh supported-host chat; second-host execution; public licensing; representative medium/large live acceptance; semantic dependency closure beyond owner review; held-out optimization evidence; confirmed_model remains null (`requested_only`); preferred Opus 5.5 medium seat remains quota-unavailable
Next: A01 natural-language fresh-chat workflow. Do not start M2 until A01 is recorded.

## 2026-10-28T17:15:00Z · A01-FRESH-CHAT · ACCEPTED
Objective: Prove a fresh supported-host chat activates Mark 2 and completes a useful small natural-language task through the CLI/host workflow.
Seat/model: Cursor Grok 4.6 orchestrator · Fresh-chat host: Composer 2.5 with entrypoint/quickstart only
Changed: A01 packet and sanitized evidence; requirement-audit A01; START-HERE / NEXT-AGENT-PROMPT; implementation-status and validation-report notes; append-only ledger
Checks: retry project init/status empty history → 0; host CLI activate/start/plan/authorize/observe/orchestrate/resume/check/accept → ACCEPTED, `provider_live_certified` true, `ISOLATED_EXECUTION_VERIFIED`, acceptance `sha256:783833b2201e13bb6dfa1c0cee0d9076fb4c12fe34ae9f1bde7580187b06712d`; unittest 4/4 pass; store has gateway `patch.apply` plus negative/positive `tests.run`; no `outcome_unknown` and no sqlite deletes on the retry project
Scope audit: docs/handoff only in the Mark 2 tree; disposable projects under `$HOME/.mark2-orchestrator/`; NEXUS_UNCHANGED yes
Still unverified: separately opened IDE tab (this used a new subagent); second host; local catalog/provider config that does not point at the Nexus handoff path; packaged reconcile of interrupted provider turns; public licensing; medium/large live work
Prior attempt not this proof: `$HOME/.mark2-orchestrator/a01-fresh-2026-10-28/` task `8b5df79c` deleted an UNCERTAIN provider invocation before continuing
Next: M2 portability. Do not start M2 until the user confirms if a human gate is required; the user already ranked M2 after A01.


