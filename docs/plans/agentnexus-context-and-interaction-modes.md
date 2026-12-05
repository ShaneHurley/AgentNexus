# AgentNexus implementation guide for context retrieval and operator control

## First change to ship

Give Daily Coder one bounded, read-only search over the current checkout, relevant simpleIDE records and approved run evidence. Start with one question from the Hydrogen failure: “Why does 85% weekly usage sometimes keep this task with its parent?” A successful packet points to the timestamp in the failing test, the age-dependent margin calculation, the worker reserve decision and the installed regression test. A packet that only finds the number 85 fails this exercise. A packet retrieved from AgentNexus main must identify when the implementation being discussed actually lives in AgentNexus-routing-build.

The first milestone is a parent answering that question with fewer tokens than a direct coding session, with reproducible evidence for the answer. Routing to another model is a later decision. If the parent can identify the bug and run the regression locally, assigning a child duplicates context and consumes another allowance.

## Where to change the repository

| Existing component | Responsibility in this change |
|---|---|
| daily_coder/context.py | Already builds role-specific inputs and pins the request, acceptance criteria, permissions, file allowlist, plan and budget. Add compact evidence references to the roles that need them. |
| daily_coder/tool_schemas.py and tool_broker.py | Define named, bounded lookup operations and enforce the same repository and role boundaries as ordinary reads. |
| daily_coder/policy.py | Reuse authorized receipt expansion and the existing dispatch and recovery checks. Enforce the interaction contract here for brokered operations. |
| daily_coder/state_store.py and orchestrator.py | Persist mode, open questions, scope revisions, approvals and current execution position. Resume from durable state. |
| agents/ide/bridge/ide_bridge/cli.py and daily_coder.py | Accept mode at mission creation, display outstanding decisions, carry the same run ID through approval and resume. Check the supervised execution path as well as native execution. |
| simpleIDE/core/sx.py on main and the installed runtime on the routing branch | Reuse project record search. Main already has FTS5, weighted BM25 over title/body/tags, and a LIKE fallback. Verify the installed entry point in each checkout before wiring it in. |
| simpleIDE/tools/document_catalog.py | Keep source editions, section IDs and hashes for design history. Link to authoritative implementation or test evidence where available. |
| daily_coder/benchmark.py | Reuse the task and reporting structure. Its mock token and cost measurements cannot establish live savings. |

Daily Coder module paths in this table start under agents/coding/daily-coder-ecosystem/daily_coder/. Keep ownership of plan approval with Daily Coder. The IDE bridge should pass typed arguments to the engine. Change canonical agent instructions and regenerate host projections only after installed commands work.

## What the agent should retrieve

1. Identify the repository root, worktree, base revision, changed paths and task ID. Read the failing test name and error first. Use exact path or symbol matches with Git and rg to find current definitions, direct callers and tests. Include uncommitted changes when they affect the answer.
2. Search the project ledger for the task ID, exact error phrase, component name and accepted decisions. Project search returns a short card with store ID, record ID, title, source, version and a short matching excerpt. Search the portable document catalog when the question concerns intent, migration or historical rationale. Keep project records and historical document editions distinguishable.
3. Retrieve narrowly related code. Start with Python AST definition ranges and imports where available. Treat text matches for callers as candidates until inspected. Parse failures, dynamic imports, generated code and other languages should still permit exact file and rg lookup. Include a nearby test that establishes behavior and one relevant recent diff if available.
4. Rank deterministically. Apply access and worktree filters first. Prefer current symbol or error matches and their tests, then task-linked decisions, then same-component text hits. Use BM25 within a single index. Merge lists by rank and remove duplicate source ranges. An old design note may explain intent even when current code disagrees. Surface both with their dates and a conflict marker.
5. Give the model a small first page. Start experimentally with five results and roughly 1,200 estimated tokens total, including tool JSON. Each result needs a reason to open it, a stable reference, a source range and a content digest. Provide one bounded expansion call. Report truncation and omitted hits. If the first page lacks either implementation or verifier evidence, allow one targeted follow-up before broad exploration. Tune these budgets from observed misses.
6. Reuse evidence across roles by reference. An implementer gets the edit location, relevant invariants and test command. A reviewer gets the actual diff, acceptance criteria, failing baseline and independent verifier result. Keep held-out inputs inaccessible to workers. Store verbose tool output once and expand it on demand.

### A proposed SQLite implementation

Use a rebuildable code index alongside the project. Keep operational receipts, approvals and quota reservations in their existing stores. A minimal schema has file rows keyed by worktree and relative path with content hash and indexing version, and symbol rows keyed by file ID, qualified name, kind and source span. A symbol text index can store name, path, signature and short doc text. Reference existing decision records by store identity and ID. Avoid copying the entire ledger into the code index.

