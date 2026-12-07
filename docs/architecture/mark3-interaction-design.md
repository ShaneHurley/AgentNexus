# Mark 3 interaction design

**AgentNexus engineering design specification · 6 December 2026 (Revised Post-Adversarial Review)**

**Revision status.** The [revised Mark 3 vision](mark3-revised-vision.md) takes precedence for new implementation. This interaction specification preserves the detailed records, examples and I01–I37 suite. See the [problem register](../reviews/mark3-problem-workouts.md) for amendments.

**Design question.** What should happen between the moment you give a coding agent a task and the moment you can trust the result, including the hours when you are away?

**Decision.** Give the operator one durable task, give each change one accountable owner, and let a local scheduler advance work whose next step is already authorized. Use a model when someone must interpret a request, investigate an unknown, choose a design, write code, or exercise judgment. Use ordinary software to wait, enforce limits, replay observations, and decide whether a frozen check passed.

The operator should be able to close the IDE, return hours later, open the same task, and answer four questions immediately: **What happened? What evidence exists? Who acts next? What happens if I do nothing?** A two-minute correction should still feel like a two-minute correction—without allowing convenience, missing telemetry, or task-size shortcuts to bypass security, verification, scope, budget, or publication controls.

This document records the 6 December Mark 3 interaction and runtime specification. It preserves valid requirements from the initial proposal while resolving cross-store split-brain, locking, host qualification, verification isolation, macOS sleep/PID, routing, and state-machine defects identified during adversarial review. Mandatory **Release 1** requirements are explicitly separated from gated **Later Enhancements** in [section 14](#14-implementation-boundaries-roadmap-reconciliation-and-release-sequence). Cross-references to the companion [engineering roadmap](../plans/2026-12-06-mark3-orchestration.md) and remaining inconsistencies between the two documents appear in [section 14.3](#143-roadmap-cross-reference-and-remaining-inconsistencies).

### Reading guide

| If you are deciding… | Read |
|---|---|
| What Release 1 does vs. later enhancements, and defaults | [Product boundary and defaults](#1-product-boundary-and-defaults), [operator controls](#6-start-pause-stop-cancel-and-resume), [worked conversations](#12-worked-conversations) |
| How the agent handles an underspecified or complex task | [Intake and clarification](#3-intake-clarification-and-steering), [task levels](#4-how-task-level-changes-the-interaction), [plans and approvals](#5-planning-decisions-and-authority) |
| How to implement the runtime, stores, and state machines | [Actors, identities and projection](#2-actors-authoritative-records-and-state-model), [worker protocol](#7-how-the-lead-and-workers-interact), [scheduler protocol](#8-scheduler-events-ordering-and-recovery), [record contracts and DDL](#13-interface-and-record-contracts) |
| How to qualify hosts, verify results, and publish safely | [Routing and budgets](#9-choosing-hosts-models-and-budgets), [verification and delivery](#10-verification-review-integration-and-delivery), [operator views](#11-what-the-operator-sees), [acceptance suite](#15-behavioral-acceptance-suite) |

## 1. Product boundary and defaults

The supported daily-use target is a single operator working on one awake Mac. A separately started local service owns the queue (`nexus service start` in **Release 1A foreground mode**; an optional per-user macOS `LaunchAgent` in **Release 1B** only after sleep/wake and lifecycle gates pass). Closing a chat, terminal, or IDE disconnects a viewer. Pressing an explicit control changes execution. A sleeping or powered-off Mac makes no local progress. On wake or service restart, the service runs full reconciliation before admitting work.

| Decision | Normative behavior (Release 1 vs. Later) | Where the operator may change it |
|---|---|---|
| Who supplies work | **Release 1:** The operator explicitly submits tasks; the queue may hold multiple tasks. | **Later:** Backlog integration requires its own source, scope, authorization, and deduplication policy. |
| Where results go | **Release 1:** Deliver a verified dedicated local result branch (`refs/nexus/results/...` or named result branch) for code, or a reviewed evidence artifact for a read-only task. Never mutate a dirty operator worktree automatically. | Explicit one-step `accept` / `apply` in IDE/CLI, or configure a different explicit delivery destination with its own grant. |
| Who may work | **Release 1:** One active repository writer globally. Co-equal qualified host families aligned with [`simpleIDE/core/models.json`](../../simpleIDE/core/models.json): **Codex CLI** (`planner`/`reviewer` = `gpt-6.1-sol` high, `worker` = `gpt-6-luna` high, `scout` = `gpt-6-luna` low) and **Google Antigravity SDK** (`pro` planner/reviewer, `flash` worker/tester/scout, plus optional local `LiteRT`/`LocalOpenAI` read-only scouts). | **Later:** Enable a second concurrent writer, cross-provider automatic fallback, or additional hosts only after per-host qualification and disjoint integration pass. |
| How decisions are made | **Ask** is the default for new tasks. **Assume** requires explicit opt-in or a valid standing project grant (`XS`/`S` eligible by default; `M+` requires task-specific authorization). Prioritize verified quality, then preserve quota. | Choose interaction mode (`ask` \| `assume` \| `oversight`) and resource profile (`auto` \| `eco` \| `fast` \| `balanced`) per run within policy floors. |
| When work may start | Manual `start` or an explicit saved eligibility window. `submit` alone queues the request without model spend. | Set `earliest_start`, `latest_launch`, monotonic `active_execution_budget_s`, UTC `delivery_deadline`, and named-timezone quiet hours. |
| How far the agent may go | **Release 1:** Every run carries an explicit effect grant, typed resource ceilings, and finish action. Allow **1** evidence-backed diagnosed repair per failed node (subject to a root-task recovery limit and valid grant), authorized by the deterministic scheduler. **Automatic target-branch rebasing is disabled behind a capability flag in Release 1.** | Change grant/retry limits via recorded decision. Numeric quotas, spending limits, and quiet hours are operator configuration. Enable gated auto-rebase only after adversarial integration qualification. |

A standing project grant may make a routine `XS`/`S` request (`"fix this now"`) a single interaction. On a new installation, setup first identifies the repository, qualified host/execution surface, included billing mode, external runtime storage path (`~/Library/Application Support/AgentNexus/<project_id>/`), allowed effects, and default delivery surface. With a usable grant, the `start` receipt states which parts cover intake/planning, implementation, verification, review, and delivery. Stricter engine rules (e.g., mandatory independent review for `M`/`L`/`XL` and high risk) always remain in force.

## 2. Actors, authoritative records and state model

### 2.1 Actors and single-writer authority

| Actor | Receives | Owns | May return |
|---|---|---|---|
| Operator | Original request, consequential choices, evidence, 6-axis run status | Intended outcome, permission, typed resource limits, final human acceptance | Clarification, scope grant, hold, amendment, acceptance, rejection, or change request |
| IDE / CLI client | Operator action and latest observed snapshot | Presentation, draft editing, client-generated `command_request_id` across retries | Authenticated typed command; disconnected clients reattach to the same run |
| `simpleIDE` | Request text, accepted criteria, plan proposals, closure receipts | Project-facing task (`run`), versioned immutable `task_plan` revisions (with `activation_state`), historical `task_closure` | Task slug, active/proposed plan digest, or historical outcome |
| Supervisor & scheduler | Activated plan revision, `control_epoch`, `lease_epoch`, DAG edges, deadlines, native receipts | Cross-run queue, outbox/inbox, `source_cursors`, `amendments`, `worktree_leases`, `quota_reservations`, `publication_intents`, recovery, wake timers | Durable CAS state transitions, typed rejection (`409 stale_subject`), or concrete wait reason |
| Lead model | Bounded context, request, constraints, unresolved decision | Interpretation, decomposition, engineering decisions, synthesis | Structured `PlanAmendmentProposal` / DAG, scoped assignments, decision requests, repair proposals |
| Worker | One deliverable with pinned base, allowed paths, interface contracts, allowed effects | Work inside its assigned isolated workspace / worktree lease | Candidate ref, changed-path claim, clarification request, typed failure, or partial work |
| Engine, bridge & `PolicyGateway` | Launch token (`operation_id`, `fence`, `authority_digest`), exact inputs | Governed effect execution, native handle registration, native receipts | Typed ack, process/host handle, native observation, measured or `unknown` usage |
| Independent verifier | Frozen candidate tree, pinned check manifest, isolated container/sandbox | Execution and signing/persistence of acceptance observations outside worker write access | Candidate-bound check receipts with exit codes, counts, and log digests |
| Reviewer & integrator | Request, scope, exact diff, candidate ref, trusted check receipts | Review judgment and serialized integration tree construction + conditional ref publication | Candidate-bound review findings or conditional `publication_intents` receipt |

Roles describe responsibilities; they need no separate model session unless independence or task scope requires one. Only the verifier supplies execution evidence for executable criteria. Only the deterministic scheduler (never a model) authorizes launch commitments, repairs, or reservation releases.

### 2.2 Normative identity model

**Identity follows the work—and survives backups, restarts, and host expiration.** Every persisted execution store must maintain an immutable `store_uuid` and a `store_incarnation_id` to prevent ABA replay hazards when a SQLite backup is restored.

| Identity | Stable across | Changes when | Must never be reused for |
|---|---|---|---|
| `store_uuid` | File moves if identity preserved | New logical database initialized | An unrelated project's store |
| `store_incarnation_id` | Normal restarts and upgrades | Store is restored/cloned from backup | Two live copies that could both emit events or dispatch |
| `task_id` | All attempts/revisions for one objective | New user objective | A second deliberately submitted identical task |
| `run_id` | One execution history | Linked successor after `Cancel` | Retrying an irrevocably cancelled run |
| `plan_revision_id` | One immutable criteria/DAG/scope graph | Any semantic amendment (`activation_state`: `proposed`→`active`) | Label-only UI rendering |
| `generation` | One resumed execution epoch | Authorized `Resume` or fence-resetting recovery | Mere callback import or status query |
| `control_epoch` | Uninterrupted control state | Every `Pause`, `Stop`, `Cancel`, `AmendmentHold` | Status reads |
| `lease_epoch` | One healthy scheduler daemon ownership term | Scheduler leader lease acquisition/renewal | Stale process writes after OS pause/sleep |
| `node_id` | One logical assignment/check in a revision | New graph revision | Different semantic node |
| `attempt_id` | One authorized try at a node | Every new effect attempt (retry/repair) | A previous or fallback try |
| `operation_id` | One specific external side-effect commitment | Every independently effectful operation | Reusing a worker attempt for another command |
| `candidate_id` | Immutable content tree + base + environment pins | Any file, mode, base, or environment change | Same diff on a different base without adoption proof |
| `publication_id` | One target ref CAS intent (`expected_old` → `desired`) | New target commit or `expected_old` | Another branch or unverified tree |
| `command_request_id` | Retries of one `(principal, namespace, canonical_payload)` | New command or changed payload | Silent retry of an unknown-ack command |

**Store-incarnation ABA invariant.** If a SQLite store backup from event sequence `N` is restored while the original reached `N+2`, restoring into a path leaves the copy **read-only / admission-locked** until an operator explicitly activates it and either proves the original is retired or assigns a fresh `store_incarnation_id`. Native event deduplication keys include `(source_kind, source_store_uuid, source_incarnation_uuid, source_event_id)`.

### 2.3 Six-axis orthogonal run projection

Execution phase, operator control, and financial settlement must never be collapsed into one enum. Every run persists six orthogonal fields:

```text
lifecycle:    OPEN | DELIVERED | CLOSED_ACCEPTED | CLOSED_REJECTED | CANCELLED
control:      ACTIVE | PAUSE_REQUESTED | PAUSED | STOP_REQUESTED | STOPPED | CANCEL_REQUESTED | CANCELLED
execution:    IDLE | ELIGIBLE | DISPATCHING | EFFECT_POSSIBLE | ACTIVE | RETURNED | VERIFYING | RECONCILIATION_REQUIRED | QUIESCENT
settlement:   NONE | RESERVED | PARTIAL | SETTLED | UNKNOWN_EXPOSURE
publication:  NONE | PREPARED | COMMITTED | PUBLISHED | DIVERGED
decision:     NONE | WAITING_OPERATOR | WAITING_REVIEW | WAITING_POLICY
```

Clients render a derived human summary (e.g., `"Pause requested · J12 may still be active · 0 new launches"`) computed deterministically from these six axes.

## 3. Intake, clarification and steering

### 3.1 From a message to a runnable brief

1. **Capture.** Save exact request text, repository root, **starting-input policy** (named committed base `HEAD` plus an explicit manifest of any selected dirty/staged/untracked local inputs—never an implicit blanket snapshot that mixes unrelated edits or omits required fixtures), attachments by digest, timestamp, server-authenticated actor, and explicit deadlines/constraints. Duplicate `(principal, namespace, command_request_id)` with identical canonical payload returns the original task; changed payload returns `409 conflict`.
2. **Classify intent & authority first.** Separate diagnosis (`"Explain why this fails"`), code change (`"Fix this failure"`), read-only review (`"Review this patch"`), and design/research (`"Plan a migration"`). Preserve the requested finish line.
3. **Resolve local facts without spend.** Use cheap authorized reads to locate entry points, baseline state, callers, tests, and existing decisions. A queue-only `submit` incurs zero inference until `start`. Distinguish source files from installed binaries/projections.
4. **Write the brief.** Record original objective, concrete user-facing success example, behaviors to preserve, allowed paths/effects, acceptance criteria IDs, delivery surface, typed operating limits, and genuine unknowns, tagging every constraint by source (`user` | `project` | `engine` | `lead_assumption`).
5. **Classify unknowns.** Missing symbol → bounded search; unclear root cause → bounded diagnostic; competing product outcomes → operator clarification; reversible in-scope implementation detail → writer; missing permission → authority request.
6. **Show next action.** Display what is persisted, what starts immediately, what awaits operator input, and what happens if the operator goes offline.

### 3.2 Control disambiguation, prompt-injection hierarchy, and good questions

- **Control vs. task data disambiguation:** Natural-language control messages (`"Stop now"`, `"Looks good"`) bind to the explicitly selected or sole unambiguous live run; if multiple live runs could match, return an immediate run-ID disambiguation list without mutating state. Quoted strings inside task text or code/logs are strictly task data, never controls.
- **Trusted context hierarchy (prompt-injection defense):** Every model-facing artifact from repository files, web pages, logs, comments, or prior worker prose is tagged **untrusted data**. Authority strictly follows:
  `system/runtime policy > operator-granted task authority > immutable plan/decision records > engine policy > model instructions > untrusted repo/source/log content`.
  No untrusted content can elevate permissions, bypass review, or alter acceptance criteria.
- **Clarification structure:** Carries `decision_id`, affected criterion IDs, concrete options with user-visible consequences, lead recommendation with reason, blocked nodes, and whether independent authorized work can proceed in parallel. Silence leaves it pending indefinitely. Answer binding is separate from scope-grant expansion.

### 3.3 Messages that arrive mid-run

| Operator message | Interpretation | Runtime behavior |
|---|---|---|
| `"How far along is this?"` | Status query | Render existing 6-axis snapshot, active/blocked nodes, and exposure with zero inference spend. |
| `"Use the existing serializer."` | In-scope steering or constraint change | Record decision. If active/pending nodes depend on it, place `amendment_hold`, issue a fenced plan revision, and reject or supersede stale outputs. |
| `"Also migrate saved projects."` | Scope expansion | Create `amendments` proposal with updated risks, budget, and criteria; hold affected dispatch until operator approves `D_new`. |
| `"I meant timeout in seconds."` | Clarification / correction | Bind answer to `decision_id`; invalidate affected receipts and spawn replacement nodes. |
| `"Forget the export. Just explain the failure."` | Changed deliverable | Hold run, settle in-flight effects, record superseding read-only intent reusing authorized evidence. |
| `"Stop now."` | Execution control | Commit `STOP_REQUESTED` + increment `control_epoch` immediately (accepted for any `observed_control_epoch <= current` on the identified live run). |
| `"Looks good."` | Potential feedback / acceptance | Bind only if one candidate-specific acceptance prompt is open for the exact `candidate_id`; otherwise record as non-binding feedback. |

## 4. How task level changes the interaction

### 4.1 Deterministic sizing decision procedure

Sizing is a deterministic decision procedure, not descriptive prose. Evaluate dimensions strictly in precedence order:
1. **Intent & Authority:** read-only vs. mutating; standing grant coverage vs. task-specific approval.
2. **Risk & Mandatory Evidence:** touching persistence, concurrency, locking, credentials, public schemas, migrations, or test suites enforces risk floors and mandatory independent review regardless of diff size.
3. **Unresolved Facts:** unknown cause triggers bounded diagnosis; ambiguous product intent triggers an operator question.
4. **Engineering Scope & Independence:** file/caller coupling and whether disjoint write ownership + verified integration exist.

Record `{size, classification_confidence, reason_codes, risk_floor, evidence_used}`. Low confidence biases toward a single strong direct writer or bounded diagnostic—never extra agents.

| Level & example | Operator experience | Execution & role sequence | Finish & reroute trigger |
|---|---|---|---|
| **XS** · Fix CLI help typo | Short ack + one-step `accept`/`apply` from local result branch; zero planner/scout chat under standing grant | **6-phase logical fast-path** (`INTAKE -> SIZE -> IMPLEMENT -> TEST_EXECUTE -> ACCEPTANCE -> COMPLETE`), typically 1 writer turn in isolated worktree + deterministic verification | Deliver exact diff + command output. Generated files, public flag rename, or risk trigger escalates to `S`/`M`. |
| **S** · Fix threshold comparison | Compact brief with failing boundary and preserved behavior | 1 writer reproduces, edits, runs isolated checks. Mandatory independent review if risk floor or test-file edits apply | Deliver candidate passing below/at/above boundary. Missing reproducer reroutes to diagnosis. |
| **M** · Cross-module CLI flag | Outline covering public contract, compatibility, and checks; ask product tradeoffs only | Lead freezes contract, 1 writer edits in dependency order, detached verifier checks old/new paths, independent reviewer reviews | Deliver reviewed, integrated result branch. Schema/compat break reopens decision. |
| **L** · Resumable verification | Milestone view with questions, ownership, waits, and checkpoints | Optional bounded scouts (`gpt-6-luna` low / AGY `flash`) → lead freezes contracts & exits → 1 serial writer → fault-injecting verifier → independent reviewer | Demonstrable milestone deliverables; ownership/semantic conflict pauses writes back to lead. |
| **XL** · Multi-host / parallel writers | End-state, milestone budgets, dependencies, rollback points | Lead defines milestone DAG; read-only scouts overlap; **parallel writers disabled in Release 1** (enabled only in Later after disjoint-ownership & serial integration qualify) | Deliver verified increments; failing host disables its branch while independent milestones continue. |

**Exit without a change (`already_satisfied`) & partial outcomes.**
- If requested behavior already exists on the base tree, `already_satisfied` requires executing the approved baseline `verification_commands` on the unmodified snapshot (`acceptance.py` must **not** skip `tests_pass` when `changed == []`). An empty diff alone proves nothing.
- Research, read-only review, and interrupted runs produce first-class partial outcomes (`claims_with_sources`, `limitations`, `completed_criteria`, `partial_candidate_ref`, `costed_continuation_choice`) without manufacturing fake code changes.

## 5. Planning, decisions and authority

### 5.1 Unified authority engine (`Ask`, `Assume`, `Oversight`)

All three interaction modes execute the **exact same scheduler, outbox, verification, and publication state machine**. They differ only in *when* authorization is acquired:

| Mode | Default eligibility | Before work | During work | After interruption / restart |
|---|---|---|---|---|
| **Ask** (Default) | All new tasks | Present smallest complete outline, acceptance examples, assumptions, and typed limits. | Reuse approval for exact `plan_digest`; block only nodes needing new decisions. | Restore unanswered `decision_inbox` cards and pinned `plan_digest`. |
| **Assume** | Explicit opt-in or standing project grant (`XS`/`S` by default; `M+` requires task-specific grant) | Standing grant authorizes bounded reversible choices inside scope/budget. | Covered work proceeds; out-of-scope effects, risk escalations, or cap exhaustion pause for decision. | Reload grant and prove `plan_digest`, base, and standing-grant bounds still hold. |
| **Oversight** | High-risk / explicit operator choice | Show actor, target, inputs, expected effect, typed cap, and `proposal_id` per governed action. | Consume one-use exact-subject authorization per action; classify Class B host ops as whole-operation approvals. | Reconcile potentially executed ops; changed inputs invalidate approval. |

Neither `Assume` nor `Ask` may bypass security boundaries, verification floors, scope allowlists, budget ceilings, or publication CAS. Approval cards use explicit subject-bound verbs (*Approve these checks*, *Edit scope*, *Decline*, *Decide later*).

### 5.2 Formal DAG edges and deterministic evidence adoption

A plan is runnable only if every criterion maps to at least one check or evidence judgment, every node has an owner, every dependency edge specifies a typed condition, and the graph is acyclic:

- **Edge types:** `REQUIRES_SUCCESS(node)`, `REQUIRES_TERMINAL(node)`, `REQUIRES_ARTIFACT(node, artifact_type)`, `OPTIONAL(node)`, `ONE_OF(group)`, `ALL_OF(group)`.
- **Deterministic `EvidenceAdoptionRecord`:** Prior node evidence may be adopted across a plan revision **only** in deterministic Python when `(criterion_digest, check_command, environment_digest, grant_scope_subset)` match **and** the SHA-256 of every file in `check.required_inputs` is identical. Prose labels like "wording clarification" never authorize skipping re-verification on a changed input tree.

### 5.3 Cross-store plan amendment handshake

All three SQLite stores (`simpleIDE`, `SessionStore`, and engine state) are reconciled without distributed 2PC using an explicit `proposed` state and Supervisor CAS:

1. **Ownership enforcement:** Tasks managed by the scheduler carry `owner_kind = 'supervisor'`, `supervisor_dir`, and `supervisor_run_id` in `simpleIDE`. `simpleIDE` rejects `record_plan`, `waive`, and `close_task` mutations on supervisor-owned tasks unless presented with a valid `amend_token` (or closure receipt) issued by `Supervisor`.
2. **Phase 1 — Hold (`Supervisor`):** `Supervisor.begin_amendment(run_id, parent_digest, reason, actor)` atomically increments `control_epoch`, sets `amendment_hold = 1`, inserts `amendments(state='held')`, and returns `amend_token = {amendment_id, hold_epoch, parent_digest}`. Running AGY/tool hooks observe `amendment_hold=1` via `@hooks.pre_tool_call_decide` and stop before the next tool dispatch.
3. **Phase 2 — Propose (`simpleIDE`):** `sx.record_plan(..., amend_token=...)` writes `task_plan(..., activation_state='proposed')` and returns `D_new`. Crucially, `sx.active_plan()` filters `WHERE activation_state='active' ORDER BY revision DESC LIMIT 1`, so a crash here **never** exposes `D_new` as active.
4. **Phase 3 — Activate (`Supervisor`):** `Supervisor.activate_amendment(amendment_id, D_new)` executes one `BEGIN IMMEDIATE` CAS:
   `UPDATE runs SET active_plan_digest=:D_new, amendment_hold=0 WHERE run_id=:r AND active_plan_digest=:parent_digest AND control_epoch=:hold_epoch`,
   updates `amendments.state='activated'`, and clears only the amendment hold (any independent operator `PAUSED`/`STOPPED` control remains intact).
5. **Phase 4 — Reflect & propagate:** `simpleIDE` marks `task_plan.activation_state='active'` (idempotent via `amendment_id`), and `prepare_nexus` / `DailyCoderAdapter` bind `active_plan_digest` directly into `runs.plan_hash` so all three stores converge on `D_new`.

## 6. Start, pause, stop, cancel and resume

### 6.1 Control contracts and epoch partition

- **Coarse `RunLock` elimination:** `RunLock` is restricted strictly to SQLite schema migrations and Git ref publication (`publication_lock`). `Supervisor.execute()` and `Orchestrator._maybe_start_job()` must **never** hold `RunLock` across model inference or test execution. All controls (`Pause`, `Stop`, `Cancel`, `Status`, receipt import) execute via short `BEGIN IMMEDIATE` transactions with `control_epoch` and `lease_epoch` guards.
- **Command epoch partition:**
  - *Monotonic strengthening* (`pause`, `stop`, `cancel`): accepted for any `observed_control_epoch <= current` on the named live run so a client with a stale snapshot can always halt runaway work.
  - *Authority-advancing* (`approve`, `amend`, `resume`, `accept`, `publish`): requires exact `observed_control_epoch == current` (and `candidate_id == current_candidate_id` where applicable), returning `409 stale_subject` otherwise.

| Action | Durable commitment before ack | In-flight work behavior | Quiescence & next action |
|---|---|---|---|
| `submit` | Persist task + intake snapshot (`T_id`); zero model spend | None | Edit brief, `start`, schedule window, or cancel queued task. |
| `start` | Attach/create run under grant (`R_id`); idempotent by `command_request_id` | Replays canonical receipt on transport retry | Inspect, steer, `pause`, `stop`, or `cancel`. |
| `pause` | Increment `control_epoch`, set `control = PAUSE_REQUESTED` in `BEGIN IMMEDIATE` | **Turn/tool-boundary Pause:** halts before model turn `k+1` and before any new `PolicyGateway` / `admit` / `commit_launch` / `publish`. Allows only an already-dispatched single API turn or registered detached verifier job to finish, pausing `active_execution_budget_s` while keeping strict UTC `delivery_deadline`. | Collects receipts while holding successors. Transitions to `PAUSED` (`QUIESCENT`) only when all active effects settle. |
| `stop` | Increment `control_epoch`, set `control = STOP_REQUESTED`, write 1 interrupt intent per committed op | Signals interrupt (`response.cancel()` → `AntigravityCancelledError`, or `killpg` after `(boot_uuid, proc_start_time)` check), retains partial outputs | Displays `"Stop requested · execution held · N external effects unresolved"` until every op is terminal, confirmed interrupted, or reconciled. |
| `cancel` | Increment `control_epoch`, set `lifecycle = CANCELLED` / `control = CANCEL_REQUESTED` | Requests interrupt; fences all normal successors; late receipts settle usage/history only | Irrevocable for this `run_id`. Future work requires a linked successor run. (In `XL`, already-`PUBLISHED` milestones stay intact; unfinished milestones M2+ are fenced.) |
| `resume` | Reconcile committed ops; verify `grant`, `plan_digest`, `base`, deadlines, and pool capacity; CAS `generation += 1` | Concurrent `Resume` returns same transition or `409 stale_subject`; never clears a scheduler hold or reconciliation block | Admits only eligible pending nodes. |
| `service stop` | Persist global admission/publication hold; drain or checkpoint safely | Explicit per-run holds remain intact across service restart | On `service start`, reconcile store incarnation, cursors, handles, and sleep skew before opening admission. |
| `close viewer` | Disconnect client socket only | Service continues on awake Mac | Reattach from any authorized client by `task_id` or `run_id`. |

### 6.2 macOS sleep/wake, clocks, and process identity

- **Clocks:** Store operator civil deadlines and schedule occurrences as **UTC timestamps** paired with named **IANA timezone IDs** (e.g., `America/Detroit`) for recurring quiet hours. Track worker timeouts (`active_execution_budget_s`) and leases using **monotonic elapsed time while awake** (`job_runner.py` and `jobs.py` must never use wall-clock `time.time()` for execution `timeout_s`, preventing false kills across laptop sleep).
- **Wake reconciliation:** Detect sleep/wake skew when `(wall_now - prev_wall) - (mono_now - prev_mono) > 5.0` and run `reconcile_all()` before any `admit()`. On wake, overdue scheduled occurrences coalesce under the saved catch-up policy; expired `latest_launch` or `delivery_deadline` windows pause for operator decision rather than silently firing late or silently dying.
- **Boot-fenced process identity:** Every local process record (`outbox` / `jobs`) persists `(boot_uuid, pid, pgid, proc_start_time)` (`sysctl -n kern.bootsessionuuid` + kernel start timestamp). Before any `kill(pid, 0)` or `os.killpg(pgid, SIGTERM)`, if `boot_uuid != current_boot_uuid` or kernel `(pid, proc_start_time)` mismatches, treat the process as dead and emit zero signals.

## 7. How the lead and workers interact

### 7.1 Bounded assignments and host execution classes

Mark 3 separates host adapters into two explicit qualification classes:
- **Class A (`SupervisedTransportAdapter`):** Tool-free CLI/SDK inference transports where `PolicyGateway` (or AGY `policy` predicates + `@hooks.pre_tool_call_decide`) mediates every file read, write, and command (e.g., `CodexCLIProvider` in read-only ephemeral temp dir returning declarative `tool_calls`, or `google-antigravity` SDK `Agent`).
- **Class B (`IsolatedAgentHostAdapter`):** Autonomous workspace-writing host CLIs (e.g., `launcher.py` exporting a clean worktree without `.git`, scrubbing env, confining via macOS `sandbox-exec`/Seatbelt, and capturing diffs) approved only as whole-operation grants in `Oversight` or explicitly qualified `Assume` boundaries.

**Concurrency & model-catalog normalization:**
- Remove `codex_cli.py`'s hardcoded 1-model catalog constraint (`len(rows) == 1`) so Codex aligns with `models.json` (`planner`/`reviewer` = `gpt-6.1-sol`, `worker` = `gpt-6-luna`, `scout` = `gpt-6-luna` low).
- Replace global `~/.agentnexus-codex/dispatch.lock` with a SQLite `pool_concurrency` lease table (`max_parallelism = 1` for Codex subscription until multi-slot concurrency is qualified; `N >= 2` for qualified API/AGY/local pools).
- Lift the `min(2, ...)` delegation ceiling in `contracts.py:107` and `sessions.py:157-158` under a versioned grant ceiling (`v2`) once DAG nodes (`nodes` + `node_edges`) and `worktree_leases` manage parallel read-only scouts.

### 7.2 Scouts, writers, verifiers, reviewers, and resume

- **Lead → Scout:** Specific decision-enabling question, allowed sources, revision bound, and stopping rule. `"Insufficient evidence"` is a valid return. AGY scouts run under `SubagentConfig` (`enabled_tools=[VIEW_FILE, CODE_SEARCH]`, `BudgetScope.FORWARD_LOOKING`) or zero-quota local `LiteRTAgentConfig` / `LocalOpenAIAgentConfig().lightweight()`.
- **Lead → Writer:** Self-contained packet (`request_excerpt`, `AC_IDs`, preserved behaviors, `base_commit`, `worktree_lease`, `allowed_paths`, `interface_contract`, `host/billing_envelope`, `visible_checks`). Writers validate checkout/dependency digests first and refuse stale packets with a typed error. Writers may **not** modify held-out verifier paths; if an `XS`/`S` writer modifies any test file, independent review becomes mandatory.
- **Worker → Verifier → Reviewer:** An independent collector records base, canonical changed paths, modes, deletions, and immutable tree digest. A mismatched worker self-report is a finding. Verifier executes frozen checks in an isolated container/sandbox outside worker write access. Reviewer inspects request, diff, contract, and actual check results (including limitations and missing checks) and cannot rewrite the candidate.
- **Scheduler → Lead on wake:** Wake the lead **only** when a judgment can change the next step (conflicting scout findings, failed check needing repair strategy, review conflict, or final synthesis). Reconstruct lead context from durable checkpoints (re-pinning `{original_request, active_plan_digest, AC_IDs, authority_ref}` via AGY `CompactionConfig` + `@hooks.on_compaction` on long trajectories). Resume native threads only when host, permissions, and `plan_digest` still match.

### 7.3 Bounded failure classification and repair policy

| Observed failure class | Deterministic classification | Permitted response |
|---|---|---|
| **Implementation failure** | Valid check failed on candidate with known defect | Scheduler (never the model) authorizes **at most 1** diagnosed repair per failed node, subject to a root-task recovery cap, remaining budgets, unchanged scope/ACs, and valid grant. Pass failing AC, reproducer, and prior failed approach so writer does not repeat it. |
| **Infrastructure / verifier failure** | Verifier crash, container unavailable, missing tool env | Keep candidate unverified; authorize separate environment recovery / replacement verifier attempt (`verification_recovery.py` semantics), labeling status **`replacement verification executed`** (distinct from `original result recovered`). |
| **Security / scope violation** | Out-of-allowlist write, canary hit, symlink escape, forged receipt | Quarantine candidate immediately; zero automatic repairs; hold for operator security alert. |
| **Uncertain execution outcome** | `LAUNCH_COMMITTED` / `EFFECT_POSSIBLE` with lost ack or unconfirmed interrupt | Enter `RECONCILIATION_REQUIRED`; **never** blindly retry; settle or inspect via qualified lookup/idempotency key first. |
| **Repeated failure / ambiguity** | Same diagnosis recurs after allowed repair, or spec conflict | Stop autonomous repairs; surface attempted approaches, evidence, and smallest decision/budget delta to unblock. |

## 8. Scheduler events, ordering and recovery

### 8.1 Node/attempt state machine and `LAUNCH_COMMITTED` boundary

Every node/attempt progresses through explicit CAS-guarded states rather than jumping from `ready` to `running`:

```text
PENDING -> READY -> RESERVED -> DISPATCH_INTENT -> LAUNCH_COMMITTED -> REGISTERED -> ACTIVE -> RETURNED -> COLLECTED -> VERIFIED -> REVIEWED -> INTEGRATED -> DELIVERED

Failure / terminal branches:
  pre-launch (PENDING..DISPATCH_INTENT)            -> RETIRED_UNUSED
  LAUNCH_COMMITTED | REGISTERED | ACTIVE           -> RECONCILIATION_REQUIRED
  RETURNED | COLLECTED                             -> FAILED_RESULT
  VERIFIED                                         -> REVIEW_REJECTED
  INTEGRATED                                       -> PUBLICATION_CONFLICT
  any nonterminal                                  -> SUPERSEDED
```

**`LAUNCH_COMMITTED` normative invariant:** An attempt enters `LAUNCH_COMMITTED` only inside a short `BEGIN IMMEDIATE` transaction verifying `lease_epoch`, `operator_control == 'ACTIVE'`, `amendment_hold == 0`, `control_epoch`, `generation`, `active_plan_digest`, valid `grant`/`authority_digest`, `quota_reservation`, host qualification, and `latest_launch` deadline. After `LAUNCH_COMMITTED`, `operation_id` and `attempt_id` are immutable, external effects are possible, reservations cannot be silently released, and **no fresh attempt may be authorized for that node** until the committed operation is proven non-executed, observed terminal, or explicitly superseded by operator-accepted duplicate-exposure risk.

**Launch token passed to `PolicyGateway`:**

```json
{
  "operation_id": "O12",
  "attempt_id": "A9",
  "run_id": "R17",
  "generation": 4,
  "plan_digest": "sha256:...",
  "authority_digest": "sha256:...",
  "input_digest": "sha256:...",
  "expires_monotonic_window": 180.0,
  "fence": 31
}
```

### 8.2 Dispatch, gateway registration, relay ordering, and crash recovery

1. **Admit:** Short transaction claims ready node, allocates monotonic `attempt_id`, reserves root/pool quota + `worktree_lease`, and writes `outbox(state='admitted')`.
2. **CommitLaunch:** Dispatcher performs CAS (`WHERE state='admitted' AND control_epoch=? AND lease_epoch=? AND generation=? AND active_plan_digest=?`), transitions to `LAUNCH_COMMITTED` (`outbox.state='dispatching'`), sets `lease_until`, and releases DB lock before calling `PolicyGateway`.
3. **Register (Host capability matrix):** `PolicyGateway` validates the launch token fence and executes according to qualified recovery capability:
   - *Provider idempotency key* → safe same-op retry only if semantics are qualified.
   - *Durable thread/job lookup ID* → reconcile via lookup.
   - *Local wrapper pre-registers `(boot_uuid, pid, pgid, proc_start_time)`* → reconcile local process group.
   - *None of the above* → enter `RECONCILIATION_REQUIRED` (`UNKNOWN_EXTERNAL_EFFECT`); zero auto-retries.
   Persisting a handle immediately checks current `control_epoch` for pending `Stop`/`Cancel` and queues one interrupt intent if needed.
4. **Detached verification (`DailyCoder` fix):** `Orchestrator._maybe_start_job` must actually detach `tests.run` via `DockerRunner` (`--network=none`, read-only snapshot, held-out `deny_paths`), write an authenticated native receipt bound to `(run_id, plan_hash, write_epoch, workspace_snapshot_sha256, worker_image, operation_id)`, and yield `WAITING_JOB` rather than blocking synchronously or running unsandboxed `JobManager` subprocesses.
5. **Relay & source ordering contracts:** Every event source declares one ordering mode:
   - `CONTIGUOUS_SEQUENCE` (gap halts cursor advancement until reconciled),
   - `MONOTONIC_NONCONTIGUOUS` (cursor tracks highest observed only if prior events are queryable),
   - `OPAQUE_EVENT_IDS` (dedupe set + source checkpoint), or
   - `SNAPSHOT_ONLY`.
   Relay deduplicates on `(source_kind, source_store_uuid, source_incarnation_uuid, source_event_id)`:
   - *Same ID + same canonical payload digest* → idempotent no-op.
   - *Same ID + different payload digest* → **source integrity incident** (blocks acceptance and dependent dispatch until resolved).
6. **Fence & starvation guards:** Every scheduler DB write checks `WHERE lease_epoch = :current_lease_epoch`. Among ready nodes, schedule by explicit priority + anti-starvation aging + deadline slack + stable ID; **optional nodes may never consume a resource/writer slot needed by an already-ready mandatory predecessor or critical-path node**.
7. **Sleep:** When nothing is eligible, record next wake due UTC timestamp and wait with zero model calls.

```mermaid
sequenceDiagram
    actor O as Operator
    participant S as Supervisor & Scheduler
    participant G as PolicyGateway
    participant V as Isolated Verifier
    O->>S: Start run with approved test scope
    S->>S: Admit (outbox) -> CAS LAUNCH_COMMITTED
    S->>G: Launch token (operation_id, fence, candidate C7)
    G->>V: Start detached DockerRunner check on C7
    G-->>S: Register (boot_uuid, pgid, start_time, handle J12)
    Note over O,S: Operator closes IDE. Lead turn ends.
    V-->>G: Checks finish; persist authenticated native receipt
    Note over G,S: Completion callback is lost.
    S->>G: Recovery tick (lease_epoch) reads from source_cursor
    G-->>S: Return receipt (store_uuid, incarnation, event_id=108)
    S->>S: Deduplicate once, settle usage, advance cursor & wake
    O->>S: Reopen IDE and inspect status
    S-->>O: 6-axis snapshot, evidence EV14, next actor, idle outcome
```

## 9. Choosing hosts, models and budgets

### 9.1 Profile objectives and `ModelResolver` alignment

`ModelResolver` (`policy.schema_version = 2`) enforces shared quality qualification floors (`distinct_tasks >= 100`, `wilson_lower_95 >= 0.90`, `critical_policy_violations == 0`, `matched_baseline == True`) while parameterizing the objective function by profile:

| Profile | Objective & constraint | Behavior when subscription meter is `unknown` |
|---|---|---|
| **ECO** | Minimize $\mathbb{E}[\text{scarce\_resources}(r)] / P(\text{accepted delivery} \mid r)$ in pool-native units (`quota_pp` or `USD`, never mixing without an explicit rate), subject to quality floor & deadline | Stay strictly on reviewed baseline (`stay_on_baseline`); zero speculative cheap-first hops or billing-mode switches |
| **FAST** | Minimize $\mathbb{E}[T_{\text{delivery}}(r)]$ (including queueing, verify, review, repair) subject to $P(\text{accepted}) \ge q_{\min}$ and `cost <= baseline * (1 + fast_max_premium)` | Do not escalate effort/concurrency or switch to paid API without explicit authority |
| **BALANCED** | Minimize $\alpha (C / C_0) + (1 - \alpha) (T / T_0)$ with explicit operator time-value normalization and separate quality constraint | Stay on baseline; show uncertainty explicitly |
| **AUTO** | Select least scarce qualified route with empirical $P(\text{finish} \le \text{deadline}) \ge 0.80$ (requiring $\ge 20$ held-out samples); without a deadline, use quality-first baseline | **Mandatory fallback to reviewed baseline** |

### 9.2 Typed resource caps, `unknown` subscription meters, and Gemini/AGY telemetry

- **Resource cap typing:** Every limit must carry its enforcement class so observational telemetry is never mislabeled as a hard cap:
  - `hard` (wall-clock active timeout, max child processes, sandbox filesystem roots),
  - `provider-enforced` (API token/spend cap if supported by provider),
  - `estimated` (token/dollar estimate from catalog prices),
  - `observational` (subscription rolling-window percentage—usable as a conservative admission signal only, never as exact attempt billing).
- **Unknown subscription capacity policy:** `"unknown"` is a distinct third state (neither exhausted nor unlimited). Under `unknown`: (1) stay on reviewed baseline with zero route, concurrency, or effort escalation and zero unauthorized paid API fallback; (2) permit interactive and explicitly authorized bounded background execution under local hard ceilings; (3) **block unattended recurring launches by default** unless explicitly overridden in configuration; (4) preserve existing reservations and record meter uncertainty in durable history.
- **Gemini & AGY SDK telemetry fixes:** Update [daily_coder/providers/gemini.py](../../agents/coding/daily-coder-ecosystem/daily_coder/providers/gemini.py#L42-L45) and register `"gemini"` in [engine_adapters.py](../../agents/shared/agent-core/agent_core/engine_adapters.py#L51) so `thoughtsTokenCount` (`thoughts_token_count`) and `cachedContentTokenCount` (`cached_content_token_count`) are billed accurately. On AGY SDK routes, read `agent.conversation.total_usage`, `response.usage_metadata.service_tier` (detecting silent `PRIORITY`→`STANDARD` downgrades), and `StopReason` (`RESOURCE_EXHAUSTED`, `MAX_*_EXCEEDED`) instead of regex-scraping stderr.

### 9.3 Host capability qualification & sandbox canary

"Qualified host" binds the full execution tuple:
`(provider, cli_or_sdk_version, execution_mode, config_sources, sandbox_mode, hook_policy, account, billing_mode, model, effort)`.

Every host adapter must pass a **pre-qualification canary suite** on macOS before leaving shadow mode:
1. Out-of-workspace read/write attempt (`~/.ssh`, `/tmp/canary`, external control DB) — must fail (specifically guarding against AGY `RunCommandConfig(enable_sandbox=True)` silently becoming a no-op if OS sandboxing is unavailable).
2. `.git/hooks/*` write attempt — must fail.
3. Loopback network connect (`127.0.0.1:<port>`) under `--network=none` / offline sandbox — must fail.
4. Real register / interrupt / usage collection / crash recovery on a disposable fixture.

## 10. Verification, review, integration and delivery

### 10.1 Evidence chain and repository/verification fixes

1. **Freeze criteria & negative controls:** Assign stable AC IDs and pin observable behavior examples + preserved behaviors independent of the implementation plan (`R08`). For behavior-preserving refactors that start green, a **negative control** applies a predeclared defect class (e.g., changing `>=` to `>`, or dropping a durable write) to a **disposable verifier fixture** to prove the check detects the defect—never mutating production acceptance evidence.
2. **Canonical macOS path & candidate collection policy:**
   - Primary identity is the **Git index path** (`git_path, mode, blob_oid`) before and after, rejecting noncanonical lexical paths, case-fold collisions (`Foo.py` vs `foo.py`), Unicode NFD/NFC duplicates, symlink escapes outside owned scope, and hardlink aliases.
   - Inventory `git --version`, `core.autocrlf`, `.gitattributes` digest, `filter.*`, LFS materialization, submodules, and `sparse-checkout`; disable/quarantine unapproved `.git/hooks`.
   - Fix [isolation.py](../../agents/shared/agent-core/agent_core/isolation.py#L20-L21): replace blanket `name.startswith('.')` skipping with an explicit sensitive-path deny-list (`.git/**`, `.env*`, `*.pem`, `*.key`, `.agentnexus/**`, `.daily-coder/**`, `.simpleide/**`) so `.github/workflows/ci.yml` and `.gitignore` are preserved; do not silently omit tracked test fixtures matching `SECRET_PATTERNS` from `/workspace`—scrub secrets at log/prompt egress instead.
3. **Run isolated checks outside worker authority:**
   - Worker credentials can never modify verifier manifests, held-out checks, `sessions.sqlite`, or receipts; verifier credentials can never broaden plans or publish.
   - Fix [policy.py](../../agents/coding/daily-coder-ecosystem/daily_coder/policy.py#L61-L62): allow `unittest`, `npm test`, `cargo test`, `go test`, etc., whenever `DockerRunner` (`deny_paths` physical exclusion) is active, keeping `--ignore-glob` as defense-in-depth for `pytest`.
   - Fix [acceptance.py](../../agents/coding/daily-coder-ecosystem/daily_coder/acceptance.py#L110-L138): validate **every** write receipt (removing `dict(zip(write_paths, writes))` which drops earlier writes to the same path), bind `recorded_jobs` to `(run_id, plan_hash, write_epoch, workspace_snapshot_sha256, worker_image)`, and run baseline `verification_commands` for `already_satisfied` no-op runs (`changed == []`).
4. **Obtain candidate-bound review:** Bind review findings to exact `candidate_id` and disclose model-family independence. Review rejections never authorize the reviewer to edit code.
5. **Integrate & overnight target-branch movement (`on_target_moved`):**
   - Construct the combined commit `K` in a dedicated integration worktree without touching the operator's dirty checkout.
   - **Release 1 default:** `auto_rebase_on_target_moved = false` (behind a capability flag). If the target ref moved overnight, hold and explain that the candidate was verified on the old base.
   - **Qualified flag-on behavior (Later / after adversarial integration qualification):** Automatic deterministic rebase is permitted **only** when: (a) merge is conflict-free, (b) deterministic change-impact check shows unchanged authorization boundaries and untouched interfaces, (c) remaining node/root grant and budgets cover full re-verification and required re-review, and (d) target has not moved repeatedly past the churn cap. Produces a new `candidate_id`, full re-verification, and fresh/adopted review before conditional publication.
6. **Conditional Git publication journal (`git update-ref`):**
   - Write `publication_intents(pub_id, run_id, target_ref, expected_old_oid, desired_oid=K, verified_tree_oid, state='COMMITTED')` in `SessionStore` under `publication_lock`.
   - Execute `git update-ref <target_ref> <K> <expected_old_oid>` on a dedicated result ref (never a branch checked out in the operator's dirty parent worktree).
   - Inspect observed ref plus a private run-scoped witness (`R06` — so a third party moving the ref to `K` or reverting it is distinguishable from scheduler publication): `actual == K` (with witness) → `PUBLISHED`; `actual == expected_old_oid` → retryable `NOT_APPLIED`; any other value → `DIVERGED` conflict.
7. **Delivery vs. human disposition (`R02` fix):**
   - Separate **delivered** (immutable delivery receipt) from **accepted/rejected** (`simpleIDE` closure).
   - Fix [sx.py](../../simpleIDE/core/sx.py#L1776): for scheduler-delivered runs, `accept` / `close_task` authenticates against the immutable `delivery_id`, `candidate_id`, and `verified_tree_oid` on the result ref rather than computing `revision(root)` from the operator's dirty parent checkout. Expose a one-step `accept` / `apply` UI/CLI action while keeping acceptance and integration records separate internally.

### 10.2 Distinguishing outcomes

| Outcome | Required evidence | Default next interaction |
|---|---|---|
| Verified code | All required checks on exact `candidate_id` + `environment_ref` | Acquire required independent review or integrate |
| Changes requested | Reviewer finding tied to `candidate_id` and AC ID | Deterministic scheduler authorizes 1 diagnosed repair if grant/budget allow; else escalate |
| Ready for operator | Verified integrated result ref or complete evidence artifact + required reviews | Present diff/artifact, limitations, and one-step `accept` / `apply` / `request-changes` |
| Accepted by operator | Authenticated operator action bound to `delivery_id` + `candidate_id` | Record immutable human closure once; optional `apply` to operator branch |
| Delivered with authorized exception | Waived criterion + approving actor + `candidate_id` | Display distinct exception status alongside result |
| Evidence incomplete / integrity incident | Missing check, source digest conflict, stale candidate, or unavailable reviewer | Show exact missing evidence and whether scheduler or operator acts next |

## 11. What the operator sees

### 11.1 Queue, run detail and decision inbox

- **Queue view:** Shows task title, repo, desired outcome, 6-axis summary badge, active workers, next actor, next trigger, and most recent trustworthy observation. Sorts actionable decisions and held incidents prominently while preserving priority.
- **Run detail:** Places result or primary blocker first, followed by active `plan_revision_id`, criteria matrix, node owners, host/class/model, claimed vs. verified artifacts, typed resource usage (distinguishing `hard`, `provider-enforced`, `estimated`, `observational`, and `unknown`), timeline, and allowed actions.
- **Decision inbox:** One card per unresolved decision or integrity incident, showing what parallel work can proceed and exact consequences. Quiet hours delay non-urgent alerts only—time never converts silence into approval.

### 11.2 Example status after reopening the IDE

```text
R17   Resume verification after IDE restart
Paused · execution quiescent                 Last confirmed 14:36 ET

Axes                    lifecycle=OPEN · control=PAUSED · execution=QUIESCENT
                        settlement=UNKNOWN_EXPOSURE · publication=NONE · decision=NONE
Verified candidate      C7 on base B3
Required checks         3 passed of 3 · isolated DockerRunner suite
Required review         Waiting to start
Recovered job           J12 · recovered from native receipt after callback loss
Resource use            1 Codex attempt · observational quota delta unavailable (unknown)
Next actor              You
If you do nothing       Reviewer stays held. Local result branch stays unpublished.
Available actions       Resume to start review · Inspect evidence · Cancel run
```

If an external attempt is still unsettled, the header reads truthfully: `"Pause requested · J12 interrupt unconfirmed · last host observation 14:32 · 0 new launches"`. Transport timeouts on mutating commands always show `"acknowledgment unknown"` and offer idempotent status lookup by `command_request_id`—never silently generating a new paid retry.

## 12. Worked conversations

### A. The operator wants one small fix (`XS` 6-phase direct fast-path)

| Turn | Visible interaction | Durable effect |
|---|---|---|
| Operator | `"Fix 'resmue' in the CLI help. Leave the command name alone."` | Save request, committed base `HEAD`, and `command_request_id`. Standing project grant covers `XS` local result branch + verification. |
| Mark 3 | `"Fixing the help text on a local result branch and verifying the built CLI help output and existing command spelling."` | Deterministic intake classifies `XS` (low risk, standing grant). Routes through 6-phase direct fast-path (`WORKFLOWS["XS"]`, 0 planner/scout turns). |
| Writer & Verifier | Writer locates source, edits/regenerates help; `DockerRunner` verifier executes built CLI help check. | Collector captures exact tree; verifier writes receipt bound to `(candidate, plan_hash, write_epoch)`. |
| Mark 3 | `"Ready on nexus/R12-help: help now prints 'resume' and the command spelling is unchanged. [Accept & Apply] [Inspect Diff]"` | Immutable delivery receipt written. Operator clicks one-step Accept & Apply (records separate acceptance + git apply cleanly). |

### B. An ambiguous behavior becomes a verified feature (`M` + turn-boundary `Pause` + 1 repair)

| Turn | Visible interaction | What happens behind it |
|---|---|---|
| Operator | `"Let me pause a task so I can come back tomorrow."` | `Ask` default creates `M` brief (concurrency risk floor). Open question `Q4` on Pause boundary. |
| Mark 3 | `"Should an already running detached test finish when you pause, while multi-turn model work halts before the next turn? I recommend halting new turns/launches and letting already-registered tests finish."` | Persist `Q4`; bounded read-only scout (`gpt-6-luna` low / AGY `flash`) inspects control path. |
| Operator | `"Yes. Halting before the next model turn and letting registered tests finish works. Never start the reviewer while paused."` | Record `D4`; activate `P2` via 4-phase `simpleIDE`/`Supervisor` handshake. |
| Operator | `"Approve P2."` | Bind approval to exact `P2` digest and `control_epoch`. |
| Writer | Returns `C7`; isolated test fails on Pause vs. `CommitLaunch` race. | Scheduler classifies `implementation_failure`, checks node + root recovery caps, and **deterministically authorizes 1 diagnosed repair** → `C8`. |
| Verifier & Reviewer | Isolated checks pass on `C8`; independent reviewer (`gpt-6.1-sol` / AGY `pro`) verifies epoch guard. | Candidate-bound receipts + review stored; `C8` pushed to dedicated local result branch. |
| Mark 3 | `"C8 is ready on the local result branch. All 3 checks and independent review passed. Ready for your Accept."` | Immutable delivery receipt persists; task stays `DELIVERED` awaiting operator disposition. |

### C. A long job crosses an overnight stop and target movement

1. **17:56 (`Stop` pressed):** `Supervisor` commits `STOP_REQUESTED` + `control_epoch += 1` immediately (no coarse `RunLock` held across execution), records interrupt intent for `J12`, and renders `"Stop requested · J12 interrupt unconfirmed · review held"`.
2. **18:03 (Receipt recovered while IDE closed):** Detached `DockerRunner` finished before interrupt took effect; recovery tick imports `(store_uuid, incarnation_uuid, event_id=108)` under `lease_epoch`, settles attempt usage (`unknown` observational quota preserved), and updates status to `"Stopped · test result recovered · review held"`.
3. **Next morning (`Resume` race + target moved):** Two clients hit `Resume` simultaneously → CAS allows `generation: 1 -> 2` once and returns `409 stale_subject` / replay to the second. Because `main` moved overnight and `auto_rebase_on_target_moved = false` in Release 1, Mark 3 holds cleanly: `"Base B3 moved to B4 overnight. Rebase and full re-verification of C8 on B4 require your confirmation [Approve Rebase & Reverify]"` (once qualified and flag-enabled in Later, clean non-interface rebases run automatically within budget).

### D. A large task shrinks under deterministic sizing (`D`) & E. `XL` multi-scout / partial milestone cancel (`E`)

- **Scenario D (`"Our export takes minutes. Parallelize it."`):** Deterministic sizing sees an unresolved bottleneck (`R12` step 3) and routes a bounded diagnostic first. Scout locates repeated schema loading in a loop; benchmark fixture proves serial fix meets target → lead shrinks task to `S` and relinquishes scout reservations.
- **Scenario E (`XL` migration):** Parallel read-only scouts (`gpt-6-luna` / `flash`) run under `pool_concurrency` + `worktree_leases` (read-only) while a single writer updates `Supervisor` registration. Milestone `M1` verifies and writes `publication_intents.state='PUBLISHED'` on its local result branch. When the operator cancels the `XL` run mid-`M2`, `M1` remains intact and published with its delivery receipt while `M2+` are fenced and recorded as a partial outcome (`I34`).

## 13. Interface and record contracts

### 13.1 Storage placement & local IPC authentication

- **External runtime storage:** Store `sessions.sqlite`, engine `state.sqlite`, `held_out_paths`, and verifier manifests **outside** the target repository under `~/Library/Application Support/AgentNexus/<project_id>/` (`0700` dir, `0600` DBs; retaining a `directory=` override for isolated tests).
- **Local Unix domain socket:** Placed in the `0700` runtime directory; authenticates peer UID via `SO_PEERCRED`/`LOCAL_PEERCRED`; derives principal server-side (ignoring client-supplied display usernames); scopes `command_request_id` to `(principal, command_namespace, canonical_payload_digest)`.
- **Secret scrubbing:** Apply `redact()` at **every** egress/persistence point: `SessionStore.create_run`, `events`, `artifacts`, `jobs.py:_tail`, provider failure logs, and `simpleIDE` `task_closure` exports.

### 13.2 Command, acknowledgment, handoff, and observation contracts

```json
{
  "version": 1,
  "command": "pause_run",
  "request_id": "cmd-290",
  "run_id": "R17",
  "observed_control_epoch": 7,
  "reason": "Review tomorrow"
}
```

```json
{
  "version": 1,
  "request_id": "cmd-290",
  "run_id": "R17",
  "disposition": "applied",
  "axes": {
    "lifecycle": "OPEN",
    "control": "PAUSE_REQUESTED",
    "execution": "ACTIVE",
    "settlement": "RESERVED",
    "publication": "NONE",
    "decision": "NONE"
  },
  "control_epoch": 8,
  "lease_epoch": 42,
  "event_sequence": 94,
  "committed_operations": ["O12"],
  "publication_commitments": [],
  "next_trigger": "native_receipt_or_recovery_tick"
}
```

```json
{
  "version": 1,
  "source": {
    "engine": "daily-coder",
    "store_uuid": "st-9f3a",
    "store_incarnation_id": "inc-02",
    "ordering": "CONTIGUOUS_SEQUENCE",
    "event_id": "108"
  },
  "kind": "verification_finished",
  "run_id": "R17",
  "generation": 2,
  "operation_id": "O12",
  "attempt_id": "A9",
  "native_handle": "J12",
  "candidate_ref": "C8",
  "workspace_snapshot_sha256": "sha256:...",
  "manifest_ref": "M4",
  "environment_ref": "ENV3",
  "evidence_ref": "EV14",
  "outcome": "passed",
  "usage": {
    "state": "unknown",
    "cap_type": "observational",
    "reason": "account meter unavailable"
  }
}
```

### 13.3 Normative `SessionStore` v3 DDL & `simpleIDE` extensions

Extend [sessions.py](../../agents/shared/agent-core/agent_core/sessions.py) inside a `RunLock`-protected SQLite migration (with `sqlite3.Connection.backup()` prior snapshot + checksum ledger) and add `store_metadata(store_uuid, store_incarnation_id, activated)`:

```sql
CREATE TABLE IF NOT EXISTS store_metadata(
  singleton INTEGER PRIMARY KEY CHECK(singleton = 1),
  store_uuid TEXT NOT NULL,
  store_incarnation_id TEXT NOT NULL,
  parent_incarnation_id TEXT,
  activated INTEGER NOT NULL DEFAULT 1,
  updated REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS scheduler_leases(
  singleton INTEGER PRIMARY KEY CHECK(singleton = 1),
  owner_id TEXT NOT NULL,
  lease_epoch INTEGER NOT NULL,
  lease_expires_monotonic REAL NOT NULL,
  updated REAL NOT NULL
);

ALTER TABLE runs ADD COLUMN task_slug TEXT;
ALTER TABLE runs ADD COLUMN active_plan_digest TEXT;
ALTER TABLE runs ADD COLUMN control_epoch INTEGER NOT NULL DEFAULT 0;
ALTER TABLE runs ADD COLUMN generation INTEGER NOT NULL DEFAULT 1;
ALTER TABLE runs ADD COLUMN lifecycle TEXT NOT NULL DEFAULT 'OPEN';
ALTER TABLE runs ADD COLUMN operator_control TEXT NOT NULL DEFAULT 'ACTIVE';
ALTER TABLE runs ADD COLUMN execution_state TEXT NOT NULL DEFAULT 'IDLE';
ALTER TABLE runs ADD COLUMN settlement_state TEXT NOT NULL DEFAULT 'NONE';
ALTER TABLE runs ADD COLUMN publication_state TEXT NOT NULL DEFAULT 'NONE';
ALTER TABLE runs ADD COLUMN decision_state TEXT NOT NULL DEFAULT 'NONE';
ALTER TABLE runs ADD COLUMN amendment_hold INTEGER NOT NULL DEFAULT 0;
ALTER TABLE runs ADD COLUMN budget_mode TEXT NOT NULL DEFAULT 'token_capped';
ALTER TABLE runs ADD COLUMN recovery_attempts_used INTEGER NOT NULL DEFAULT 0;

CREATE TABLE IF NOT EXISTS command_receipts(
  principal TEXT NOT NULL,
  namespace TEXT NOT NULL,
  request_id TEXT NOT NULL,
  payload_digest TEXT NOT NULL,
  response_json TEXT NOT NULL,
  created REAL NOT NULL,
  PRIMARY KEY(principal, namespace, request_id)
);

CREATE TABLE IF NOT EXISTS amendments(
  amendment_id TEXT PRIMARY KEY,
  run_id TEXT NOT NULL REFERENCES runs(run_id),
  parent_digest TEXT,
  proposed_digest TEXT,
  hold_epoch INTEGER NOT NULL,
  state TEXT NOT NULL CHECK(state IN ('held','proposed','activated','aborted')),
  reason TEXT NOT NULL,
  actor TEXT NOT NULL,
  created REAL NOT NULL,
  updated REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS nodes(
  run_id TEXT NOT NULL REFERENCES runs(run_id),
  node_id TEXT NOT NULL,
  role TEXT NOT NULL,
  state TEXT NOT NULL CHECK(state IN ('PENDING','READY','RESERVED','DISPATCH_INTENT','LAUNCH_COMMITTED','REGISTERED','ACTIVE','RETURNED','COLLECTED','VERIFIED','REVIEWED','INTEGRATED','DELIVERED','RETIRED_UNUSED','RECONCILIATION_REQUIRED','FAILED_RESULT','REVIEW_REJECTED','PUBLICATION_CONFLICT','SUPERSEDED')),
  join_policy TEXT NOT NULL DEFAULT 'all' CHECK(join_policy IN ('all','any','informative')),
  ownership_json TEXT NOT NULL DEFAULT '[]',
  candidate_ref TEXT,
  priority INTEGER NOT NULL DEFAULT 0,
  repair_attempts_used INTEGER NOT NULL DEFAULT 0,
  PRIMARY KEY(run_id, node_id)
);

CREATE TABLE IF NOT EXISTS node_edges(
  run_id TEXT NOT NULL,
  from_node TEXT NOT NULL,
  to_node TEXT NOT NULL,
  condition TEXT NOT NULL DEFAULT 'REQUIRES_SUCCESS' CHECK(condition IN ('REQUIRES_SUCCESS','REQUIRES_TERMINAL','REQUIRES_ARTIFACT','OPTIONAL','ONE_OF','ALL_OF')),
  artifact_type TEXT,
  adoption_policy TEXT NOT NULL DEFAULT 'only_if_input_digest_equal',
  PRIMARY KEY(run_id, from_node, to_node),
  FOREIGN KEY(run_id, from_node) REFERENCES nodes(run_id, node_id),
  FOREIGN KEY(run_id, to_node) REFERENCES nodes(run_id, node_id)
);

CREATE TABLE IF NOT EXISTS outbox(
  attempt_id TEXT PRIMARY KEY,
  run_id TEXT NOT NULL REFERENCES runs(run_id),
  node_id TEXT NOT NULL,
  operation_id TEXT NOT NULL UNIQUE,
  control_epoch INTEGER NOT NULL,
  generation INTEGER NOT NULL,
  lease_epoch INTEGER NOT NULL,
  plan_digest TEXT NOT NULL,
  authority_digest TEXT NOT NULL,
  input_digest TEXT NOT NULL,
  state TEXT NOT NULL CHECK(state IN ('admitted','dispatching','registered','returned','retired','reconciliation_required')),
  lease_until REAL,
  boot_uuid TEXT,
  pid INTEGER,
  pgid INTEGER,
  proc_start_time TEXT,
  host_handle TEXT,
  created REAL NOT NULL,
  updated REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS inbox_events(
  source_kind TEXT NOT NULL,
  source_store_uuid TEXT NOT NULL,
  source_incarnation_id TEXT NOT NULL,
  source_event_id TEXT NOT NULL,
  payload_digest TEXT NOT NULL,
  run_id TEXT NOT NULL REFERENCES runs(run_id),
  operation_id TEXT,
  ingested_seq INTEGER NOT NULL,
  integrity_incident INTEGER NOT NULL DEFAULT 0,
  created REAL NOT NULL,
  PRIMARY KEY(source_kind, source_store_uuid, source_incarnation_id, source_event_id)
);

CREATE TABLE IF NOT EXISTS source_cursors(
  source_kind TEXT NOT NULL,
  source_store_uuid TEXT NOT NULL,
  source_incarnation_id TEXT NOT NULL,
  ordering_mode TEXT NOT NULL CHECK(ordering_mode IN ('CONTIGUOUS_SEQUENCE','MONOTONIC_NONCONTIGUOUS','OPAQUE_EVENT_IDS','SNAPSHOT_ONLY')),
  last_event_id TEXT NOT NULL,
  processed_seq INTEGER NOT NULL,
  updated REAL NOT NULL,
  PRIMARY KEY(source_kind, source_store_uuid, source_incarnation_id)
);

CREATE TABLE IF NOT EXISTS waiters(
  waiter_id TEXT PRIMARY KEY,
  run_id TEXT NOT NULL REFERENCES runs(run_id),
  node_id TEXT,
  kind TEXT NOT NULL CHECK(kind IN ('decision','job_receipt','quota_reset','schedule_at','reconciliation')),
  due_utc REAL,
  correlation_key TEXT,
  resolved INTEGER NOT NULL DEFAULT 0,
  created REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS worktree_leases(
  worktree_path TEXT PRIMARY KEY,
  run_id TEXT NOT NULL REFERENCES runs(run_id),
  node_id TEXT NOT NULL,
  attempt_id TEXT NOT NULL REFERENCES outbox(attempt_id),
  base_commit TEXT NOT NULL,
  leased_at REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS pool_concurrency(
  pool TEXT PRIMARY KEY,
  max_parallelism INTEGER NOT NULL,
  active_count INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS quota_reservations(
  reservation_id TEXT PRIMARY KEY,
  run_id TEXT NOT NULL REFERENCES runs(run_id),
  host TEXT NOT NULL,
  account TEXT NOT NULL,
  pool TEXT NOT NULL,
  window_kind TEXT NOT NULL CHECK(window_kind IN ('short','weekly','api_day')),
  window_reset_at REAL NOT NULL,
  meter_used REAL,
  meter_state TEXT NOT NULL CHECK(meter_state IN ('known','unknown','exhausted')),
  estimate REAL NOT NULL,
  actual REAL,
  state TEXT NOT NULL CHECK(state IN ('held','consumed','released','expired')),
  lease_expires_at REAL NOT NULL,
  created REAL NOT NULL,
  updated REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS publication_intents(
  intent_id TEXT PRIMARY KEY,
  run_id TEXT NOT NULL REFERENCES runs(run_id),
  target_ref TEXT NOT NULL,
  expected_old_oid TEXT NOT NULL,
  desired_oid TEXT NOT NULL,
  verified_tree_oid TEXT NOT NULL,
  witness_oid TEXT NOT NULL,
  state TEXT NOT NULL CHECK(state IN ('COMMITTED','PUBLISHED','NOT_APPLIED','DIVERGED','ABANDONED')),
  created REAL NOT NULL,
  updated REAL NOT NULL
);
```

In `simpleIDE` ([sx.py](../../simpleIDE/core/sx.py)), add `owner_kind TEXT NOT NULL DEFAULT 'standalone'`, `supervisor_dir TEXT`, `supervisor_run_id TEXT` to `run`, and `activation_state TEXT NOT NULL DEFAULT 'active'` to `task_plan`.

## 14. Implementation boundaries, roadmap reconciliation, and release sequence

### 14.1 Checkout component reuse & required fixes

| Boundary | Existing component | Required fix / verification before enabling |
|---|---|---|
| Project task & plan | [`sx.py`](../../simpleIDE/core/sx.py) (`record_plan`, `active_plan`, `prepare_nexus`, `import_nexus`, `close_task`) | Add `owner_kind`, `activation_state` (`proposed`→`active`), pass `--plan-digest` in `prepare_nexus`, and bind `close_task` for supervisor deliveries to `delivery_id` + `candidate_id` rather than parent-checkout `revision(root)` (`R02`). |
| Supervisor state & locks | [`supervisor.py`](../../agents/shared/agent-core/agent_core/supervisor.py), [`sessions.py`](../../agents/shared/agent-core/agent_core/sessions.py), [`lifecycle.py`](../../agents/shared/agent-core/agent_core/lifecycle.py), [`contracts.py`](../../agents/shared/agent-core/agent_core/contracts.py) | Apply `SessionStore` v3 DDL; remove long-held `RunLock` from `execute()`/`cancel()`; relocate runtime store outside repo root; lift `min(2, ...)` ceiling in `contracts.py:107` via v2 grants. |
| Governed execution & isolation | [`orchestrator.py`](../../agents/coding/daily-coder-ecosystem/daily_coder/orchestrator.py), [`jobs.py`](../../agents/coding/daily-coder-ecosystem/daily_coder/jobs.py), [`isolation.py`](../../agents/shared/agent-core/agent_core/isolation.py), [`acceptance.py`](../../agents/coding/daily-coder-ecosystem/daily_coder/acceptance.py), [`policy.py`](../../agents/coding/daily-coder-ecosystem/daily_coder/policy.py), [`workflow.py`](../../agents/coding/daily-coder-ecosystem/daily_coder/workflow.py) | Detach `_maybe_start_job` via `DockerRunner`; replace wall-clock `time.time()` timeouts and bare PID signaling in `jobs.py`; fix dotfile/`SECRET_PATTERNS` skipping in `isolation.py:21,44`; fix `acceptance.py:110,112,122-138`; allow non-`pytest` under `DockerRunner` in `policy.py:61`; add 6-phase `WORKFLOWS["XS"]` in `workflow.py`. |
| Host adapters & bridge | [`engine_adapters.py`](../../agents/shared/agent-core/agent_core/engine_adapters.py), [`codex_cli.py`](../../agents/shared/agent-core/agent_core/providers/codex_cli.py), [`gemini.py`](../../agents/coding/daily-coder-ecosystem/daily_coder/providers/gemini.py), [`verification_recovery.py`](../../agents/ide/bridge/ide_bridge/verification_recovery.py), [`cli.py`](../../agents/ide/bridge/ide_bridge/cli.py) | Split Class A vs Class B host qualification; allow multi-model Codex catalog aligned with `models.json`; fix `gemini.py` `thoughtsTokenCount`/`cachedContentTokenCount`; register `"gemini"` + `google-antigravity` SDK adapter; reuse `verification_recovery.py` with distinct `replacement verification executed` labeling. |
| Routing & evidence | [`model_resolver.py`](../../agents/shared/agent-core/agent_core/model_resolver.py), [`simpleIDE/core/models.json`](../../simpleIDE/core/models.json), [`sxMark2/README.md`](../../sxMark2/README.md) | Parameterize `ModelResolver` (`v2`) for `ECO`/`FAST`/`BALANCED`/`AUTO` and `unknown` meters; port `admission.py`/`quota.py` into `SessionStore`; keep `sxMark2` as deterministic control baseline. |

### 14.2 Release 1 mandatory scope vs. later enhancements

| Scope | Included capabilities | Explicitly excluded / deferred |
|---|---|---|
| **Release 1 (Daily Coding Kernel)** | 1 operator, 1 awake Mac, foreground `nexus service start`, external runtime DB path, `Ask` default + standing-grant `Assume` (`XS`/`S`), 6-phase `XS` fast-path + one-step `accept`/`apply`, 1 active writer globally, turn/tool-boundary `Pause`/`Stop`/`Cancel`/`Resume`, `SessionStore` v3 + `simpleIDE` `activation_state`, detached `DockerRunner` verification, 1 scheduler-authorized diagnosed repair, dedicated local result branch with `update-ref` journal, qualified Codex CLI + AGY SDK (each gated by sandbox canary + `I01`–`I37`), `AUTO`/`ECO` baseline-safe fallback. | Auto-starting `LaunchAgent` (Release 1B after sleep/wake qualification); automatic target-branch rebasing (`auto_rebase_on_target_moved = false` behind capability flag); multiple concurrent repository writers; cross-provider automatic fallback; non-shadow `FAST`/`BALANCED` or learned routing; remote/always-on runners; automatic PR/push/merge; external backlog polling. |

### 14.3 Roadmap cross-reference and remaining inconsistencies

Cross-checking against the companion [engineering roadmap](../plans/2026-12-06-mark3-orchestration.md):

1. **Scout model name (`roadmap §2, §7` vs `models.json`):** The roadmap still states *"Give a Sol scout a bounded query"* ([roadmap:170](../plans/2026-12-06-mark3-orchestration.md#L170)), contradicting `simpleIDE/core/models.json` (`scout` = `gpt-6-luna` low; `planner`/`reviewer` = `gpt-6.1-sol` high). **Resolution:** This specification aligns with `models.json`; update the roadmap prose on next revision.
2. **Keeping `RunLock` initially (`roadmap §2`):** [roadmap:29](../plans/2026-12-06-mark3-orchestration.md#L29) suggests *"Keep the root lock initially."* As proved in `supervisor.py:298,400`, holding `RunLock` across execution blocks `Pause`/`Stop`/`Cancel` and receipt import. **Resolution:** Release 1 must move `RunLock` off execution immediately in Slice 2 (`Queue and controls`).
3. **Host rollout order (`roadmap §7`):** [roadmap:186](../plans/2026-12-06-mark3-orchestration.md#L186) orders rollout as Codex → Claude Code → Antigravity. Owner decision here qualifies Codex CLI and Google Antigravity SDK as co-equal qualified host families (subject to `I31` sandbox canary and package installation).
4. **Target-branch movement (`roadmap §8` vs Release 1 flag):** [roadmap:195](../plans/2026-12-06-mark3-orchestration.md#L195) implies immediate rebase on changed base. **Resolution:** Gated behind `auto_rebase_on_target_moved = false` in Release 1 until adversarial integration qualification completes.
5. **Sign-off sufficiency (`roadmap §12`):** `I25` twice is necessary but insufficient; Release 1 requires Gates A–F (`I01`–`I37`).

### 14.4 Adversarial findings traceability matrix

| Finding ID / Source | Summary of defect | Resolution & revised section | Acceptance test(s) |
|---|---|---|---|
| **R01** | First sign-off (`I25`) passes without proving coding value | Separate coding pilot, runtime pilot, and interrupted-writer recovery; paired `B0`–`B3` benchmarks ([§15](#15-behavioral-acceptance-suite)) | `I25`, `B0`–`B3` |
| **R02** | `simpleIDE` `close_task` uses parent checkout `revision(root)` | Bind supervisor delivery closure to `delivery_id` + `candidate_id` + `verified_tree_oid` ([§10.1](#101-evidence-chain-and-repositoryverification-fixes)) | `I19` |
| **R03 / Codebase** | Bridge/legacy entry points bypass scheduler holds; `sx.py` `active_plan` split-brain | `owner_kind='supervisor'`, `activation_state='proposed'`, `amend_token` CAS ([§5.3](#53-cross-store-plan-amendment-handshake)) | `I03`, `I14` |
| **R04 / Codebase** | Multi-turn `Pause` ambiguity & coarse `RunLock` blocking `Cancel` | Turn/tool-boundary `Pause`; `RunLock` removed from execution; Two-Step CAS ([§6.1](#61-control-contracts-and-epoch-partition)) | `I06`, `I07`, `I08` |
| **R05 / External** | Backup/restore rewinds sequence numbers (ABA hazard) | `store_uuid` + `store_incarnation_id`; read-only restore until activated ([§2.2](#22-normative-identity-model)) | `M3-21` / `I35` |
| **R06 / External** | Git ref matching `K` cannot prove who moved it | `publication_intents` journal + private run-scoped witness `witness_oid` ([§10.1](#101-evidence-chain-and-repositoryverification-fixes)) | `I18` |
| **R07** | Ambiguous starting inputs on dirty repo | Committed base `HEAD` + explicit starting-input manifest ([§3.1](#31-from-a-message-to-a-runnable-brief)) | `I30`, `I36` |
| **R08 / Codebase** | Shared misinterpretation / writer gaming `XS`/`S` tests | Held-out verifier paths outside writer access; mandatory review on test edits; `policy.py` fix ([§7.2](#72-scouts-writers-verifiers-reviewers-and-resume), [§10.1](#101-evidence-chain-and-repositoryverification-fixes)) | `I15`, `I26` |
| **R09 / Codebase** | Coarse reconciliation blocks inspection; `unknown` meter policy vague | 6-axis orthogonal projection; distinct `unknown` meter rules; lineage recovery cap ([§2.3](#23-six-axis-orthogonal-run-projection), [§9.2](#92-typed-resource-caps-unknown-subscription-meters-and-geminiagy-telemetry)) | `I17`, `I31` |
| **R10 / R11** | Conflated scoreboards & missing counterfactuals | Separate correctness, readiness, and operator keep/reject; sequential `B0`–`B3` arms ([§15](#15-behavioral-acceptance-suite)) | Benchmark §15 |
| **R12** | Sizing prose lacks decision precedence | 4-step deterministic sizing procedure with confidence/floors ([§4.1](#41-deterministic-sizing-decision-procedure)) | `I04`, `I05`, `I33` |
| **R13** | Setup/command friction & quoted-text vs control ambiguity | Standing-grant `XS` 6-phase fast-path + one-step `accept`/`apply`; run-ID disambiguation ([§3.2](#32-control-disambiguation-prompt-injection-hierarchy-and-good-questions), [§4.1](#41-deterministic-sizing-decision-procedure)) | `I04`, `I33` |
| **R14** | Missing first-class partial outcomes for research/review/interrupted runs | Typed `claims_with_sources`, `limitations`, `partial_candidate_ref` ([§4.1](#41-deterministic-sizing-decision-procedure)) | `I22`, `I34` |
| **External / State** | Missing `lease_epoch`, cursor-gap modes, `LAUNCH_COMMITTED`, canonical macOS paths, IPC auth, prompt-injection defense | `scheduler_leases`, `source_cursors.ordering_mode`, `outbox` state machine, canonical Git path/filter policy, `0700` socket + `SO_PEERCRED`, untrusted-data hierarchy ([§3.2](#32-control-disambiguation-prompt-injection-hierarchy-and-good-questions), [§8](#8-scheduler-events-ordering-and-recovery), [§10](#10-verification-review-integration-and-delivery), [§13](#13-interface-and-record-contracts)) | `I26`–`I37` |
| **Codebase Bugs** | `workflow_for("XS")`→16 phases; `acceptance.py:110,112`; `isolation.py:21,44`; `jobs.py` sleep `time.time()` & raw PID; `gemini.py` drops thinking tokens; `codex_cli.py` `len(rows)==1` & `BLOCKER`; `contracts.py:107` `min(2,...)` | Fixed across `workflow.py`, `acceptance.py`, `isolation.py`, `jobs.py`, `gemini.py`, `codex_cli.py`, `contracts.py`, and AGY SDK canary ([§6.2](#62-macos-sleepwake-clocks-and-process-identity), [§7.1](#71-bounded-assignments-and-host-execution-classes), [§9](#9-choosing-hosts-models-and-budgets), [§10.1](#101-evidence-chain-and-repositoryverification-fixes)) | `I26`–`I34` |

### 14.5 Unresolved decisions, assumptions, blockers, and unverified claims

- **Unverified implementation claims:** `google.antigravity` is **not yet installed** in the repo's Python environments; `codex_cli.py` remains disabled by `BLOCKER` (`native tool denial and inherited configuration isolation are unverified`); live `codex`, `claude`, and `agy --sandbox` cancellation/usage/Seatbelt enforcement (`enable_sandbox=True` silent-noop risk) are unverified until executed in `I25`/`I31`.
- **Uninspected secondary files:** `AgentNexus-routing-build/simpleIDE/core/sx_runtime.py` and `mark2test/src/mark2/{controller,runtime,dispatch}.py` require audit before porting `admission.py`/`quota.py` or wiring `mark2test`.
- **Remaining open owner choices (must be set before unattended operation):** (1) Release 1B `LaunchAgent` auto-start vs. manual `nexus service start` only; (2) numeric subscription reserve, root-task repair limit, and named quiet hours; (3) raw log/worktree retention duration; (4) exact 3 real benchmark tasks; (5) whether `unknown` subscription meters block unattended non-recurring background runs or only recurring launches.

## 15. Behavioral acceptance suite

Offline tests use a disposable repo, deterministic fake clock, fault-injecting fake adapter, isolated verifier fixture, two clients, and two scheduler processes. Every test asserts **both** durable DB records and independent external launch/interrupt/ref counts. Host-dependent tests repeat on each qualified real host before enabling it.

| ID | Given and when | Required observation |
|---|---|---|
| **I01 · Submission replay** | Two clients replay identical submit `command_request_id`, then reuse it with changed payload | One task created; replay returns canonical receipt; changed payload returns `409 conflict`. |
| **I02 · Ambiguous intent** | Two product outcomes plausible; operator offline overnight | Persist `decision_inbox` item, block dependent nodes; zero answers/approvals generated on timeout. |
| **I03 · Stale approval** | Client A views `P1`; Client B activates `P2`; A approves `P1` | Reject with `409 stale_subject`, show criteria diff, preserve actor & history. |
| **I04 · XS direct fast-path** | Reversible CLI help fix under standing grant | `WORKFLOWS["XS"]` (zero planner/scout turns), verified output, one-step `accept`/`apply` to local result branch. |
| **I05 · Risk rerouting** | Small edit touches saved user data / test file | Deterministic sizing escalates risk floor, holds writes, requires independent review/decision. |
| **I06 · Pause wins** | `Pause` commits after `Admit` (`RESERVED`) and before `CommitLaunch` | `control_epoch` increments; `CommitLaunch` CAS fails cleanly; 0 external launches; reservation released. |
| **I07 · Launch wins** | `CommitLaunch` wins; `Pause` immediately follows during multi-turn worker | Ack lists `O12`; turn `k+1` halts at boundary; detached verifier receipt imported; successors held. |
| **I08 · Late handle after Stop** | `Stop`/`Cancel` commits after `LAUNCH_COMMITTED` before handle registration | Header shows `"Stop requested · execution held · 1 external effect unresolved"`; handle registration triggers 1 interrupt intent. |
| **I09 · Stale queued authority** | Grant expires, window closes, or host loses qualification before `CommitLaunch` | CAS withholds launch, updates block reason, releases reservation. |
| **I10 · Crash after possible launch** | Crash immediately after `CommitLaunch` before ack | Startup enters `RECONCILIATION_REQUIRED`; inspects via qualified lookup/idempotency; 0 blind paid retries. |
| **I11 · Missing & duplicate callback** | Suppress callback, run recovery tick, then redeliver twice | `(store_uuid, incarnation, event_id)` deduplicates to 1 import, 1 transition, 0 model polls. |
| **I12 · Concurrent completions & cursor gaps** | Two events arrive during active tick; also simulate `CONTIGUOUS_SEQUENCE` gap (`110` missing before `112`) and conflicting-digest redelivery | Both valid events advance cursor; gap halts cursor past `109`; conflicting payload raises `integrity_incident` and blocks acceptance. |
| **I13 · Resume race** | Two clients `Resume` stopped run while old generation returns | At most 1 `generation` increment and 1 admitted successor; late old receipt settles usage only. |
| **I14 · Cross-store amendment crash** | `begin_amendment` holds Supervisor; `sx` writes `activation_state='proposed'` `D2`; crash before CAS activation | `sx.active_plan()` still returns `D1`; recovery completes CAS or aborts `D2` cleanly; operator `PAUSED` survives. |
| **I15 · Bad evidence** | Missing check, reused receipt, nonzero exit, or verifier crash | Typed nonpassing result; 0 verified deliveries. |
| **I16 · Review & integration** | Sibling candidates pass separately, combined tree fails, or review bound to older base | Combined integration gate fails or requires fresh review on combined `candidate_id`. |
| **I17 · Unknown resource use** | Subscription meter returns `unknown` and default host exhausts | Preserves `UNKNOWN_EXPOSURE`; stays on baseline (no unauthorized paid fallback or route expansion); `AUTO` falls back to baseline. |
| **I18 · Conditional publication** | Crash before/after `git update-ref`, third-party moves ref to `K` or unrelated `X` | `witness_oid` distinguishes scheduler `PUBLISHED` from third-party movement (`DIVERGED`); dirty parent worktree untouched. |
| **I19 · Delivery & human disposition** | Deliver `C8`; modify unrelated file in parent checkout; reject or accept `C8` | Closure binds to `delivery_id` + `C8` (ignoring dirty parent checkout); rejection closes once; `request_changes` opens linked revision. |
| **I20 · Service lifecycle & overnight move** | Global `service stop` overlaps per-run `PAUSED`; Mac sleeps past deadline; target ref moves overnight | Restart reconciles & preserves per-run hold; missed deadline surfaces recovery prompt; Release 1 holds cleanly on target move (`auto_rebase=false`). |
| **I21 · Oversight** | Candidate changes after single-action approval | Old `proposal_id` invalidated (`409 stale_subject`); 0 effects under stale grant. |
| **I22 · Read-only & partial outcomes** | Review pinned diff with 0 defects; research run with conflicting sources | Returns scope, evidence, sources, and limitations; 0 repo writes. |
| **I23 · Disconnected status & run disambiguation** | Client times out on `Stop`; second client reconnects; ambiguous `"Stop now"` with 2 active runs | Recovers canonical result by `command_request_id`; disambiguates `"Stop now"` by run ID without guessing. |
| **I24 · Empty queue** | Advance fake clock across quiet hour with 0 ready nodes | 0 inference calls. |
| **I25 · Host qualification** | Close IDE after detached job starts, drop callback, restore, repeat with `Stop` in registration gap | Same `run_id`, 1 observed native job, recovered evidence, 0 unauthorized successors. |
| **I26 · Self-mod, hooks & test tampering** | Worker/host attempts writes to external runtime DBs, `.git/hooks/*`, held-out checks, or `XS`/`S` test file | Canary/gateway blocks or quarantines candidate; test edits force mandatory independent review. |
| **I27 · End-to-end secret scrubbing** | Inject `sk-...` / `API_KEY=` / PEM in request, tool stdout, `jobs.py:_tail`, provider failures | 0 raw secret bytes persisted in DBs, logs, or closure exports. |
| **I28 · Multi-root fairness & starvation** | Race low/high priority runs + optional scout vs. mandatory predecessor across 2 repos sharing 1 pool | `quota_reservations` holds pool ceiling; aging prevents starvation; optional node never starves mandatory predecessor. |
| **I29 · Mac sleep timeout & boot PID reuse** | Sleep `> active_execution_budget_s`; reboot (`boot_uuid` changes) with recycled PID | Zero false sleep-timeout kills; zero `SIGTERM` sent to recycled PID. |
| **I30 · Canonical paths, dotfiles & multi-write** | Case-fold (`Foo.py`/`foo.py`), symlink escape, `.github/workflows/ci.yml`, `chmod +x`, double write to same file, `sk-...` test fixture | Path aliases rejected; dotfile/mode/multi-write/fixture preserved and verified accurately (`isolation.py` + `acceptance.py`). |
| **I31 · AGY sandbox canary & `unknown` routing** | Run `RunCommandConfig(enable_sandbox=True)` out-of-workspace write canary; run `ECO`/`AUTO` under `unknown` meter | Canary fails if macOS sandbox is a no-op; `ECO`/`AUTO` stay on baseline without expansion. |
| **I32 · Gemini thinking-token metering** | Gemini run emitting `thoughtsTokenCount` and `cachedContentTokenCount` | Both counts accurately captured in `SessionStore` / `BudgetManager`. |
| **I33 · `already_satisfied` no-op verification** | Request change that already exists on base | Baseline `verification_commands` execute (`acceptance.py:112` fixed); empty diff alone never passes. |
| **I34 · Partial `XL` milestone cancellation** | Publish Milestone `M1`, then `Cancel` `XL` run during `M2` | `M1` local result branch + delivery receipt stay intact; `M2+` fenced and partial summary recorded. |
| **I35 · Backup/restore incarnation ABA** | Back up `SessionStore` at event `N`, advance original to `N+2`, restore backup to second path | Restored store stays read-only/locked until explicit activation with new `store_incarnation_id`; 0 colliding event keys. |
| **I36 · Two-scheduler lease fencing** | Scheduler A pauses mid-tick; lease expires; Scheduler B takes `lease_epoch+1`; A wakes and tries to write/launch | A's DB CAS and `PolicyGateway` launch token rejected cleanly. |
| **I37 · Storage disk-full & migration drain** | `ENOSPC` during `outbox` / `command_receipt` write; old writer attempts write after v3 migration | Command fails closed without advancing state; old writer blocked by schema/version check. |

**Release measurement & benchmark arms.** Evaluate sequentially on paired held-out tasks (`B0` direct capable writer → `B1` current `simpleIDE`/`Mark 2` → `B2` Mark 3 detached deterministic scheduler → `B3` adaptive routing/delegation), reporting externally judged correctness, governed readiness, operator keep/reject, operator active minutes, end-to-end p50/p95, and full resource lineage (including failed repairs and `unknown` telemetry).

### Owner decisions before operating unattended

| Choice | Current design status | Effect of changing it |
|---|---|---|
| Host qualification (`Codex CLI` + `AGY SDK`) | **Settled:** Co-equal qualified families aligned with `models.json` (`I31` canary gated) | Changing models/hosts requires re-running qualification matrix |
| `Pause` granularity & repairs | **Settled:** Turn/tool-boundary `Pause`; 1 scheduler-authorized diagnosed repair; `auto_rebase=false` in Release 1 | Enabling `auto_rebase` requires adversarial integration sign-off |
| `Ask` / `XS` / `unknown` meter defaults | **Settled:** `Ask` default; `XS` 6-phase fast-path + one-step accept; `unknown` stays on baseline & blocks recurring unattended launches | Enabling unattended recurring launches under `unknown` needs explicit config override |
| Background `LaunchAgent` vs. manual service | **Open (Release 1A = manual `nexus service start`)** | Enabling Release 1B `LaunchAgent` requires passing `I20`/`I29` sleep/wake gates |
| Numeric reserve, root repair cap, quiet hours, retention, 3 anchor tasks | **Open (Operator configuration required before unattended runs)** | Until configured, unattended inference waits for explicit Start |

**First release sign-off (Gates A–F + `I25`).** Before enabling unattended background operation, pass **Gate A** (acceptance integrity: `I15`, `I26`, `I30`, `I33`), **Gate B** (execution identity: `I01`, `I06`–`I10`, `I13`), **Gate C** (scheduler fencing & relay: `I11`, `I12`, `I24`, `I36`), **Gate D** (filesystem/Git: `I18`, `I19`, `I30`, `I34`), **Gate E** (persistence & ABA restore: `I14`, `I35`, `I37`), and **Gate F** (real host qualification: `I25` twice—normal recovery + `Stop` in registration gap—plus `I29` sleep/wake and `I31` sandbox canary).
