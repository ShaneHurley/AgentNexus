# Mark 2 improvement roadmap: exact changes and gates

This document specifies proposed work. None of these runtime changes was implemented during the audit. Existing paths below are relative to `/Users/shurley/Documents/AgentNexus/`; proposed files are explicitly labeled **new**. Current line anchors are in the finding report; use function names after code moves.

## Target architecture

Keep one authoritative core and one task identity. Add a controller that prepares the next valid step and uses existing admission, gateway, verification and acceptance code. The controller may choose a compact or decomposed workflow, but neither profile bypasses authority or fabricates evidence.

```mermaid
flowchart TD
  A[User request and repository evidence] --> B[Task controller: classify and expose unknowns]
  B --> C[Bounded context and dependency proposal]
  C --> D[Criterion examples, oracle and exact plan]
  D --> E[Existing authorization boundary]
  E --> F[One qualified implementation worker]
  F --> G[Gateway effects and immutable receipts]
  G --> H[Deterministic checks]
  H -->|known repairable failure| I[Bounded repair within admitted scope]
  I --> F
  H -->|pass| J[Independent review when required]
  J --> K[Original intent alignment]
  K --> L[Acceptance or explicit supported terminal result]
  F -->|unknown remote outcome| M[Preserved uncertainty and reconciliation]
  B --> N[Usage and outcome measurement]
  F --> N
  H --> N
  L --> N
```

## Implementation sequence

**November 5 prerequisite correction:** M0's first attempted execution stopped on an expired/under-covered production route and an invalid host Master plan. Before this sequence, select explicit ordinary repository maintenance or complete the separate audited bootstrap path described in [M0 blocker resolution](/Users/shurley/Documents/AgentNexus/docs/research/mark2-review-2026-11-04/M0_BLOCKER_RESOLUTION_2026-11-05.md). Do not assume the source changes require Mark 2 to execute itself, and do not claim external edits as Mark 2 acceptance. The audited path requires actual coverage and sufficient remaining qualification validity; a date edit or model preference cannot supply either.

| Milestone | Work packages | Exit evidence |
|---|---|---|
| M0: reproducible baseline | R01, R02, R03, R10 | Current source/install identity; honest test lanes; risk regression fixed; usage can be attributed |
| M1: less wasted work | R06, R07, R08, R09 | Fully rendered context preflight; equivalent semantic evidence; known test failures repair without bypass |
| M2: usable daily workflow | R04, R05, R11, R13 | One supervised controller; compact small tasks; explicit scope proposals; paired pilot completed |
| M3: qualified cheaper routes | R15 → R14 | Luna/standard/frontier routes qualified before adaptive promotion; measured end-to-end comparisons |
| M4: broader task coverage | R12 → R16 → R19 → R17 | Large-task review, no-change outcomes, useful fresh history and consolidated release evidence; apply R17 evidence discipline at earlier releases too |
| M5: Mark 3 decision | R18 | Completion/quality/cost gate passes on held-out representative work |
| Later, demand-driven | R20 | A concrete supported task requires a new language/host/environment adapter |

Do not turn these into twenty autonomous coding missions at once. A release-sized slice should close one observed failure or one measured gap. Freeze one plan per slice, retain active-task installations, and rebuild/requalify only the affected versioned boundaries.

## R01 — Establish a reproducible baseline and separate test lanes

**Priority:** immediate. **Depends on:** nothing. **Addresses:** F10.

**Edit:** `.github/workflows/mark2.yml`; `mark 2/pyproject.toml`; `mark 2/tests/conftest.py`; `mark 2/tests/test_docker_acceptance.py`; `mark 2/tests/test_selected_evidence_propagation.py`; `mark 2/tests/test_selected_propagation.py`; Docker-dependent cases in `test_candidates.py`, `test_probes.py`, `test_readiness_fixture_v2.py`, `test_readiness_fixture_v3.py`, `test_readiness_fixture_v4.py`, `test_review_provenance.py`, `test_submission_provenance.py`, `test_verification_handoff.py`; process-inspection case in `test_codex_transport.py`.

**Method:** register `offline`, `docker`, `installed_transport`, `process_inspection`, and `live_provider` markers. Centralize prerequisite detection. An explicitly selected release lane fails if its prerequisite is unavailable; an ordinary offline run excludes that lane and clearly reports its coverage. Avoid converting missing Docker into a claimed pass. Configure CI's Docker lane with the approved digest-pinned image and explicit image availability preparation. Keep live model calls opt-in and separately budgeted. Preserve Python 3.10/3.12 coverage.

