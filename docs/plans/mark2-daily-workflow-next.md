# Next product milestone: a usable proportional daily coding workflow

## User objective

One coding entry point handles routine fixes cheaply and brings in more planning, investigation and independent review when complexity, uncertainty or risk warrants it. Larger tasks become coherent milestones with explicit dependencies and ownership. Progress survives interruptions. The user should not need to operate individual pipeline commands or paste full transcripts between agents.

This is the current product direction. The interruption repairs support it; completing every possible resilience enhancement is not a prerequisite to a useful first workflow.

## Evidence at this handoff

- The standalone `docs/plans/evidence/ir3_accounting_probe.py` was independently rerun: successful worker time is recorded as 12 seconds, the unknown outcome records 12 seconds and remains UNCERTAIN, and renewal preserves an omitted execution policy. All three cases passed without live provider calls.
- The other agent reports 788 passing offline tests and independent approval. This handoff did not independently rerun that complete suite or audit the entire crash-recovery implementation.
- `mark2test/src/mark2/routing.py` already offers deterministic size/risk assessment and qualified route selection. `orchestration.py` already offers serial execution; CLI commands expose the underlying pieces separately.
- The earlier R06 context omission remains visible in the renderer: its canonical frozen decision omits choice/rationale, and deduplication removes exclusions. Verify and repair this before building a compact path on that renderer.
- Candidate-5's historical qualification applies to its exact installation and S/low/low implementer/reviewer coverage. It does not certify the changed development runtime, a cheaper model, larger tasks or new roles.

## Intended user experience

The user supplies a request and repository. The host/controller derives a bounded plan and verification criteria, explains material uncertainty, reuses valid task authority, and shows a concrete approval only when authority is actually missing. It then runs, verifies, reviews when required, and returns the diff, check evidence, usage and next action.

Persist a task ID and stage. Continuation reads that state instead of replaying the chat. An unresolved provider outcome remains explicit; the workflow must not manufacture a successful retry.

| Work class | Intended execution |
|---|---|
| Mechanical, low-risk XS/S | Existing host supplies the compact plan when possible; one qualified implementation worker; deterministic checks; independent review only when required by current policy. No automatic specialist fan-out. |
| Medium or uncertain work | One accountable coordinator, bounded investigation for named unknowns, coherent work items, one active writer and appropriate independent review. |
| Large or high-risk work | Explicit interfaces, dependency graph and milestones; parallel read-only investigation when independent; serial integration initially; independent review of the integrated result. |

Small size does not neutralize security, migration, concurrency or other risk. Cheap routes must be qualified for the actual role/risk/effort/task class. Low reasoning effort and a cheaper model are separate choices.

## Build order

### 1. Ship the compact daily path first

Deliver a minimal R04/R05 vertical slice through proposed `mark2 run` and `mark2 continue` entry points, using the same core task identity, gateway, admission, verification and acceptance code. Do not implement a second coding engine. These command names are proposed interfaces, not commands available today.

First map the original R04 prerequisites R03/R07/R08/R10 to current code and tests. Close the concrete prerequisites needed for this slice in separate reviewable change groups. The known R06 omission and exact final-request admission must be addressed. Existing checks must test the actual requested behavior; missing oracles are not replaced with placeholders.

The first controller may consume host-produced structured planning judgments. Do not add a dedicated planning model call merely to restate information the host already has. Validate those judgments through the existing plan/authority boundary. Document the boundary between a host supplying a plan and a standalone natural-language planning capability.

Acceptance for the slice:

1. A small source fix, a behavior bug with a meaningful regression, and a small two-file change each traverse one documented flow to a checked result using synthetic providers offline.
2. A superficially small high-risk change selects stronger requirements, never the cheap path merely due to file count.
3. An oversized actual provider envelope is rejected before inference, with component diagnostics and intact essential semantics.
4. Repeated continuation cannot duplicate effects; settled waiting resumes; unknown effects checkpoint with an actionable reason.
5. The public entry point explicitly selects the supported durable policy when authorized. New Python APIs alone do not establish that ordinary CLI/host users can access the behavior.
6. Small fixtures trigger no planning/sizing/researcher/brainstormer provider calls solely for bookkeeping. Assert expected call traces for the frozen fixtures; do not impose a universal one-call limit on useful tool iterations.
7. Required independent review and intent alignment remain substantive. No acceptance is inferred from worker completion or a model's approval text alone.
8. Output includes final diff, checks, task state, all known usage and unobserved components, and the exact next action if incomplete.

### 2. Extend the same controller to medium and large work

Persist dependency-ordered milestones and per-item context. Add independent read-only investigators only for named questions whose answers affect implementation. Keep one writer per overlapping file set. Parallel writers require isolated worktrees, explicit interfaces, integration/conflict checks and fresh combined verification as a separate supported feature.

Do not pass the full parent transcript to every worker. Give each worker its objective, required semantics, selected source, owned files, interfaces, checks and bounded output contract. Escalate capability on concrete uncertainty or failure evidence within a bounded repair policy. Do not endlessly restart weak workers.

### 3. Demonstrate economy and qualify cheaper routes

Prepare paired representative fixtures and compare the same task, tools, authority and verification under the existing route and proposed compact/cheaper route. Record accepted-task quality, total tokens including failed attempts and reviews, calls, latency, human intervention, and cash/credit observations where available. Unknown usage stays unknown.

Offline tests prove call structure and accounting, not real coding quality or token savings. Choose defaults only after a separately authorized, bounded live pilot on the actual packaged runtime and route configurations. Do not claim that subscription usage consumes no tokens or credits.

### 4. Add browser controls to the existing workflow

A browser page can provide task intake, diff/check inspection, budget/status, pause and continue. It should call the same controller. It should not create an additional reasoning agent or duplicate task state. Browser automation is a task tool for relevant UI behavior, not a mandatory step for filesystem coding.

## Delivery boundaries

Implementation proceeds as ordinary repository maintenance in `mark2test`. Preserve historical candidates, routes, databases and other contributors' changes. Daily Coder/Research Forge missions retain their ide-bridge requirements; do not bypass PolicyGateway or manually set IDE_BRIDGE_ACTIVE.

Run focused tests during changes, required full checks after the final integration, and independent review of substantive changes. Reopen completed infrastructure only for a reproduced failure affecting this slice or a concrete unresolved correctness finding. Do not require IR-4/IR-5 completion to build the offline controller unless a specific dependency is demonstrated.

The first deliverable is a working compact flow and its evidence, not a claim to support all repositories, languages and task sizes. Record unsupported cases honestly and extend coverage incrementally. No live inference, promotion or global installation is included in this handoff.
