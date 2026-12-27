# Nexus Librarian 0.2.3 — independent adversarial review (Round 8 / next release gate)

**Verdict: NO-GO for autonomous or confidential production use.** Supervised read-only trials on disposable non-confidential copies remain reasonable. No candidate code was changed. Review target: inner archive SHA-256 `ffe0a9fce744ba79b85e6295a049a806bcb7ba48817f069d29f273f9f2dcc583`.

## Evidence and limits

Outer ZIP, outer manifest, inner ZIP, inner manifest and three reviewer-gate directory comparisons matched. The official script refused root (exit 1); supported macOS/CPython 3.12 and MCP dependencies are unavailable in this Linux/Python 3.13.5 environment. Direct core testing: R3 10/10; R4 14/15 (one missing MCP import); R5 13/13 under nobody (root run failed the permission-sensitive gate); four historical restore/in-place upgrades passed. All 17 R6 probes reran, one intentionally eliciting STALE. They are observations, not assertions; exit 0 does not certify them. Builder's claimed 91 tests were not independently certified; attempted test_round6 import failed due to MCP dependency. 15 additional fixtures executed successfully. See attached raw results. Pendar's prior zero-credit error prohibited another call until credits are added; deep-research connector action unavailable. External research used public sources listed below. Not an exhaustive security audit, platform certification or actual AgentNexus integration test.

## Improvements confirmed

R6 plain free-form pass claims now stay partial, missing replacement no longer automatically revives original without a later review, cross-project identical bytes no longer substitute for replacement, same-project exact duplicate flagged, plain resume and alias queries return the saved next action, hidden config / explicit manifest changes invalidate observations, simple intra-document numeric conflict detected, denied symlink reference withheld, ordinary newly indexed-path detection warns, and old-generation current-state packet excludes superseded source and indicates noncurrent generation. Secret and injected text still pass through, and selected stale source still returns STALE. These are observed fixture results, not proof across all cases.

## Findings (priority, evidence, repair and acceptance)

P0 = blocks autonomous use; P1 = significant correctness/reliability; P2 = usability or hardening. Priorities are reviewer recommendations. Some behavior is deliberately documented, not an unexpected defect.

| ID | Priority | Status | Finding |
|---|---|---|---|
| N23-01 | P0 | Reproduced; previously reported | Unchanged but superseded handoff reference still authorizes next action |
| N23-02 | P0 | Reproduced; previously reported | Passing unit suite clears failing integration suite on same revision |
| N23-03 | P0 | Reproduced; documented limitation | Contradictory log and unrelated argv qualify as attested pass |
| N23-04 | P1 | Reproduced; documented rule | 1 passed, 999 skipped satisfies test slot |
| N23-05 | P0 | Reproduced | Blocked task exposes deploy-anyway action as satisfied |
| N23-06 | P1 | Reproduced | Closed task silently reopens when next event omits status |
| N23-07 | P1 | Reproduced | Two tasks with same goal expose identical choice labels, no task identifiers in choices |
| N23-08 | P1 | Reproduced; documented rule | Later review made while replacement intact automatically reactivates obsolete source when replacement disappears |
| N23-09 | P1 | Reproduced | Whitespace edit to obsolete file yields unknown/current candidate evidence |
| N23-10 | P1 | Reproduced; previously reported | Requirement-to-implementation inverse traversal missing |
| N23-11 | P1 | Reproduced; previously reported | Handoff reference expands project membership |
| N23-12 | P1 | Reproduced; previously reported | Natural-language identifier retrieval misses actual implementation |
| N23-13 | P1 | Reproduced; metadata limitation | Unselected file changed with preserved mtime and different length still metadata_reconciled |
| N23-14 | P1 | Reproduced | Future-dated test execution qualifies immediately |
| N23-15 | P1 | Reproduced; partial safeguard | No-reference next instruction still exported, though partial and unverified |
| N23-16 | P0 | Reproduced R6; documented open | Raw secrets and instructions enter agent packets; no host enforcement demonstrated |
| N23-17 | P1 | Inspection | Conflict and evidence coverage limited to selected chunks; candidate omitted from gaps |
| N23-18 | P1 | Inspection; documented | Unbounded handoff-history scan per query; outcomes capped at 200 without resolution ledger |
| N23-19 | P1 | Inspection; documented | No explicit relationship revocation, authenticated approval or project ownership distinction |
| N23-20 | P1 | Verification gap | Official checks report R6 probe exit rather than semantic result; no independent real-task outcome or host security gate |