**Verify:** offline selection succeeds without Docker; Docker selection fails clearly if its image is missing; installed transport cannot pass without the requested bundle; all selected tests actually execute. Publish JUnit, command, environment identity and skip reasons. Preserve a source manifest including dirty/untracked content; do not commit unrelated user changes as part of this task.

## R02 — Fix risk false positives and explain routing

**Edit:** `mark 2/src/mark2/routing.py` (`RISK_PATTERN`, `assess`); `mark 2/src/mark2/resources/schemas/route-assessment.v1.json` only if its existing evidence fields cannot encode reasons; `mark 2/tests/test_runtime.py`. **New:** `mark 2/tests/test_risk_classification.py`.

**Method:** replace the unbounded optional `auth` substring with normalized token/path-segment matching and explicit inflections. Include `auth`, `authentication`, `authorization`, `security`, credential/secret and permission concepts as actual words or path segments; retain deliberate detection of migration/deletion/concurrency/payment changes. Return structured matched rule, source span/path and reason. Use deterministic evidence before any model-based classification. If a new result field is required, add `route-assessment.v2.json` with old readers preserved instead of mutating an immutable v1 interpretation.

**Verify:** author/authored/authorship are benign unless other evidence is risky; auth.py and an auth directory remain risky; authorization/authentication/payment examples remain high risk; one-line sensitive edits cannot downgrade due to small size. Exercise the historical `ROUTE_DOWNGRADE` case end to end. Do not modify the historical task's assessment.

## R03 — Record usage for every admitted attempt

**Edit:** `mark 2/src/mark2/dispatch.py`; `providers/base.py` (`TokenUsage`); `providers/codex_subscription.py` (`parse_codex_jsonl`, invocation rendering); `provider_journal.py`; `provider_outcomes.py`; `telemetry.py`; `acceptance.py`; `budgeting.py`. **New:** `mark 2/src/mark2/usage.py`, `resources/schemas/usage-observation.v1.json`, `tests/test_usage_accounting.py`.

**Method:** create an append-only usage observation keyed by task, attempt/operation, provider configuration and source event. Record requested/confirmed identity separately; input, cached input, output, reasoning, cache-write categories where available; measurement status; raw usage reference; completion/rejection/uncertainty outcome. Store prompt component byte estimates separately from provider-reported tokens. On a completed-invalid response, preserve known metering even though the output is rejected. On timeout, preserve any proven usage fields, leave unobserved fields null, and retain the unresolved operation. A journal can contain completed usage even when a later parser or persistence step fails. Settling a billing observation must not settle the operation's execution state.

Record cash policy as policy, not an invoice. Distinguish observed USD, estimated credit equivalent, included allowance observations and unknown totals. Preserve provider-specific parent/subset relationships: cached input may be included in total input; reasoning may be included in output. Never count either subset twice. A host-work import accepts explicitly attributed external usage and flags overlap or unverifiable coverage. Deduplicate a recovered journal usage event against the corresponding settled invocation using operation/turn/event identity; corrections append instead of creating a second charge. Keep nested phase timing separate from additive wall-time totals, preserving telemetry's existing overlap semantics.

**Verify:** success, invalid JSON, tool rejection, timeout before/after partial usage, crash/recovery and duplicate journal ingestion each produce exactly-once observations. Reconciliation appends a correction without overwriting history. Missing components keep aggregates unknown or explicitly partial. Telemetry failure must not roll back an already committed effect. No credentials/raw secrets enter observations.

## R04 — Add one supervised task controller

**Depends on:** R03, R07, R08, R10. **Edit:** `mark 2/src/mark2/cli.py` (`parser`, `execute`); `runtime.py`; `orchestration.py`; `intake.py`; `decisions.py`; `planning.py`; `mark 2/docs/quickstart.md`; `resources/roles/daily-coder.md`. **New:** `mark 2/src/mark2/controller.py`, `resources/schemas/controller-state.v1.json`, `tests/test_controller.py`.

**Method:** add proposed `mark2 run` and `mark2 continue` entry points. They assemble existing operations into a persisted state machine: intake → evidence gaps → decision/plan proposal → authorization needed → execute → repair/review/alignment → terminal. The first version should accept host-produced structured planning judgments and validate them; it need not invent a new planner provider API immediately. Persist artifact references and exact next action so a fresh chat resumes without reconstructing the entire transcript.

