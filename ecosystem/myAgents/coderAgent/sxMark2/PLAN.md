# sxMark2 implementation plan

**Objective.** A master can finish its turn and exit while descendants work. A child completion makes its dependants eligible immediately. A durable callback or a recovery timer can wake the master with the original goal and just the evidence needed to decide. The operator selects a cost, speed or automatic policy up front. The scheduler may adjust individual future assignments within the approved envelope.

**Start here.** Build the durable waiter for one approved isolated test job first. Kill the initiating process after dispatch, complete the job, and recover the same run and receipts in a fresh process. This proves the riskiest interface before changing the execution lock, adding model routing or spending a full benchmark window.

## Evidence and design decisions

| Question | Finding and implication |
|---|---|
| Does a worker need a live parent? | AWS documents a workflow that suspends on a callback token until a worker signals a terminal outcome. A heartbeat timeout covers a lost worker. Apply the pattern locally with a run-bound waiter, callback and recovery deadline. [AWS service integrations](https://docs.aws.amazon.com/step-functions/latest/dg/connect-to-resource.html) |
| What happens on replay? | LangGraph documents that resumed nodes can start again from the beginning. Persist dispatch intent and an operation identity before any paid call or edit. Recover the existing receipt or reconcile the outstanding operation on restart. [LangGraph interrupts](https://docs.langchain.com/oss/python/langgraph/interrupts) |
| Can two callbacks safely claim the same work? | SQLite serializes writers. Acquire a short write transaction for checking eligibility, reserving a slot and recording ownership. Release it before any CLI, Docker or network operation. This fits a single-machine pilot. [SQLite isolation](https://www.sqlite.org/isolation.html) · [Transaction semantics](https://www.sqlite.org/lang_transaction.html) |
| Can we resume cheaply with the same context? | Prompt caches can reuse eligible matching prefixes. Keep stable instructions and tool contracts first, then append checkpoint and receipt deltas. Count observed cache reads and writes. Subscription window impact needs separate readings. Native session continuity, semantic checkpoint continuity and billed cache reuse need three separate tests. [OpenAI prompt caching](https://developers.openai.com/api/docs/guides/prompt-caching/) |
| Can a model selector learn the cost/quality tradeoff? | RouteLLM trained routers using preference data and evaluated the cost/quality tradeoff on other tasks. This supports testing local selectors against a fixed baseline. The paper's results do not establish a saving for AgentNexus coding workflows. [Ong et al., RouteLLM](https://arxiv.org/abs/2406.18665) |

The attached proposal supplies the target behaviors. The repository audit identifies integration hazards. The Hydrogen transcripts document the context handoff and benchmark history. I used the current checkout and the primary sources above to select the implementation order. The worked percentages, suggested concurrency levels and provider names in the attachments are hypotheses until measured against this installation.

## Where it fits in AgentNexus

| Current component | Reuse and change |
|---|---|
| [SessionStore](../agents/shared/agent-core/agent_core/sessions.py) and [Supervisor](../agents/shared/agent-core/agent_core/supervisor.py) | Reuse run identity, parent pins, migrations and cancellation. The supervisor currently holds a root-wide execution lock. Start with one job. Before enabling sibling concurrency, move long work outside the lock and prove atomic tree-wide admission, cancellation and reconciliation. Depth and active-child checks currently cap at two. |
| [Daily Coder orchestration](../agents/coding/daily-coder-ecosystem/daily_coder/orchestrator.py), [jobs](../agents/coding/daily-coder-ecosystem/daily_coder/jobs.py) and [state](../agents/coding/daily-coder-ecosystem/daily_coder/state_store.py) | The run loop recognizes WAITING_JOB. The current verification path executes approved tests synchronously through the gateway. Preserve the isolated runner, plan hash, write epoch and test receipts when moving work to a detached worker. Passing approved commands straight to a host subprocess would change the execution boundary. |
| [Role context](../agents/coding/daily-coder-ecosystem/daily_coder/context.py) and [policy gateway](../agents/coding/daily-coder-ecosystem/daily_coder/policy.py) | Reuse pinned scope, role-visible evidence, receipt expansion and operation identity. Restore the approved revision and recheck digests and read grants at resume. The held-out verifier stays outside worker context. |
| [Master DAG contract](../agents/ide/canonical/master-orchestrator.md) and [Research Forge scheduler](../agents/research/research-forge/src/research_forge/wave2/scheduler.py) | Translate the accepted task graph into run-scoped dependencies. Reuse lane ownership and deterministic fan-in where applicable. Begin with independent read-only work and one writer. |
| [Evaluation](../agents/shared/agent-core/agent_core/evaluation.py), [resolver](../agents/shared/agent-core/agent_core/model_resolver.py) and [activation](../agents/shared/agent-core/agent_core/routing_runtime.py) | Both evaluator and resolver require a cheaper candidate today. Add profile-specific objective evidence in both places. Preserve quality qualification, pinned catalog and explicit activation. |
| [Paired benchmark](../agents/coding/daily-coder-ecosystem/daily_coder/live_benchmark.py) and SimpleIDE routing | Reuse the task freezer, baseline verifier and three-arm comparison. The separate local branch `codex/simpleide-routing-build` has `simpleIDE/core/{quota,routing,admission}.py` and host adapters for Claude, Codex and Antigravity. Import the reviewed admission contract after reconciling branches. The routing checkout contains local changes. |

The new folder owns the reference experiment and plan. Production state belongs to the existing stores. A third permanent ledger would make crash reconciliation harder.

## Runtime contract

1. **Intake and preflight.** Pin the objective, acceptance checks, selected interaction mode, plan revision, repository/worktree identity and allowed effects. Pin the host/model/effort envelope, included billing paths, budget, deadline, profile and policy/catalog hashes. Validate the DAG for cycles, unknown parents and scope conflicts. An infeasible hard deadline returns a decision to the operator. A soft target can be missed with a recorded reason.
2. **Dispatch and suspend.** In one short transaction, create eligible work, register its waiter, reserve the root budget and insert a dispatch-outbox row. Commit before launching a subprocess. The master releases its worker, run lock and model session. The scheduler can continue fetching eligible work without asking the master.
3. **Receive a child or grandchild event.** Bind each event to root, immediate parent, node, attempt, execution generation and operation ID. Verify the sender and receipt against the accepted plan. Deduplicate by event ID and logical completion. Store the receipt and release newly satisfied dependencies atomically. A grandchild satisfies its parent's waiter. Only a matching root predicate can trigger root synthesis.
4. **Choose a wake reason.** Ordinary success advances graph edges. A failed verifier enters bounded repair. Conflicting evidence, an exhausted recovery policy, an approved decision point or final synthesis can justify a model turn. Human approval resumes the matching plan revision. A timer checks overdue waiters, quota resets and leases. It reconciles observable external work before retrying.
5. **Resume.** One consumer claims the wake generation. Load the goal, accepted decisions, outstanding tasks, granted tools, remaining budget and new receipt references since the last cursor. Try the recorded provider session only when identity, worktree, policy and grants still match. Otherwise reconstruct the role packet. Reauthorize each artifact expansion. Store the new checkpoint and cursor together.
6. **Finish or cancel.** Record actual usage once, settle the reservation and run the independent verifier. Cancellation fences descendants and later callbacks. Mark an externally dispatched attempt with an unknown outcome as awaiting reconciliation. A timeout or app restart alone supplies no authority to launch it again.

### Proposed persistent records

| Record | Key fields and invariants |
|---|---|
| Checkpoint | Run ID, generation, graph/plan hash, event cursor, context references and digests, budgets, optional native session ID. Retain original objective and approval history across generations. |
| Node and dependencies | Root, node, parents, role, assigned worktree, allowed paths, predicted cost/duration, route and reason. Eligibility requires all declared predecessor outcomes plus available grants. |
| Waiter and inbox | Waiter ID, expected event, correlation key, generation, expiry and state. Inbox key includes source and event ID. Accept duplicate delivery in any order and record one logical outcome. |
| Dispatch outbox and lease | Unique root/node/attempt/operation key, owner, generation, deadline, provider handle, reservation ID and lifecycle. Persist intent before launch. Fence stale workers and distinguish known failure from unknown external effects. |
| Receipts and accounting | Result ref/hash, verifier outcome, usage provenance, window observation times and resets, timing, retries, repairs and error. Separate missing usage from observed zero. |

Use the supervisor database for cross-run wake ownership, tree budgets and dispatch intents. Keep engine-specific command evidence in Daily Coder. When a native receipt and a supervisor wake span databases, a relay reads completed native receipts by durable cursor and resends until acknowledged. A unique source receipt key makes recovery idempotent without a cross-database transaction.

## Cost and speed calibration

First remove avoidable launches. Keep research and planning together when the accepted design allows it. Keep independent verification and approval boundaries intact. One previously saved minimal Hydrogen launch recorded **26,808 tokens**. The previous small fixture estimated **18 Daily Coder invocations across two arms** before the single direct launch. A suspended model already awaiting I/O may consume no additional inference tokens. The measurable savings come from eliminating status turns, reducing repeat launches and shortening reconstructed inputs.

| Profile | Production selection rule |
|---|---|
| ECO | Among quality-qualified routes inside the grant, minimize expected cost per accepted task, including retries and escalation. In subscription mode optimize measured quota burn per accepted task within the applicable windows. |
| FAST | Minimize predicted completion time inside the hard cost/quota cap. Compute the longest remaining dependency path. Spending extra on a branch with slack helps only when it changes expected completion time. |
| BALANCED | Apply an operator-selected time valuation or normalized cost/latency weights to qualified alternatives on the cost–latency frontier. Record the units and weights in the run. |
| AUTO | Preflight chooses the least costly qualified route expected to meet the deadline. Recompute for pending nodes when queue delay, verifier results, quota or elapsed time changes. Preserve in-flight assignments, pinned grants and the quality floor. |

**Measurement loop.** Use held-out historical runs to estimate success, tokens, cache read/write, repair probability, launch latency, queue delay and duration per task class, host, model, effort and context strategy. Keep a separate tuning split. Collect fresh catalogs and window telemetry before dispatch. Reserve predicted headroom for concurrent work. A stale or missing reading yields an explicit wait or a separately authorized bounded calibration. Settle using observed receipts, record quota reset boundaries and mark overlapping account activity as a confounder. One window delta cannot establish a token-to-percent exchange rate.

**Session experiment.** Compare a cold launch, native same-session resume and checkpoint reconstruction on identical accepted tasks. For each host, probe installed CLI support, session lifetime, usage fields, billing flags and isolation using an adapter fixture first. Measure warm/cold cache cases and idle intervals separately. Keep API billing fields nullable for subscription runs. A new Gemini API adapter or SDK upgrade is a separate optional project. The initial benchmark can use the subscription CLI adapter.

## Build sequence and acceptance

| Slice | Implementation and exit test |
|---|---|
| 0 · Freeze a baseline | Start from the current context branch with the benchmark parser fixes reviewed. Freeze an external task with a failing baseline, accepted criteria and verifier digest. Capture host versions, tree hashes, usage schema and exact launch count. Replay usage fixtures offline. |
| 1 · Complete one job after exit | Add a backward-compatible waiter/outbox migration to SessionStore. Bind the approved isolated verification command to a native receipt. Modify Daily Coder so dispatch commits WAITING_JOB and returns. A local watcher receives the receipt and calls the existing resume entry point. Kill the parent after dispatch, drop the callback and restart the watcher. Require one verified effect and one accepted transition. |
| 2 · Make recovery reliable | Add attempt fencing, cancel propagation, bounded retry/backoff, timeout reconciliation and housekeeping. Inject crashes before dispatch, after external launch and after receipt commit. Race two watchers and replay late completions from a superseded generation. Unknown effects remain pending reconciliation. Reopen an older database and resume an older run. |
| 3 · Release DAG dependencies | Run two read-only sibling tasks and a three-level tree. Release the downstream node as soon as its own predecessor finishes. Test root-wide budget races, legacy pins, overlapping edits and cancellation before narrowing locks. Permit parallel writes only with isolated worktrees, disjoint approved scope and a verified merge. Start with the existing limits. |
| 4 · Resume with bounded context | Pass role-specific checkpoint deltas, then add optional native resume per host. Verify stale refs, hidden-verifier isolation, permission changes, digest mismatches, native-session eviction and host changes. Track reconstruction size, cache evidence and rework. |
| 5 · Route within an approved envelope | Add profile-aware evidence to evaluator and resolver. Wire the reviewed SimpleIDE admission, launch and reconcile contract. Record route alternatives, slack, budget and rejection reasons. Test FAST at a higher allowed cost, ECO under quota pressure, AUTO after a missed soft target, and zero launches when the reserve blocks admission. |
| 6 · Expose the workflow | Add proposed commands `nexus run --profile auto`, `nexus status`, `nexus resume` and `nexus explain` through the existing launcher/bridge interfaces. Assume records scoped decisions, Ask waits for an accepted outline, Oversight requests a one-use grant per governed action. Test all three across restart. Existing approval and write gateways retain authority. |
| 7 · Qualify and roll out | Shadow the scheduler on recorded events, then enable it for one low-risk frozen task. Compare with direct CLI and current Daily Coder. A feature switch routes new runs back to the existing executor. Drain or reconcile in-flight attempts under their pinned policy before rollback. |

**First production patch boundary.** Change the supervised state migration, the Daily Coder job dispatch/resume boundary, the watcher entry point and the corresponding recovery tests. Keep the first patch on one host and one approved test command. Gate merge on normal callback, missed callback, double callback, expiration and restart. The next patch can address sibling locking independently.

## Experiment and promotion rules

Use the same starting commit, task prompt, verifier, permissions, role grants, model/effort and cache condition for paired comparisons. Alternate arm order. Use four prospective tasks initially, covering an exact-symbol bug, stale guidance, a cross-file change and an ambiguous request. Measure the ambiguous task's operator time separately. Exclude tasks whose verifier already passes at baseline. Reproduce the direct result before expanding the matrix.

| Stage | Comparisons and decision |
|---|---|
| Baselines | B0 direct single CLI, B1 current Daily Coder. Retain both context-off and Patches 1–2 baselines where attribution requires them. |
| Runtime changes | B2 event-driven wait only, B3 dependency scheduling, B4 bounded resume context, B5 eligible per-node routing, B6 critical-path scheduling. Introduce one change per comparison. Include a combined research/planning variant to isolate launch-count savings. |
| Profiles | B7 ECO, B8 FAST, B9 AUTO, plus BALANCED against the same frozen controls. Run matched repeats with cold and warm starts. Count unsuccessful attempts and aborted launches in the relevant denominators. |

For each arm publish accepted/attempted, observed tokens and quota per accepted fix, API dollars where known, missing coverage, p50/p95 wall time, time to first verified result, master and worker calls, idle model polls, duplicate effects, cache reads/writes, retries, repairs and operator interruptions. Include uncertainty intervals and per-task paired differences. Report p95 as exploratory on small samples.

The proposal's later **ECO target** is 30% lower cost with at most 10% additional time. Its **FAST target** is 30% lower elapsed time with at most 25% additional cost. Choose the quality noninferiority tolerance and primary cost unit before collecting results. Preserve the existing production qualification requirements of at least 100 distinct repeated tasks, Wilson 95% lower bound of at least 0.90 and zero critical violations. Adopt profile-specific cost/latency criteria only after evaluator and resolver agree. Require zero model status polls and zero unauthorized spending. The pilot qualifies no provider or production policy.

## Delivery boundary

Implemented here: a process-exit checkpoint, persisted dependency state, local worker callbacks, recovery tick, new-process synthesis, replay and concurrency tests, an independent boundary check and a synthetic preflight solver. Planned production work includes the background watcher, host authentication and billing admission, real descendant and model-session resumption, live feedback calibration, atomic tree-wide reservations and CLI integration. Speculative or hedged work should enter a later measured experiment only for safe read-only operations with separately reserved capacity.
