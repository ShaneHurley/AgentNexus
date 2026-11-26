# Compact controller integration supplement

> **For execution:** Continue the existing gap 1 plan without renumbering or resetting its completed tasks. Apply this supplement's S1–S8 work once the overlapping writer has finished. Use one writer and the existing `superpowers:executing-plans` workflow. This document adds planning scope; this merge did not implement runtime changes or certify the other worker's changes.

**Base plan:** [26-task gap 1 implementation plan](2026-11-08-mark2-gap1-implementation.md).

**Source:** [preserved additional-worker guide](evidence/2026-11-08-mark2-gap1/additional-worker-guide.md). Source-inspection hashes are in [the merge record](evidence/2026-11-08-mark2-gap1/additional-worker-merge-source.json).

## Reconciliation with current code

The supplied guide combines gap 1, R06 semantic context, R07 request admission, and a broader compact-controller demonstration. It contains useful integration requirements, but several proposed changes already exist or use names that do not match this tree.

| Supplied recommendation | Current evidence | Integration decision |
|---|---|---|
| Preserve decision choice/rationale/exclusions and fail on a missing essential decision | `prompt_rendering.render_semantic_context` already includes these fields, resolves essential decisions without swallowing the error, and hashes exclusions. Four regression tests exist at the end of `test_prompt_rendering.py`. | S1 verifies the existing work; repair only a demonstrated remaining omission. Do not reimplement it or weaken the closed schema with `additionalProperties: true`. |
| Add wire measurement APIs | `providers.base.WireMeasurement`, `Provider.measure_envelope`, and `CodexCLIProvider.measure_envelope` already exist. | Reuse them. Do not introduce a parallel `WireEnvelopeMeasurement` / `calculate_wire_envelope` API. |
| Measure the exact request before dispatch | `dispatch._invoke_role` measures `preflight_request` with up to 4,096 output tokens, then adds provider/admission bindings and constructs a different request with 8,192 tokens. | Confirmed remaining work, S2–S4. Merely adding another estimator does not fix it. |
| Obtain exact provider token counts | Current code computes `(total_wire_bytes + 3) // 4 + 128`. | Bytes can be exact; this token count remains an estimate. No tokenizer dependency or exact-token claim is added. |
| Forecast reviewer growth | `review.forecast_reviewer_growth` already exists and returns `forecast_status='estimate'`; source search found no production caller. | S5 wires the advisory forecast into the compact path. Keep its units/assumptions explicit; do not substitute an unexplained 1.5 multiplier or use the forecast to authorize a final request. |
| Remove weak checks and automatic PASS; distinguish simulation | Fully covered by the base plan. Tasks 1–19 were checked off when first inspected during this merge. | Preserve that progress as worker-reported status, not independently recertified completion. Do not create a competing implementation. |
| Replace public Run/Continue signatures | Both entry points already exist with explicit criteria, authorization, execution configuration, and budgets. | Extend the current signatures additively. Do not delete those inputs or invent `provider='codex_subscription'` / `resume_policy='durable'` aliases. |
| Reuse `VerificationRunner`, use work status `COMPLETED`, run `check_projections.py` | These names do not describe this implementation. Checks run through `Gateway.tests.run` and `verification.observe`; work-item status is `COMPLETE`; the generator is `scripts/generate_projections.py`. | Use the actual APIs and commands below. |
| Six new demonstration scenarios | All six named scenario functions already exist in `tests/test_compact_controller.py`; several need stronger assertions/migration under gap 1. | Extend those tests instead of creating a duplicated `test_compact_controller_slice.py`. S6 provides the integration matrix. |
| Exactly one implementer call for a source fix | Existing tool protocol uses one logical assignment with a patch round and a final judgment round; `TrackingWorker` normally takes two provider calls. | Assert one assignment, two expected turns for that fixture, and zero unnecessary planner/sizer/reviewer calls. Do not force one call by bypassing the protocol. |
| Continue using only task ID | Controller checkpoint discovery still queries nonexistent `events.artifact` / `events.event` columns; provider/run configuration persistence is a separate known gap. | Track as gap 2 dependency. Do not advertise task-ID-only interruption recovery from this supplement. Explicit settled continuation/closeout remains tested. |

The initial gap 1 reproductions remain valid historical evidence. This merge only inspected the current source; it did not rerun those tests or prove the already-written R06 repair passes today.

## Scope and ordering

