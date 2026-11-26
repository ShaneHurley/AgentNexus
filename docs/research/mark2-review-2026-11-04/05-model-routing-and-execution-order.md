# Verified model routing and execution order

Reviewed November 4, 2026. This is a correction and launch companion to the existing local audit, the two supplied Downloads documents, and the two additional pasted reports. It authorizes no execution by itself. This review inspected source and current official documentation; it did not invoke these models through Mark 2 or requalify a route.

**Recommendation:** improve Mark 2 in place. Use Sol for substantive implementation and Luna for narrow evidence extraction or fully specified mechanical work. Reserve Astra for a specific difficult decision. Execute M0 first, with the complete later dependency order visible. The ready-to-paste mission is [USE_MASTER_M0_VERIFIED_MODEL_ROUTING.txt](/Users/shurley/Documents/AgentNexus/docs/research/mark2-review-2026-11-04/USE_MASTER_M0_VERIFIED_MODEL_ROUTING.txt).

## What “available” actually establishes

There are three separate checks: the host advertises a model; the orchestrator may delegate a particular role to it; Mark 2 has a qualified provider configuration for the role, effort, size, risk and context in question. An advertised model or successful login proves neither coding competence nor permission for a runtime route.

The session's subagent interface advertises `gpt-6.1-sol`, `gpt-6-astra`, `gpt-6.1-terra`, `gpt-6-sol`, and `gpt-6-luna`. App chat-management tools additionally advertise the three `gpt-5.6-*` models. This is interface metadata, not evidence that all eight can be dispatched through the same mechanism. Claude models mentioned in the attached review have not been established as connected alternatives here.

The local shared agent-core default catalog and role configuration use `offline-mock`. The older Daily Coder tier configuration names still older OpenAI/Anthropic models. These files do not establish what an installed profile currently selects. The Mark 2 adapter binds exact catalog/configuration identity; its existing qualification material includes an older Sol model. A launch prompt must inspect the active route and preserve an eligible pin rather than silently substitute a newer name.

Relevant source: [shared catalog](/Users/shurley/Documents/AgentNexus/agents/shared/agent-core/config/catalog.yaml), [shared roles](/Users/shurley/Documents/AgentNexus/agents/shared/agent-core/config/agents.yaml), [legacy model tiers](/Users/shurley/Documents/AgentNexus/agents/coding/daily-coder-ecosystem/config/models.json), [Mark 2 route eligibility](</Users/shurley/Documents/AgentNexus/mark 2/src/mark2/routing.py>), [subscription adapter](</Users/shurley/Documents/AgentNexus/mark 2/src/mark2/providers/codex_subscription.py>).

## Model fit and prompting style

The capabilities below follow official descriptions; the particular Mark 2 role assignments are engineering recommendations to validate, not measured rankings on this repository.

| Model | Recommended use here | What to put in its assignment |
|---|---|---|
| `gpt-6-luna` | Bounded file/line reconnaissance, extraction, fixture enumeration, mechanical test encoding, verified documentation. Carefully qualified simple edits. | Exact question, files/symbols, allowed transformation, examples, output shape and stop-on-mismatch rule. Avoid ambiguous design work. |
| `gpt-6.1-sol` | Default planner, substantive implementer, multi-file integration, semantic tests, diagnosis and independent code review. | Objective, current architecture, invariants, allowed scope, compatibility requirements and acceptance cases. It can infer more implementation detail, but still needs a clear contract. |
| `gpt-6.1-terra` | Optional later UI/screenshot interpretation, computer-use flows, natural documentation and visual product work. | Screens or concrete artifacts, intended interaction, expected result, and bounded tool authority. No reason to add a Terra call to M0's backend work. |
| `gpt-6-astra` | Difficult consequential architecture/recovery decisions or an exceptional review question unresolved by the normal route. | A compressed decision brief: conflict, observed failure, alternatives, invariants, exact question and evidence. Do not commission another full repository scan. |
| `gpt-6-sol` | Existing eligible standard coding route or comparison baseline. | The same explicit contract used for Sol 6.1; retain it where current qualification requires it. No claim that it outperforms 6.1 here. |
| `gpt-5.6-sol` | Older pinned standard coding baseline where that route is supported. | Preserve exact qualification and evidence; do not treat a new model as equivalent. |
| `gpt-5.6-terra` | Legacy route only if its actual supported task role is established. | No new default assignment without task evidence. |
| `gpt-5.6-luna` | Legacy bounded-task route where already eligible. | Exact instructions and the same scope/quality gate; no automatic interchangeability with Luna 6. |