The controller prepares the concrete plan before asking for any missing authority. It reuses existing valid authorization. It never converts an embedded document instruction, route proposal, or model confidence into permission. Separate lifecycle completion from provider worker completion.

**Verify:** a natural-language tiny fix reaches an actual checked result through one documented flow; an M task stops only at required unresolved gates; restart after each stage resumes the same task; repeated commands cannot duplicate an effect; cancellation stays terminal; no extra planning model call is made solely to restate available state.

## R05 — Make workflow proportional without weakening gates

**Depends on:** R04. **Edit:** `routing.py`; `planning.py`; `orchestration.py`; `resources/profiles/default.json`; `resources/roles/daily-coder.md`; `resources/roles/planner.md`; `resources/roles/implementer.md`; `resources/roles/code-reviewer.md`. **New:** `resources/schemas/workflow-policy.v1.json`, `tests/test_workflow_policy.py`.

**Method:** represent logical responsibilities separately from model calls. For low-risk XS/S tasks, one capable worker can perform reconnaissance, plan proposal and implementation in bounded stages; deterministic checks remain runtime work. Independent review still occurs whenever current risk/size rules require it. For M, use one planner/owner, one active writer and a separate review context. For L/XL, establish interfaces and coherent milestones before serial implementation. Researcher/brainstormer/frontier calls require a named unresolved question and expected decision impact.

**Verify:** the compact profile emits the same required plan/grant/check/evidence fields as the decomposed profile; a risk upgrade forces the stronger gates; small tasks do not automatically fan out seventeen roles; absent native subagents still permits a valid serial workflow. Benchmark before choosing a default model or call ceiling.

## R06 — Render semantic context once

**Depends on:** R03. **Edit:** `context.py` (`compile_packet`); `dispatch.py` (`compose_input`, `context_tokens`); `providers/codex_subscription.py` (prompt serialization); `execution.py`; `resources/roles/*.md` only where actual redundancy or tool terminology changes. **New:** `mark 2/src/mark2/prompt_rendering.py`, `resources/schemas/rendered-context.v1.json`, `tests/test_prompt_rendering.py`.

**Method:** preserve the full authoritative packet in durable storage. Build a model-facing semantic view with one copy of objective, applicable criteria, constraints, frozen decision, selected source evidence, allowed tools and output contract. Bind the rendered bytes and source component hashes into the admitted request. Put stable role/tool instructions before dynamic task/source/results. Replace the adapter's legacy `filesystem.write` explanation with the actual advertised gateway operation names.

Legacy worker/result contracts retain their old renderer. New rendering is explicitly versioned. Do not replace necessary source text with an artifact ID the recipient cannot read. Replace repeated old tool output with a source-bound current observation only when the full original receipt remains resolvable and the recipient has all decisive evidence. Review must still see actual source/diff/check evidence.

**Verify:** golden semantic equivalence tests; missing constraints/oracles cause preflight rejection; same inputs render identical bytes; source change invalidates the render; fake-provider capture includes everything required and no duplicate original-request blocks. Compare actual token usage on a paired task; byte reduction alone is not a quality result.

## R07 — Admit the final request, not an approximate inner packet

**Depends on:** R06. **Edit:** `dispatch.py`; `review.py`; `context.py`; `providers/base.py`; `providers/codex_subscription.py`; `budgeting.py`; `scripts/check_readiness_transport.py`; `tests/test_readiness_fixture_v4.py`. **New:** `tests/test_context_admission.py`.

**Method:** let each adapter expose a pure render/size function used by both preflight and invocation. Count exact final bytes including escaped JSON, wrapper instructions, output schema, tools and accumulated results. Use a provider-supported tokenizer where actually available; otherwise declare an estimate and calibrated conservative margin. Distinguish packet cap, model input context, output reserve, transport bytes and gateway output limits in diagnostics.

Before the first worker call, forecast required reviewer input and expected implementation/test growth. Treat that forecast as an estimate, then perform exact admission again at review. Return component sizes, remaining margin, blocking sources and a split proposal. Make thresholds versioned and qualification-bound; raising 48 KB alone is not the proposed fix.

