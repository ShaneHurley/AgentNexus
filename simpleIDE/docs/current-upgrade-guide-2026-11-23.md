# AgentNexus and simpleIDE upgrade guide

23 November 2026 · Operator and engineering handoff · Scope: the simpleIDE delivery ledger, Nexus execution and recovery, host integration, and the project knowledge catalog.

## Executive summary

Start with one delivery a second maintainer can verify after the chat ends. In a fresh checkout, bind two requirements to a CSV export fix. Pass the server check and fail the browser check. Remove the browser check from project defaults. An attempted acceptance must still identify the missing proof. Then record an authorized change of scope, close the task, alter the working tree, and reproduce the original decision from the ledger. This is the first release demonstration.

Three independent defects make that work urgent. In disposable installed projects, removing the last failed check allowed closure. Changing stored criteria after closure changed the next export. A v1 check that was already running committed a passing result after another connection raised the schema version in a prototype. The first two concern the current CLI. The third sets a requirement for the future migration. The original evidence and executable controls are available together. [Reproduction archive](evidence/simpleide-review-probes-2026-11-22.zip)

Keep the working documentation catalog, full-source restore, and polyglot check discovery. Build project-store migration and reliable closure first. In parallel, qualify the repaired Nexus handoff and design a read-only run import. Expand delegation only after the same work can be measured with one parent and with a child. The sections below name suggested owners by role and specify the evidence that allows the next increment to start.

## What is already available

| Surface | Evidence on 23 November | Consequence |
|---|---|---|
| simpleIDE | The checkout still defines project schema v1. The installed project supports task records, check observations, a compact catalog and exact tag filtering. Its Python 3.12 suite ran 87 tests successfully. | Keep the installed CLI as the compatibility boundary. Passing tests coexist with the three reproduced cases above. |
| Documentation | Before adding this guide, the catalog held nine sources and 153 sections. Its database passed SQLite integrity checking. The previous restore drill matched all nine original files byte for byte. | Continue using title-first lookup and full-source recovery. Add new editions atomically and test restoration after each catalog release. |
| Nexus supervision | Read-only aggregation of the local supervisor store found 22 live Daily Coder records: 2 COMPLETE, 6 CANCELLED, 10 FAILED and 4 RECONCILIATION_REQUIRED. All 18 Research Forge records in that store were simulated. The selected supervised-bridge suite passed 12 tests. | These are historical run statuses in one store, potentially spanning revisions and repeated tasks. They supply recovery fixtures. They cannot establish a user acceptance rate or qualify the current repair. |
| Hosts and daily use | The recorded Codex trials establish partial capability. The comparison sheet still lists the nine real comparison tasks as pending. | Retain explicit bindings and parent-only work. Track live callbacks, observed models and genuine user decisions on the candidate. |

The local revision is d52f433 with working-tree changes. Capture the commit and the effective installed file hashes for each new gate. A branch name alone cannot identify the code or rules that produced an observation. [Host evidence](verified.md) · [Comparison protocol](comparison.md) · [Nexus stabilization record](../../docs/nexus-stability.md)

## Delivery order

| Increment | Suggested owner | Dependency | What unlocks the next step |
|---|---|---|---|
| 1. Pin baseline and installation | Runtime maintainer | Current checkout | Repeatable before-state from an installed scratch project |
| 2. Project schema and restore | Storage maintainer | 1 | Old writers accounted for and verified restored copy |
| 3. Plans, checks and waivers | Ledger maintainer | 2 | Removed or changed requirements remain visible |
| 4. Closure, human verdict and daily CLI | Ledger and CLI maintainers | 3 | Historical delivery survives rerun, crash and export |
| 5. Nexus recovery and handoffs | Bridge and engine maintainers | Baseline now; link to local plans after 3 | Read-only linkage first, recoverable dispatch second |
| 6. Host and worker qualification | Adapter maintainer | 1 for fixtures, 4–5 for end-to-end trial | Actual host events and a usable fallback |
| 7. Usage, documentation and context | Data and operator leads | Catalog now; usage joins depend on attempt IDs | Reconstructable source and comparable per-task evidence |
| 8. Pilot, component decisions and release | Operator and release owner | 1–7 | User judgments, qualified hosts, comparative results, CI and restore |

## 1. Establish a baseline the installer can reproduce

Run the baseline commands at the end of this guide. Keep the reviewed project in the monorepo for this sequence. The earlier draft’s repository split would affect installation, source links, release ownership and the handling of untracked files. Schedule a separate decision if independence becomes necessary.

Capture the two-check and one-check cases, the add/forget sequence and the in-flight check. In regression tests parse IDs from real stdout and assert both exit code and specific failure. A bad CLI argument must fail the reproduction. Keep the existing fix that gives Python, npm, Cargo and Go distinct test names in a mixed project, and preserves the single-ecosystem name and custom configurations.