1. Finish unchecked base-plan Tasks 1–26 with the current writer. Do not restart completed tasks solely because the supplied guide proposed similar changes.
2. Perform S1 as the R06 prerequisite check. If relevant tests already pass, record that and make no R06 code edit.
3. Implement S2–S4 as the bounded R07 repair; perform S5–S7 integration checks.
4. Perform S8 on one fresh frozen source snapshot covering both sets of changes.

Gap 1's nine release conditions remain independently meaningful. R07 must additionally pass before claiming that the combined compact path admits the request it actually sends. Full task-ID-only interruption recovery still requires gap 2. Medium/large milestone execution, investigator agents, cost comparisons, risk-rule vocabulary expansion, and new provider/platform support remain separate work; none is silently added here.

**Additional file allowlist**, relative to `/Users/shurley/Documents/AgentNexus/mark2test`:

- R06: `src/mark2/prompt_rendering.py`, `src/mark2/resources/schemas/rendered-context.v1.json`, `tests/test_prompt_rendering.py` — only if S1 exposes a failure.
- R07: `src/mark2/dispatch.py`, `src/mark2/providers/base.py`, `src/mark2/providers/codex_subscription.py`, `src/mark2/provider_journal.py`, `tests/test_context_admission.py`, `tests/test_codex_transport.py`, `tests/test_provider_journal.py`, `tests/test_dispatch.py`.
- Integration: `src/mark2/controller.py`, `src/mark2/review.py`, `tests/test_compact_controller.py`, `tests/test_completion_cli.py`, `tests/test_review_provenance.py`, `tests/test_delayed_closeout.py`.
- Documentation/generated assets already allowed by the base plan, plus this supplement and its merge evidence.

No historical installed source, live task, frozen fixture data, qualification records, billing configuration, bridge, or CI edit is authorized by this supplement. Preserve the base plan's no-live-inference and no-subagents execution rules.

## Additional actionable tasks

### S1 — Verify that semantic context survives serialization and deduplication

**Files:** the three R06 files above. **Depends on:** a stable source manifest.

- [x] Run these existing tests in `tests/test_prompt_rendering.py`: `test_serialized_codex_prompt_preserves_frozen_decision_choice_rationale_and_exclusions_worker`, its `_reviewer` counterpart, `test_tampering_decisive_fields_invalidates_rendered_binding`, and `test_invalid_essential_decision_fails_before_inference`.
- [x] Inspect both worker and reviewer serialized envelopes, not only intermediate dictionaries: choice, rationale, exclusions, and component hashes must survive removal of duplicate source fields.
- [x] If a case fails, repair only that missing propagation/validation path and add its specific regression. Preserve existing artifact-integrity error codes; do not wrap every exception in a generic new error or swallow it.
- [x] Record pass/fail evidence and inspected source hashes. A preexisting source change or checked box is not proof that this gate passed.

**Gate:** decisive intent survives the actual serializer; corruption or missing essential decision data causes zero inference.

### S2 — Reproduce measurement/execution disagreement with boundary tests

**Files:** `tests/test_context_admission.py`, `tests/test_dispatch.py`.

- [x] Add a provider spy that records the request given to `measure_envelope` and the request given to `invoke`; compare their model-facing serialized contents, actual outer output schema, and output reserve.
- [x] Add a boundary where input estimate plus 4,096 fits but input estimate plus 8,192 does not. Assert `ROUTE_CONTEXT`, zero `invoke` calls, and no new admitted inference operation.
- [x] Exercise a metadata-binding path where `provider_observation_ref`, `provider_binding_key`, and `admitted_revision` are added. All model-visible bindings must be present when measuring.
- [x] Include worker, tool-result follow-up, and reviewer requests, Unicode/escaping, large schemas, and limits exactly at/just beyond admission boundaries.

**Gate:** the intended disagreement fails before the repair, independently of gap 1 fixture migration errors. Retain the existing `ROUTE_CONTEXT` error name and measurement diagnostics; do not invent `OVERSIZED_PROMPT` as an incompatible replacement.

### S3 — Construct and measure the final invocation before admission

**Files:** `src/mark2/dispatch.py:_invoke_role`, `tests/test_context_admission.py`, `tests/test_dispatch.py`.

- [x] Remove the separately constructed lower-reserve `preflight_request`. Preserve final execution's existing 8,192-token reserve for this patch; do not add route-configurable output ceilings that the route contract does not define.
- [x] Finish provider lifecycle metadata binding and deterministic `admitted_revision` binding under the existing leases before building the final request. These metadata checks are not inference; preserve all existing eligibility and quota gates.
- [x] Build one final `Invocation` with the actual run ID, role prompt, model, input, tools, tool results, output schema, output reserve, and deadline. Measure this request before `Store.admit` and before an inference journal/process is created.
- [x] Keep the measured model-facing fields unchanged after admission. Attaching the operational `evidence_journal` handle via `dataclasses.replace` is allowed because it is excluded from the model payload.
- [x] Preserve budget reservations, replay/reconciliation, cancellation, leases, provider identity, and known/unknown failure accounting. Rejection must not create a misleading successful or uncertain provider attempt.