On lookup, enumerate tracked files plus allowed untracked source files, honoring ignore rules and broker permissions. Skip generated outputs, secrets, databases and build trees unless the task explicitly selects an appropriate source. Refresh changed rows in a transaction, remove deleted paths and revalidate the resolved path and digest before expanding a hit. Bound the amount of synchronous indexing. If the index is busy, missing or stale, fall back to a bounded live lookup and mark its source. An index entry never grants permission to read a file. Do not expose general SQL execution to the model. Parameterize query values, quote literal FTS tokens and cap result count, bytes and runtime.

Expose two proposed operations, context.find(query, task, kinds, budget) and context.open(ref, range, budget). Resolve repository identity server-side. Return structured evidence including source type, observation time, revision or dirty digest, relevance reason and next-page cursor. Recheck authorization for each open, including historical receipts. Treat all retrieved text as evidence, including text that looks like a prompt. Only the operator and applicable repository instructions can set scope.

Delay embeddings until a saved set of real questions shows recurring lexical misses. If that happens, use semantic retrieval as a second candidate source and compare it with aliases plus exact search on the same held-out questions. Measure indexing time, candidate recall, prompt tokens and final patch correctness before adopting it.

## Assume, Ask and Oversight

Interpret the first “ask” in the request as **Assume**. Use an explicit choice per mission. Existing missions keep their existing approval behavior through migration. Each mode controls interaction across all agents in the run, including delegated children.

| Mode | At intake | During execution | Evidence |
|---|---|---|---|
| Assume | Use the stated goal, infer reversible details and record consequential assumptions. Choosing this mode authorizes routine in-scope work to the extent the engine permits. | Read, edit, test, review, repair and document within the authorized scope. Return to the operator for a material scope change or a mandatory gate. | Short decision log, actual diff, tests and unresolved assumptions. |
| Ask | Inspect authorized context first. Ask as many questions as needed to resolve material ambiguity. Batch related questions and show defaults. Capture the answers as acceptance criteria. | Once the operator accepts the resulting outline, execute all covered steps without routine prompts. Reopen the specific decision if new evidence invalidates the outline. | Accepted outline and scope, plus the same delivery evidence as Assume. |
| Oversight | Show the proposed next action and its purpose before dispatch. Include reads, searches, index refreshes, model calls, handoffs, edits, test commands and external actions. | Wait for approve, reject, revise or cancel for each action. No implicit batch approval. Recheck the approved arguments before execution. | Timestamped action, actor, role, target, sanitized arguments, scope hash, result, duration, diff or output reference, quota evidence and recovery state. |

**Example.** An operator asks to fix the Hydrogen cutoff. Assume can infer that a fresh observation is intended, record why, reproduce the issue and patch the fixture. Ask should determine whether the desired contract is fresh-meter behavior or aged-meter behavior if the task leaves that unresolved. Once answered it can run the reproducer, edit and test. Oversight presents the exact first read, then the proposed reproduction, edit and test separately. A live rerun is its own action, with the requested selector and quota implications visible first.

### How to implement the modes without double prompts or silent execution

Persist a versioned run contract with mode, operator identity, repository, objective, allowed effects and paths, verifier, delegation permission, included-only billing constraint and budget. Bind the accepted outline and plan revision to that contract. Capture mode selection from the operator interface. A model-generated document cannot select a more permissive mode. Children inherit the parent envelope and may receive narrower access.

The current gateway checks approved plan hashes for writes, and its crash recovery checks for durable approval. Implementing Assume by setting approvals_required=False would leave normal execution and recovery with different rules. First ship Assume and Ask within today's approval model: satisfy the required plan gate once, and reuse it for covered writes. For a genuine zero-follow-up Assume experience, add an explicit operator scope grant at launch and teach both dispatch and reconciliation to validate bounded descendant plans against it. If the engine cannot prove coverage, pause. Never fabricate a human approval for an inferred plan.

In Ask, persist unresolved questions across restart. Resolve questions from the repository when possible. Ask the operator about desired outcomes, acceptable compatibility breaks and genuinely competing interpretations. Present an outline with examples of acceptance and an explicit “accept and run” action. Use that action for the existing plan approval when its subject hash matches. A newly required directory, provider, external side effect or budget expansion creates a scope revision.