If splitting sx.py, extract one helper at a time. Update the installer’s ownership manifest, doctor, rollback and uninstall handling in that patch. Test a path with spaces, a subdirectory, a linked worktree, the legacy mem.py entry point, and a modified user-owned file. Add an optional extra-input list for checks through a backwards-compatible parser. Hash named inputs before and after execution. An unreadable required input makes freshness unknown. [Installer](../install.py) · [Current runtime](../core/sx.py)

## 2. Migrate the project store and rehearse reversal

Separate the project connection role from shared lessons at every open. The local task feature needs project v2. The shared lessons store keeps its compatible schema. The Nexus supervisor database has a separate version history and recovery contract. Never run the simpleIDE migration against it.

1. Install both runtimes in a disposable project. Record store ID, row counts by kind/outcome, record IDs, sequences, FTS availability, linked-worktree resolution, artifact locations and sample exports.
2. Stop new writers from every host and linked worktree. Let existing checks complete or record interruptions. A CLI flag understood only by v2 cannot drain a running v1 process. If exclusive control is unavailable, defer that project.
3. Back up the quiesced database using SQLite’s backup API. Preserve its matching runtime, manifest and referenced files. Enable foreign keys on each new connection. Take a writer transaction, reread role, schema and user_version, apply the exact next transition and commit once.
4. Race two openers, interrupt on both sides of commit, and repeat with a v1 check paused during its shell command. Require a complete old or new schema and zero old completions eligible as new acceptance evidence.
5. Restore to a separate location and reopen using v1. Check identities, search, exports and linked-worktree binding. Preserve the upgraded store and later artifacts for reconciliation. Historical closed tasks retain their original outcome; open legacy tasks require explicit adoption of a baseline.

**Stop condition:** an unexpected identity, mixed schema, missing evidence or unaccounted writer blocks the next project. Preserve the copy for diagnosis. [Recovery guide](migrations-and-recovery.md) · [Detailed schema and migration cases](plans/2026-11-22-nexus-implementation-plan.md)

## 3. Freeze what will count as success

Bind a plan at task start, before dispatch. Record project identity, task lineage, attempt, mode, stable requirement IDs, criteria text, evaluator reference, test commands, inputs and canonical payload digest. An undecided task can gather information. An evidence-only task declares the deliverable, review criteria and required decision evidence. A checks-required task enumerates each obligation. A confirmed empty project configuration cannot silently choose a mode.