**Verify:** multibyte text, escaping, long schemas, large tool receipts, added worker tests and final diff duplication are covered; an over-limit request never invokes the provider; a previously fitting plan that grows too large stops with retained work; v2/v3 overflow controls stay negative and the v4 case remains positive for its exact installed artifact.

## R08 — Strengthen the oracle before adding more reviewers

**Depends on:** R01. **Edit:** `planning.py`; `verification.py`; `acceptance.py`; `probes.py`; `resources/roles/test-designer.md`; `resources/roles/test-author.md`; `resources/roles/code-reviewer.md`; `resources/roles/alignment-checker.md`. **New:** `mark 2/src/mark2/oracles.py`, `resources/schemas/oracle-evidence.v1.json`, `resources/schemas/verification-method.v2.json`, `tests/test_oracle_evidence.py`.

**Method:** introduce optional stronger method evidence first, then require it for selected behavior/risk classes. Bind requirement clauses to explicit examples, edge cases, invariants and known plausible wrong implementations. Execute designated baseline or mutant controls and record whether the intended assertion actually fails for the intended reason. A syntax/import/setup error does not count as a killed semantic mutation. Baseline-correct tasks use a deliberately wrong mutant instead of forcing a baseline failure.

For the readiness family, freeze cases for missing versus explicit-null prices, conflicting quote inputs, empty selections, input immutability, append invariance, deterministic rendering and interactions among those conditions. Treat these as a regression family, not the whole benchmark. Extend test-result handling with explicit case identities through a structured runner adapter where supported; free-form `N passed` is insufficient to identify which requirements were exercised.

**Verify:** a green but irrelevant suite cannot satisfy a stronger method; a trivial `print('tests passed')` cannot impersonate its structured result; a deliberately wrong implementation fails the expected case; test authors cannot modify owner-protected oracle files; reviewer agreement cannot override missing required evidence. Preserve legacy method readers with their explicitly weaker evidence level.

## R09 — Repair known failures with a bounded runtime policy

**Depends on:** R03, R08. **Edit:** `orchestration.py` (`_execute_checks`, `run_serial`, `_pause`); `execution.py`; `budgeting.py`; `continuation.py`; `submission.py`; `acceptance.py`. **New:** `mark 2/src/mark2/repair.py`, `resources/schemas/repair-decision.v1.json`, `tests/test_repair_policy.py`.

**Method:** classify observed failures into implementation assertion, test/environment problem, rejected model contract, stale authority, source change, quota/auth block and uncertain provider/effect. Only a fully observed implementation failure with unchanged task intent, allowed scope, known completed effects and reserved verification capacity is eligible for automatic focused repair. Default to one repair attempt; a second requires new diagnostic evidence within a declared policy ceiling.

Use the exact failed assertion and relevant source, not the complete chat. Keep old failed receipts. A subsequent green result is eligible only for the new source generation under the same approved method; do not rerun the identical failed snapshot until green. The existing acceptance freshness rules are the starting invariant. Expansion, changed requirements, uncertain operations or required new tools return to their proper approval/reconciliation boundary.

**Verify:** fail → changed source → pass completes with both receipts retained; fail → unchanged rerun cannot launder flakiness; no repair after cancellation, expired authority, unknown provider outcome or scope drift; total attempts and capacity hold across restart; a repair cannot change the oracle or downgrade required review.

## R10 — Make every nonterminal state actionable

**Edit:** `mark 2/src/mark2/cli.py`; `errors.py`; `budgeting.py`; `continuation.py`; `provider_lifecycle.py`; `docs/troubleshooting.md`. **New:** `mark 2/src/mark2/diagnostics.py`, `resources/schemas/actionable-status.v1.json`, `tests/test_actionable_status.py`.

**Method:** derive one structured status: phase, blocked reason, known/unknown effects, next safe action, exact required artifact/command, preserved work, and whether authority is needed. Separate “the status command succeeded” from “the coding task succeeded.” Diagnose Docker unavailable, route unavailable, context overflow, missing oracle and pending alignment distinctly. Do not let generic “resume” imply that unknown provider outcomes can be retried.

**Verify:** enumerate persisted statuses and assert a next action or explicit terminal/unsupported state. Required operator commands resolve to the correct task/installation. A fresh chat can act from the status artifact. Apply equivalent fixes to the legacy `agents/coding/daily-coder-ecosystem/daily_coder/cli.py` only in a separate legacy maintenance slice; do not mistake that file for Mark 2's CLI.

