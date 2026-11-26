# Next worker: finish G07 CLI validation before G10/G08

**Current assignment (2026-11-09):** use [the G07 CLI correction prompt](2026-11-09-mark2-g07-cli-correction-prompt.md). The five original G07/G09 reproductions now pass, as do 35 focused tests. One installed CLI path still bypasses route/config validation through provider_factory and creates a task for a mismatched model; the equivalent API call correctly blocks. Finish that bounded G07 correction. G09 stays closed for the corrected defects. The G10/G08 assignment below is retained for the subsequent milestone; its old baseline counts/hashes are historical.

## Deferred assignment: project test systems (G10) and bounded repair (G08)

This replaces the earlier G07/G09 guided-setup and scope-discovery assignment. G01, G02, G03, G04, G05, G06, G07, and G09 are closed for their original offline defects and remain regression gates. The next two priorities are **G10 (Initial-project test system integration and baseline failure attribution)** and **G08 (Evidence-driven, bounded diagnosis and repair loop)**. Implement and verify both; do not stop after writing a plan.

```text
Use /mark2 and applicable Superpowers debugging, planning, testing and verification guidance.

Work in /Users/shurley/Documents/AgentNexus. Active runtime source:
/Users/shurley/Documents/AgentNexus/mark2test

Complete these next two priorities:
1. G10: Initial-project test system integration and baseline failure attribution (pytest integration, observable nonempty checks, distinguishing pre-existing vs regression failures).
2. G08: Bounded diagnosis and repair (failure attribution from observations/tracebacks, bounded repair attempts with monotonic hypothesis progression, no blind retries).

Read once:
- /Users/shurley/Documents/AgentNexus/AGENTS.md
- /Users/shurley/Documents/AgentNexus/docs/superpowers/plans/2026-11-08-mark2-readiness-gap-ledger.md
- /Users/shurley/Documents/AgentNexus/docs/superpowers/plans/2026-11-08-mark2-code-audit.md

The current audit recorded 910 passing offline tests, 13 passing bridge tests, 6 passing installation identity tests, 8 passing G06/G02 acceptance tests, 10 passing G07 setup/preflight tests, 9 passing G09 scope discovery tests, and 1 passing integrated acceptance test.
Source runtime hash:
sha256:542306de690a0f37b726bfed54e7db20da2d80fde1e492dbc7c15ae2344a0244
Resource hash (111 assets):
sha256:a0ba6dd88625efcb8c870d14820649ce9a02213fb900f2dc09bdf3193069a2d7
Active verified installation:
/Users/shurley/Documents/AgentNexus/mark2test/dist/g07-g09-20261108 (via mark2test/dist/active_installation)

Treat this as a baseline to verify, not a live qualification claim.
G01–G07 and G09 original offline defects are fixed: preserve their tests and do not implement those repairs again.

This is repository maintenance. I authorize implementing and testing the two priorities. Write a compact implementation brief, choose and record the necessary interfaces, then proceed through regression tests, implementation and verification. Do not end after planning or ask me to approve routine implementation choices. Follow platform permission requirements normally.

Scope:
- One writer, no subagents. Preserve unrelated/concurrent edits.
- Own the relevant controller/CLI/verification/repair changes under mark2test/src/mark2, required schemas/generated projections, relevant tests, and documentation. Reuse the existing task store, gateway, authority and acceptance boundaries.
- Do not edit mark 2, the historical installations, real task databases, credentials or live route configuration. Do not implement G11–G15 beyond directly necessary integration.
- No live/paid provider calls, route promotion, global installation, commits, pushes or IDE_BRIDGE_ACTIVE override. Use fake providers and disposable projects.

PRIORITY 1 — G10: project test systems and baseline failures

Inspect current test runner and verification state:
- Current verification relies heavily on explicit text or synthesized checks; connecting to repository native test systems (e.g. pytest for Python projects) requires robust harness integration.
- Tasks need to distinguish pre-existing baseline test failures from regressions introduced by task changes.

Required behavior:
- Integrate project test runner adapters (starting with pytest/unittest for the supported Python class) to run observable tests in the target workspace.
- Capture baseline test pass/fail state before applying changes; attribute new failures to current changes while isolating baseline pre-existing failures.
- Preserve evidence typing and criterion linkage for all observations without metadata-only approximation.

PRIORITY 2 — G08: bounded diagnosis and repair

Inspect current diagnostic and retry state:
- Attempt tracking and checkpointing exist, but failure handling currently stops or marks unverified without structured repair loops.

Required behavior:
- Extract failure attribution from test failures, tracebacks, and unexpected check output.
- Formulate concrete repair hypotheses and execute bounded repair attempts (configurable max attempts, e.g. 2–3 turns).
- Enforce monotonic hypothesis progression to prevent oscillatory edits or blind retry loops.
- Protect unknown outcomes: do not silently refund or repeat work on uncertain provider outcomes.

Required acceptance evidence:
AC-12: Test runner harness integrates with project test suites (e.g. pytest), executing nonempty observable checks with baseline failure attribution.
AC-13: Retain evidence typing and criterion linkage for all probe and test outputs.
AC-14: Bounded failure diagnosis extracts actionable root causes and hypotheses from observed failure traces.
AC-15: Repair loops execute within bounded budgets and attempts, terminating when verified or escalating to alignment without infinite retries.
AC-16: Offline unit and acceptance tests verify test runner harness and repair loop in clean environments without live network or provider calls. All G01–G07 and G09 regression gates pass.

Verification and delivery:
- Run focused tests while editing, then required offline suites on one frozen final source snapshot. Preserve G01–G07 and G09 regressions, recovery, accounting, authority, and installation-identity tests.
- Regenerate resources/projections with existing scripts if schemas or prompts change; never patch hashes manually.
- Report environment restrictions and unrun lanes accurately. Do not claim a fake-provider test qualifies live use.
- Finish with changed files, interface decisions, exact commands/counts, source/build hashes, the fresh installed launcher, retained evidence, and remaining limitations. Update all G01–G15 ledger rows.

Stop when this two-priority slice meets its acceptance criteria, or report a concrete blocker with preserved state. Do not expand into a broad rewrite or another full-roadmap audit.
```