Use a positive revision and composite uniqueness on (task, digest). Amend under the write lock by comparing the expected parent digest, then record the reason, author and decision reference. Reject a stale parent. Protect the verifier used to judge the requirement by pinning its bytes or taking it from an evaluator-controlled location. The worker may still improve its own tests. Undermind surfaced Mohammadi and Bindschaedler’s study of 230 merged bug fixes. Of the 172 that changed tests, 160 edited an existing test. That observation motivates a protected acceptance witness alongside ordinary test evolution. [Original workshop paper](https://doi.org/10.1145/3843776.3844673)

A waiver names the plan, attempt, candidate, requirement, reason, decision and either a specific observation or an explicit missing state. Reference the actual rec table and validate decision kind and ownership. Test a valid waiver, a waiver for another requirement, missing decision, superseded plan and changed candidate. Export the waived state and its owner. Keep the previous plan readable when the customer genuinely removes a requirement.

## 4. Close once and let another person resume

**Write path.** First compare a terminal task with normalized caller intent. An identical request returns the stored digest even if its file has moved. On an open task, capture artifact metadata and candidate identity outside the writer lock. Under BEGIN IMMEDIATE, check terminal state again, then reload active plan, result, waiver scope and latest observation identity and completion fields for every requirement. Detect both an appended rerun and an in-place completion of an old row. On a mismatch, roll back and reevaluate with a bounded retry.

**Commit and read path.** Insert the canonical closure bytes and update the run in one transaction. Generate historical Markdown from those bytes with a versioned renderer. Keep current availability and subsequent verdicts in a separate view. A failed or abandoned run can record an inaccessible file or malformed config and its diagnostic. A writing task needs the reviewed document digest and a judgment for each criterion. A customer rejection appends against the closure digest; a corrected delivery links its next attempt.

**Daily commands to build.** Task start should bind goal, criteria and plan atomically. Status should identify the blocking requirement, source, waiver, pending judgment and usable resume command. Task verdict should require attributable judgment evidence. Keep old command forms while introducing these interfaces. Prefer explicit task and validated session/worktree binding. If the selection is ambiguous, list the choices without writing.

**Demonstration:** race identical and conflicting closes, lose the reply, move the artifact, and replay the original. Require one stored closure. Reopen in a new session and ask a second operator to identify the original obligation, the evidence, the actor and any later rejection. Include a prompt containing Markdown fences in the export test. [All 25 numbered acceptance cases and five additional controls](plans/2026-11-22-nexus-implementation-plan.md)

## 5. Repair the governed execution path before adding dispatch volume

**Daily Coder.** The stabilization record documents a run that consumed 133,849 reported tokens and failed before writing because the implementer could not use the planner’s evidence. The working tree contains subsequent receipt-grant and context changes. Exercise a new bounded mission on the exact candidate with its own plan approval. Verify receipt access is restricted to granted references, the worker sees scope and exclusions, a file change actually occurred, verification ran after the last write, and independent review points to saved evidence. Retain the failed run for comparison. Record requested versus provider-observed model and any unobserved usage. [Acceptance code](../../agents/coding/daily-coder-ecosystem/daily_coder/acceptance.py) · [Stabilization record and Docker gate](../../docs/nexus-stability.md)

**Unknown provider calls.** Review the four local run records in reconciliation-required state individually. Inspect the saved intent, provider acceptance evidence, reservations and any final usage. Preserve uncertainty when the destination cannot identify a call. The stabilization record describes an 80,000-token reservation requiring independent evidence before release. Scope recovery to the affected run and retain its audit trail. A green smoke test on a new run cannot settle an old bill.

**Read-only import first.** Given a known supervisor location and run ID, check engine, workspace, session, mode and run identity. Persist the observed state, timestamp, source reference and local plan digest. Duplicate imports of the same observation should be harmless. Exercise simulated Research Forge, pending clarification, approved live work, failure and unknown identity. Show the authoritative engine state and the local human verdict independently. Qualify Wave 1 on its actual adapter before claiming support for later waves. The dashboard should link to these same IDs. [Bridge](../../agents/ide/bridge/ide_bridge/supervised.py) · [Supervisor adapters](../../agents/shared/agent-core/agent_core/engine_adapters.py)

**Dispatch second.** Persist intent before the external call. Bind destination session, operation key and normalized request digest. Implement atomic create-or-lookup at the destination; current duplicate-key rejection alone cannot return a lost run ID. Return a durable identifier before waiting for execution. Retry identical intent by lookup; conflicting reuse fails. Test response loss before create, after create and after completion. All approval and execution authority stays with the owning engine. [Session store](../../agents/shared/agent-core/agent_core/sessions.py)

**Mark 2.** In the selected development runtime, reproduce the earlier reviewer-context omission using frozen choice, rationale and exclusions as sentinels. Inspect actual rendered reviewer input. Repair only a demonstrated loss, then qualify the changed runtime. Build the compact small-task run/continue path around persisted stage, one accountable writer, deterministic checks, and policy-required review. Qualify cheaper roles separately. Extend to larger tasks after a real small task can resume cleanly. Keep the existing Mark 2 CLI boundary. [Daily workflow handoff](../../docs/plans/mark2-daily-workflow-next.md)

## 6. Qualify hosts and enforce capacity

Keep admission separate from observation. Atomically reserve capacity before launch, correlate return by stable child and host/session IDs, and release each reservation once. Unsupported, duplicate or unmatched events need distinct outcomes. Race four admissions against three slots, then finish three and admit a fourth sequential worker. An observational hook failure should leave a usable parent workflow. An enforcing hook must use the return-body and exit semantics of its particular host.

For each target host, record the build, install scope, actual loaded rules, request capture, child launch, observed model, return, restart/resume and hook behavior. Perform the trial through the normal host interface. Keep screenshots or trace/receipt IDs per capability. A rendered role file or shell-only handler test is fixture evidence. Start with the host with the best current evidence, then qualify a second supported adapter. Track Antigravity’s missing capabilities explicitly. Maintain the parent-only path throughout. Change canonical agent definitions first and regenerate projections.

Measure successful cold and warm handlers separately. Record count, machine, result and latency. Preserve the existing G5 ceilings for idle context, rule/skill bytes and hook latency. Test the actual installed assets at boundaries. Label proposed tighter budgets as stretch targets. A handler that exits quickly with an error cannot pass a working latency benchmark. [Host qualification ledger](verified.md) · [Gate definitions and budgets](finalization-plan-2026-11-14.md)

## 7. Make cost and project knowledge recoverable

**Usage receipts.** Key receipts by source, scope, source-issued ID and metric. Persist task/attempt, unit, exact currency amount, interval or counter epoch, parent inclusion and original evidence. Identical replay is a no-op; changed content under the same key is a conflict. A correction appends. Test cumulative 100→150 = 150, distinct deltas 100+50 = 150, and parent-inclusive 200 with a 40-token child = 200. Missing price, uncertain overlap and unknown model stay visible. Measure elapsed latency and operator-active minutes separately.

**Knowledge handoffs.** Keep the complete original bytes, digest and edition when importing a document. Put concise titles, task, tags and provenance in the catalog. Start retrieval with a task or exact tags, open relevant IDs, and inspect alternatives when the decision is disputed. A worker brief should identify the project store, document edition and record IDs plus the exact candidate and acceptance criteria. A free-standing P-number is ambiguous across stores. The measured 267-versus-5,339-token example recorded in the lookup guide is one retrieval question. Retain correctness and recall alongside payload size before changing the default context budget. [Documentation and restore guide](sqlite-documentation-and-lookup.md)

After a documentation release, back up the catalog with SQLite’s backup API, restore to a separate directory, verify every original against SHA-256 and exercise lookup from the backup. Back up project and shared ledgers and referenced files separately. Keep a copy in a separate failure domain. A new tag index, embeddings or external service needs a measured retrieval failure or latency problem and a comparison with the current exact-tag plus text search.

## 8. Earn the release decision

| Gate | Evidence the release owner should collect for this candidate |
|---|---|
| G1 · Two live hosts | Versioned capability rows for actual runs and hooks, including explicit unsupported or unknown observations. Resolve any required capability still missing. |
| G2 · False successes | Reproduce the pinned failures and verify the corrected behavior through the installed CLI. Include migration, waiver, race, replay and export controls. |
| G3 · Ordinary use | Register 15 ordinary tasks, at least three per size, before learning results. Record deferrals, failures, retries, user judgments, friction and usage coverage. |
| G4 · Comparative value | Nine paired tasks, three per size, with a frozen rubric and isolated stores. For delegation use the same kit parent-only versus delegation enabled. Score each assigned lineage once per arm at cutoff; charge all retries. Compare kit adoption separately if that is the decision. |
| G5 · Budgets | Measured installed bytes, estimated context under a stated method, successful handler timings and evidence of performance on the target host. |
| G6 · Component ownership | For each component list owner, consumers, authority, observed use, cost, keep/port/retire decision, and reversible migration for callers. |
| G7 · Release and reversal | Exact candidate SHA, green remote matrix, successful restore and compatible runtime, retained evidence and tag on the tested commit. |

The 14 November completion report covers historical G2/G5/G7 work. Preserve it and attach new candidate evidence. A local green suite cannot qualify two live hosts or determine whether delegation pays. When no case is accepted, report spend and zero acceptances. With incomplete usage coverage, report observed spend and missing coverage. A three-case size slice can guide the next trial; it has limited power to justify a blanket policy. [Historical report](gates-G2-G5-G7-completion.md) · [Comparison sheet](comparison.md)

## Conditional upgrades and decisions to defer

- **Local MCP adapter.** If fewer than 80% of applicable daily steps are completed, inspect which step caused friction. If an adapter addresses that step, expose status and evidence lookup first. Check parity with CLI results before exposing mutations.
- **Unattended runner.** More than two distinct real requests triggers a design review. Before enabling work, require a hard, enforceable spending limit, reservations, deadlines, cancellation and recovery from uncertain provider acceptance. Test concurrent requests for the last available budget.
- **Standalone repository, model changes and retirements.** Inventory consumers, ownership, data paths and rollback first. Promote a cheaper route only with task-class evidence. Schedule removal only after a verified replacement is available. An open item in an old blueprint is insufficient reason to ship it now.

## Run the checks and hand off the first patch

Run from the AgentNexus root. The first three commands exercise local paths. The last command checks the unstaged diff for formatting errors. For the release candidate, also inspect the staged diff and remote CI on the exact commit.

```sh
python3.12 -m unittest discover -s simpleIDE/tests -v
.venv/bin/python -m pytest -q agents/ide/tests/test_supervised_bridge.py
.venv/bin/python agents/ide/scripts/sync_ide_agents.py --check
git diff --check
```

For the reproduction, unpack the evidence archive in a disposable directory and invoke its reproduce.py with the absolute AgentNexus checkout path. It installs a scratch copy. For governed release qualification, run the shared-core, bridge and Daily Coder suites, native Daily Coder validation and the Docker integration lane. Inspect real-host and provider evidence separately. [CI commands and matrix](../../.github/workflows/agentnexus.yml)

Save one evidence entry per completed change: **owner, candidate commit and installed hashes, fixture and input, command, predicted failure, observed exit and durable result, artifact reference, rollback outcome, and residual unknowns**. The first patch is ready for review when another maintainer can reproduce the current false acceptance on the baseline and the new test fails on that behavior for exactly the expected reason. Release it only after the corrected candidate passes.

For the expanded field definitions, SQL relationship model, original blueprint task IDs and pass conditions for every test, use the [implementation crosswalk](plans/2026-11-22-nexus-implementation-plan.md). For a narrative walk-through of the architecture, use the [engineering paper](how-agentnexus-and-simpleide-work-2026-11-22.docx).
