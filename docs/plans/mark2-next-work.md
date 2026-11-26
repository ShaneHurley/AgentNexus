# Mark 2 next work: R06 completion, R07, then M2

The current product direction is [a usable proportional daily coding workflow](mark2-daily-workflow-next.md). Use that handoff for the next milestone. This document retains the detailed R06/R07 prerequisites and earlier assessment; its baseline counts and interruption-investigation status are historical. It supersedes the old Candidate-3/4/5 qualification mission as a prerequisite for source maintenance. Historical qualification records and installed candidates remain evidence for their exact versions.

## Current evidence

- Candidate-5 completed live S/low/low implementer and code_reviewer qualification. Its exported route and installation stay intact.
- Development has moved to `/Users/shurley/Documents/AgentNexus/mark2test`. Candidate-5 qualification does not transfer to this changed runtime.
- R06 is implemented in that workspace. This review independently ran all 30 prompt-rendering tests successfully, verified projections report VALID with no changes, and reran the full offline suite: **717 passed, 39 deselected, no failures/skips**, in 236.87 seconds. That measured duration is evidence, not a future deadline.
- A new pure, no-inference reproduction shows that the final reviewer prompt loses the frozen decision's `choice`, `rationale`, and explicit task `exclusions`. All three were present in the authoritative input. Passing existing tests does not cover that omission.
- The M2 plan at `/Users/shurley/.gemini/antigravity/brain/e0ed32aa-d964-4fef-8673-32702e6359e0/m2_implementation_plan.md` is a design outline. Its controller methods contain `pass`; it is not an executable implementation specification.

## Development proceeds by evidence, not calendar dates

The following are not prerequisites for source maintenance, planning, deterministic tests, fake-provider integration, or packaging:

- Waiting for a historical quota-reset date or a particular time of day.
- Finishing before Candidate-5's evidence expiry.
- Renewing an unrelated historical qualification or resuming its task.
- Repeating the old qualification mission's 5,400-second session deadline, 7,200-second evaluation clock, or one-live-attempt rule as limits on this development assignment.
- Completing every change within one chat or repeating fixed review rounds merely because a previous workflow used them.

Use persisted work, explicit acceptance criteria, scoped changes and current test evidence to continue across sessions. A quota block prevents the affected provider call; it does not prevent independent offline development. Do not start periodic waits or assume that an elapsed reset estimate grants provider access.

This removes time-based development blockers. The user subsequently clarified that runtime interruptions also require investigation. The resulting [interruption-resilience findings and repair packages](/Users/shurley/Documents/AgentNexus/docs/plans/mark2-interruption-resilience.md) cover quota waits, delayed closeout, process deadlines and connection-loss recovery. Prioritize its outcome-classification and delayed-closeout repairs before another live campaign, and integrate durable continuation before the R04 controller. Runtime code remains unchanged by the investigation; new policies must preserve cancellation, exclusive ownership, remaining spending authority and actual account eligibility without rewriting historical dates.

## Immediate assignment: close the R06 semantic gap

Workspace: `/Users/shurley/Documents/AgentNexus/mark2test`.

Relevant files:

- `src/mark2/prompt_rendering.py`: `render_semantic_context`, `deduplicate_model_input`, `serialize_codex_prompt`.
- `src/mark2/dispatch.py`: `compose_input`.
- `src/mark2/context.py`: `compile_packet`, if worker protected fields need corresponding preservation.
- `src/mark2/resources/schemas/rendered-context.v1.json` and generated manifests.
- `tests/test_prompt_rendering.py` and focused dispatch/reviewer contract tests.

Observed causes:

1. Semantic frozen-decision construction retains only its reference, invariants and local choices. The selected option and rationale are omitted.
2. Reviewer deduplication removes the original complete frozen-decision object, so those omitted fields have no remaining readable copy.
3. Modern input construction/deduplication omits exclusions without placing them in the canonical semantic context. A reference/hash alone does not convey their meaning.

Required work:

1. Add failing regression tests against the final serialized model request, using distinct sentinel text for the selected option, its meaning/rationale, explicit exclusions and relevant frozen requirements. Test both reviewer and modern worker paths.
2. Preserve the full decision semantics needed by the recipient in one readable canonical location. Preserve explicit exclusions and their source bindings. Do not merely keep redundant full packets to make an omission test pass.
3. Extend schema/hash coverage to the preserved fields. A change to a decisive field must invalidate the corresponding render binding.
4. Check exception handling around frozen-decision resolution: an invalid/unavailable essential decision must fail before inference rather than silently becoming empty invariants or a reference-only substitute.
5. Preserve actual diff/source/check evidence, citation constraints, allowed operations, immutable stored packets and legacy contract behavior. Explicitly test legacy behavior against its intended prior contract; existing tests that merely accept a transformed packet do not prove byte-level compatibility.
6. Run focused rendering/dispatch/reviewer tests, regenerate projections through the generator, then run the full offline suite once after final edits.

Completion: final serialized requests retain all decisive semantics; absence/tampering is rejected appropriately; existing contract/provenance tests pass; changed files and results are recorded. No live model call is necessary to establish these deterministic properties. Do not claim demonstrated token savings or live quality equivalence from these tests.

