# simpleIDE Evolution & Capability Blueprint Implementation Plan

> **Implementation review, 22 November 2026.** Use the [reviewed build sequence and corrected contracts](2026-11-22-nexus-implementation-plan.md) when implementing this draft. It resolves the schema, installation, hook, measurement and release issues identified in review.

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Transform simpleIDE from an in-chat conversational ritual and fragile agent dispatcher into a high-integrity, host-independent, durable task, acceptance, and evidence ledger across Claude Code, Codex, Cursor, and Antigravity.

**Architecture:** A lightweight, modular SQLite-backed control plane (split into `ledger`, `closure`, `checks`, and `mem`) adhering to a strict two-zone oracle model (Mohammadi & Bindschaedler 2026) and crash-safe write-before-effect logging (Pasandi & Sepahi 2026). The host handles all in-session subagent dispatching; simpleIDE records frozen plans, scoped waivers, machine-verified test freshness, immutable closure snapshots, and post-closure human verdicts.

**Tech Stack:** Python 3.10+ (standard library only: `sqlite3`, `hashlib`, `json`, `subprocess`, `argparse`), Git, OpenTelemetry GenAI semantic conventions (for usage schemas).

**Spec:**
- [simpleIDE_review_and_evolution_paper.md](file:///Users/shurley/.gemini/antigravity/brain/92e2714d-ab80-4941-ba97-a6a6ff8e2e98/.user_uploaded/media_1795296887898_b73ddc70.md)
- [simpleIDE_universal_coding_assistant_capability_blueprint_2026-11-21.md](file:///Users/shurley/.gemini/antigravity/brain/92e2714d-ab80-4941-ba97-a6a6ff8e2e98/.user_uploaded/media_1795296875320_66297901.md)
- [simpleIDE_additional_research_release_gates_2026-11-21.md](file:///Users/shurley/.gemini/antigravity/brain/92e2714d-ab80-4941-ba97-a6a6ff8e2e98/.user_uploaded/media_1795296875321_43fed79a.md)

---

## Global Constraints

- **Dependency Limits:** Python standard library only for the core runtime (`core/`). Zero third-party runtime package dependencies.
- **File Size Budgets:** No file may exceed 600 lines (target $\le 400$ lines per module). Maximum line length: 120 characters. No multi-statement lines joined with `;`.
- **Runtime Budgets:** Idle prompt token overhead $\le 1,000$ tokens; installed rule file $\le 2,500$ bytes; installed skill file $\le 3\text{ KB}$; hook execution latency $\le 100\text{ ms}$.
- **Failure Boundaries:** Observational hooks (`UserPromptSubmit`, `Stop`, `SubagentStart`, `SubagentStop`) MUST fail open (exit 0) and never block prompts. Only `shell-guard` and `dispatch-guard` fail closed.
- **Oracle Mutability Policy:** Two-zone test authority. Evaluator-owned canonical checks/expected criteria are frozen at task plan binding; agent-editable tests cannot alter canonical criteria without an explicit, recorded plan amendment (`--expect-plan`).
- **Storage Durability:** SQLite WAL mode with `PRAGMA foreign_keys = ON;`. Distinct roles: Project Store (`v2`) and Shared Lessons Store (retained at `v1`).
- **Immutability of Terminal Records:** Completed tasks close only via an atomic `task_closure` snapshot. Closed tasks refuse criteria/result deletion or mutation; later human feedback is appended as a `task_verdict`.

---

## Review Focus

1. **Concurrent / Stale Plan Amendments:** An agent attempts to amend a plan concurrently or with a stale parent digest. *Expected:* Command is refused via `--expect-plan <parent_digest>`, requiring an explicit re-fetch.
2. **Post-Closure Manipulation:** An agent or user runs `sx mem add criteria`, `delete`, or `forget` on an accepted task. *Expected:* The command fails closed; the closure record and all referenced goals/criteria remain immutable.
3. **Polyglot Check Discovery Collisions:** A repository containing Python, TypeScript, and Go is scanned. *Expected:* Distinct canonical check keys are generated (`python-test`, `npm-test`, `go-test`), preventing silent overwrite.
4. **Broken Environment Hook Execution:** Observational hooks run in a bare git worktree with no database or uninitialized context. *Expected:* Hook logs diagnostic to stderr/file and exits 0 cleanly, never blocking user interaction.
5. **Multi-Temporality Usage Collision:** Ingesting cumulative counters, delta increments, and parent-child overlaps into the usage receipts. *Expected:* Ingestion keys idempotently; cumulative metrics do not sum into deltas; cross-currency totals are blocked.

---

## Task Decomposition

### Task 1: Stage 0 — Repository Decoupling (D3), Freeze Rule, and Credential Remediation

**Files:**
- Create: `/Users/shurley/Documents/simpleIDE/.git` (Standalone repository)
- Modify: `docs/backlog.md`
- Modify: `docs/verified.md`
- Documentation: `docs/security/credential-exposure-remediation.md`

**Interfaces:**
- Consumes: Existing files in `/Users/shurley/Documents/AgentNexus/simpleIDE`
- Produces: Clean, decoupled Git repository at `/Users/shurley/Documents/simpleIDE` with passing CI and established freeze rules.

- [ ] **Step 1: Verify current baseline test suite**
Run: `python3 -m unittest discover -s /Users/shurley/Documents/AgentNexus/simpleIDE/tests`
Expected: 84 tests run, 83 passed, 1 skipped.

- [ ] **Step 2: Decouple simpleIDE into standalone repository**
Initialize `/Users/shurley/Documents/simpleIDE`, copy tracked simpleIDE assets (excluding dirty parent AgentNexus work), initialize git, and set branch to `main`.
```bash
mkdir -p /Users/shurley/Documents/simpleIDE
rsync -av --exclude '.git' --exclude '__pycache__' --exclude '*.pyc' /Users/shurley/Documents/AgentNexus/simpleIDE/ /Users/shurley/Documents/simpleIDE/
cd /Users/shurley/Documents/simpleIDE && git init && git add . && git commit -m "chore: initialize standalone simpleIDE repository (Decision D3)"
```

- [ ] **Step 3: Document Freeze Rule & Decision Defaults in `docs/backlog.md`**
Add the four binding defaults at the top of `docs/backlog.md`:
1. Daily Driver Host: Claude Code / Antigravity
2. Repository Independence: Dedicated repository (D3 accepted)
3. Unattended Runner: Stage 5 trigger-only
4. Unattended Spend Ceiling: Strict budget required prior to runner release

- [ ] **Step 4: Execute Historical Credential Verification Checklist**
Follow [credential-exposure-remediation.md](file:///Users/shurley/Documents/AgentNexus/docs/security/credential-exposure-remediation.md) to inspect the historical value in `ORIGINAL_REQUEST.md` (redacted), verify revocation with provider, and record completion date.

- [ ] **Step 5: Run standalone test suite and commit**
Run: `cd /Users/shurley/Documents/simpleIDE && python3 -m unittest discover -s tests`
Expected: All 84 tests pass.
Commit: `git add . && git commit -m "docs: establish Stage 0 freeze rule, decision defaults, and verified baseline"`

---

### Task 2: Stage 1a — Defect Reproduction Fixtures (F1–F5, Blockers 1 & 2)

**Files:**
- Create: `tests/repro_findings.py`
- Modify: `core/sx.py` (read-only baseline target)

**Interfaces:**
- Consumes: Baseline `sx.py` CLI
- Produces: Automated regression tests that fail against baseline `d52f433`, proving the reproduction of findings F1–F5 and Blockers 1 & 2.

- [ ] **Step 1: Write reproduction tests for F1–F5 and Blockers 1 & 2**
Author test cases in `tests/repro_findings.py`:
- `test_f1_empty_config_allows_closing_failing_task`: removing checks allows task close.
- `test_f2_criteria_and_results_mutable_after_closure`: adding/deleting criteria on closed task succeeds.
- `test_f3_check_discovery_collision`: polyglot files overwrite check definitions.
- `test_f4_token_cost_relabel_and_overwrite`: second token import overwrites first session.
- `test_f5_budget_timing_exits_nonzero`: hook handler errors swallowed or misreported.
- `test_blocker1_arbitrary_decision_acts_as_waiver_and_can_be_deleted`: non-waiver decision passes `--exception` and is deleted post-closure.
- `test_blocker2_export_recalculates_status_dynamically`: post-closure check run alters export from closed state.

- [ ] **Step 2: Run reproduction tests to verify they FAIL on current codebase**
Run: `python3 -m unittest tests/repro_findings.py`
Expected: FAIL (all reproduction assertions trigger, proving presence of defects).

- [ ] **Step 3: Save reproduction outputs as pinned reference**
Run: `python3 -m unittest tests/repro_findings.py > tests/fixtures/repro_d52f433_failures.txt 2>&1 || true`
Commit: `git add tests/repro_findings.py tests/fixtures/ && git commit -m "test: pin failing reproduction fixtures for F1-F5 and Blockers 1-2"`

---

### Task 3: Stage 1a — Modular Decomposition of `core/sx.py`

**Files:**
- Create: `core/ledger.py` (Database connection, WAL mode, transaction wrappers, event logging)
- Create: `core/closure.py` (Task closure evaluation, plan validation, waiver checks)
- Create: `core/checks.py` (Check discovery, execution, tree hashing, freshness checking)
- Create: `core/mem.py` (Memory search, lesson management, decisions)
- Refactor: `core/sx.py` (CLI entry point, dispatchers, hook guards $\le 400$ lines)
- Test: `tests/test_modular_architecture.py`

**Interfaces:**
- Consumes: SQLite database connection
- Produces: Clean Python modules under `core/`, each $\le 400$ lines with explicit public interfaces:
  - `ledger.get_db(role='project'|'shared') -> sqlite3.Connection`
  - `closure.evaluate_closure(conn, task_slug) -> ClosureResult`
  - `checks.run_checks(conn, task_slug, config) -> Dict[str, CheckObs]`
  - `mem.search_memory(conn, query, host) -> List[MemoryEntry]`

- [ ] **Step 1: Write tests for modular component interfaces**
Create `tests/test_modular_architecture.py` asserting that `core.ledger`, `core.closure`, `core.checks`, and `core.mem` can be imported and execute independently without circular imports.

- [ ] **Step 2: Run interface tests to verify failure**
Run: `python3 -m unittest tests/test_modular_architecture.py`
Expected: FAIL (`ModuleNotFoundError: No module named 'core.ledger'`).

- [ ] **Step 3: Extract `ledger.py`, `closure.py`, `checks.py`, and `mem.py`**
Migrate functions from `core/sx.py`:
- Move DB connection, transactions, and event log to `core/ledger.py`
- Move closure evaluation and export rendering to `core/closure.py`
- Move check runners, freshness hashing, and test execution to `core/checks.py`
- Move memory search and lesson storage to `core/mem.py`
- Retain CLI parsing and hook routing in `core/sx.py` (ensuring line count $\le 400$ lines).

- [ ] **Step 4: Verify all original unit tests and new modular tests pass**
Run: `python3 -m unittest discover -s tests`
Expected: 84 existing tests + modular interface tests PASS.

- [ ] **Step 5: Verify line budget compliance**
Run: `wc -l core/*.py`
Expected: All files under 600 lines (target $\le 400$ lines each).
Commit: `git add core/ tests/ && git commit -m "refactor: decompose core/sx.py into modular architecture"`

---

### Task 4: Stage 1a — Versioned Migration Framework (v1 $\rightarrow$ v2) & Restore Drills

**Files:**
- Create: `core/migrations.py`
- Create: `tests/test_migrations.py`
- Test Fixture: `tests/fixtures/v1_populated_store.sqlite`

**Interfaces:**
- Consumes: Existing SQLite project store (`SCHEMA_VERSION = 1`)
- Produces:
  - `migrations.migrate_project_store(conn: sqlite3.Connection) -> int`
  - `migrations.backup_store(source_path: Path, backup_path: Path) -> None`
  - `migrations.verify_schema_version(conn: sqlite3.Connection, expected: int) -> bool`

- [ ] **Step 1: Write migration and rollback tests**
In `tests/test_migrations.py`:
- Test migrating a populated v1 fixture to v2 preserves all `store_id`, record numbers, `sqlite_sequence`, FTS indexes, and outcomes.
- Test process interruption during migration cleanly rolls back or finishes, never leaving a mixed schema.
- Test concurrency: two connections attempting migration simultaneously succeed safely.
- Test older runtime (v1) cleanly rejects v2 project store with actionable upgrade message.
- Test restore drill: backup v1, migrate to v2, restore from backup, reopen with v1 runtime.

- [ ] **Step 2: Run migration tests to verify failure**
Run: `python3 -m unittest tests/test_migrations.py`
Expected: FAIL.

- [ ] **Step 3: Implement `core/migrations.py`**
Implement ordered, idempotent migration runner:
- Step 1: Pre-flight `PRAGMA integrity_check;` and `PRAGMA foreign_key_check;`.
- Step 2: Atomic SQLite backup using `sqlite3.Connection.backup()`.
- Step 3: Migration transaction updating `schema_version` to 2 and creating tables: `task_plan`, `waiver`, `task_closure`, `task_verdict`, `usage_receipt`.
- Shared lesson store explicitly retained at v1.

- [ ] **Step 4: Run migration tests to verify pass**
Run: `python3 -m unittest tests/test_migrations.py`
Expected: PASS.
Commit: `git add core/migrations.py tests/ && git commit -m "feat: implement versioned SQLite migrations and restore drill"`

---

### Task 5: Stage 1b — Plan Binding (`task_plan`) & Scoped Waivers (`waiver`)

**Files:**
- Modify: `core/ledger.py`
- Modify: `core/closure.py`
- Modify: `core/sx.py`
- Test: `tests/test_plan_binding.py`

**Interfaces:**
- Consumes: Task slug, task mode, plan criteria, and check definitions
- Produces:
  - `ledger.bind_task_plan(conn, task_slug, mode, criteria, checks, expected_rev=0) -> str (plan_digest)`
  - `ledger.amend_task_plan(conn, task_slug, parent_digest, reason, author, criteria, checks) -> str (new_digest)`
  - `ledger.add_waiver(conn, task_slug, plan_digest, requirement_id, observation_id, reason, decision_ref) -> int`

- [ ] **Step 1: Write failing tests for plan binding and scoped waivers**
In `tests/test_plan_binding.py`:
- Test task created without plan mode defaults to `undecided`; closing or dispatching workers is blocked.
- Test task bound in `checks_required` mode snapshots check definitions and criteria into `task_plan`.
- Test removing a check from `config.json` after plan binding leaves task close refused (Fixes F1).
- Test `--expect-plan` rejects concurrent/stale amendments.
- Test adding an arbitrary decision does NOT waive a failing check (Fixes Blocker 1).
- Test scoped waiver requiring exact requirement ID and observation ID succeeds and renders "waived", not "pass".
- Test deleting a decision referenced by a waiver is blocked by foreign key / referential integrity (Fixes Blocker 1).

- [ ] **Step 2: Run tests to verify failure**
Run: `python3 -m unittest tests/test_plan_binding.py`
Expected: FAIL.

- [ ] **Step 3: Implement `task_plan` and `waiver` schemas and operations**
In `core/ledger.py` & `core/closure.py`:
- Schema:
  ```sql
  CREATE TABLE task_plan (
    task TEXT NOT NULL, revision INTEGER NOT NULL, parent_digest TEXT,
    mode TEXT CHECK(mode IN ('undecided','checks_required','evidence_only')),
    criteria_json TEXT NOT NULL, checks_json TEXT NOT NULL,
    digest TEXT NOT NULL UNIQUE, created_at TEXT NOT NULL,
    PRIMARY KEY (task, revision)
  );
  CREATE TABLE waiver (
    id INTEGER PRIMARY KEY AUTOINCREMENT, task TEXT NOT NULL,
    plan_digest TEXT NOT NULL, requirement_id TEXT NOT NULL,
    observation_id INTEGER NOT NULL, reason TEXT NOT NULL,
    decision_id TEXT NOT NULL, created_at TEXT NOT NULL,
    FOREIGN KEY (task, plan_digest) REFERENCES task_plan(task, digest)
  );
  ```
- Implement plan binding validation in CLI `sx task bind` and check evaluation in `closure.py`.

- [ ] **Step 4: Run tests to verify pass**
Run: `python3 -m unittest tests/test_plan_binding.py`
Expected: PASS.
Commit: `git add core/ tests/ && git commit -m "feat: implement plan binding, amendments, and scoped waivers (resolves F1 & Blocker 1)"`

---

### Task 6: Stage 1b — Atomic Closure Snapshot (`task_closure`) & Immutable Exporter

**Files:**
- Modify: `core/closure.py`
- Modify: `core/ledger.py`
- Modify: `core/sx.py`
- Test: `tests/test_atomic_closure.py`

**Interfaces:**
- Consumes: Task closure command and evidence
- Produces:
  - `closure.close_task_atomic(conn, task_slug, outcome, result_id, actor, refs) -> str (closure_digest)`
  - `closure.render_export(conn, task_slug) -> str (markdown_content)`

- [ ] **Step 1: Write failing tests for atomic closure and export immutability**
In `tests/test_atomic_closure.py`:
- Test closing task writes exactly one atomic `task_closure` record containing frozen criteria, requirement states, observation IDs, source fingerprint, waivers, and harness digest.
- Test running new checks after closure does NOT alter subsequent `sx mem export` output (Fixes Blocker 2).
- Test adding criteria or results to a closed task fails (Fixes F2).
- Test deleting goal or criteria of an accepted task fails (Fixes F2).
- Test exporter killed midway or deleted file regenerates byte-for-byte identical markdown from stored closure payload.
- Test captured prompt with fake "Outcome: accepted" headers renders inside fenced blocks, preventing structure spoofing (Fixes Finding 7).

- [ ] **Step 2: Run tests to verify failure**
Run: `python3 -m unittest tests/test_atomic_closure.py`
Expected: FAIL.

- [ ] **Step 3: Implement atomic closing transaction & snapshot exporter**
In `core/closure.py`:
- Schema:
  ```sql
  CREATE TABLE task_closure (
    task TEXT PRIMARY KEY, format_version INTEGER NOT NULL,
    payload_json TEXT NOT NULL, digest TEXT NOT NULL UNIQUE,
    created_at TEXT NOT NULL
  );
  ```
- Closure flow:
  1. Compute tree hash outside DB lock.
  2. Acquire short `BEGIN IMMEDIATE` lock.
  3. Validate plan, latest observations, and waivers.
  4. Write `task_closure` and update task status atomically.
  5. Commit transaction.
- Update `render_export` to read exclusively from `task_closure` for closed tasks.
- Enforce check in `ledger.py` preventing mutations to closed tasks.

- [ ] **Step 4: Run tests to verify pass**
Run: `python3 -m unittest tests/test_atomic_closure.py`
Expected: PASS.
Commit: `git add core/ tests/ && git commit -m "feat: implement atomic closure snapshot and immutable export rendering (resolves F2 & Blocker 2)"`

---

### Task 7: Stage 1b — Authoritative Human Verdicts & Multi-Temporality Usage Receipts

**Files:**
- Modify: `core/ledger.py`
- Modify: `core/closure.py`
- Modify: `core/sx.py`
- Test: `tests/test_verdicts_and_usage.py`

**Interfaces:**
- Consumes: Task slug, human verdict, telemetry receipts
- Produces:
  - `ledger.record_verdict(conn, task_slug, verdict, reason, evidence_refs) -> int`
  - `ledger.ingest_usage(conn, source, scope, receipt_id, metric, unit, value, temporality) -> bool`

- [ ] **Step 1: Write failing tests for verdicts and usage receipts**
In `tests/test_verdicts_and_usage.py`:
- Test human rejection appends a `task_verdict` row, keeping assistant closure visible while updating accepted status under latest-verdict rule.
- Test usage receipts:
  - Cumulative test: 100 then 150 from same counter yields 150.
  - Delta test: 100 and 50 yields 150; importing either twice yields 150.
  - Overlap test: parent 200 with child 40 yields 200, with 40 detail.
- Test replaying identical receipt is a no-op; conflicting receipt under same key raises conflict error (Fixes F4).
- Test cross-currency or multi-unit summing is prevented.

- [ ] **Step 2: Run tests to verify failure**
Run: `python3 -m unittest tests/test_verdicts_and_usage.py`
Expected: FAIL.

- [ ] **Step 3: Implement `task_verdict` and `usage_receipt` tables**
In `core/ledger.py`:
- Schemas:
  ```sql
  CREATE TABLE task_verdict (
    id INTEGER PRIMARY KEY AUTOINCREMENT, task TEXT NOT NULL,
    closure_digest TEXT NOT NULL, verdict TEXT CHECK(verdict IN ('accepted','rejected','amended')),
    reason TEXT, evidence_refs TEXT, actor TEXT NOT NULL, created_at TEXT NOT NULL
  );
  CREATE TABLE usage_receipt (
    source TEXT NOT NULL, scope TEXT NOT NULL, receipt_id TEXT NOT NULL,
    metric TEXT NOT NULL, unit TEXT NOT NULL, value REAL NOT NULL,
    temporality TEXT CHECK(temporality IN ('cumulative','delta','overlap')),
    observed_at TEXT NOT NULL, raw_evidence TEXT,
    PRIMARY KEY (source, scope, receipt_id, metric)
  );
  ```
- Implement `sx task verdict` command and usage receipt aggregation in `stats`.

- [ ] **Step 4: Run tests to verify pass**
Run: `python3 -m unittest tests/test_verdicts_and_usage.py`
Expected: PASS.
Commit: `git add core/ tests/ && git commit -m "feat: implement task_verdict and multi-temporality usage_receipt (resolves F4)"`

---

### Task 8: Stage 1b — Observational Hook Fail-Open Architecture & Polyglot Namespacing

**Files:**
- Modify: `core/sx.py` (hook handlers)
- Modify: `core/checks.py` (check discovery)
- Test: `tests/test_hooks_and_checks.py`

**Interfaces:**
- Consumes: Host hook events, repository file tree
- Produces:
  - Observational hooks exiting 0 on error, logging diagnostics.
  - `checks.discover_checks(root_path) -> Dict[str, CheckDef]` with distinct keys (`python-test`, `npm-test`, `go-test`, `cargo-test`).

- [ ] **Step 1: Write failing tests for hook resilience and check discovery**
In `tests/test_hooks_and_checks.py`:
- Test running observational hooks (`UserPromptSubmit`, `Stop`, `SubagentStart`, `SubagentStop`) in a worktree without context or on broken database exits 0, never blocking prompt submission (Fixes Finding 4).
- Test `shell-guard` and `dispatch-guard` fail closed on violation.
- Test dispatch guard counts only observed starts (`SubagentStart`), admitting a fourth sequential worker when prior workers finished (Fixes Finding 5).
- Test polyglot check discovery produces distinct non-colliding names (`python-test`, `npm-test`, `go-test`, `cargo-test`) (Fixes F3).
- Test budget doctor benchmark: handlers that fail do not report `ok` (Fixes F5).

- [ ] **Step 2: Run tests to verify failure**
Run: `python3 -m unittest tests/test_hooks_and_checks.py`
Expected: FAIL.

- [ ] **Step 3: Implement fail-open hook handlers and check namespacing**
- In `core/sx.py`: Wrap observational hook handlers in try-except; log errors to stderr or log file and `sys.exit(0)`.
- In `core/sx.py`: Update dispatch-guard tracking to inspect observed starts rather than raw pending requests.
- In `core/checks.py`: Namespace discovered test runners by technology tag (`python-test`, `npm-test`, `go-test`, `cargo-test`).
- In `core/sx.py`: Ensure doctor reports accurate timing and checks exit statuses cleanly.

- [ ] **Step 4: Run tests to verify pass**
Run: `python3 -m unittest tests/test_hooks_and_checks.py`
Expected: PASS.
Commit: `git add core/ tests/ && git commit -m "feat: implement fail-open observational hooks and polyglot check namespacing (resolves F3, F5, Findings 4 & 5)"`

---

### Task 9: Stage 1b — Full Acceptance Test Catalogue Execution (25-Item Suite Verification)

**Files:**
- Create: `tests/test_acceptance_catalogue.py`
- Modify: `docs/gates-G2-G5-G7-completion.md`

**Interfaces:**
- Consumes: The entire simpleIDE CLI and library suite
- Produces: Automated test coverage for all 25 items in the Stage 1 Acceptance Test Catalogue.

- [ ] **Step 1: Write end-to-end integration test suite covering all 25 items**
Implement all items from Section 8 of the spec in `tests/test_acceptance_catalogue.py`:
- **1a Items (7 items):** Pinned failing outputs against d52f433; populated v0/v1 migration; process interruption during migration; concurrent migration; older runtime refusal; backup/restore drill; linked worktree resolution.
- **1b Items (18 items):** Config removal refusal; config rename stable ID preservation; evidence-only task closure; waiver scoping (lint vs browser); concurrent check completion during closure; duplicate closure idempotency; conflicting closure refusal; exporter kill/delete byte-identical regeneration; post-closure immutability; subsequent human rejection verdict; stale amendment rejection (`--expect-plan`); unreadable config diagnostic closure; observational hook exit 0 across edge cases; sequential worker admission; distinct polyglot check names; usage receipt temporality (150, 150, 200); fenced export prompt rendering; canonical encoding and harness digest stability.

- [ ] **Step 2: Run full test catalogue and verify 100% pass**
Run: `python3 -m unittest tests/test_acceptance_catalogue.py`
Expected: 25/25 checks PASS.

- [ ] **Step 3: Run complete project test suite**
Run: `python3 -m unittest discover -s tests`
Expected: All tests PASS with zero regressions.

- [ ] **Step 4: Update gate completion report and commit**
Document completion in `docs/gates-G2-G5-G7-completion.md`.
Commit: `git add tests/ docs/ && git commit -m "test: verify all 25 items in Stage 1 Acceptance Test Catalogue"`

---

### Task 10: Stage 2 — Streamlined CLI Daily Path & Token Budget Hardening

**Files:**
- Modify: `core/sx.py`
- Modify: `core/rule.md`
- Modify: `skill/SKILL.md`
- Test: `tests/test_stage2_cli.py`

**Interfaces:**
- Consumes: High-level developer commands
- Produces:
  - `sx task start <slug> "<goal>" --size <S|M|L> [-c "<criterion>"]`
  - `sx task status [--json]`
  - `sx task verdict <slug> <accepted|rejected> [-r "<reason>"]`
  - Re-authored `rule.md` ($\le 1,800$ bytes) and `SKILL.md` ($\le 2,500$ bytes) reducing idle context token overhead below 600 tokens.

- [ ] **Step 1: Write tests for single-command start, status, and verdict**
In `tests/test_stage2_cli.py`:
- Test `sx task start` creates task, binds plan, and records criteria in a single transaction.
- Test `sx task status --json` returns machine-readable actionable state (open obligations, bound requirements, last check state).
- Test `sx task verdict` records human decision and updates terminal status.
- Test single-task inference: commands default to the open task ONLY when exactly 1 task is open, and print its slug; when multiple tasks are open, refuses with disambiguation list (Rule 5).

- [ ] **Step 2: Implement CLI commands and streamlined rules**
In `core/sx.py`:
- Add `task start`, `task status`, and `task verdict` subcommands.
- Implement Rule 5 default task resolution.
- Re-author `core/rule.md` and `skill/SKILL.md` to be concise, removing obsolete 14-command ritual instructions.

- [ ] **Step 3: Run test suite and check token budgets**
Run: `python3 -m unittest tests/test_stage2_cli.py`
Expected: PASS.
Run: `wc -c core/rule.md skill/SKILL.md`
Expected: `rule.md` $\le 2,500$ bytes, `SKILL.md` $\le 3,000$ bytes.
Commit: `git add core/ skill/ tests/ && git commit -m "feat: implement Stage 2 streamlined CLI and harden token budgets"`

---

### Task 11: Stages 3–7 — Execution Triggers, Dogfooding, Measurement, and 1.0 Release

**Files:**
- Modify: `docs/comparison.md`
- Modify: `docs/verified.md`
- Create: `docs/friction_log.md`
- Test: Live operational tests

**Interfaces:**
- Consumes: Real development tasks
- Produces:
  - Stage 3: 15 closed real tasks with human verdicts and telemetry usage (Release Gate G3).
  - Stage 4: Local MCP server (`core/mcp_server.py`) triggered if ritual completion $< 80\%$.
  - Stage 5: Headless runner `sx-run` with write-before-effect receipts and hard spend ceiling, triggered if unattended work requested $> 2$ times.
  - Stage 6: Nine-task paired comparison in `docs/comparison.md` (Release Gate G4).
  - Stage 7: AgentNexus component disposition (Release Gate G6), store upgrade drill, and v1.0 tag.

- [ ] **Step 1: Initialize Stage 3 Dogfooding Tracker & Friction Log**
Create `docs/friction_log.md` with templates for logging developer turns, ritual completion rate, and host capability observations.
Update `docs/verified.md` to establish daily host qualification rows for Claude Code and Antigravity.

- [ ] **Step 2: Commit Stage 3 documentation scaffolding**
Commit: `git add docs/ && git commit -m "docs: scaffold Stage 3 dogfooding log, friction tracking, and evaluation protocol"`
