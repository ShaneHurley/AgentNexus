# Mark 3 adversarial design review

**Decision on 6 December 2026: revise before enabling unattended coding.** Proceed with a verified single-writer pilot and a separately tested recovery path. Defer automatic model selection and concurrent writing until their intended benefits can be measured against the operator's normal workflow.

The strongest part of the proposal is its separation of human intent, execution authority and verification. Its most consequential gap is that a team could satisfy the proposed first sign-off by recovering a test process while the operator still gets worse code, more interruptions, or the wrong branch. The [revised product vision](../architecture/mark3-revised-vision.md) changes both the release sequence and what counts as success.

The [follow-up engineering review](mark3-problem-workouts.md) checks the later PDF, both prototype snapshots and the revised interaction spec. Its remedies are incorporated in the [revised vision](../architecture/mark3-revised-vision.md).

## Scope and confidence

Reviewed the full [engineering roadmap](../plans/2026-12-06-mark3-orchestration.md), [interaction design](../architecture/mark3-interaction-design.md), their treatment of the supplied blueprints and prior reviews, the local runtime boundaries, archived comparison, and deterministic pilot. Three independent Sol passes challenged product fit, runtime correctness, and evaluation. Findings below distinguish observed implementation behavior, design ambiguities, and product hypotheses. A predicted failure is an acceptance case to run in a controlled fixture. It is not a claim that a live host exhibited it.

| Evidence | What was established in this review |
|---|---|
| Source baseline | Inspected the working checkout at commit `211e0521796a`. The working tree includes uncommitted work. The pilot and saved comparison are local untracked material in this checkout. The hash alone cannot reproduce the entire evidence set. |
| Fresh pilot run | Eight of eight deterministic tests passed, including a missed callback, racing resumers and an incorrect edit. These exercise Python fixture workers. [Test source](../../sxMark2/test_pilot.py) |
| Fresh ledger checks | Three selected installed-ledger tests passed in disposable projects: a missing required check, concurrent close/replay conflict, and failed close with corrupt configuration. These are useful existing protections to preserve. [Test source](../../simpleIDE/tests/test_delivery_ledger.py) |
| Archived live comparison | Recomputed from six saved records. Mark 2 and simpleIDE each passed 229 grader cases across three tasks. Total reported tokens were 337,361 and 453,483 respectively. With cached input removed the corresponding totals were 43,345 and 46,443. Two Mark 2 tasks still required review. Both dollar cost and subscription delta are null. No live trial was repeated here. [Records](../../sxMark2/comparison/results.json) · [Method](../../sxMark2/comparison/README.md) |
| Prior team trial | The pasted account reports 62 quota points for a team and at least 20 for direct Sol, with other activity on the meter. The actual attributable ratio is unknown. The arithmetic upper bound of 3.1 assumes clean attribution and cannot establish savings on that account. |
| Limits | No production daemon, live provider cancellation, real host isolation, multi-store recovery, or actual Git publication race was qualified in this review. All proposed release gates below remain prospective. |

**Severity.** A blocker prevents a particular capability from shipping. A high finding can invalidate a claimed result or an investment decision. A medium finding can cause repeated friction or misleading evidence. Each finding names the capability it affects so a blocked advanced feature need not delay a safe simpler one.

## Findings by consequence

### R01 · High · The first sign-off can pass without delivering coding value

The final I25 exercise starts after a candidate exists. A verifier can finish correctly, lose its callback, and be recovered while the lead still chooses the wrong implementation, fails to retain a writer's work, or consumes more operator time than a direct session. Conversely, the roadmap places daily use behind several service milestones. Building all of those first delays the earliest evidence about whether the coding product is worthwhile. [Interaction sign-off](../architecture/mark3-interaction-design.md#15-behavioral-acceptance-suite)

**Required change and test.** Pilot one writer plus independent acceptance through an existing governed path while developing detached verification. For the coding pilot, ship a real bounded change the operator would keep. For the runtime pilot, recover one registered governed job. For the background-coding claim, interrupt an actual writer with unfinished work and demonstrate recovery of its candidate, engineering decisions and remaining obligations. Grade these three demonstrations separately.

### R02 · Blocker for human acceptance · Closeout can refer to a different checkout

