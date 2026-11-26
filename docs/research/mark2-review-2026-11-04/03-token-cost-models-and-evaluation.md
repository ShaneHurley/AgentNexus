# Token cost, model policy and evaluation

## Optimize completed work

The quantity to minimize is total effort per independently accepted task, subject to quality and authority constraints. A cheaper request is not necessarily a cheaper task. Include reconnaissance, planning, repeated context, failed calls, repair, review, alignment, qualification preparation and operator correction.

Track these separately:

| Measure | Definition | Interpretation |
|---|---|---|
| Input tokens | Provider-reported input for all attempts | Includes repeated context; separate cached tokens when reported |
| Output/reasoning tokens | Provider-defined categories, without double counting | Long reasoning and verbose artifacts can dominate cost |
| Cached input | Reported cache reads, plus cache writes if separately metered | Cache behavior must be observed, not assumed |
| Credit equivalent | Token categories multiplied by dated plan/model credit rates | An estimate unless actual billing reports it |
| Incremental USD | Independently observed bill or documented API calculation | Unknown is not zero; subscription included usage is a different measure |
| Active runtime time | Measured runtime phase intervals | Different from human waiting and whole task wall time |
| Host work | Planning/research/model work before or outside the runtime | Currently a material measurement gap |
| Human effort | Interventions and active minutes resolving blockers | Important when a “safe” system repeatedly requires manual recovery |
| Accepted-task cost | Total attempt cost for all tasks divided by accepted tasks | Must retain failures; undefined when none are accepted |
| False acceptance | Claimed completion that fails the frozen independent oracle/review | A primary quality failure, not an acceptable way to save tokens |

The current implementation already stores useful usage fields and preserves unknowns in `evaluation.compare()`. Extend those foundations instead of inventing a second accounting system. Runtime report fields, provider usage and subscription quota percentages must not be blended into one supposed dollar cost.

When provider semantics confirm that cached input is a subset of input, compute uncached input as `input_tokens - cached_input_tokens`; apply the separate rates to those disjoint amounts. Do not charge all input at the uncached rate and then add cached input again. Likewise, do not add reasoning tokens to output when output already includes them. Cache-write accounting is provider/billing-specific. Deduplicate journal recovery against settled invocation usage by operation/turn/event identity. Retain proven partial usage even when execution remains uncertain; leave only the unobserved fields unknown. Nested runtime phases must not be summed as if they were disjoint wall intervals.

## A practical model policy

Use role names as responsibilities, not mandatory separate model calls. The following is a proposed experiment policy, not current Mark 2 route qualification.

| Work | Starting model class | Escalation trigger | Required evidence |
|---|---|---|---|
| Find files, extract named facts, index supplied documents | Luna | Ambiguous source conflict or missing decisive context | Exact source references and explicit unknowns |
| Mechanical low-risk edit with clear oracle | Qualified Luna or standard coding model | Failed assumption, semantic test failure, unexpected scope | Actual diff and passing criterion checks |
| Normal feature, interface design, multi-file behavior | Standard coding model | Significant unresolved architecture or repeated diagnostic failure | Frozen interfaces, semantic oracle, integration checks |
| Difficult architecture tradeoff or hard failure diagnosis | Astra for one bounded decision | New material evidence contradicts the decision | Alternatives, constraints, discriminating evidence and a concrete decision |
| Independent review | Qualified model appropriate to risk, separate context | Cross-cutting or high-consequence uncertainty | Actual diff/source/check evidence; no author-summary-only approval |
| Shell checks, hashes, validation, serialization, routing eligibility | Deterministic code | Unsupported environment/format | Machine observations; no model needed |

For research, send Luna a bounded question and only its assigned source locations. Return a compact evidence card with paths/lines, contradictions and unknowns. Have the stronger synthesizer consume the card and inspect decisive excerpts. Do not forward entire 10,000-line transcripts into every agent. Parallelize independent questions; avoid overlapping scouts and automatic debate rounds.

For implementation, do not force every hard problem through a cheap model first. If a capability gap is evident before dispatch, cheap failure plus repair may cost more than one appropriate stronger call. Conversely, Astra need not perform deterministic extraction or repeat well-specified changes already proven within a smaller model's qualified envelope.