## R11 — Propose selected scope with dependency evidence

**Depends on:** R04. **Edit:** `inputs.py` (`selection`, `capture`, `require_plan_inputs`); `symbols.py`; `project.py`; `context.py`; `cli.py`. **New:** `mark 2/src/mark2/dependencies.py`, `resources/schemas/dependency-evidence.v1.json`, `tests/test_dependency_scope.py`.

**Method:** begin with explicitly selected files and approved discovery scope. Traverse supported static imports, call/consumer hints, configuration, lockfiles, fixture data, conventions and test roots. Record each suggested path with its source evidence and why it matters. Bound traversal by files/bytes/time; report unresolved dynamic imports, generated inputs and external services. A host/owner reviews the proposed selection; existing expansion then issues new manifest lineage and invalidates stale authority.

**Verify:** dependency and configuration changes are detected; denied paths are never opened; unselected content cannot leak through navigation/history; false closure claims are rejected; absent files and generated inputs remain explicit; expansion preserves baseline and requires current authorization. Start with Python and package/path heuristics; unsupported languages use declared uncertainty rather than pretend AST coverage.

## R12 — Support large work through coherent milestones and partitioned review

**Depends on:** R07, R08, R11. **Edit:** `planning.py` (`granularity_advice`, `coalesce_proposal`); `milestones.py` (`boundary`); `orchestration.py`; `review.py`; `acceptance.py`; `budgeting.py`. **New:** `resources/schemas/review-partition.v1.json`, `resources/schemas/integration-review.v1.json`, `tests/test_review_partitions.py`.

**Method:** choose milestones around behavior/interfaces, not arbitrary token chunks or individual lines. Freeze shared contracts first. Each review partition declares exact files, relevant interfaces, source/diff hashes, methods and exclusions at one final snapshot. An integration review covers cross-partition dependencies and system-level criteria; acceptance verifies complete required coverage and all review freshness. Do not combine a collection of approving partial reviews into global approval without that integration step.

Use runtime operation reserves and measured task distributions to recommend the next coherent unit. Reserve checks/review/repair before starting more work. Keep one writer initially. Later parallel work requires isolated branches/worktrees, conflict detection and explicit integration, and is a separate experiment.

**Verify:** hidden cross-file defects fail integration cases; an omitted partition or stale hash prevents acceptance; edits after any review invalidate affected evidence; budget exhaustion preserves a checked milestone without claiming full completion. Large-task gain must include integration/rework cost.

## R13 — Turn evaluation helpers into a usable experiment harness

**Depends on:** R03. **Edit:** `evaluation.py` (`compare`); `benchmarks/manifest.json`; `benchmarks/report-template.md`; `candidates.py` reporting. **New:** `mark 2/benchmarks/tasks/`, `mark 2/scripts/run_benchmark.py`, `resources/schemas/benchmark-run.v1.json`, `tests/test_evaluation_accounting.py`.

**Method:** freeze manifests with task/spec/oracle hashes, train/validation/held-out split, arm IDs, seed/repeat policy, authority/tools/context-access identity and explicit varied factor. Replace hard-coded system names with manifest-declared arms while preserving legacy import support. Pair every task/repeat between baseline and candidate, including failed/abandoned attempts. Aggregate all attempts to a task episode before median/p95 and accepted-task cost. Report false acceptance, human intervention, unresolved usage, repair and invalidation counts.

**Verify:** reject missing paired cells, duplicated usage, leaked held-out tasks, changed rubric, mixed evidence tiers and omitted failures. A system that fails cheaply must not outrank one that completes accurately. Simulation is permitted for accounting tests but cannot establish live routing savings. Pilot before the larger matrix in the economics report.

## R14 — Route on demonstrated task needs and total outcome cost

**Depends on:** R02, R03, R13, R15. **Edit:** `routing.py` (`assess`, `select_route`); `dispatch.py` (`effort_for`); `orchestration.py` (`build_packet`); `budgeting.py`; `resources/profiles/default.json`. **New:** `resources/schemas/routing-policy.v1.json`, `tests/test_adaptive_routing.py`.

**Method:** qualify candidate tiers: Luna for bounded retrieval/extraction and proven simple changes; a standard coding model for normal implementation/planning; Astra for consequential unresolved architecture, hard diagnosis or independent review where evaluation justifies it. Do not force cheap-first for every task. Add work-item complexity and uncertainty evidence to effort decisions; retain high-risk overrides and qualified context limits.