## Next assignment: R07 exact request admission

Do this after the R06 correction, as its own reviewable package.

Use the provider's actual rendering path as the source of truth. The current M2 proposal places `calculate_wire_envelope(provider_config, rendered_context, tools, output_schema)` in dispatch, but those arguments alone do not explicitly cover role instructions, accumulated tool results, output reserve or provider wrapping. Avoid a second approximate serializer that can drift from invocation.

Files:

- `src/mark2/providers/base.py`: pure render/size interface and returned measurement contract.
- `src/mark2/providers/codex_subscription.py`: actual envelope/schema rendering shared by preflight and invocation.
- `src/mark2/prompt_rendering.py`: reuse R06 serialization and evidence bindings.
- `src/mark2/dispatch.py`, `review.py`, `context.py`, `budgeting.py`: admission and reviewer-growth diagnostics.
- `scripts/check_readiness_transport.py`, `tests/test_readiness_fixture_v4.py`, new `tests/test_context_admission.py`: installed evidence and regressions.

Freeze the concrete interface before implementation. It must consume the complete invocation and produce the exact serialized prompt/schema bytes and component byte counts, plus explicitly labeled token estimates and output reserve. The same rendered material must be used for dispatch. Rendering must perform no provider/account call and create no execution authority.

Acceptance:

- Unicode, JSON escaping, role instructions, tools, output schemas and accumulated receipts are measured as actually serialized.
- Distinguish packet bytes, transport bytes, estimated model input, output reserve and gateway-output limits.
- Oversize requests cause zero provider invocations and retain actionable component diagnostics.
- Forecast reviewer growth before the first worker; label the forecast as an estimate. Perform exact serialization/admission again on the completed review request.
- If final work grows beyond the bound, preserve it and propose a coherent split; do not truncate decisive evidence or raise limits to obtain a pass.
- Preserve historical v2/v3 overflow controls for their pinned installations. If a new renderer legitimately changes fixture fit, record versioned evidence and maintain explicit over-limit negative controls rather than changing old evidence.
- Validate the resulting installed candidate, not only source imports. The old 67-byte readiness/v4 margin belongs to Candidate-5 and must be remeasured for this runtime.

## Remaining order and corrections to the M2 outline

Recommended sequence: **R06 completion → R07 → R08 → R09 → R04 → R05 → R11**, with the R13 accounting harness prepared independently once its R03 inputs are available.

- R08 and R09 need separate contracts and test gates. Do not combine them into one broad repair/oracle rewrite.
- R04 depends on R03/R07/R08/R10 in the original roadmap. Finishing R09 first is useful for the planned repair path, but the first controller must not depend cyclically on future R05/R11 features. Use existing scoped-input and planning interfaces first; add those integrations later.
- Remove the proposal's path that substitutes lightweight preflight/oracle adapters and backfills correctness later.
- R05 must use the runtime's review requirement rules, including candidate-evaluation and risk overrides. Size S alone does not imply reviewer omission, and self-review does not satisfy an independent-review requirement.
- R13 depends on R03 for accounting scaffolding; final controller comparisons naturally wait for the actual controller. Freeze authority/tools/context access, task/oracle hashes and the varied factor across arms. Include failed and abandoned attempts. Do not use an undefined "naive" baseline.
- AST discovery proposes selected scope; it cannot authorize reading every unselected file or claim complete dynamic dependency closure.
- Keep optional model-cost comparisons and live qualification at a deliberate release boundary. A source change does not require a fresh live run after every edit.

## Execution and release boundaries

Use ordinary repository-maintenance authority in `mark2test`. Keep one writer per overlapping file set. An available teamwork workflow may provide implementation and independent review; no fixed three-reviewer floor or repeated victory audit is required by this handoff. Review again for new changes or unresolved findings, not merely elapsed time.

Preserve the dirty checkout, `mark 2/` historical candidates, the exported Candidate-5 route and existing databases. Do not run a HEAD-only checkout assuming it contains untracked development work. Do not publish or replace installed bundles in place.

Package the chosen coherent R06/R07 release into a new immutable installation after deterministic gates pass. Its runtime/resource hashes differ from Candidate-5, so any later live use requires qualification appropriate to that actual build and task class. Until then, offline maintenance remains unblocked. No calendar date defines the release gate.

## Copyable next-agent assignment

Read /Users/shurley/Documents/AgentNexus/docs/plans/mark2-next-work.md and root AGENTS.md. Work in /Users/shurley/Documents/AgentNexus/mark2test as ordinary repository maintenance. First close the demonstrated R06 final-prompt semantic omissions: selected frozen decision and rationale, explicit exclusions, and invalid essential decision handling. Add meaningful failing regressions at the final provider-envelope boundary, preserve legacy/provenance/citation behavior, fix the narrow cause, regenerate projections, and run focused plus full offline checks. Then report the actual diff and evidence with an exact R07 interface proposal. Do not implement the M2 controller yet. Do not wait for historical quota dates, Candidate-5 expiry, or old session deadlines to do offline work. Preserve historical installed candidates, routes and databases. Do not change runtime expiry enforcement as part of this semantic-rendering assignment. No live qualification or global installation change is included.