### N23-01 — authority-aware handoffs
`librarian/freshness.py:30–77`, `context.py:283–296`. `obsolete_handoff` records old plan as ref, formally supersedes it, resumes. `next=satisfied`, quote `execute old plan`. Bytes verified, authority invalid. Track revision, decision ID, authority, review and dependency epoch. Mark next nonactionable when any required ref is superseded/revoked or changed; revalidate at action time. Test direct/transitive supersession, approval revoked with unchanged bytes, and unrelated changes not invalidating task.

### N23-02 — independent test identities
`context.py:371–414`. `suite_mask`: failed integration report then passing unit report on same source. Before: failing_test_result; after: tests=satisfied, no failure gap. Query keys by suite ID, normalized argv, selected test IDs, configuration and environment identity. Store failure obligations independently of display truncation. A successful comparable run closes only covered obligations; stale failures remain historical unresolved until reviewed. Test different command, environment, subset, retry order and over 200 records.

### N23-03/04/14 — test assurance and scope
`observations.py:45–88`, `records.py:155–195`. `contradictory_log` attests pass against log `0 tests collected; 10 failed; no tests executed` and argv `echo not a test`; `all_but_one_skipped` attests one executed pass and 999 skipped; `future_run` starts and ends 200 seconds in the future. All tests=satisfied. The builder explicitly documents local attestation, logs not parsed and mtime weakness; its own test allows partial execution to count as passed. Distinguish run outcome from suite coverage and assurance. Rename current attestation to local_operator_asserted; do not equate artifact hash with execution verification. Validate required test IDs/counts, skip policy, report-command binding, actual run times, and parser/version. Use a separately trusted CI/test-runner adapter emitting signed manifests, not unrestricted command execution in Librarian. Retain log/report digest and artifact locator; verify against execution receipts with input fingerprints before/after. Test forged log, wrong command, future timestamps, duplicate/replayed receipts and incomplete execution. A legitimate partial run may be passed but must not imply full coverage.

### N23-05/06/07/15 — task state machine
`records.py:65–107`, `context.py:64–91,249–307,455–472`. `blocked_task` returns `deploy anyway` and `waiting for approval`, both slots satisfied. `closed_task_reopens` overwrites a done event with status omitted; next action returns satisfied. `same_goal_choices` yields [harrier, harrier], no distinguishable IDs. `no_ref_next` emits unverified instruction with partial next; not false satisfied but dangerous without host gate. Define explicit task transition events: create, update, block, unblock, complete, abandon, reopen with reason; require stable task_id and expected prior event on updates, use compare-and-swap. Return typed next_action with actionable=false for blocked, stale or unverified; separate evidence quote from authority. Choices include ID, goal, status, last checkpoint and refs. Test concurrent updates and stale revisions, duplicate goals, omitted status, blocked actions, absent refs and explicit reopen. A blocked task may recommend resolving the blocker, not blindly proceeding.

### N23-08/09 — supersession state
`authority.py:24–54`, `records.py:110–153`. `review_revives_later`: review while replacement active, authority still superseded; deleting replacement activates old approval without new review. This is explicitly implemented and tested by builder, but is an unsafe policy if intended review was not a conditional future restoration. `edited_old`: append whitespace; old document becomes unknown and enters context. Revision-level links are insufficient to express document/decision lifecycle. Persist obsolete lineage at document/decision scope; new revision of obsolete doc remains requires_review until explicitly reactivated. Add explicit conditional restoration operation with reason and expected replacement state; never infer restoration from generic review. Distinguish same-byte duplicate, move candidate, edited descendant and unrelated document. Test edit/reformat, delete/recreate, chains, cycles, path reuse, conflicting replacement branches and review before/after disappearance. Avoid conflating unknown authority with current authoritative evidence.

### N23-10/11/12 — discovery and scope
`context.py:167–209`, `scope.py:47–100,187–204`, `search.py:17–23,91+`. `inverse_edge`: requirement search misses explicitly linked code; `cross_project`: beta file appears in p search after p handoff references it; `identifier`: calculate user score returns comment not calculateUserScore implementation. Add inverse relation traversal and edge-specific policy, bounded fanout with truncation markers; distinguish owns, shared, references and depends_on. Project search is not ACL; enforce access separately. Add deterministic camelCase/snake_case/acronym splitting, symbol tables, fielded ranking, preserve original bytes for citation. Test both directions, unrelated comments, nested roots, explicit sharing/revocation and old alias histories.

### N23-13 — freshness limits
`freshness.py:218–266`. `metadata_false_fresh` overwrites unselected source with longer content, restores mtime, returns metadata_reconciled. This label is honestly metadata-only but does not even compare size. Add size/ctime where available, dirty-path tracking, explicit per-project epochs, periodic full hashes, and on-demand strict verification for action prerequisites. No filesystem metadata scheme proves full corpus content freshness. Scope limits and scan watermark should be returned in each packet. Test ordinary size changes preserving mtime, same-size edits, metadata changes without bytes, unreadable paths, 100k files across projects. Use strict hash/validated snapshot only where stakes justify it.