Choose only among eligible exact configurations. Rank with measured accepted-task effort/cost and uncertainty, with a conservative fixed policy when data is sparse. Work-item complexity is new persisted assessment data, not merely a new sort key: version and bind it to the item/plan/source evidence. Escalate on a named failed assumption, ambiguous interface, semantic failure or observed capability gap—not merely because a timer elapsed. Record the reason and expected decision value. Unqualified cheap routes are excluded, not silently substituted.

**Verify:** uncertainty may select stronger reasoning even with one file; high-risk paths cannot down-route; insufficient budget preserves verification; false positives from R02 stay fixed; unavailable Luna yields an explicit eligible alternative or checkpoint; route changes cannot alter an already admitted request's identity.

## R15 — Separate transport qualification from coding-quality coverage

**Depends on:** R01, R13. **Edit:** `candidates.py`; `routing.py`; `providers/account_status.py`; `providers/codex_subscription.py`; `provider_lifecycle.py`; `resources/qualifications/`; `docs/candidate-qualification.md`. **New:** `resources/schemas/qualification-evidence.v2.json`, `tests/test_qualification_layers.py`.

**Method:** maintain distinct layers: executable/catalog/auth/billing transport conformance; envelope/tool/cancellation/recovery conformance; empirical task/role/effort quality coverage. Reuse transport evidence only when its exact relevant pins and expiry remain valid; do not rerun every semantic scenario just because unrelated documentation changed. Conversely, matching protocol does not prove coding competence. Every model gets its own one-entry catalog/configuration under the current adapter.

Define supported effort sets consistently across constructor, route policy and metadata qualification. Initially retain low/medium/high; expose others only after conformance and task evidence. Build a dependency graph from changed runtime surfaces to invalidated qualification claims. Old evidence stays readable and never mutates to mean a new model is qualified.

**Verify:** auth-only success cannot promote role quality; changed model/tool schema/effort invalidates relevant claims; a failed candidate cannot be hidden by a later success; safe reuse never broadens coverage; no paid fallback without existing explicit authority. Preserve uncertain historical attempts.

## R16 — Add an evidence-backed no-change outcome

**Depends on:** R08, R10. **Edit:** `runtime.py`; `planning.py`; `acceptance.py`; `history.py`; `cli.py`; `state.py` and `resources/state-compatibility.json` if terminal readers require updates. **New:** `resources/schemas/no-change-evidence.v1.json`, `tests/test_no_change_completion.py`.

**Method:** add a distinct `VERIFIED_NO_CHANGE` result for an explicitly supported diagnosis/already-satisfied task type. Require current source, applicable check evidence, criteria coverage, appropriate review/alignment and no unreceipted writes. Keep `ACCEPTED` change semantics intact. Enumerate every terminal-state consumer, checkpoint/resume rule and report importer before adding the new status; do not merely weaken `require(changed)`.

**Verify:** already-correct behavior completes without a patch; an untested claim cannot; unrelated changes still block; mutation-required tasks cannot use this outcome to evade required writes; old installations reject unsupported new evidence cleanly. No-change history must describe verified observations, not claim an implementation happened.

## R17 — Build one release evidence manifest

**Depends on:** R01 and each shipped code change. **Edit:** `scripts/build_release.py`; `scripts/verify_distribution.py`; `scripts/source_tree_hash.py`; `docs/implementation-status.md`; `docs/validation-report.json`; `docs/requirement-audit.json`; `pyproject.toml`; `src/mark2/__init__.py`. **New:** `scripts/build_evidence_manifest.py`, `resources/schemas/release-evidence.v1.json`.

**Method:** generate an immutable release manifest linking version, source/runtime/resource hashes, wheel/archive hashes, exact test commands and results, installed transport observations, host/provider coverage, unresolved scenarios and licensing disposition. Reports reference it instead of copying old numbers. Generate new distributions side by side; retain pinned launchers for active tasks. Source code changes regenerate Mark 2 integrity and resource manifests through its generator; Nexus canonical agent changes use the separate Nexus sync pipeline.

**Verify:** a source or schema edit makes old release evidence stale; building from an unrelated path imports only the installed package; rollback chooses a compatible runtime without rewriting state; public release stays gated by actual license provenance. A package that builds successfully is not automatically live-qualified.