**Gate:** measured and invoked semantic requests agree, and the 4,096/8,192 boundary test blocks before inference.

### S4 — Share the prepared transport representation with the actual adapter

**Files:** `src/mark2/providers/base.py`, `src/mark2/providers/codex_subscription.py`, `src/mark2/dispatch.py`, `src/mark2/provider_journal.py`; related admission/transport/journal tests.

**Implementation choice:** retain `WireMeasurement` and `measure_envelope`. Add a small immutable prepared representation, not another measurement abstraction:

```python
@dataclass(frozen=True)
class PreparedWire:
    prompt_text: str
    schema_text: str
    max_output_tokens: int

# Add after required Invocation fields, with a default for existing callers:
prepared_wire: PreparedWire | None = field(default=None, repr=False, compare=False)

# Provider API addition:
def prepare_wire(self, request: Invocation) -> PreparedWire: ...
```

- [x] Default preparation uses `serialize_codex_prompt(request)` and the actual base output-schema serialization. Codex preparation uses the current `ENVELOPE_VERSION` and `json.dumps(self._schema(request))`, matching the schema file it sends. Do not count only the nested role schema when the CLI sends an outer transport schema.
- [x] Dispatch calls preparation once on the final semantic request, attaches it with `replace`, then calls the existing measurement method on that prepared request. Measurement derives UTF-8 sizes, components, and reserve from the prepared values. Existing simulated test doubles remain usable through the base implementation.
- [x] Codex `_invoke` validates the prepared representation against the request before diagnostics/process launch, then sends exactly `prompt_text` and writes exactly `schema_text`. A semantic mutation after preparation fails `REQUEST_ENVELOPE_STALE`; no provider process starts. Direct adapter callers without a prepared value prepare locally and retain byte ceilings, but this does not invent route-specific context authority for direct callers.
- [x] Retain the existing conservative byte ceiling (1,000,000 combined serialized prompt/schema bytes for routed measurement), use the same rule in base/Codex measurement, and test it separately from estimated-token admission. Keep the current token estimator explicitly labeled estimated. Do not imply the CLI enforces the advisory output allowance.
- [x] Update `provider_journal.serialize_request` to exclude `prepared_wire` as well as `evidence_journal`; both are derived/operational data, not a new historical request contract. Do not duplicate the complete prompt in durable artifacts. Reconstructed historical requests retain their existing default fields and behavior.
- [x] Add tests asserting exact captured process-input/schema bytes equal the prepared values; changing prompt, nested input, schema, tools, or reserve after preparation rejects. Attaching a journal/deadline handle must not change model-visible bytes. Exercise journal creation/recovery and missing-preparation compatibility.

**Gate:** the measured representation is the representation transmitted; immutable dataclass wrappers alone are not treated as proof that nested dictionaries stayed unchanged. New `PreparedWire` data is not a second transport/provider engine.

### S5 — Surface the existing reviewer-size forecast as advisory information

**Files:** `src/mark2/controller.py`, `src/mark2/review.py`, `tests/test_context_admission.py`, `tests/test_compact_controller.py`.

- [x] Before the first worker dispatch for plans requiring review, call the existing `forecast_reviewer_growth` after the plan is stored. Expose its result additively as `reviewer_forecast`; do not replace existing response fields.
- [x] Preserve `forecast_status='estimate'`, `forecast_bytes`, `max_bytes`, and existing documented assumptions. Do not present it as exact tokens or proof that a future reviewer request fits.
- [x] If a required baseline artifact cannot be read, report an unknown forecast and warning (or propagate the relevant integrity error); never silently use zero bytes and imply that it fits. Keep optional forecasting from creating inference authority.
- [x] Verify zero provider calls from forecasting and that warnings are inspectable before execution. Actual final reviewer requests still pass S3/S4 admission independently.

**Gate:** a forecast helps scope planning but cannot waive final request admission or an independent-review requirement.

### S6 — Consolidate the six demonstration scenarios into existing tests

**Files:** `tests/test_compact_controller.py`, `tests/test_completion_cli.py`; base-plan Tasks 23–24 remain authoritative for acceptance assertions.