The interaction design delivers a separate result branch and lets the operator accept its candidate. Current simpleIDE code refuses accepted closure from a linked execution checkout and calculates the code fingerprint from the root where closure runs. Meanwhile, `revision()` includes working files. With unrelated changes in the operator's parent checkout, calling today's close command cannot by itself establish acceptance of the delivered tree. The existing closure checks are doing useful work for a different contract. [Current closure and revision functions](../../simpleIDE/core/sx.py) · [Proposed delivery flow](../architecture/mark3-interaction-design.md#10-verification-review-integration-and-delivery)

**Required change and test.** Add a scheduler-owned disposition path that reads an authenticated delivery ID, immutable base/commit/tree and candidate-bound evidence. Preserve the existing path for legacy tasks. Verify C on a local result branch, change an unrelated file in the parent checkout, accept C, and prove the recorded acceptance names C and preserves the parent's bytes and index. If a newer delivery supersedes C, an old Accept must identify the conflict.

### R03 · Blocker for unattended control · Authority must hold at every supported entry point

The design authenticates the new command interface. The existing bridge also forwards native approvals and can resume through a native path when supervised arguments are absent. The existence of a second path does not prove a live bypass, but it does make front-door checks insufficient to guarantee a scheduler-owned hold. The same issue applies to legacy close, administrative recovery and tool-bearing child sessions. [Bridge dispatch](../../agents/ide/bridge/ide_bridge/daily_coder.py) · [Command contract](../architecture/mark3-interaction-design.md#13-interface-and-record-contracts)

**Required change and test.** Persist ownership at the engine/effect boundary. Build a supported-entry-point matrix covering IDE, CLI, bridge, native resume, approval, cancellation, recovery and closure. For a held owned run, each surface must observe, route through the owner, or reject a conflicting mutation. A caller-supplied display name cannot grant human authority. The same commands must continue working on a legacy-owned fixture.

### R04 · Blocker for the Pause promise · One model turn can contain many effects

The draft already handles a launch winning a race with Pause and a late worker handle following Stop. The remaining ambiguity is the unit of commitment. An opaque host could have one model turn committed and still initiate many internal tool calls. “One active worker may finish” does not tell the operator which additional files, resources or external systems it can affect. In the current Supervisor the root lock can span adapter execution. A UI acknowledgment also has to remain responsive during that call. [Supervisor execution](../../agents/shared/agent-core/agent_core/supervisor.py) · [Existing control design](../architecture/mark3-interaction-design.md#6-start-pause-stop-cancel-and-resume)

**Required change and test.** Qualify each route as individually brokered actions or one bounded opaque session. Show the maximum remaining scope and uncertain consumption. Commit control holds independently of long-running execution. Under a delayed adapter, acknowledge the durable hold before the adapter finishes. Under an opaque writer, show its residual private-workspace authority and prevent any newly committed successor or publication. A route that cannot enforce its advertised boundary is ineligible for that mode.

### R05 · Blocker after restore · A valid database backup can rewind an external effect

The design deduplicates receipts by engine/store/event ID. The existing SessionStore export backs up one SQLite store. Restoring only Supervisor can erase its memory of a paid launch even if the engine is ahead. Restoring the engine alone can put it behind a saved cursor or reuse a sequence number. Both databases can pass integrity checks. No corrupt bytes are required for the two histories to disagree. [Export implementation](../../agents/shared/agent-core/agent_core/sessions.py) · [Relay and recovery](../architecture/mark3-interaction-design.md#8-scheduler-events-ordering-and-recovery)

**Required change and test.** Restore into an explicit recovery hold, fence the old executor, establish a new store incarnation, reconcile history high-water marks, open effects and published refs. Restore each store independently around a job start and a receipt. Require recovered evidence or an explicit history gap, zero blind launches, and no discarded event due to reused sequence numbers. With no external evidence or way to fence an old instance, keep unattended admission disabled.

### R06 · Blocker for automatic publication · The current Git ref cannot prove who moved it

The roadmap says a target equal to the desired ref value can complete publication recovery. Another authorized actor could have selected that commit. Conversely, the scheduler could have moved the ref and a later operator could have moved it back before recovery. Expected-old-value updates protect the moment of a write. Neither current value establishes publication history or actor identity. [Roadmap publication rule](../plans/2026-12-06-mark3-orchestration.md#8-what-qualifies-a-change-for-delivery)

**Required change and test.** Use a private run-scoped result ref and a protected operation-specific Git-side witness for automatic recovery, or report ambiguous publication and require observation. Keep ref provision, later operator integration, and human acceptance separate. Simulate a matching target established by another client, and a real publication followed by a user ref change. The system must preserve the current target, distinguish attributable publication from mere availability, and avoid repeating a previously committed update.

### R07 · High · “Start on this repository” needs an exact input policy

The documents protect the dirty parent during publication and discuss capturing a worker’s output. Neither fully settles whether an uncommitted user edit, staged version, local dependency or untracked fixture becomes the worker’s *starting input* or appears in its delivered branch. This checkout itself has untracked evidence and user edits. A clean worktree can silently reproduce the wrong bug. A blanket snapshot can silently include unrelated work. [Repository fingerprint](../../simpleIDE/core/sx.py) · [Roadmap source inventory](../plans/2026-12-06-mark3-orchestration.md#2-where-the-next-build-starts)

**Required change and test.** Default to a named committed base and detect relevant divergence. Offer an explicit manifest of selected local inputs when required. Distinguish user-provided baseline content from agent-authored changes, and show the relationship to the target. Exercise a differing index and working file, relevant untracked fixture, unrelated edit and private ignored file. Verify baseline, delivered diff, excluded material and parent working state separately.

### R08 · High · A complete check set can still encode the wrong requirement

The design insists on fresh candidate-bound evidence and negative controls. That is necessary. If both planner and check author misinterpret the same ambiguous request, every check can sincerely pass. Repeatedly exposing held-out failures to the writer also turns a final grader into a development feedback channel. A flaky test that finally turns green can resemble a successful repair. [Verification design](../architecture/mark3-interaction-design.md#10-verification-review-integration-and-delivery)

**Required change and test.** Keep a user-facing behavior example and preservation case independent of the implementation plan. Distinguish public development checks, protected release checks, and sequestered evaluation tasks. Record flakiness and all attempts under a declared rerun policy. Seed a plausible change that passes visible checks but breaks an existing caller, an invalid grader that rejects a correct change, and an alternating result on identical inputs. Require the right disposition in each case, including “grader disputed.”

### R09 · High · Unknown spend, unknown execution and retry authority are different

The product must preserve pending exposure, but a coarse “needs reconciliation” state can also prevent the operator from reading an already verified candidate. Current Supervisor recovery explicitly consults known usage for interrupted segments. A per-node retry allowance alone can be multiplied through plan amendment or node replacement. Meanwhile, a shared subscription percentage cannot always be attributed even after an otherwise proven completion. [Supervisor accounting boundary](../../agents/shared/agent-core/agent_core/supervisor.py) · [Budget proposal](../architecture/mark3-interaction-design.md#9-choosing-hosts-models-and-budgets)

**Required change and test.** Record execution certainty, artifact quality, and resource settlement independently. Keep lineage-wide ceilings and remaining unreflected pool exposure. When policy permits, a completed candidate can be inspected and adjudicated while new spending stays held. Test two roots sharing a pool through a reset, a missing meter, a valid receipt and an amendment after a failed attempt. Budget consumption and retry history must survive revision changes.

### R10 · High · “Best agent” has three different scoreboards

The roadmap's independent acceptance rate and the interaction design's delivery-gate attainment can diverge. Correct code might wait for a reviewer. A policy-complete change might be rejected by the operator. A system could apparently improve its results by choosing easier tasks, declining difficult ones or measuring only the runs with complete telemetry. Three historical task pairs cannot select a winning policy. [Roadmap scorecard](../plans/2026-12-06-mark3-orchestration.md#11-how-to-prove-which-route-wins) · [Actual evaluator](../../agents/shared/agent-core/agent_core/evaluation.py)

**Required change and test.** Record externally judged task correctness, governed readiness and operator keep/reject separately. Pre-enroll tasks, report pending/aborted/abstained outcomes, report operator minutes and unfinished delivery times, and declare an observation window. Blind quality assessors to the route. Include compatibility, scope fidelity, maintainability and post-delivery rework. Apply these metrics to a good patch awaiting review, a fully checked rejected patch, and a zero-delivery cohort.

### R11 · High · Shadow routing lacks the missing counterfactual

A route explanation can prove eligibility. It cannot reveal how an unused writer, different model or absent scout would have performed. A comparison that changes model, effort, host and team structure together identifies only the whole bundle. Simulated recovery also cannot measure actual operator minutes saved. [Comparison arms](../plans/2026-12-06-mark3-orchestration.md#11-how-to-prove-which-route-wins)

**Required change and test.** Compare equal-model/equal-effort direct and governed execution first. Then toggle one delegation pattern with fixed resources. Separately compare the full adaptive policy with the strongest normal direct workflow on a prospectively selected cohort. Use both uninterrupted and controlled-interruption pairs. Predeclare quality tolerance, minimum material gain, budget and decision rule. Keep an optional route in shadow when evidence is inconclusive. Preserve current resolver floors for every route to which they apply. [Qualification implementation](../../agents/shared/agent-core/agent_core/model_resolver.py)

### R12 · Medium · Task size is descriptive, while the code needs a decision procedure

XS can include generated help, but regeneration could touch an unowned file. A two-file change may alter one shared schema. An L performance complaint may have a small fix after diagnosis. The existing size table recognizes most of these cases without stating what wins when dimensions disagree. [Sizing](../architecture/mark3-interaction-design.md#4-how-task-level-changes-the-interaction)

**Required change and test.** Apply intent and authority first, risk and mandatory evidence second, unresolved facts third, then independence and expected benefit. Reassess before expanding effects. Show the reason and next obligation in the UI. Compare two one-line edits with very different risks, a bulk mechanical edit, a generated out-of-scope change and an uncertain read-only investigation.

### R13 · Medium · Control language and setup can overburden routine work

The command model supports queueing, but a literal Submit → Start → approve implementation sequence for a typo makes the operator manage the runtime. The prose also treats “Stop now” as a command without describing how to distinguish a control from a quoted error message or which run to stop when several are visible. [Intake](../architecture/mark3-interaction-design.md#3-intake-clarification-and-steering) · [CLI example](../architecture/mark3-interaction-design.md#one-operator-journey-from-the-cli)

**Required change and test.** Under a valid standing grant, one explicit “fix this now” can submit and start using one logical request. Preserve queue-only submission. Bind actionable controls to the active run or an explicit selection. A quoted string stays task data. If the run is ambiguous, offer an immediately actionable selection with run IDs. Test first-time setup, an authorized XS request, an ambiguous stop and a lost acknowledgment. Count manual decisions and elapsed operator time.

### R14 · Medium · Research, reviews and interrupted work need useful partial outcomes

The prior design supports evidence artifacts and scout returns. The evaluation corpus and recovery demonstration primarily cover code and verification. A source-dependent research task can end honestly with conflicting or unavailable evidence. An interrupted writer can return a useful partial candidate without meeting delivery criteria. These outcomes deserve a stable product path. [Worker handoffs](../architecture/mark3-interaction-design.md#7-how-the-lead-and-workers-interact)

**Required change and test.** Preserve existing research-orchestrator ownership, add a claim/source/limitation contract, and evaluate research separately. Provide inspectable partial candidate, completed criteria, last trustworthy observation, and a costed continuation choice at a hard limit. Test contradictory sources, stale sources, unavailable evidence and an exhausted repair budget.

## What survives the review

Keep one accountable writer by default, the existing bridge and PolicyGateway for governed work, frozen plan and candidate identities, independence where required, isolated evidence collection, and deterministic waits. Retain the original I01–I25 cases as a regression catalog. In particular, lost callbacks, concurrent resume, pause before/after launch commitment and stale approvals are real design constraints.

One overlooked reuse opportunity is the existing administrative replay for isolated verification. It conserves the uncertain original record and obtains evidence from a separately identified replacement run under specific predicates. Inspect it before adding new reconciliation code. In product status, distinguish **original result recovered** from **replacement verification executed**. Neither event implies that an unknown model call was safe to repeat. [Existing recovery implementation](../../agents/ide/bridge/ide_bridge/verification_recovery.py)

## Disposition

Proceed with the coding-quality pilot and fake-adapter recovery work. Resolve R02–R04 before claiming unattended control or trustworthy human acceptance. Resolve R05 before resuming autonomous work from restored state. Resolve R06 before claiming automatic publication recovery. R07–R09 gate the affected input, verification and cost capabilities. R10–R14 determine what may be advertised or promoted by task class. The revised vision assigns each finding a delivery gate and provides a fallback when qualification fails.