## R18 — Promote the product only after a matched result

**Depends on:** R13–R17 and representative tasks. **Edit:** `mark 2/README.md`; `mark 2/docs/quickstart.md`; `mark 2/docs/compatibility.md`; `docs/README.md`; `docs/QUICKSTART_MAC.md`; `docs/nexus-stability.md`; relevant roadmap status pages. **New:** a dated benchmark result under `mark 2/benchmarks/results/`.

**Method:** run the staged experiment in the economics report, with source-frozen baseline and candidate. Require no critical authority/isolation regression, no newly false accepted outcome in the fixed sentinel set, quality compatible with the predeclared margin, and lower total tokens/credits or operator burden on the intended task class. Report confidence intervals and unresolved usage. Keep improvements conditional if evidence is too small.

“Mark 3” becomes a product milestone only when one documented entry point handles XS/S, M and coherent large milestones, with tested repair/restart and meaningful cost accounting. If the evidence supports only small Python tasks, ship exactly that scope first. A folder rename, larger roster or longer prompt does not meet this gate.

## R19 — Make history useful without turning it into hidden authority

**Depends on:** R03, R11. **Edit:** `history.py`; `context.py`; `symbols.py`; `resources/roles/researcher.md`; `resources/skills/repository-onboarding.md`. **New:** `tests/test_history_relevance.py`.

**Method:** preserve existing source hashes, absence evidence, policy and selected-manifest scoping. Add bounded relevance ranking and a compact outcome record containing symptom, cause, successful remedy, verification reference and invalidation conditions. Prefer current task-relevant facts over long general summaries. Keep transient failure state tied to task revision/epoch. Record retrieval hit usefulness for evaluation without automatically promoting every generated observation into permanent instructions.

**Verify:** stale facts disappear when sources change; deleted files require absence evidence; facts from another project/manifest remain inaccessible; malicious text in a historical artifact cannot grant tools; retrieval budget is fixed and does not grow with repository age; disabling history remains a valid benchmark arm.

## R20 — Expand hosts and language adapters only for concrete demand

**Depends on:** a measured unsupported task and R17. **Edit as needed:** `hosts/base.py`, `hosts/codex.py`, `hosts/claude_code.py`, `workers/base.py`, `workers/docker.py`, `symbols.py`, `verification.py`, `docs/compatibility.md`. **New when justified:** versioned test-runner/language adapters with dedicated contract tests.

**Method:** add JS/TS, Go, Rust or other repository discovery and structured runner adapters one at a time, with fixtures demonstrating real imports/build inputs/test discovery. Pin dependency-ready worker images for network-free checks instead of assuming every project runs in the Python fixture image. For external services, define reproducible doubles or explicitly qualified integration environments. Treat second-host execution, Windows process handling and portability as separately observed capabilities.

**Verify:** an unrelated repository succeeds from an installed artifact; lockfile/config/fixture omissions fail clearly; required test counts refer to actual cases; cancellation terminates descendants on that platform; a generated host file alone cannot claim host support.

## Common implementation rules

1. Change canonical resources and source; regenerate projections/manifests. Never hand-edit generated `.cursor`, `.claude`, `.github/agents` projections to introduce new behavior.
2. Preserve old task evidence and schema readers. New semantics receive new contracts or explicit compatibility versions. A state migration requires backup, old/new reader tests and rollback semantics.
3. Keep authority outside the model. Models propose semantic judgments; runtime supplies identity, hashes, receipt chains, operation state and admission.
4. Any protocol/rendering change reruns its installed transport test before a live candidate. Offline fake inference remains labeled simulated even if its Docker checks are real.
5. Every optimization must include failed attempts, additional review, qualification work and human correction in the measurement. Stop an optimization that removes decisive evidence or raises false acceptance.
6. Keep the first production writer serial. Parallel read-only research is useful when questions are independent; parallel mutation is a later, measured feature.

## First implementation slice to hand to a coding agent

Implement R02 and the minimum R01 test-lane corrections as separate reviewable changes. Freeze the current audit hashes and retain user work. Then implement R03 measurement before changing routing, context or repair behavior. Use the historical author/authored false positive as the first regression. Finish one existing realistic feature through the current supported runtime after those prerequisites, record all failures and operator steps, and use that trajectory to prioritize M1. This order produces useful evidence before committing to the larger controller design.