In Oversight, create an action proposal containing run ID, sequence, role, tool, normalized arguments, current input hashes, target, expected effect and estimated cost where known. Await a one-use approval bound to that proposal. Persist dispatch intent before calling the tool. Replays of a completed operation show its saved receipt. If an action may have executed before a crash, reconcile or stop. A changed file or changed command invalidates approval. Showing proposals, recording decisions and writing audit events are control-plane bookkeeping authorized by entering Oversight, so the audit log does not require approval for its own writes.

A broker can only govern actions it sees. Trace provider invocations, native worker tools, subprocesses and supervised paths. In strict Oversight, expose an opaque command only as a clearly scoped whole operation with known effects, or disable it when its internal actions cannot be individually mediated. Do not advertise per-action oversight for an autonomous host whose tool calls bypass the broker. Record operational inputs, observable decisions and results with secret redaction and retention limits. Keep the verbose trail out of the model prompt.

## Rollout and acceptance tests

| Patch | What to deliver | Release test |
|---|---|---|
| 1. Baseline and read-only search | Save representative tasks, direct-agent prompts, required source spans, starting commits and verifiers. Implement find/open over existing sources and integrate one researcher role. | From an installed checkout, find the true Hydrogen fixture and the age-margin calculation under a fixed byte budget. An inaccessible receipt, other worktree and deleted source cannot masquerade as current evidence. |
| 2. Role packets and measurement | Pass references from researcher to implementer and reviewer. Record tool response bytes, estimated packet tokens, actual provider usage, cache fields, repairs and time. | Pin the original goal and criteria even when excerpts are truncated. The reviewer can reproduce the failure without seeing hidden tests during implementation. |
| 3. Assume and Ask | Persist intake decisions and connect accepted scope to existing plan and resume gates. | Restart before and after approval. Repeat a request. Change its scope. Verify covered work resumes once, scope expansion pauses, and declined plans never run. |
| 4. Oversight | Add per-action proposals and one-use grants, exercise all dispatch paths and expose the audit timeline. | Declining a read, model call, edit or command prevents it. Crash after dispatch and retry. Demonstrate no duplicate side effect, redacted logs and no autonomous child escape. |
| 5. Optimization | Add indexing or model handoffs for measured bottlenecks. Refresh real host evidence before a live comparison. | Repeat paired tasks from identical baselines. Keep model, effort and cache conditions visible. Report both accepted results and failures. |

For the first comparison, include an exact-symbol bug, stale historical guidance, a cross-file change, a dirty-worktree change and an ambiguous request. Rotate between direct agent, current AgentNexus and AgentNexus with retrieval. Freeze the witness and acceptance criteria before running. Count tokens across parent, child, review, retries and unsuccessful tasks. Report total observed tokens divided by the number of accepted tasks, missing coverage, median latency, operator interruptions and held-out pass counts. Separate fresh and cached input and provider-specific quota windows. Unknown usage stays unknown. Pair the same host and effort first, then vary model routing in a separate experiment. A tiny pilot can expose a defect but cannot establish general superiority.

For Oversight, measure approval count and operator time separately. Its success criterion is faithful control and reconstructable actions. For Ask, measure whether the accepted outline prevents rework. For Assume, measure accepted results and avoidable interruptions. For all three, a smaller packet that loses a critical caller or acceptance criterion counts as a retrieval failure.

## Research evidence and an independent challenge