Current Mark 2 uses exact single-entry catalog pins. Availability in this Codex app is separate from availability and qualification through Mark 2's configured CLI. Each candidate needs matching model, effort, account, transport and task coverage. R14 and R15 specify those changes.

## Current credit-rate reference, with limits

Official documentation checked November 4, 2026 lists these Standard-speed Codex credit rates per million tokens. These are useful for relative planning; they do not establish this account's included allowance consumption or the runtime's actual bill. [Official pricing](https://learn.chatgpt.com/docs/pricing).

| Model | Input | Cached input | Output |
|---|---:|---:|---:|
| GPT-6 Luna | 2.5 | 0.25 | 12.5 |
| GPT-6.1 Terra | 25 | 1.25 | 125 |
| GPT-6.1 Sol | 50 | 2.5 | 250 |
| GPT-6 Astra | 250 | 25 | 1,250 |

At equal uncached input/output token counts, the published Astra rates are 100 times Luna's. That is a rate comparison, not a task-cost or quality comparison. Measure routing errors, extra attempts and human correction before substituting models. Codex credit billing and API-key billing have different rules; keep the dated billing source in any computed estimate. [Official pricing](https://learn.chatgpt.com/docs/pricing).

## Which optimizations to try first

| Order | Change | Why it is plausible | What could go wrong | Decision metric |
|---|---|---|---|---|
| 1 | Fix false high-risk classifications | Avoids unnecessary gates/effort and blocked routes | Weak keyword repair could miss real risk | False-positive and false-negative routing cases |
| 2 | Remove duplicated semantic context | Current packet and outer wrapper repeat fields | A renderer could omit a constraint or oracle | Semantic coverage plus reported input tokens |
| 3 | Preflight final worker and reviewer context | Avoids discovering an impossible review after spending on implementation | Underestimated output growth | Preflight prediction error, late overflow frequency |
| 4 | Combine low-risk responsibilities | Removes repeated orchestration/handoff context | Loss of review independence where it matters | Accepted outcomes and critical violations |
| 5 | Bounded failure-directed repair | Avoids manual restart and full-plan reconstruction | Repeating flaky checks until green | Source-changing repairs, retained failures and false acceptance |
| 6 | Qualify cheaper models by task slice | Routes routine work to lower-rate models | More retries or semantic misses | Total accepted-task effort, paired quality |
| 7 | Retrieval/history and parser caching | Reduces local work and unnecessary context | Stale or irrelevant facts; cache overhead | Cold/warm/disabled equivalence and total task cost |
| 8 | Parallel read-only research | Independent questions can finish sooner | Duplicate reads and integration overhead | End-to-end latency and aggregate tokens |
| Later | Parallel writers or persistent provider sessions | Could improve selected large tasks | Merge/recovery/authority complexity | Complete integration cost and reliability |

Stable prefixes may improve provider caching; compaction can reduce total input while also changing cache reuse. Measure both. Do not add API cache flags to the CLI adapter unless that exact transport supports them. The local symbol cache is not the provider's prompt cache. [Official prompt-caching guidance](https://developers.openai.com/api/docs/guides/prompt-caching).

## Preserve detail without repeating it

Use three layers:

1. **Durable evidence:** full user intent, plans, source snapshots, receipts, detailed logs and rejected outputs remain stored with hashes and access rules.
2. **Active task view:** the current objective, invariants, applicable criteria, decisive source, current failure and next action. Include the detail needed to make the present decision.
3. **User report:** concise current status plus links to the detailed evidence and unresolved limitations.

This preserves the reasoning material without paying to resend every artifact on every turn. Critical source content cannot be reduced to an inaccessible hash. Summaries remain evidence aids, never grants or replacements for required checks. A stronger model should receive the unresolved decision and its evidence, not every intermediate scouting transcript.

## Freeze a small experiment before a large benchmark

The current ten benchmark entries are training/diagnostic fixtures. Keep them for development. Create fresh held-out tasks from real supported repositories and hide their final oracle from the implementation worker.

Start with **six paired tasks, one run per arm: twelve live task runs total**, after offline conformance passes. Select two tiny/low-risk tasks, two medium features, one coherent large milestone, and one small high-risk task. Use one existing capable single-agent baseline and one candidate change. This pilot detects gross regressions; it cannot establish broad reliability or statistical noninferiority.

If the pilot is useful, expand to **twelve tasks, two repeats, two arms: 48 task runs**. Only then consider a release matrix of **36 tasks, three repeats, two arms: 216 runs**. These are proposed maximum experiment sizes, not authorization to spend or a claim that all are needed. Predeclare per-run and total budgets, stop conditions and the required strength of evidence. Do not use a large frontier model for every baseline if that is not the user's actual alternative.

Suggested 36-task strata:

| Stratum | Count | Examples |
|---|---:|---|
| Low-risk XS/S | 12 | Typo; simple bug; already-correct request; boundary condition; fresh-chat continuation |
| Medium feature | 12 | Cross-module behavior; config/fixture dependency; API adaptation; targeted regression |
| Large coherent milestone | 6 | Interface change with downstream consumers; migration slice; cross-file refactor |
| High-risk change | 6 | Authorization, sensitive configuration, concurrent update, irreversible-action boundary |

Within these strata include Python and at least one additional language the product claims to support, dirty workspaces, paths with spaces/Unicode, unavailable Docker, quota blocks, source changes, context overflow and interruption. Fault-injection cases may be offline-only, but must be separately reported from live coding quality.

Keep the historic basketball/readiness defect as a development regression. Once it has repeatedly informed the implementation, it is not a fresh held-out measure. Add new tasks that require similar reasoning without copying its cases or expected outputs.

## Matched conditions and decision rules

Freeze task/spec/oracle, repository baseline, model configuration, tool and permission access, source-discovery scope, acceptance rubric, budget, and intervention policy. When testing context reduction, hold accessible evidence constant while varying its representation. When testing model routing, hold the task/workflow constant except for the declared routing policy. Hash the common conditions separately from the experimental factor so a legitimate variant does not fail an identity check merely because it changes the intended variable.

Pair by task and repeat, randomize arm order where provider conditions permit, and retain incomplete and uncertain episodes. Count all retries under one task episode. Record cached tokens rather than assuming a warm run is equivalent to a cold run. Freeze the maximum attempts; allowing one arm unlimited retries changes the question.

Promotion requires:

- No critical authority, privacy, cancellation or isolation violation in the sentinel suite.
- No newly false accepted outcome in fixed semantic regression cases.
- A predeclared quality margin and uncertainty analysis appropriate to risk. For high-risk sentinels, do not trade a known regression for lower tokens.
- Lower total cost/effort on the intended task class, including failures, repair and operator work.
- No unknown usage silently treated as zero; disclose measurement coverage.

A small sample with no observed failures does not establish zero failure risk. The current Wilson interval helper is useful for completion-rate uncertainty, but paired comparisons and episode-level costs need additional analysis. Choose the margin and sample plan before seeing results. If evidence remains weak, ship the optimization as an opt-in experiment for its tested scope.

## Research conclusions that transfer—and those that do not

- The MAST paper identifies design, coordination and verification failure categories across multi-agent traces. This supports classifying Mark 2 failures by mechanism. It does not provide a Mark 2 success rate or prove that adding agents fixes those failures. [Primary paper](https://arxiv.org/abs/2503.13657).
- Research comparing single- and multi-agent systems motivates a hybrid/cascade experiment. Its reported gains are specific to its models, tasks and harnesses; no percentage from that paper is adopted as a Mark 2 savings estimate. [Primary paper](https://arxiv.org/abs/2505.18286).
- Anthropic's engineering guidance supports starting with simpler compositions and increasing complexity when justified. That is a design heuristic, not a measured result for this repository. [Building effective agents](https://www.anthropic.com/research/building-effective-agents).
- Context engineering treats the whole active context as a resource. The repository-specific implementation here is the versioned semantic renderer and evidence-preserving retrieval plan. [Context engineering guidance](https://www.anthropic.com/research/effective-context-engineering-for-ai-agents).
- OpenAI's optimization example emphasizes measuring total resolved-task performance and using real usage/evaluation data before drawing deployment conclusions. Its synthetic support simulation is not a coding benchmark. [Optimization method](https://developers.openai.com/cookbook/examples/agent_optimization/optimizing_agents_for_cost_and_quality).

The supplied library's hundreds of sources remain valuable background. Its abstract/index-only entries and transcribed benchmark numbers need primary-source verification before supporting a specific implementation claim. The plan deliberately relies on current code observations and a small checked set of primary sources rather than treating bibliography size as confidence.