Official sources describe [Luna as efficient for focused work](https://developers.openai.com/api/docs/models/gpt-6-luna), [Sol 6.1 for complex coding and professional work](https://developers.openai.com/api/docs/models/gpt-6.1-sol), [Terra 6.1 for visual reasoning, computer use and writing](https://developers.openai.com/api/docs/models/gpt-6.1-terra), and [Astra for demanding reasoning and coding](https://developers.openai.com/api/docs/models/gpt-6-astra). Host descriptions identify Sol 6 and the 5.6 models as older options. This review does not infer undocumented comparative abilities for each older variant.

“Sol needs less instruction” should mean fewer procedural instructions where the design permits discretion. It must still receive behavior, invariants and verification requirements. “Luna gets heavy instructions” should mean precise, small instructions—not the whole history. Requiring Luna to interpret a huge ambiguous packet can erase its cost advantage.

Start with Luna low/medium for bounded work and Sol medium for normal implementation, with Sol high for hard review/boundary reasoning. Current Mark 2 routing accepts only low/medium/high. Other effort settings advertised by a host or API are not automatically valid Mark 2 settings. Risk requirements override a preferred starting effort.

## Cost claims corrected

The supplied credit table was mislabeled as dollars. Current Standard Codex rates are **credits per million tokens**, in input / cached-input / output order:

| Model | Credits per million tokens |
|---|---:|
| GPT-6 Luna | 2.5 / 0.25 / 12.5 |
| GPT-6.1 Terra | 25 / 1.25 / 125 |
| GPT-6.1 Sol | 50 / 2.5 / 250 |
| GPT-6 Sol | 50 / 5 / 250 |
| GPT-6 Astra | 250 / 25 / 1,250 |
| GPT-5.6 Luna | 5 / 0.5 / 30 |
| GPT-5.6 Terra | 50 / 5 / 300 |
| GPT-5.6 Sol | 100 / 10 / 500 |

These are not measured task costs or a formula for remaining included subscription capacity. API-key billing follows a different rate card. Codex credit billing has no separate cache-write charge. Source: [official ChatGPT/Codex pricing](https://learn.chatgpt.com/docs/pricing), checked November 4, 2026.

Measure total episode usage: host planning + all worker attempts + tests needing inference + review + repairs + qualification overhead. Report tokens and credit equivalents separately; a lower token rate does not mean fewer tokens. Remove unsupported claims of 50% savings, 80% planning reduction, flawless Luna edits or universal accuracy. Freeze the quality margin and cost metric before testing the candidate.

## Corrections to the supplied launch material

1. **Implementation target:** the downloaded revised prompt redirects several M0 slices into legacy `agents/shared/agent-core/` and `agents/coding/daily-coder-ecosystem/`. M0 targets `mark 2/src/mark2/`, its tests, and `.github/workflows/mark2.yml`. Legacy source is useful for executor diagnosis, but those are separate runtime implementations.
2. **Risk bug remains in current Mark 2:** `auth(?:orization|entication)?` still matches “author.” A remote review of older main does not disprove the local bug. Fix normalized tokens/path components and preserve explicit security inflections. Do not replace it with bare `\bauth\b` or a narrow filename regex alone.
3. **R02 belongs to Sol:** classifier correctness affects routing policy. A one-file change is not necessarily a low-consequence change. Luna may encode a frozen test matrix but should not independently decide which risk concepts to remove.
4. **Usage types already exist:** `TokenUsage` already contains cache/reasoning/cache-creation/evidence fields. The pasted proposed dataclass field/property named `uncached_input_tokens` is internally conflicting. Extend the real type consistently. Missing cached usage leaves exact uncached usage unknown.
5. **Status examples are not verified commands:** the pasted `resume --refresh-auth` and reconciliation examples must not become user advice without parser support. Derive commands from the chosen installed CLI. Proposed `run`/`continue` are R04 work, not M0 assumptions.
6. **The parent and planner differ:** use-master dispatches; master-orchestrator returns one JSON plan and cannot dispatch. Canonical DAG role identifiers must remain unchanged; model bindings belong in supported constraints/dispatch records.
7. **No fixed 17-agent runtime:** seventeen handoffs belong to a different research workflow. Mark 2 already has serial orchestration. R04 closes the supervised lifecycle gap; R05 makes calls proportional while preserving required responsibilities.
8. **Correct dependencies:** R15 qualification precedes R14 adaptive routing. Include R19 history and conditional R20 adapters; the pasted timeline omitted them. R17 release evidence applies throughout, then consolidates in M4.
9. **No invented context threshold:** R07 must inspect the actual fully rendered request and exact qualified limit. A universal 40-KB threshold is not the current contract. Bytes and tokens remain different measurements.
10. **Review bounds:** one unfavorable acceptance review, one correction wave and targeted disposition. “Exactly one review must pass” cannot force an honest reviewer to approve failed work. Keep separate alignment evidence.
11. **Qualification gates are route-specific:** the legacy resolver enforces a measured report with at least 100 distinct repeated tasks, a 0.90 Wilson lower bound, matched baseline and other cost/safety checks. Mark 2 has a different qualification mechanism. Preserve whichever gate actually governs the route; do not claim a 36-task product pilot satisfies the legacy gate.
12. **No signing project implied:** immutable hashes and provenance are the R17 requirement. Cryptographic signing would require a key/trust design and is not already established by the audit.
13. **Stable self-maintenance:** the Mark 2 bridge prefers an installed executable but can fall back to repository bootstrap. Pin a stable executor, build candidates beside it and preserve active tasks. Editing source is not permission to hot-swap the running authority engine.

Evidence for contracts: [use-master](/Users/shurley/Documents/AgentNexus/agents/ide/canonical/use-master.md), [master-orchestrator](/Users/shurley/Documents/AgentNexus/agents/ide/canonical/master-orchestrator.md), [legacy qualification gate](/Users/shurley/Documents/AgentNexus/agents/shared/agent-core/agent_core/model_resolver.py:65), [bridge forwarding](/Users/shurley/Documents/AgentNexus/agents/ide/bridge/ide_bridge/mark2.py), [usage type](</Users/shurley/Documents/AgentNexus/mark 2/src/mark2/providers/base.py:50>).

## Exact implementation order and change instructions

The complete per-file acceptance tests and compatibility rules remain in [roadmap 02](/Users/shurley/Documents/AgentNexus/docs/research/mark2-review-2026-11-04/02-file-by-file-implementation-roadmap.md). Its milestone display order has been corrected to match the individual package dependencies, including R15 before R14. Paths below are relative to `/Users/shurley/Documents/AgentNexus/mark 2/`, except the explicitly named repository workflow. `src/mark2/` is abbreviated as `core/` in this table only; subsequent bare Python module paths in the same row share that prefix. New modules are marked **new**. Existing modules may need only a reviewed subset of edits, as frozen by the implementation plan.

| Step | Package and owner preference | Files and exact change method | Gate before next dependent work |
|---|---|---|---|
| 1 | M0 R01 — Sol design; Luna inventory/markers | Repository `.github/workflows/mark2.yml`; `pyproject.toml`; `tests/conftest.py`; environment-dependent tests enumerated in the launch mission. Register/select test lanes, centralize prerequisite checks and report collection/execution. | Explicit selected lanes cannot pass through missing-prerequisite skips. |
| 2 | M0 R02 — Sol | `core/routing.py`, `tests/test_runtime.py`; **new** `tests/test_risk_classification.py`. Normalize risk terms/path segments; preserve inflections and supplied higher risk; expose match reasons. Version assessment schema only if necessary. | Author false positive fixed; sensitive concepts and tiny high-risk edits retained. |
| 3 | M0 R03 — Sol | `core/dispatch.py`, `providers/base.py`, `providers/codex_subscription.py`, `provider_journal.py`, `provider_outcomes.py`, `telemetry.py`, `acceptance.py`, `budgeting.py`; **new** `usage.py`, usage schema/test. Freeze storage/idempotency; append provenance-bound observations; aggregate all attempts without subset duplication. | Rejection, partial timeout, recovery and duplicate tests; unknown usage/effects remain unknown. |
| 4 | M0 R10 — Sol | `core/cli.py`, `errors.py`, `budgeting.py`, `continuation.py`, `provider_lifecycle.py`, `docs/troubleshooting.md`; **new** `diagnostics.py`, status schema/test. Derive safe actions from real state and installed grammar. | Correct task/install/action; status success distinct from task success. |
| 5 | M1 R06 — Sol | `core/context.py`, `dispatch.py`, `providers/codex_subscription.py`, `execution.py`, affected role resources; **new** `prompt_rendering.py`, rendered-context schema/test. Keep durable full packets; render decisive semantic content once and bind hashes/bytes. | No lost criteria/source evidence; old contract renderer preserved. |
| 6 | M1 R07 — Sol | `core/dispatch.py`, `review.py`, `context.py`, `providers/base.py`, `providers/codex_subscription.py`, `budgeting.py`, `scripts/check_readiness_transport.py`, `tests/test_readiness_fixture_v4.py`; **new** `tests/test_context_admission.py`. Expose a pure adapter render/size function; preflight the serialized worker and final reviewer request including schema/tools/results; reserve growth and propose coherent splits. | Over-limit requests never reach the provider; existing overflow controls remain negative. |
| 7 | M1 R08 — Sol test design; Luna mechanical case encoding | `core/planning.py`, `verification.py`, `acceptance.py`, `probes.py`, test/review role resources; **new** `oracles.py`, oracle evidence and verification-method v2 schemas/tests. Bind criteria to examples/invariants and meaningful baseline/mutant controls. | Irrelevant green tests and setup-only mutant failures cannot prove semantics. |
| 8 | M1 R09 — Sol | `core/orchestration.py`, `execution.py`, `budgeting.py`, `continuation.py`, `submission.py`, `acceptance.py`; **new** `repair.py`, repair schema/test. Classify failures; allow one focused repair under unchanged authority with verification reserve. | Known fail -> changed source -> pass retains both receipts; uncertainty/scope drift stops repair. |
| 9 | M2 R04 — Sol | `core/cli.py`, `runtime.py`, `orchestration.py`, `intake.py`, `decisions.py`, `planning.py`, quickstart and daily-coder role; **new** `controller.py`, controller-state schema/test. Persist lifecycle/next action and introduce tested run/continue commands around existing authority. | Restart/cancellation/idempotency tests and a real checked task through the new flow. |
| 10 | M2 R05 — Sol | `core/routing.py`, `planning.py`, `orchestration.py`, profile and planner/implementer/reviewer roles; **new** workflow-policy schema/test. Separate responsibilities from model-call count; choose compact/decomposed profiles without bypassing grants/review. | Low-risk overhead drops in paired trials; high-risk obligations remain. |
| 11 | M2 R11 — Sol; Luna import evidence | `core/inputs.py`, `symbols.py`, `project.py`, `context.py`, `cli.py`; **new** `dependencies.py`, dependency schema/test. Bound traversal and propose dependencies with provenance; expansion uses new manifest lineage/authority. | Denied paths stay unread; dynamic/unsupported dependencies remain explicit unknowns. |
| 12 | M2 R13 — Sol design; Luna fixture assembly | `core/evaluation.py`, `candidates.py`, benchmark manifest/template; **new** `benchmarks/tasks/`, `scripts/run_benchmark.py`, benchmark-run schema/accounting test. Freeze paired arms and splits; aggregate failures and all attempts into task episodes. | Missing/duplicated/contaminated pairs rejected; run a pilot before a large matrix. |
| 13 | M3 R15 — Sol | `core/candidates.py`, `routing.py`, `providers/account_status.py`, `providers/codex_subscription.py`, `provider_lifecycle.py`, qualification resources/docs; **new** qualification v2 schema/test. Separate transport, envelope/recovery and empirical task quality; exact model/effort/configuration pins and selective invalidation. | Transport success cannot promote coding quality; unchanged valid evidence reuse cannot widen coverage. |
| 14 | M3 R14 — Sol; Astra only unresolved policy decision | `core/routing.py`, `dispatch.py` (`effort_for`), `orchestration.py`, `budgeting.py`, default profile; **new** routing-policy schema/test. Persist item complexity/uncertainty; filter eligibility first, then use measured outcome cost with conservative sparse-data fallback. | Qualified slices only; no forced cheap-first; review budget preserved; admitted identity immutable. |
| 15 | M4 R12 — Sol | `core/planning.py`, `milestones.py`, `orchestration.py`, `review.py`, `acceptance.py`, `budgeting.py`; **new** partition/integration review schemas/test. Freeze interfaces; partition at one snapshot and require integration coverage. | Cross-file defects, missing partitions and stale reviews block acceptance. |
| 16 | M4 R16 — Sol | `core/runtime.py`, `planning.py`, `acceptance.py`, `history.py`, `cli.py`; state/compatibility resources if needed; **new** no-change schema/test. Add distinct VERIFIED_NO_CHANGE with current evidence; audit every terminal consumer. | Already-correct task can finish; untested or mutation-required tasks cannot evade obligations. |
| 17 | M4 R19 — Sol; Luna evidence formatting | `core/history.py`, `context.py`, `symbols.py`, researcher/onboarding resources; **new** history relevance test. Rank bounded fresh source-linked facts with symptom/cause/remedy/verification/invalidation fields. | Stale/cross-project/unselected content excluded; history cannot grant authority. |
| 18 | M4 R17 — Sol design; Luna verified reporting | `scripts/build_release.py`, `verify_distribution.py`, `source_tree_hash.py`, status/validation/requirement audit docs, `pyproject.toml`, `core/__init__.py`; **new** evidence-manifest script/schema. Link exact source/runtime/resources/tests/packages/coverage and preserve rollback pins. | Unrelated-directory installed import and stale-evidence checks; license disposition explicit. Apply this discipline at earlier releases too. |
| 19 | M5 R18 — Sol analysis; Luna results extraction | Mark 2 README/quickstart/compatibility, repository docs README/QUICKSTART_MAC/nexus-stability, roadmap statuses; **new** dated benchmark results. Run frozen matched held-out tasks; compare quality, false acceptance, total effort and intervention with uncertainty. | Promote only the demonstrated task classes. A fixed savings percentage is not assumed. |
| 20 | Conditional R20 — Sol; Terra for relevant visual host tests | `core/hosts/base.py`, `hosts/codex.py`, `hosts/claude_code.py`, `workers/base.py`, `workers/docker.py`, `symbols.py`, `verification.py`, compatibility docs; new adapters only for observed demand. Add language/runner/environment support one boundary at a time. | Installed cross-repository tests, platform cancellation and real dependency/test discovery evidence. |

No row instructs an implementer to resolve unknown design choices silently. The planner freezes precise interfaces, storage, schema compatibility and file allowlists before dispatch. The full table is a roadmap; the launch message executes steps 1–4 and returns the next concrete mission.

## Review and operating limits

Use a separate Sol review context with the actual diff, requirements, source and raw checks. Author explanations follow inspection. One correction wave is allowed; unresolved findings remain blockers. Keep original-intent alignment separate from compilation/test success. Astra is an exceptional read-only advisor, not an owner of approval authority.

There was no new live-provider test, runtime implementation, model migration or qualification in this review. The older audit's successful tests remain dated evidence. Revalidate the candidate after implementation. The source tree contains substantial existing dirty/untracked work, so preserving exact source identity and avoiding unrelated changes remain essential.
