# AgentNexus Mark 3.1 · implementation and operator guide

7 December 2026 · implementation proposal for one operator on macOS · Session 01 is ready to start.

Read this with the [product and interaction contract](../architecture/mark3-revised-vision.md), [findings and release decisions](../reviews/mark3-consultation-review.md), [failure exercises W01–W28](../reviews/mark3-problem-workouts.md) and [current builder handoff](mark3-build-handoff.md). The product contract governs what the operator should experience. This guide governs build order. The original prototypes remain test references. The proposed `mark3` client commands below become available only after implementation. The Antigravity command in the next section works with the installed builder today.

## Start the builder on this Mac

Antigravity is the operator-run engineering tool for implementing Mark 3. Runtime worker qualification is a separate Session 06 decision. Paste this into Terminal or the terminal panel of the IDE. It changes to the checkout containing this guide. The prompt asks for the first slice only.

```sh
cd /Users/shurley/Documents/AgentNexus && \
  /Users/shurley/.local/bin/agy --sandbox --mode=plan --effort=high \
  --settings '{"useG1Credits":false,"toolPermission":"request-review"}' \
  --prompt-interactive 'Read AGENTS.md and docs/plans/mark3-build-guide.md. Start Session 01 only. Inspect the working tree, present the scoped plan for my approval, then implement it, run its offline gate, and record the handoff. Preserve unrelated edits.'
```