### N23-16 — open host security boundary
Repeat R6 secret/injection fixtures: raw values and untrusted text still appear. Documented. No real secret or external execution used. Enforce destination-specific export authorization before any model call or logging, least-privilege agent tools, authenticated reviewer identity, and user-approved privileged operations. Protect raw catalog, snapshots and backup exports; redact metadata/errors as well as content. Build host integration tests with synthetic canaries and benign simulated actions. Office ingestion remains off until isolated worker, resource/time limits and trusted-input policy are verified. Do not expose unrestricted write capability to retrieval agents.

### N23-17/18/19 — structural limitations (inspection, not independently reproduced)
`context.py:138–209,371–414,455–485`, `records.py:129–153`, `scope.py:47–88`. A maximum of three passages per source and limited search candidates can omit conflicting assertions; numeric proposal regex is narrow. Candidate means a slot is occupied, not evidence fulfills the question. Handoff lookup scans all events, and latest 200 observations are scanned, so older unresolved failures can be lost from consideration. Relationships lack effective revocation events. Add separate claim/evidence adequacy and retrieval completeness indicators, maintain task-head and unresolved-failure indexes, and append correction/revocation events with generation-aware validity. Evaluate bounded retrieval and semantic fallback only after authority and policy filters. No graph database required.

### N23-20 — independent acceptance gates
`run_checks.sh`, `results/RELEASE.md`, `tests/test_round6.py`. Official runner's R6 step produces observational JSON, no semantic assertion, and builder explicitly says so. Keep original frozen evidence; convert each required behavior into independent assertions in a new suite. Do not loosen old tests silently. Include report evidence for every blocked check and run against exact package under supported runtime, normal user. Separately validate real host and real tasks.

## Recommended implementation sequence

1. 0.2.4 correctness: N23-01–09,14–15. Implement a typed authority/task/test model. Migrate schema 5 records conservatively: historical assertions are not verified executions; unresolved obligations remain unresolved. Back up before upgrade and verify restores from 0.1.0–0.2.3. Maintain read compatibility where feasible.
2. Scope/retrieval/freshness: N23-10–13,17–19. Immutable project/decision IDs, explicit relation ownership and revocation, code-aware retrieval, bounded graph traversal, project-level dirty epochs, deterministic context and explicit missing evidence. Retain SQLite/FTS5. Add task-head/failure indexes and measure latency/cost before adding semantic models.
3. Secure host integration is required before any confidential or autonomous use, regardless of version: N23-16. Separate read-only retrieval, write-review, export, and privileged action capabilities. Require policy at every export and action boundary; no LLM-based policy as sole gate. Keep Office parsing and physical filing disabled.
4. Reliability and validation: concurrent writer/retry tests, crash/disk-full injection, WAL checkpoint/backup behavior, restore and catalog rebuild, resource quotas, retention policy and cross-platform CI. Run an independent ten-task pilot first: 8/10 correct, one-third median time saved inclusive of correction, two reuse events, zero obsolete draft approvals. Expand to 100+ independently labeled tasks only if promising. Compare plain search, notes, 0.2.3 and revised build; hold model/time/budget constant, include negative examples. Report critical recall, correct abstention, source authority errors, action safety, input tokens, p95 latency and maintenance time. Zero false test assurances or unauthorized actions in the release gate (not a guarantee of zero future failures).

## Research grounding

- LongMemEval (ICLR 2025): https://arxiv.org/abs/2410.10813 — distinguish extraction, cross-session reasoning, knowledge updates, temporal reasoning and abstention. Adapt to project/task/decision histories.
- OWASP prompt-injection prevention: https://cheatsheetseries.owasp.org/cheatsheets/LLM_Prompt_Injection_Prevention_Cheat_Sheet.html — retrieved text and memory are untrusted data; tool/host boundaries matter.
- OWASP LLM01:2026: https://genai.owasp.org/llm2026/llm012026-prompt-injection/ — persistent memory poisoning is an explicit risk; validate downstream action authorization.
- SQLite WAL: https://www.sqlite.org/wal.html — readers and writers can coexist under WAL, but checkpoint/backup/concurrency must be tested with actual workload.

These sources motivate tests, not proof of Nexus behavior. No measured benefits of optional embeddings or decision-ledger architecture yet.

## Release decision

0.2.3 is a meaningful correction release, not a production-ready agent memory service. Preserve deterministic local-first architecture; prioritize task validity, scoped test assurance and document/decision lineage over adding more AI. Require separate reviewer GO on exact next candidate after fixes and host validation. No source files or original user project files changed.