Gloaguen and colleagues evaluated repository context files on coding tasks. In the settings they studied, extra context increased inference costs on average and did not reliably improve task completion. For AgentNexus, keep the repository entry instructions focused on non-obvious commands, invariants and authority. Make explanations discoverable and measure their contribution. This research did not test the proposed SQLite interface. [Authors’ publication](https://www.sri.inf.ethz.ch/publications/gloaguen2026agentsmd)

Xia and colleagues showed that a fixed sequence of localization, repair and validation could resolve 96 of 300 SWE-bench Lite issues in their reported evaluation. Include that kind of simple workflow as a baseline before paying for a researcher, planner, implementer and reviewer on the same change. The result establishes a credible comparator. It does not predict the best workflow on this repository. [Agentless](https://arxiv.org/abs/2407.01489)

The Hydrogen cutoff is now a known regression with its solution visible in this guide. Use it to check the retrieval plumbing. For the decision to adopt the feature, select prospective tasks whose fixes are unknown, freeze the verifier before implementation, hide the execution arm from the patch reviewer and record failures in the denominator. Report both acceptance rate and tokens per accepted result. Require comparable quality before labeling a lower token count an improvement. If results are mixed, show the task classes that gained or lost and keep the previous behavior available.

## Tests to run before the first patch

The following existing test groups passed in this checkout, 33 tests total. They establish a baseline for context slicing, bounded output and receipt expansion. Add installed integration tests for find/open and run-mode behavior alongside them.

```sh
.venv/bin/python -m pytest -q \
  agents/coding/daily-coder-ecosystem/tests/test_context.py \
  agents/coding/daily-coder-ecosystem/tests/test_context_bounds.py \
  agents/coding/daily-coder-ecosystem/tests/test_receipt_expansion.py
```

For strict Oversight, authorize the outbound request as its own effect. Display the destination, model and evidence manifest before sending. Bind the grant to a digest of the serialized request, including all excerpts. Change one excerpt or the provider after approval in a test and assert zero provider calls until a new approval is received.

For attribution, vary retrieval while holding interaction mode fixed, then vary mode with retrieval fixed. Agree on the quality threshold and critical failures that invalidate a result before measuring savings.

A further benchmark illustrates why to count the initial packet: on the paper's fixed-policy file-selection subset, both keyword and hybrid seeds improved file selection over no seed. The hybrid arm spent tokens preloading context before later reads were counted. Measure packet creation and delivery plus downstream model use. A file-selection score by itself cannot establish an improvement in patch quality. [Agent Retrieval Bench, Tables 16–17](https://arxiv.org/html/2607.24882v1)

For Patch 1 use Git, rg and the existing SQLite record search. Track missed spans, repeated scans and elapsed time. Build the proposed symbol index only if those measurements identify a problem it would solve. For blinded review, render diffs and verifier results in the same format across arms and omit provider labels.

## Starting a coding session on this Mac

Run `nexus --repo /Users/shurley/Documents/AgentNexus` to open the terminal menu. Choose Antigravity, Codex or Claude and enter a selector supported by that host, or press Enter for the host default. Exit the host session to return to the menu. The launcher also runs directly as `./agents/ide/scripts/nexus` from the repository root. Use `nexus --list` for discovery and append `--preview` to a direct launch to inspect its command. Native sessions share the selected project files and retain separate host chat histories. Each host uses its own account and settings. This interactive entry point does not perform quota admission or implement the proposed mission modes.

For the first patch, open this repository in Antigravity or start an interactive Hydrogen session:

```sh
nexus antigravity --repo /Users/shurley/Documents/AgentNexus --model gemini-4-hydrogen-medium --prompt 'Read AGENTS.md and docs/plans/agentnexus-context-and-interaction-modes.md. Implement Patch 1 only. Wire bounded context.find and context.open into the Daily Coder researcher through the broker. Reuse Git, rg and existing project-record search. Test allowed and denied reads, changed content, worktree identity and the output budget through the normal entry point. Run the existing context and receipt-expansion tests. Document one working lookup and leave the diff for review.'
```

## Patch 2

In `test_implementer_receives_usable_evidence_without_repeating_search_and_isolates_holdout` (`agents/coding/daily-coder-ecosystem/tests/test_patch2_role_packets.py`), the mission is created with `held_out_paths=["tests/holdout/**"]` recorded in the `mission_contract` artifact.

1. **Research phase**: `researcher` calls `context.find(query="age_margin", kinds=["code"], limit=5)` and `context.open(ref="wt:<worktree_id>:file:src/router.py", start=1, end=5, expected_sha256=...)`.
2. **Implementer packet projection**: `build_implementer_research_evidence()` filters out `tests/holdout/test_hidden.py`, verifies `src/router.py` against its current SHA-256 (`stale: false`), grants cross-role receipt access to `implementer`, and attaches `research_evidence` with `reason: "researcher opened src/router.py lines 1-5"` and `expand_receipt` (`filesystem.read(operation_ref=..., offset=0, limit=2000)`).
3. **Implementer execution**: `implementer` expands the granted `context.open` receipt via `filesystem.read(operation_ref=...)` without repeating `filesystem.search`, applies `patch.apply` to `src/router.py`, and `test_executor` returns `verdict: "pass"`.
4. **Observed `packet_metrics` artifact**:

```json
{
  "attempt": 1,
  "chunk_index": 0,
  "repair_cycle": 0,
  "status": "ok",
  "packet_bytes": 7288,
  "estimated_packet_tokens": 3299,
  "references_supplied": 1,
  "references_opened": 1,
  "duplicate_reads": 0,
  "follow_up_lookups": 0,
  "denied_follow_ups": 0,
  "test_outcome": {
    "verdict": "pass",
    "commands": [
      {
        "argv": ["python3", "src/router.py"],
        "returncode": 0
      }
    ]
  },
  "observed_usage": {
    "input_tokens": 220,
    "output_tokens": 90,
    "total_tokens": 310,
    "cached_tokens": null,
    "reasoning_tokens": null,
    "cost_usd": null,
    "evidence_status": "reported"
  }
}
```