The local CLI identified itself as Antigravity 1.5.25. Plan mode opens an interactive conversation. Inspect the proposed files, checks and effects, then approve the implementation in that conversation. A tool permission request may still appear. This invocation requests sandboxing and disables use of G1 credits through the indicated session setting. Actual subscription eligibility, available capacity and containment depend on the account and host. The supplied prompt contains no project data beyond local paths. The builder is the interactive coding session itself. A named built-in agent called `builder` does not appear in the installed agent list. Installing the prototype or starting a managed service is unnecessary for this step. [CLI options](https://antigravity.google/docs/cli/reference/) · [Interaction modes](https://antigravity.google/docs/cli/modes/) · [CLI settings](https://antigravity.google/docs/settings/?app=cli)

For later visits use the same command and replace the last quoted prompt with the following. Choose the next session from the durable handoff. If you recorded the correct Antigravity conversation ID, its `--conversation` option selects that conversation. In a new conversation the handoff and receipts are sufficient.

> Read AGENTS.md, docs/plans/mark3-build-guide.md and docs/plans/mark3-build-handoff.md. Verify the checkout, pending diff and predecessor evidence. Reconcile any unfinished unit before starting the next eligible session. Show the exact session, scope, tests and stop condition for approval. Perform that session and record its outcome and next action.

## What the operator gets

One front door accepts a coding task, investigation, design, review or interrupted job. The operator can use the existing IDE for a small request and choose managed execution when continuity matters. The lead tracks each mandatory clause and its evidence. A route can finish the objective, resolve an unknown, or preserve work until the next authorized action. “Verified complete” requires evidence for every mandatory clause. A missing dependency, unsupported host or exhausted budget remains visible as an open obligation, even in Full Autopilot.

| Example request | What appears first | What the operator can do next | What counts as success |
|---|---|---|---|
| “Fix the CSV export when a name contains a comma.” | Direct route, example row, preservation check, allowed file scope. | Use a standing grant or give one action permit. Inspect the resulting diff. | Parse actual CLI output for a quoted field and an ordinary field on the exact candidate. |
| “Migrate my queue without losing v1 jobs. Start tomorrow before 08:00.” | Original objectives, v1 fixture availability, earliest/latest local times, approved account and estimated range. | Queue without spending. Arm a start. Pause from another window, then inspect the control receipt. | A migrated old job resumes once and a new job still completes. A missed start or absent fixture yields an accurate handoff. |
| “Design a scheduler, compare two storage designs and leave a build plan.” | Three criteria, sources needed, decision owner and artifact destination. | Select speed and oversight separately. Accept a reasonable delegated assumption or answer a material product question. | Deliver the design, comparison with failure behavior, and staged build plan. Tool calls and changes to runtime code earn no credit toward these criteria. |

### Two controls and the preview

Store project defaults and per-task overrides separately. Display the effective values and their origin at intake and on resume. Start a new project at Balanced + Ask as a reversible proposed default. Allow presets at 0, 25, 50, 75 and 100, any intermediate value, a manual eligible route, and independently chosen hard limits. Increasing speed may use more tokens or the same route. Fewer tokens may sometimes also be faster. Never manufacture five different workflows for five presets.

1. Freeze the original objective, success criteria, preserved behavior, permissions and mandatory review floor. Keep hard limits with their units, enforcement boundary and expiry. Show a hard-token-cap route as ineligible when its adapter provides estimates only.
2. Enumerate eligible routes, indicate uncertainty, and display comparable token and end-to-end latency ranges plus expected operator minutes. With insufficient calibration use an explicitly labeled baseline suited to the task, or present an investigation. Avoid fake precisions on the slider.
3. Apply the frontier rule in design §2. Use the same selected latency statistic and cohort throughout a decision. At identical scores use a stable route ID after the specified quality/resource ties. Save the candidates and reasons so the decision is explainable. Show the selected route's first action and the grants it requires.
4. A slider-only change recomputes future ranking. It cannot spend, unpause, invalidate a completed criterion, or confer another mode's permission. A change of mode affects subsequent decisions only. Lower authority immediately fences new commitments outside the reduced grant. Increasing delegation presents the new envelope for explicit approval. In-flight effects receive the applicable control/grant decision at their next qualified boundary.
5. Oversight asks for the exact effective operation. Ask obtains the decisions needed for the frozen plan. Full Autopilot uses a preauthorized scope, recipients, budget and stops. Material decisions outside that scope hold dependent nodes. The operator can continue independent authorized work. Every mode shows the same original criteria and supports Pause, Stop and Cancel.

### End-to-end handshake on one task

| Boundary | Required input | Durable output and next reader | If the reply is lost |
|---|---|---|---|
| User → lead | Original request, repo identity, desired result, mode/preference and effect authorization. | Project ledger writes objective revision + criterion IDs. Lead proposes a route and plan against that revision. | Read existing command receipt. Ask only for material unresolved choices. |
| Lead → Supervisor | Frozen terms, typed operations, dependency graph, acceptance examples, recipient, resource bounds and expected revisions. | Supervisor commits the active plan revision and any matching grants. simpleIDE eventually mirrors a read-only view. | Re-read active revision. Stale views cannot approve a transition. |
| Scheduler → gateway | Current fence/epoch, exact operation, permission and reserved capacity. | Commit intent and consume operation token. Native registration may follow. Only a trusted adapter reports the native handle. | Query the same identity if supported. Unknown committed work retains capacity/exposure. |
| Writer → collector | Pinned B, accepted operator overlay U if present, requested edits, scoped resources. | Collector seals exact candidate C and scope diff. Worker output is a claim until checked. | Inspect a sealed artifact or reattach to the original job. Preserve independent unknown cost. |
| Collector → verifier → reviewer | C, pinned obligations, independent check/environment, expected observations, qualified reviewer if required. | Bind each receipt to exact inputs and candidate. Regrade affected obligations on a combined tree. | A lost or changed review holds delivery; late evidence cannot approve a successor. |
| Publisher → operator | Fenced publication intent, qualified custody, matching review and verification. | Create one private ref to an authenticated tag reaching C. Display durable delivery ID and exact evidence. | Verify the existing immutable subject; ambiguous history holds automation. |
| Operator → project ledger | Delivery ID, C and current disposition subject. | Record keep, request changes or reject. A target-bound Apply is another operation. | Replay same decision ID. A moved target requires an explicit new integration decision. |

## Reuse and ownership

| Change surface | Existing integration point in the primary tree | What the builder creates |
|---|---|---|
| Direct acceptance and task coverage | `agents/coding/daily-coder-ecosystem/daily_coder/acceptance.py::evaluate`, `orchestrator.py`, `simpleIDE/core/sx.py` | Observable criterion contract, unchanged-candidate result, exact dispositions, legacy-owner routing. |
| Execution control | `agents/shared/agent-core/agent_core/sessions.py`, `supervisor.py`, `engine_adapters.py`, `agents/ide/bridge/ide_bridge/daily_coder.py` | Versioned commands, global pool/lineage allocation and short transactions, control epochs, native job interface and recovery receipts. |
| Host boundaries | Existing PolicyGateway, `agent_core/isolation.py`, `secret_broker.py`, adapter implementations | Typed effective operations, managed-role capability registry, operator-only control/publisher, verifier separated from product child. Inventory exact gateway callers before editing. |
| Scheduling and interactions | Existing Nexus entry point and dashboard, IDE bridge | Thin `mark3` client, foreground scheduler, control/status/inbox, one-shot timers and continuation packets. Reuse existing identity and grants. |
| Routing and measurement | `agent_core/model_resolver.py`, `evaluation.py`, `sxMark2/comparison/`, `benchmarks/mark3/` | Estimate table keyed by cohort and host tuple, selection preview, task-level scorecard, promotion and rollback decision records. |
| Cross-checkout sources | `AgentNexus-routing-build` at `7c9406a`, `AgentNexus-sx-upgrade` at `1fc240d`, `AgentNexus-evidence` | Inspect source and tests for specific compatible behavior. Record the exact borrowed commit or dirty-diff digest. Evidence directory contains historical observations. Keep active modifications in the primary checkout. |

Inventory the installed schema and live migration owner before choosing tables or schema numbers. Required facts include project objectives/dispositions, Supervisor plans/controls, attempts/resources, outbox/receipts, account incidents and publication history. Reuse appropriate existing tables or add indexes/columns transactionally. Schema count is an implementation decision. Give globally shared account capacity one atomic allocator per operator/pool across projects. Mixed old/new executors must demonstrably fail closed on writes they cannot understand.

## Build in four visits

Each visit contains two independently resumable sessions. A session ends at its evidence gate, so a short visit can finish one unit. The builder may complete the second unit on the same visit after the first passes and the operator selects it. Never infer approval for a live account run from a successful offline test. Keep existing direct workflows available throughout.

| Visit | Sessions | What the operator can inspect at the end |
|---|---|---|
| 1 · Make correctness visible | 01 direct evidence, 02 ownership/migration | A correctly graded unchanged or fixed task, a versioned objective and an idempotent control receipt. |
| 2 · Make interrupted work recoverable | 03 admissions/effects, 04 sealed delivery | One independently counted fake effect through interruption, and a private exact-candidate result with evidence. |
| 3 · Make it usable on this Mac | 05 controls/routing, 06 host qualification | A foreground queue tested under all settings, and a report listing exactly which local host roles work. |
| 4 · Decide where it earns its cost | 07 paired tasks, 08 promotion/optional features | Measured direct vs managed outcomes, explicit release decision and retained simple default for unproven cohorts. |

### Session 01 · direct acceptance and baseline (G0)

**Inputs.** Record repository root, HEAD, status and relevant dirty-file hashes, Python and Git version, installed test launcher, current acceptance hooks and a reproducible failing task. Read the source of `evaluate` and its call sites; a missing change list or empty command list can suppress the verification requirement. Start with an unchanged candidate that still fails the user's example, and a genuinely already-satisfied companion. Capture/check the effective repository, including dotfiles when in scope. Work on private fixtures for the gate.

**Build.** First preserve current caller behavior on legacy missions. Bind the proposed Mark 3 direct path to at least one outcome observation per mandatory criterion. A no-op may close only when every mandatory criterion already passes on the exact base. A check that never ran or a grader error holds that result. Wire this into the normal direct entry point. Add a focused test for the broken no-op and a positive equivalent implementation. Record raw commands, observations and candidate digest. Avoid introducing the scheduler in this session.

**Offline gate.** Run the commands below, then the new acceptance tests through the project's existing interpreter/runner. Verify both fixtures through the normal entry point; assert a wrong no-op cannot reach verified-complete and a genuinely satisfied task can. Save process exit codes, test counts and any skips. The historical suites support baseline calibration; passing them alone cannot close this session.

```sh
python3.12 -B benchmarks/mark3/benchmark.py self-check --seed 1207
python3.12 -B -m unittest discover -s benchmarks/mark3 -p test_grader.py -v
python3.12 -B -m unittest discover -s sxMark2 -p test_pilot.py -v
(cd simpleIDE/tests && python3.12 -B -m unittest -v test_delivery_ledger.DeliveryLedger.test_1b1_single_check_and_missing_check)
```

**Product baseline.** Collect five separately selected everyday direct tasks with consent for any paid execution. Include one straightforward fix, one ambiguous behavior, one multi-file change, one resumable task and one design/review. Record where durable control or recovery would actually have changed the outcome. If fewer than two of five show a need, retain Direct as the provisional default and name the missing use case to sample. A need in two or more of five supports continued investment only. Runtime authority still requires G1–G5. An operator with a concrete unattended requirement can continue building the managed path while product value is pending. Finish offline work when live trials are unavailable and leave the product evidence explicitly open.

### Session 02 · one owner per fact and safe migrations (G1)

**Prerequisite.** A reproducible direct acceptance result. Capture schema versions, backup method, actual writers and existing jobs. List native simpleIDE close/amend/waiver, bridge write and dashboard write paths. Bind existing legacy-only tasks to their original semantics. Use restored copies.

**Build.** Add stable IDs for objective, criterion, plan, run, operation, generation, account, delivery and control command. Supervisor owns plan proposals/activation. A project mirror includes its source revision and read time. For an actual goal change place a hold on the old objective, durably record the new project revision, activate an authorized matching plan, then release the hold idempotently. Persist amendments, command request hash, action receipt, operator principal, expected epoch and new epoch. Migrate additively with a migration lock, predecessor fingerprint and verified postconditions. Fence old mutators before managed writes.

**Gate.** Exercise two simultaneous clients sending the same command, conflicting content with the same ID, P1→P2→P1 and stale project-view acceptance. Kill the test process before and after each migration/goal-change boundary on a restored fixture. Count one authoritative plan; a stale mirror cannot authorize work. A concurrent Pause remains durable. Check legitimate legacy paths still work. Failures disable new managed admissions and preserve old-data inspection. Record T02/T06 and W02–W04 evidence. For historical I14, retain the crash and concurrent Pause observation. Replace its older two-owner activation sequence with two current fixtures: an execution-only plan revision whose read-only mirror lags, and an actual objective amendment whose hold survives a crash. Run both before enabling managed mutations.

### Session 03 · accounting, native effects and interruption (G2)

**Build.** Split `Supervisor.execute` so execution, process waits and model calls occur outside the control transaction. One SQLite authority arbitrates cross-project account capacity and lineage launch exposure, including lead/scout/reviewer/repair. Reserve once and convert the reservation to a commitment once. Persist interrupt intent per operation independently of transient run state. Add adapter prepare, commit/consume, register, inspect, interrupt, collect and usage observation. Classify each effect as local transactional, isolated process, remotely idempotent/queryable, or opaque. A timeout at the last class yields unknown. Enforce exclusive custody of the old local executor before takeover and record remote uncertainty separately. Account incidents survive dropping their originating task.

**Gate.** With two test clients and a fake adapter that counts effects outside the scheduler store, race two projects for the last slot. Inject termination before/after reserve, commit, consume, native registration, receipt and import. Assert ≤1 effect, retained unknown exposure, and no blind retry. Pause before commit gives zero launches. Stop then Resume before registration still interrupts a late handle. Restore into a new incarnation with old work pending; verify read-only status, no new paid launch and independent receipt reconciliation. Check duplicate, missing, out-of-order and conflicting native receipts. Require a detached deterministic verifier to reattach by exact handle. T01–T03, T06 and T12. If any boundary fails, retain attended direct operation.

### Session 04 · input, exact candidate, review and delivery (G3)

**Build.** Capture B/U/C, original request, pinned dependencies and independent observation IDs. Collector alone seals the candidate, verifier runs user code in a restricted child, reviewer binds C plus current check and environment, publisher owns one create-only authenticated ref. In the local-Mac design, a publisher-only MAC key can authenticate canonical versioned manifest bytes to trusted local verifiers; store outside the worker's and candidate's reach. Preserve rotation history and separately retained key/restore anchor. Use a qualified signature or independent verifying service when sharing authenticity across principals without the ability to sign. Record disposition independently of technical readiness. First release can end at a sealed private delivery. Enable Apply only after exact accepted C, named target, expected old tip and safe target exclusion are independently demonstrated.

**Gate.** Use a trusted reference and several wrong candidates, two legitimate solutions, empty diff, changed check with same review rule, moved parent, dirty operator overlay, dotfile input, missing observation and broken checker. After combining serial candidates rerun affected predecessor checks on the final tree. Interrupt publication around intent/object/ref/ack, assert Git retains C through collection and history is resolved by the authenticated subject. A request-changes on C1 remains attached to C1 if C2 later exists. A moved checkout target must preserve the operator's work and accepted C. T04–T07; W09–W15. Disable automated publication on a provenance failure even if code behavior passed.

### Session 05 · foreground scheduler, controls and routing UI (G4)

**Build.** A manually started `mark3 run` loop drives deterministic, bounded ticks. `queue` persists a brief only; `start RUN` arms a specific run. Provide preview, status/log/diff, scoped pause/stop/resume/cancel, decisions, preference edits and exact-delivery acceptance. `service stop` drains global admission. Closing the IDE and stopping the service have different effects. Before launch enforce earliest start, latest start, hard cutoff capability, active budget and current authorization. Schedule interrupt reconciliation first; rotate eligible projects, age ties, and avoid optional work delaying required work. Coalesce native updates by run/generation and only wake a paid lead on a new decision. Rebuild short continuation packets from the objective ledger after compaction.

**Gate.** Exercise all 15 initial settings and 210 distinct ordered changes, plus 15 same-setting replays. Include queued, active, paused, stopped, cancelled, amending and unknown-effect states around reserve/commit. Assert no scope shrink, hidden authority, duplicate launch or silent verification waiver. Replay an ambiguous local time and a wake after latest start. An idle clock and duplicate receipt storm consume zero inference. Preserve every mandatory criterion through five compactions. Test competing project arrivals and recovery that outlives the window. Show the operator what is running, what was last observed, what may still cost, and one next action. T08/T09/T12 and applicable I01–I37/W01–W28. Record each inapplicable capability with reason and owning gate.

### Session 06 · qualify a specific real host (G5)

**Prerequisite.** Owner selects role, account, exact expense ceiling or accepted unknown range, allowed inputs, recipients and stop conditions. Qualification uses synthetic project data. Candidate roles include a subscription writer, separate verifier and possibly a reviewer. Using Antigravity interactively to build the product establishes none of these runtime roles.

| Host trials | Direct observations required on the actual macOS transport |
|---|---|
| H01–H03 · identity, containment, account | Hash binary/config; pin auth mode and disabled fallback. With benign disposable canaries confirm denied access outside the role, including credentials, local sockets and control files. Test auth expiry and account-wide incident persistence. |
| H04–H06 · roles | Observe writer modify only its allowed workspace, verifier reject an incorrect candidate on the real path, reviewer use read-only tools and return a candidate-bound verdict. Keep sensitive content out of process arguments and logs. |
| H07–H10 · interruption | Close the IDE; omit a callback; restart; Stop before handle registration; put the test Mac through sleep/wake. Record per-operation identity, descendants, last confirmed execution, pending billing and whether late work actually stopped. |
| H11–H14 · actual use | Check Documents/TCC and noninteractive auth, storage limits and retention, concurrent unrelated account usage and a real interrupted change against its matched direct task. Capture exact candidate and operator recovery time. |

A role passes only for the exact binary, config, model/alias observation, account mode, sandbox/tool profile and recovery class exercised. Hash the sanitized evidence. An unknown result withholds the dependent capability. A host that verifies code correctly while interruption is unqualified may provide attended verification, with its limitations displayed. Qualification expires on relevant drift. T07/T11/T12. Do not enable launch-on-login as a side effect of this session.

### Session 07 · compare outcomes on matched tasks (G6)

**Build.** Freeze a sequestered cohort covering XS–XL, no-op, design, migration, public compatibility, insufficient permissions and forced interruption. Keep the repository's public grader and answer key out of blind writer inputs. Freeze base, task, allowed effects, horizon, observer, rubric, eligibility, metric margins and sample/stopping rule before randomization. Randomize order within task, use independent clean copies, and blind grader/adjudicator to route. Record assignment even when a launch never occurs.

**Arms.** B0 strongest normal direct workflow. B1 same writer plus independent acceptance. B2 same settings plus durable scheduling. B3 adds one scout or one review change. B4 changes model/effort only. B5 adds qualified independent read-only concurrency only. B6 compares the selected whole policy to B0. B5 can remain deferred to G7; run B6 on the explicitly named supported policy and rerun it if later promoted features alter that policy. Report historical Mark 2 separately. Unknown or unsupported arms remain unscored.

**Gate.** Publish one row per task/arm/repetition with original criteria, eligibility, host/config digest, exact input/candidate, outcome by cutoff, useful partial criteria, human disposition, all attributable token categories including retries, cached-token accounting method, missing categories, operator minutes, latency breakdown and adverse events. Include failures in denominators. Report paired differences and task-clustered uncertainty; report completion fraction alongside time-to-verified by horizon. A zero-success arm has undefined cost per success. Missing comparable token evidence precludes an efficiency claim in that cohort. Count cancellations and waiting time explicitly. Predeclare the acceptable quality margin with the owner; a permissions or safety invariant failure blocks promotion regardless of speed. T10/T11. [OpenAI evaluation guidance](https://developers.openai.com/api/docs/guides/evaluation-best-practices)

### Session 08 · release decision, recovery exercise and optional expansion (G6 close / G7)

**Build.** Produce a capability-by-cohort release matrix with owner, exact qualified tuple, evidence files, expiry, default state, rollback action and last drain/recovery check. Test rollback with unresolved native work. Disable new admissions, preserve receipts/exposure/artifacts, retire obsolete executors, and confirm the operator can still inspect or complete the task directly. Rollback must never replay prior paid work. Preserve an open objective even when its route is withdrawn.

**Gate.** Operator reviews the held-out comparison and chooses defaults per cohort. An unproven or costly managed route remains opt-in or disabled. Open separate follow-up slices for login service, richer notifications, second reviewer, bounded scouts, caches and multiple writers only when each has a measured use case. Multiple writers require isolation of resource ownership, serial integration and full acceptance on the combined tree. An all-in-one front door ships ahead of these optimizations when the supported direct path and explicit handoffs meet the acceptance contract.

## What to leave between sessions

Update the [handoff](mark3-build-handoff.md) at every stopping point, including a failed gate. Store evidence outside mutable worker authority in a managed implementation; for development use local test records with inputs, exact commands, exit status, environment and evidence digest. Inspect diffs for unrelated changes before naming the exact tested tree. A HEAD alone cannot identify a dirty tree.

| Field | Required content |
|---|---|
| Scope | Session ID, exact starting commit and relevant dirty-input digest, agreed files, original criterion IDs and acceptance examples. |
| Result | Implemented entry point, changed files/diff digest, exact commands and working directory, outputs/skips, test fixture/seed, pass/fail and what is still unknown. |
| Authority | Owner, granted effects, pending approvals, live operations, unknown or reserved exposure, applicable holds. Keep credentials out of the handoff. |
| Continuation | Next session or smallest failing test, required input/grant, exact repeat command, how to inspect the retained candidate and one practical rollback action. |

On return the builder compares repository identity and digests, reads the receipts, repeats the smallest predecessor smoke test and checks for live operations before changing files. A mismatch opens reconciliation on the affected work. Use independent eligible work to make progress. Only the operator can change mandatory scope or accept a different delivery.

## Implementation decisions from the December consultation

- **Python, adapters and discovery.** The benchmark commands use the installed Python 3.12. Resolve each product component's actual supported interpreter and locked dependencies in Session 01. Use the Nexus launcher's resolved binary plus hash/version for host qualification; an executable elsewhere on PATH may be a different build. Inventory the installed Codex CLI/app-bundle route as a possible first writer, Claude Code as a possible read-only reviewer, and Antigravity as the interactive builder. A particular vendor/model pairing is eligible only after a role-specific trial. An absent SDK is unnecessary for the builder command.
- **Small-task overhead.** Measure the normal direct entry point and existing workflow phases before adding planner calls. An XS private documentation fix can run with one writer, a rendered-output check and no model planner. Check caller impact before selecting XS. An apparently tiny auth or data-migration change inherits the high-risk review floor. A direct route is a legitimate choice at every task size where it can satisfy the whole contract.
- **Runner details.** In Session 01 inventory dotfile handling in `agent_core/isolation.py`, existing XS routing in `daily_coder/workflow.py`, and test restrictions in `daily_coder/policy.py`. Preserve the existing route for legacy tasks. In Sessions 03–04 admit explicitly pinned non-pytest checks into the qualified runner with exact interpreter, image/dependencies, input manifest, expected observation IDs and reserved exit meanings. A plan preview must run no code. Any baseline execution during preparation is a separately granted verifier operation. A runner transport error, product rejection and a successful verified no-op are three different results.
- **Status can stay compact.** Show four expandable groups: control and holds; native execution and resource exposure; verification and review; delivery and human disposition. Persist their constituent facts separately. A stopped process with unknown spend, a passing candidate with review pending, and an accepted artifact with a failed Apply must each be representable. Example: “Paused · worker exited, usage unknown · 2/2 criteria verified, review pending · private candidate available.” The next action is to finish the required review or inspect the candidate.
- **Recover local capacity without erasing provider exposure.** Reboot proves a prior local process cannot still occupy this Mac. On the same boot, use trusted containment and exact identity or require evidence-backed settlement. Release a purely local slot on positive proof. Retain the provider concurrency slot whenever a remote operation might still execute, and retain unresolved quota/billing independently even after remote termination is known. If the global cap includes any possible live remote operation, unrelated paid jobs must wait; local offline work can proceed. An operator assertion of cost cannot close a provider accounting gap. Display separately the resource released and the resource still held.
- **One-ref recovery.** Under publisher exclusion, reconcile the operation journal, authenticated manifest and independent history before changing a ref or cleaning a lock. File age alone cannot prove ownership or authorize deletion. Keep manual inspection available when authorship, reachability or key custody cannot be established.