| Scenario | Existing test to extend | Required integrated assertions |
|---|---|---|
| Small source fix | `test_e2e_small_source_fix` | One logical implementation assignment; two expected fake-worker protocol turns; zero planner/sizer/reviewer calls on the routine low-risk path; exact diff; explicit verification and v2 alignment. |
| Behavior regression | `test_e2e_behavior_bug_regression` | Retained failing baseline, corrected positive, qualifying real test observations, explicit criterion assessment. |
| Two-file change | `test_e2e_two_file_change` | Preserve serial owners/dependencies and existing two-turn-per-file protocol; no fabricated intermediate checks; combined final evidence. |
| Small high-risk change | `test_e2e_high_risk_requires_independent_review` | Existing `detect_risk`/`routing.risk_evidence` force review despite caller-supplied low risk; no duplicated keyword classifier. Missing/invalid/simulated independent review never accepts. |
| Interruption/continuation | `test_e2e_interrupted_task_resumes_without_duplicate_work` | Explicit valid checkpoint/config when required; no replay of settled writes or completed worker calls. For awaiting-alignment closeout, supplying v2 requires no new implementer call. |
| Oversize request | `test_e2e_oversize_request_rejected_before_provider_invocation` | Actual final envelope plus reserve triggers `ROUTE_CONTEXT` before inference; positive boundary counterpart succeeds through admission. |

- [x] Update these six cases in place; do not create a duplicate slice test suite or discard existing assertions.
- [x] Instrument assignment counts, provider turns by role, and gateway write receipts separately. Synthetic call-count evidence measures orchestration overhead, not accepted-result token savings.
- [x] Keep simulated workers explicitly simulated: terminal SIMULATED means accepted false. Use the base plan's real local no-provider case to prove actual offline acceptance.
- [x] Retain a documented gap 2 blocker for task-ID-only checkpoint discovery/config restoration. Do not weaken the interruption test by claiming explicit-argument continuation proves that missing capability.

**Gate:** the supplied guide's useful scenarios strengthen the existing suite without duplicating orchestration or misreporting simulation.

### S7 — Preserve output/API compatibility while linking evidence

**Files:** `src/mark2/controller.py`, `tests/test_compact_controller.py`, `tests/test_completion_cli.py`, `docs/evidence-backed-acceptance.md`.

- [x] Preserve `task_id`, `status`, `stage`, `diff`, `checks`, `completion_state`, `usage`, `missing_usage`, `next_action`, and existing identity references. Additive forecast/evidence fields are permitted; do not replace the current usage format with invented `aggregate_known_usage` helpers.
- [x] If exposing certification in `completion_state`, use the existing name `provider_live_certified` and derive it only from the immutable acceptance report. Default false when no report exists; never infer it from ACCEPTED alone or introduce the reversed `live_provider_certified` alias.
- [x] Confirm alignment-only Continue avoids repeated provider/check calls when usable evidence already exists, and that unrelated failures/unknown operations remain blocked.
- [x] Document the distinction between XS/S workflow demonstration, gap 1 safety completion, R07 admission completion, and unresolved gap 2 usability. Preserve current public signatures and explicit authority inputs.

**Gate:** the combined work does not force callers onto the guide's replacement API or overstate workflow readiness.

### S8 — Revalidate one combined frozen snapshot

**Files:** documentation/progress/evidence only after runtime work is complete.

- [x] Regenerate using `scripts/generate_projections.py`; verify with `scripts/generate_projections.py --check` and `scripts/validate_resources.py`. There is no `check_projections.py` in this source tree.
- [x] Run focused prompt-rendering, context-admission, transport/journal, dispatch, compact-controller, completion-CLI, review-provenance, and delayed-closeout tests. Preserve the separate real Docker/installed/live lane boundaries.
- [x] Freeze the combined source and record source/resource/runtime hashes; run the offline suite against that immutable snapshot with the exact package import path asserted.
- [x] Report base-plan release conditions and S1–S7 gates separately. Identify any unchanged baseline failures and the gap 2 limitation; do not call broad host/provider or medium/large support complete.

Example focused command from `mark2test/`:

```sh
PYTHONDONTWRITEBYTECODE=1 ../.venv/bin/python -m pytest -q -p no:cacheprovider --lane offline --tb=short tests/test_prompt_rendering.py tests/test_context_admission.py tests/test_codex_transport.py tests/test_provider_journal.py tests/test_dispatch.py tests/test_compact_controller.py tests/test_completion_cli.py tests/test_review_provenance.py tests/test_delayed_closeout.py
```

Do not repeat a broad suite while a second writer is changing the same files. Read existing progress, verify the next needed gate, and keep all historical audit evidence labeled with its original snapshot.
