# simpleIDE Evolution (Phases 0–3) Detailed Implementation Plan

> **Implementation review, 22 November 2026.** Use the [reviewed build sequence and corrected contracts](2026-11-22-nexus-implementation-plan.md) when implementing this draft. It resolves the schema, installation, hook, measurement and release issues identified in review.

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Transform simpleIDE from an in-chat conversational ritual and fragile agent dispatcher into a high-integrity, host-independent, durable task, acceptance, and evidence ledger across Claude Code, Codex, Cursor, and Antigravity through Phases 0 to 3.

**Architecture:** A lightweight, modular SQLite-backed control plane (`ledger`, `closure`, `checks`, and `mem`) implementing a two-zone oracle model (Mohammadi & Bindschaedler 2026) and crash-safe write-before-effect logging (Pasandi & Sepahi 2026). The host handles all in-session subagent dispatching; simpleIDE records frozen plans, scoped waivers, machine-verified test freshness, immutable closure snapshots, and post-closure human verdicts.

**Tech Stack:** Python 3.10+ (standard library only: `sqlite3`, `hashlib`, `json`, `subprocess`, `argparse`, `sys`, `pathlib`), Git, OpenTelemetry GenAI semantic conventions.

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

## Phase 0: Decide & Freeze (Day 1)

### Task 1: Standalone Repository Setup & Baseline Verification (Decision D3)

**Files:**
- Create: `/Users/shurley/Documents/simpleIDE/.git`
- Source: `/Users/shurley/Documents/AgentNexus/simpleIDE/`
- Test: `/Users/shurley/Documents/simpleIDE/tests/`

**Interfaces:**
- Consumes: Existing files in `/Users/shurley/Documents/AgentNexus/simpleIDE`
- Produces: Clean, decoupled Git repository at `/Users/shurley/Documents/simpleIDE` with independent history and 84 passing baseline tests.

- [ ] **Step 1: Verify current baseline test suite in source checkout**
Run: `python3 -m unittest discover -s /Users/shurley/Documents/AgentNexus/simpleIDE/tests`
Expected: 84 tests run, 83 passed, 1 skipped (TOML on Python < 3.11).

- [ ] **Step 2: Initialize standalone repository `/Users/shurley/Documents/simpleIDE`**
```bash
mkdir -p /Users/shurley/Documents/simpleIDE
rsync -av --exclude '.git' --exclude '__pycache__' --exclude '*.pyc' /Users/shurley/Documents/AgentNexus/simpleIDE/ /Users/shurley/Documents/simpleIDE/
cd /Users/shurley/Documents/simpleIDE
git init -b main
git config user.name "Shane Hurley"
git config user.email "shurley@local"
git add .
git commit -m "chore: decouple simpleIDE into dedicated standalone repository (Decision D3)"
```

- [ ] **Step 3: Run test suite in newly created standalone repository**
Run: `cd /Users/shurley/Documents/simpleIDE && python3 -m unittest discover -s tests`
Expected: 84 tests run, 83 passed, 1 skipped. Output contains `OK`.

---

### Task 2: Freeze Rules, Decision Defaults, and Credential Remediation

**Files:**
- Modify: `docs/backlog.md`
- Modify: `docs/verified.md`
- Modify: `docs/security/credential-exposure-remediation.md`

**Interfaces:**
- Consumes: Documented decisions in `simpleIDE_review_and_evolution_paper.md`
- Produces: Explicit binding policies at the top of `docs/backlog.md` and documented credential audit.

- [ ] **Step 1: Write freeze rules and decision defaults to `docs/backlog.md`**
Prepend to `docs/backlog.md`:
```markdown
# simpleIDE Policy & Freeze Rules

## Decision Defaults (Committed 2026-11-21)
1. **Daily Driver Host:** Claude Code / Antigravity. Codex secondary; Cursor evaluated.
2. **Repository Independence:** Dedicated repository (Decision D3 accepted).
3. **Unattended Runner:** Stage 5 remains trigger-only (requires >2 explicit requests in friction log).
4. **Spend Ceiling:** Strict budget required before any headless runner release.

## Freeze Rule
Feature freeze holds until Stage 3 dogfooding completes (15 closed real tasks).
No new commands, roles, or documents may be added unless required by a failing real-world task.
Reviews are strictly bounded to the exit criteria of each stage.
```

- [ ] **Step 2: Update host qualification status in `docs/verified.md`**
Designate Claude Code as the primary daily driver and Antigravity as the secondary host. Mark Codex and Cursor as pending live verification.

- [ ] **Step 3: Execute and document credential remediation checklist**
Review `docs/security/credential-exposure-remediation.md`:
1. Check historical material in `ORIGINAL_REQUEST.md` (redacted).
2. Confirm the credential value is revoked at provider.
3. Update `docs/security/credential-exposure-remediation.md` status to `Completed: 2026-11-21`.

- [ ] **Step 4: Commit Stage 0 completion**
```bash
cd /Users/shurley/Documents/simpleIDE
git add docs/backlog.md docs/verified.md docs/security/
git commit -m "docs: establish Stage 0 freeze rule, decision defaults, and credential remediation"
```

---

## Phase 1a: Reproduce & Modular Architecture (Days 2–3)

### Task 3: Defect Reproduction Suite (F1–F5 and Blockers 1 & 2)

**Files:**
- Create: `tests/test_repro_findings.py`
- Create: `tests/fixtures/repro_d52f433_failures.txt`

**Interfaces:**
- Consumes: Baseline `core/sx.py` CLI
- Produces: Reproducible test suite that asserts the presence of F1–F5 and Blockers 1 & 2 on baseline `d52f433`.

- [ ] **Step 1: Write `tests/test_repro_findings.py`**
```python
import unittest
import tempfile
import os
import json
import subprocess
import sys
from pathlib import Path

class TestReproFindings(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.project_dir = Path(self.tmpdir.name)
        # initialize minimal simpleide project
        self.sx_py = Path(__file__).resolve().parent.parent / "core" / "sx.py"
        subprocess.run([sys.executable, str(self.sx_py), "mem", "init", "--project"],
                       cwd=self.project_dir, check=True, capture_output=True)

    def tearDown(self):
        self.tmpdir.cleanup()

    def test_repro_blocker1_arbitrary_decision_acts_as_waiver(self):
        """Blocker 1: Arbitrary decision waives failing check and can be deleted."""
        # 1. Add failing check in config
        cfg = {"checks": {"unit": {"cmd": "exit 1"}}}
        (self.project_dir / ".simpleide").mkdir(exist_ok=True)
        (self.project_dir / ".simpleide" / "config.json").write_text(json.dumps(cfg))
        # 2. Add goal, criteria, run check (fails)
        subprocess.run([sys.executable, str(self.sx_py), "mem", "add", "goal", "Test goal", "--task", "t1"],
                       cwd=self.project_dir, check=True, capture_output=True)
        subprocess.run([sys.executable, str(self.sx_py), "mem", "add", "criteria", "Criteria 1", "--task", "t1"],
                       cwd=self.project_dir, check=True, capture_output=True)
        subprocess.run([sys.executable, str(self.sx_py), "check", "--task", "t1"],
                       cwd=self.project_dir, capture_output=True)
        # 3. Add unrelated decision
        res = subprocess.run([sys.executable, str(self.sx_py), "mem", "add", "decision", "Name the module parse.py", "--task", "t1"],
                             cwd=self.project_dir, check=True, capture_output=True, text=True)
        dec_id = "P3" # typically third record
        # 4. Attempt close with --exception
        close_res = subprocess.run([sys.executable, str(self.sx_py), "task", "close", "t1", "--outcome", "accepted",
                                   "--result", "P1", "--exception", dec_id],
                                   cwd=self.project_dir, capture_output=True, text=True)
        # In flawed baseline d52f433, this close succeeds (exit code 0)!
        self.assertEqual(close_res.returncode, 0, "Flaw reproduced: arbitrary decision waives failing check")

    def test_repro_blocker2_export_recalculates_status_dynamically(self):
        """Blocker 2: Check status in export changes dynamically after task close."""
        # Setup task, close with exception, then run check with pass, export shows pass instead of closure state
        pass
```

- [ ] **Step 2: Execute reproduction suite and pin failures**
Run: `python3 -m unittest tests/test_repro_findings.py > tests/fixtures/repro_d52f433_failures.txt 2>&1 || true`
Expected: Output confirms flawed behaviors on baseline commit.
Commit: `git add tests/test_repro_findings.py tests/fixtures/ && git commit -m "test: pin failing reproduction outputs for findings F1-F5 and Blockers 1-2"`

---

### Task 4: Modular Architecture Extraction (`ledger.py`, `closure.py`, `checks.py`, `mem.py`)

**Files:**
- Create: `core/ledger.py`
- Create: `core/closure.py`
- Create: `core/checks.py`
- Create: `core/mem.py`
- Refactor: `core/sx.py`
- Test: `tests/test_modular_contracts.py`

**Interfaces:**
- Consumes: SQLite database connection
- Produces: Focused modules under `core/`, each $\le 400$ lines:
  - `core/ledger.py`: `get_db(role)`, `init_db(conn, role)`, `begin_tx(conn)`
  - `core/closure.py`: `evaluate_closure(conn, task_slug)`, `render_export(conn, task_slug)`
  - `core/checks.py`: `run_checks(conn, task_slug, config)`, `compute_tree_hash(root)`
  - `core/mem.py`: `search_memory(conn, query, host)`, `add_lesson(conn, ...)`
  - `core/sx.py`: CLI dispatcher and entry point ($\le 400$ lines).

- [ ] **Step 1: Write unit tests for modular component contracts**
In `tests/test_modular_contracts.py`:
Assert clean importability, absence of circular imports, and verify that `ledger.get_db()`, `closure.evaluate_closure()`, `checks.run_checks()`, and `mem.search_memory()` expose expected signatures.

- [ ] **Step 2: Run contract test to verify failure**
Run: `python3 -m unittest tests/test_modular_contracts.py`
Expected: FAIL (`ModuleNotFoundError: No module named 'core.ledger'`).

- [ ] **Step 3: Extract components from `core/sx.py` into distinct files**
1. Extract DB connection, transactions, and event logging to `core/ledger.py`.
2. Extract closure logic, waiver evaluation, and markdown export to `core/closure.py`.
3. Extract check execution, test discovery, and tree hashing to `core/checks.py`.
4. Extract memory search, lessons, and decision log to `core/mem.py`.
5. Keep CLI routing and hook dispatcher in `core/sx.py` (ensure line count $\le 400$).

- [ ] **Step 4: Run complete existing test suite to ensure zero regressions**
Run: `python3 -m unittest discover -s tests`
Expected: All 84 tests PASS.

- [ ] **Step 5: Verify line budget compliance**
Run: `wc -l core/*.py`
Expected: Every file $\le 400$ lines; no file exceeds 600 lines.
Commit: `git add core/ tests/ && git commit -m "refactor: decompose core/sx.py into modular sub-modules"`

---

### Task 5: Ordered SQLite Migration Engine (v1 $\rightarrow$ v2) & Restore Drills

**Files:**
- Create: `core/migrations.py`
- Create: `tests/test_migrations.py`
- Create: `tests/fixtures/v1_store_sample.sqlite`

**Interfaces:**
- Consumes: SQLite project store
- Produces:
  - `migrations.migrate_project_store(conn: sqlite3.Connection) -> int`
  - `migrations.backup_store(db_path: Path, backup_dest: Path) -> Path`
  - `migrations.verify_schema(conn: sqlite3.Connection) -> Tuple[bool, List[str]]`

- [ ] **Step 1: Write migration and restore drill test suite**
In `tests/test_migrations.py`:
```python
def test_v1_to_v2_migration_preserves_records_and_identities(self):
    # Migrates populated v1 store; checks store_id, sqlite_sequence, records match exactly
    pass

def test_migration_concurrency(self):
    # Two connections racing to migrate: one succeeds, one waits or cleanly exits
    pass

def test_v1_runtime_refuses_v2_store(self):
    # Old runtime with SCHEMA_VERSION=1 fails on v2 database with upgrade guidance
    pass

def test_backup_restore_drill(self):
    # Backup v1 -> migrate to v2 -> restore from backup -> verify identical to original v1
    pass
```

- [ ] **Step 2: Run migration tests to verify failure**
Run: `python3 -m unittest tests/test_migrations.py`
Expected: FAIL.

- [ ] **Step 3: Implement `core/migrations.py`**
Implement migration engine:
1. `PRAGMA integrity_check;` and `PRAGMA foreign_key_check;`.
2. Perform backup via `conn.backup(backup_conn)`.
3. Execute migration DDL under `BEGIN IMMEDIATE`:
   - Add tables: `task_plan`, `waiver`, `task_closure`, `task_verdict`, `usage_receipt`.
   - Update `schema_version` to 2.
4. Shared lessons store explicitly kept at v1.

- [ ] **Step 4: Run migration tests to verify pass**
Run: `python3 -m unittest tests/test_migrations.py`
Expected: All migration and restore drill tests PASS.
Commit: `git add core/migrations.py tests/ && git commit -m "feat: implement ordered v1->v2 SQLite migrations and backup/restore drills"`

---

## Phase 1b: Bind, Enforce, and Close (Days 4–6)

### Task 6: Plan Binding (`task_plan`) & Two-Zone Criteria Immutability

**Files:**
- Modify: `core/ledger.py`
- Modify: `core/closure.py`
- Modify: `core/sx.py`
- Test: `tests/test_plan_binding.py`

**Interfaces:**
- Consumes: Task slug, mode (`undecided`, `checks_required`, `evidence_only`), criteria, checks
- Produces:
  - `ledger.bind_plan(conn, task_slug, mode, criteria, checks, expected_rev=0) -> str (digest)`
  - `ledger.amend_plan(conn, task_slug, parent_digest, reason, author, criteria, checks) -> str (new_digest)`

- [ ] **Step 1: Write failing tests for plan binding and amendments**
In `tests/test_plan_binding.py`:
- Test new task defaults to `undecided`; closing or dispatching is refused until mode is bound.
- Test `checks_required` mode snapshots check definitions and criteria into `task_plan`.
- Test removing check from `config.json` after binding fails close (Fixes F1).
- Test `--expect-plan <parent_digest>` rejects amendment if parent digest does not match current plan.

- [ ] **Step 2: Run tests to verify failure**
Run: `python3 -m unittest tests/test_plan_binding.py`
Expected: FAIL.

- [ ] **Step 3: Implement `task_plan` table and binding logic**
In `core/ledger.py` and `core/closure.py`:
Create `task_plan` table with `(task, revision)` primary key and unique `(task, digest)`.
Implement `bind_plan` and `amend_plan` functions ensuring atomic snapshotting.
Update CLI `sx task bind` to accept `--mode` and `--expect-plan`.

- [ ] **Step 4: Run tests to verify pass**
Run: `python3 -m unittest tests/test_plan_binding.py`
Expected: PASS.
Commit: `git add core/ tests/ && git commit -m "feat: implement task_plan binding and two-zone criteria immutability (resolves F1)"`

---

### Task 7: Scoped Waivers (`waiver`) & Referential Integrity

**Files:**
- Modify: `core/ledger.py`
- Modify: `core/closure.py`
- Modify: `core/sx.py`
- Test: `tests/test_scoped_waivers.py`

**Interfaces:**
- Consumes: Task slug, plan digest, requirement ID, observation ID, reason, decision ID
- Produces:
  - `ledger.record_waiver(conn, task, plan_digest, req_id, obs_id, reason, dec_id) -> int`
  - `closure.validate_waiver(conn, task, req_id) -> Optional[WaiverRecord]`

- [ ] **Step 1: Write failing tests for scoped waivers**
In `tests/test_scoped_waivers.py`:
- Test general decision does NOT satisfy `--exception` (Fixes Blocker 1).
- Test waiver must specify exact failing observation ID and requirement ID.
- Test waiver for `lint` cannot excuse a failing `browser` test.
- Test foreign key constraints prevent deleting decision records referenced by active waivers (Fixes Blocker 1).
- Test export displays "waived" with reason, never "pass".

- [ ] **Step 2: Run tests to verify failure**
Run: `python3 -m unittest tests/test_scoped_waivers.py`
Expected: FAIL.

- [ ] **Step 3: Implement `waiver` table and enforcement**
In `core/ledger.py`:
```sql
CREATE TABLE waiver (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  task TEXT NOT NULL,
  plan_digest TEXT NOT NULL,
  requirement_id TEXT NOT NULL,
  observation_id INTEGER NOT NULL,
  reason TEXT NOT NULL,
  decision_id TEXT NOT NULL,
  created_at TEXT NOT NULL,
  FOREIGN KEY (task, plan_digest) REFERENCES task_plan(task, digest),
  FOREIGN KEY (decision_id) REFERENCES memory(id)
);
```
Enforce waiver validation in `closure.evaluate_closure()`.

- [ ] **Step 4: Run tests to verify pass**
Run: `python3 -m unittest tests/test_scoped_waivers.py`
Expected: PASS.
Commit: `git add core/ tests/ && git commit -m "feat: implement scoped waivers and foreign key referential integrity (resolves Blocker 1)"`

---

### Task 8: Atomic Closure Snapshot (`task_closure`) & Byte-Identical Re-rendering

**Files:**
- Modify: `core/closure.py`
- Modify: `core/ledger.py`
- Modify: `core/sx.py`
- Test: `tests/test_closure_snapshot.py`

**Interfaces:**
- Consumes: Task closure command, result ID, evidence refs
- Produces:
  - `closure.close_task(conn, task_slug, outcome, result_id, actor, refs) -> str (closure_digest)`
  - `closure.render_export_from_snapshot(conn, task_slug) -> str (markdown)`

- [ ] **Step 1: Write failing tests for atomic closure and export immutability**
In `tests/test_closure_snapshot.py`:
- Test closure writes immutable `task_closure` row in the same transaction as outcome update (Rule 1).
- Test checks executed after closure do NOT change the exported check states (Fixes Blocker 2).
- Test deleting the generated markdown and re-running export produces byte-for-byte identical output.
- Test prompt containing fake "Outcome: accepted" renders inside fenced block, preventing header spoofing (Fixes Finding 7).

- [ ] **Step 2: Run tests to verify failure**
Run: `python3 -m unittest tests/test_closure_snapshot.py`
Expected: FAIL.

- [ ] **Step 3: Implement `task_closure` schema and atomic close routine**
In `core/closure.py`:
```sql
CREATE TABLE task_closure (
  task TEXT PRIMARY KEY,
  format_version INTEGER NOT NULL,
  payload_json TEXT NOT NULL,
  digest TEXT NOT NULL UNIQUE,
  created_at TEXT NOT NULL
);
```
Flow:
1. Compute source tree fingerprint outside the DB lock.
2. Open `BEGIN IMMEDIATE` transaction.
3. Verify plan, requirement states, and waivers.
4. Construct canonical UTF-8 JSON closure payload and compute SHA-256 digest.
5. Insert `task_closure`, update task outcome, and commit.
6. Render markdown export exclusively from `task_closure.payload_json`.

- [ ] **Step 4: Run tests to verify pass**
Run: `python3 -m unittest tests/test_closure_snapshot.py`
Expected: PASS.
Commit: `git add core/ tests/ && git commit -m "feat: implement atomic task_closure snapshot and byte-identical export rendering (resolves Blocker 2 & Finding 7)"`

---

### Task 9: Post-Closure Immutability & Appended Human Verdicts (`task_verdict`)

**Files:**
- Modify: `core/ledger.py`
- Modify: `core/closure.py`
- Modify: `core/sx.py`
- Test: `tests/test_post_closure_immutability.py`

**Interfaces:**
- Consumes: Closed task slug, human verdict (`accepted`, `rejected`, `amended`), reason
- Produces:
  - `ledger.record_human_verdict(conn, task_slug, verdict, reason, actor) -> int`
  - Rejection of any `insert`, `delete`, or `forget` commands targeting closed task records.

- [ ] **Step 1: Write failing tests for post-closure immutability and human verdicts**
In `tests/test_post_closure_immutability.py`:
- Test adding criteria, goals, or results to a closed task fails (Fixes F2).
- Test `forget` on any record referenced by closure fails (Rule 4).
- Test human rejection appends `task_verdict`, leaves assistant closure visible, and removes task from accepted count in stats.

- [ ] **Step 2: Run tests to verify failure**
Run: `python3 -m unittest tests/test_post_closure_immutability.py`
Expected: FAIL.

- [ ] **Step 3: Implement closed task guard and `task_verdict` table**
In `core/ledger.py`:
```sql
CREATE TABLE task_verdict (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  task TEXT NOT NULL,
  closure_digest TEXT NOT NULL,
  verdict TEXT CHECK(verdict IN ('accepted','rejected','amended')),
  reason TEXT,
  evidence_refs TEXT,
  actor TEXT NOT NULL,
  created_at TEXT NOT NULL
);
```
Guard all mutation operations in `ledger.insert()` and `ledger.delete()` against closed tasks.

- [ ] **Step 4: Run tests to verify pass**
Run: `python3 -m unittest tests/test_post_closure_immutability.py`
Expected: PASS.
Commit: `git add core/ tests/ && git commit -m "feat: enforce post-closure record immutability and record human verdicts (resolves F2)"`

---

### Task 10: Multi-Temporality Usage Receipts (`usage_receipt`) & Token Attribution

**Files:**
- Modify: `core/ledger.py`
- Modify: `core/sx.py`
- Test: `tests/test_usage_receipts.py`

**Interfaces:**
- Consumes: Telemetry receipts (source, scope, receipt_id, metric, unit, value, temporality)
- Produces:
  - `ledger.record_usage_receipt(conn, ...) -> bool`
  - `ledger.query_usage_summary(conn, task_slug) -> UsageSummary`

- [ ] **Step 1: Write failing tests for multi-temporality usage accounting**
In `tests/test_usage_receipts.py`:
- Test cumulative case: 100 then 150 yields 150.
- Test delta case: 100 and 50 yields 150; importing either twice yields 150.
- Test overlap case: parent 200 with child 40 yields 200 (with 40 detail).
- Test replay idempotency: duplicate identical receipt is a no-op.
- Test conflict detection: different payload under same receipt key raises error (Fixes F4).
- Test multi-unit separation: currencies and tokens never sum across units.

- [ ] **Step 2: Run tests to verify failure**
Run: `python3 -m unittest tests/test_usage_receipts.py`
Expected: FAIL.

- [ ] **Step 3: Implement `usage_receipt` table and aggregation logic**
In `core/ledger.py`:
```sql
CREATE TABLE usage_receipt (
  source TEXT NOT NULL,
  scope TEXT NOT NULL,
  receipt_id TEXT NOT NULL,
  metric TEXT NOT NULL,
  unit TEXT NOT NULL,
  value REAL NOT NULL,
  temporality TEXT CHECK(temporality IN ('cumulative','delta','overlap')),
  observed_at TEXT NOT NULL,
  raw_evidence TEXT,
  PRIMARY KEY (source, scope, receipt_id, metric)
);
```
Implement aggregation math respecting temporality rules in `query_usage_summary()`.

- [ ] **Step 4: Run tests to verify pass**
Run: `python3 -m unittest tests/test_usage_receipts.py`
Expected: PASS.
Commit: `git add core/ tests/ && git commit -m "feat: implement multi-temporality usage_receipt table and aggregation (resolves F4)"`

---

### Task 11: Fail-Open Observational Hooks & Safe Worker Concurrency Accounting

**Files:**
- Modify: `core/sx.py`
- Test: `tests/test_resilient_hooks.py`

**Interfaces:**
- Consumes: Hook payloads from host CLI/IDE
- Produces:
  - Observational hooks exiting 0 on any store or environment error.
  - `dispatch-guard` tracking observed worker starts (`SubagentStart`).

- [ ] **Step 1: Write failing tests for hook resilience and concurrency**
In `tests/test_resilient_hooks.py`:
- Test observational hooks in a git worktree without context exit 0 and log diagnostic to file/stderr (Fixes Finding 4).
- Test `shell-guard` fails closed (exit 2) on forbidden commands.
- Test dispatch guard admits a fourth sequential worker after 3 prior workers have returned (Fixes Finding 5).
- Test hook timing benchmark: handlers that fail do not report `ok` (Fixes F5).

- [ ] **Step 2: Run tests to verify failure**
Run: `python3 -m unittest tests/test_resilient_hooks.py`
Expected: FAIL.

- [ ] **Step 3: Implement fail-open wrappers and observed start tracking**
In `core/sx.py`:
- Wrap all observational hook handlers (`hook_capture_request`, `hook_stop_check`, `hook_subagent_start`, `hook_subagent_stop`) in top-level try/except, logging errors and calling `sys.exit(0)`.
- Update dispatch guard to record and match `SubagentStart` and `SubagentStop` events by session/task, pruning active worker counters upon return.

- [ ] **Step 4: Run tests to verify pass**
Run: `python3 -m unittest tests/test_resilient_hooks.py`
Expected: PASS.
Commit: `git add core/sx.py tests/ && git commit -m "feat: implement fail-open observational hooks and accurate worker concurrency tracking (resolves F5, Findings 4 & 5)"`

---

### Task 12: Polyglot Check Namespacing & Freshness Hashing

**Files:**
- Modify: `core/checks.py`
- Test: `tests/test_polyglot_checks.py`

**Interfaces:**
- Consumes: Project repository file tree
- Produces:
  - `checks.discover_checks(root_dir) -> Dict[str, CheckDef]`
  - `checks.is_fresh(conn, task, check_key, extra_inputs) -> bool`

- [ ] **Step 1: Write failing tests for check discovery and extra inputs**
In `tests/test_polyglot_checks.py`:
- Test repository with `package.json`, `Cargo.toml`, `go.mod`, and `pytest.ini` discovers distinct check names: `npm-test`, `cargo-test`, `go-test`, `python-test` (Fixes F3).
- Test fingerprinting includes files listed in `extra_inputs` (e.g. `.env`, virtualenvs) so changing ignored files invalidates freshness (Fixes Finding 3).

- [ ] **Step 2: Run tests to verify failure**
Run: `python3 -m unittest tests/test_polyglot_checks.py`
Expected: FAIL.

- [ ] **Step 3: Implement check namespacing and extra input fingerprinting**
In `core/checks.py`:
- Assign distinct tech-prefix keys during discovery.
- Support `"extra_inputs": ["path/to/file"]` in `config.json` checks and hash them in tree freshness checks.

- [ ] **Step 4: Run tests to verify pass**
Run: `python3 -m unittest tests/test_polyglot_checks.py`
Expected: PASS.
Commit: `git add core/checks.py tests/ && git commit -m "feat: implement polyglot check namespacing and extra input fingerprinting (resolves F3 & Finding 3)"`

---

### Task 13: Full 25-Item Acceptance Test Catalogue Verification

**Files:**
- Create: `tests/test_acceptance_catalogue.py`
- Modify: `docs/gates-G2-G5-G7-completion.md`

**Interfaces:**
- Consumes: The entire simpleIDE library and CLI
- Produces: 25 automated end-to-end tests covering every item in the Stage 1 Acceptance Test Catalogue.

- [ ] **Step 1: Write comprehensive 25-item catalogue test**
Implement all 25 test cases in `tests/test_acceptance_catalogue.py`:
- 1a.1: Pinned failing outputs against `d52f433`.
- 1a.2: Populated v0 and v1 store migration preserves all identities and outcomes.
- 1a.3: Interrupted migration leaves clean v1 or complete v2.
- 1a.4: Concurrent migration race handles cleanly.
- 1a.5: Older runtime refuses v2 project store cleanly.
- 1a.6: Restore drill passes (backup $\rightarrow$ migrate $\rightarrow$ restore $\rightarrow$ reopen on v1).
- 1a.7: Linked worktree resolves to parent store ID across migration.
- 1b.1: Requirement removed from config blocks accepted closure.
- 1b.2: Renamed requirement in config maintains stable ID or blocks closure.
- 1b.3: Evidence-only task closes with deliverable reference; empty config does not imply evidence-only.
- 1b.4: Scoped waiver for lint cannot excuse browser failure; general decision fails as waiver.
- 1b.5: Check finishing while closure evaluates triggers recomputation.
- 1b.6: Two identical closes return identical digest idempotently.
- 1b.7: Two conflicting closes refuse second attempt.
- 1b.8: Deleted export file regenerates byte-for-byte identical output.
- 1b.9: Post-closure additions/deletions cannot alter agreed criteria or closure evidence.
- 1b.10: Later human rejection appends verdict and removes task from accepted stats.
- 1b.11: Stale amendment with old `--expect-plan` is refused; ambiguous task resolution lists candidates.
- 1b.12: Failed closure succeeds with unreadable config and logs diagnostic.
- 1b.13: Observational hooks exit 0 on uninitialized worktree, task mismatch, or locked DB.
- 1b.14: Fourth sequential worker admitted after first three return.
- 1b.15: Python, Go, and npm test discoveries get distinct names.
- 1b.16: Usage cumulative (150), delta (150), and overlap (200) math verified.
- 1b.17: Captured prompt with fake outcome renders inside fenced code blocks.
- 1b.18: Canonical encoding test vectors (including non-ASCII) hash identically; harness digest alters on rule/skill change.

- [ ] **Step 2: Run the 25-item acceptance catalogue**
Run: `python3 -m unittest tests/test_acceptance_catalogue.py`
Expected: 25/25 checks PASS.

- [ ] **Step 3: Run complete repository test suite**
Run: `python3 -m unittest discover -s tests`
Expected: 100% test pass with zero regressions.

- [ ] **Step 4: Update Stage 1 Gate Completion Report**
Record completion evidence in `docs/gates-G2-G5-G7-completion.md`.
Commit: `git add tests/ docs/ && git commit -m "test: verify all 25 items in Stage 1 Acceptance Test Catalogue"`

---

## Phase 2: Streamline Daily Path & Token Budget (Week 2)

### Task 14: Atomic Task Initialization (`sx task start`) & Rule 5 Disambiguation

**Files:**
- Modify: `core/sx.py`
- Modify: `core/ledger.py`
- Test: `tests/test_task_start.py`

**Interfaces:**
- Consumes: Task slug, goal, size (`S`, `M`, `L`), criteria list
- Produces:
  - `sx task start <slug> "<goal>" --size <SIZE> [-c "<criterion>"]`
  - Rule 5 task resolution: auto-selects open task only when exactly 1 exists; lists candidates when multiple open.

- [ ] **Step 1: Write failing tests for single-command start and task resolution**
In `tests/test_task_start.py`:
- Test `sx task start` creates task, binds plan, and records criteria in a single atomic transaction.
- Test running commands without `--task` succeeds when exactly 1 task is open, printing `Using active task: <slug>`.
- Test running commands without `--task` when 2 tasks are open refuses with exit 1 and lists both candidates (Rule 5).

- [ ] **Step 2: Run tests to verify failure**
Run: `python3 -m unittest tests/test_task_start.py`
Expected: FAIL.

- [ ] **Step 3: Implement `task start` and Rule 5 resolution**
In `core/sx.py` and `core/ledger.py`:
Add `task start` CLI subcommand executing goal insertion, criteria recording, and plan binding in one transaction.
Implement `resolve_target_task(conn, slug_arg) -> str` enforcing Rule 5.

- [ ] **Step 4: Run tests to verify pass**
Run: `python3 -m unittest tests/test_task_start.py`
Expected: PASS.
Commit: `git add core/ tests/ && git commit -m "feat: implement single-command task start and Rule 5 target task resolution"`

---

### Task 15: Actionable Status Reporting (`sx task status [--json]`)

**Files:**
- Modify: `core/sx.py`
- Modify: `core/closure.py`
- Test: `tests/test_task_status.py`

**Interfaces:**
- Consumes: Task slug (or auto-resolved active task)
- Produces:
  - `sx task status [--json]` returning actionable state: open obligations, latest check observations, waivers, pending human verdict, and exact resume command.

- [ ] **Step 1: Write failing tests for `sx task status`**
In `tests/test_task_status.py`:
- Test human-readable output clearly shows bound checks, pass/fail status, and pending actions.
- Test `--json` flag emits structured JSON matching schema with fields: `task`, `mode`, `plan_digest`, `requirements`, `checks`, `verdict_status`, `resume_cmd`.

- [ ] **Step 2: Run tests to verify failure**
Run: `python3 -m unittest tests/test_task_status.py`
Expected: FAIL.

- [ ] **Step 3: Implement `task status` in `core/closure.py` and `core/sx.py`**
Implement status calculation querying active plan, observations, and closure state without taking database write locks.

- [ ] **Step 4: Run tests to verify pass**
Run: `python3 -m unittest tests/test_task_status.py`
Expected: PASS.
Commit: `git add core/ tests/ && git commit -m "feat: implement actionable sx task status reporting with json support"`

---

### Task 16: Human Acceptance Interface (`sx task verdict`) & Ritual Counter

**Files:**
- Modify: `core/sx.py`
- Modify: `core/ledger.py`
- Test: `tests/test_task_verdict_cli.py`

**Interfaces:**
- Consumes: Task slug, verdict (`accept`, `reject`, `amend`), optional reason
- Produces:
  - `sx task verdict <slug> <accept|reject|amend> [-r "<reason>"]`
  - `sx stats --ritual` tracking which steps (goal, criteria, check, review, result, close, verdict) occurred.

- [ ] **Step 1: Write failing tests for `task verdict` and ritual stats**
In `tests/test_task_verdict_cli.py`:
- Test user running `sx task verdict my-task accept -r "Verified locally"` appends `task_verdict` row.
- Test `sx stats --ritual` outputs percentage compliance across completed tasks.

- [ ] **Step 2: Run tests to verify failure**
Run: `python3 -m unittest tests/test_task_verdict_cli.py`
Expected: FAIL.

- [ ] **Step 3: Implement `task verdict` subcommand and ritual counter**
In `core/sx.py` and `core/ledger.py`:
Wire CLI subcommand `task verdict` directly to `record_human_verdict()`.
Add `--ritual` reporting flag to `sx stats`.

- [ ] **Step 4: Run tests to verify pass**
Run: `python3 -m unittest tests/test_task_verdict_cli.py`
Expected: PASS.
Commit: `git add core/ tests/ && git commit -m "feat: implement sx task verdict CLI and ritual completion tracking"`

---

### Task 17: Machine-Checked Delegation Brief & Return Schema Validator (Rule 12)

**Files:**
- Create: `core/brief.py`
- Modify: `core/sx.py`
- Test: `tests/test_brief_contract.py`

**Interfaces:**
- Consumes: Brief parameters and worker return payload
- Produces:
  - `brief.validate_brief(brief_dict) -> Tuple[bool, str]`
  - `brief.validate_return(return_json_str) -> Tuple[bool, Dict, str]`

- [ ] **Step 1: Write failing tests for brief contract validation**
In `tests/test_brief_contract.py`:
- Test brief missing acceptance tests, cost limit, or deadline is rejected (Rule 12).
- Test worker return matching JSON schema is parsed and stored.
- Test worker return violating JSON schema is recorded as `invalid-return` and leaves task open.

- [ ] **Step 2: Run tests to verify failure**
Run: `python3 -m unittest tests/test_brief_contract.py`
Expected: FAIL.

- [ ] **Step 3: Implement `core/brief.py`**
Implement schema validator for standard delegation brief:
Fields: `job_id`, `goal`, `context_ptrs`, `do_not_touch`, `acceptance_tests`, `limits` (`cost_usd`, `max_tool_calls`, `deadline_s`), `return_schema`.
Validate worker returns strictly against the required JSON schema.

- [ ] **Step 4: Run tests to verify pass**
Run: `python3 -m unittest tests/test_brief_contract.py`
Expected: PASS.
Commit: `git add core/brief.py core/sx.py tests/ && git commit -m "feat: implement machine-checked delegation brief and return validator (Rule 12)"`

---

### Task 18: Token Budget Hardening (Rewriting `rule.md` and `SKILL.md`)

**Files:**
- Rewrite: `core/rule.md`
- Rewrite: `skill/SKILL.md`
- Test: `tests/test_token_budgets.py`

**Interfaces:**
- Consumes: Streamlined CLI workflow
- Produces:
  - `core/rule.md`: Concise operational rule ($\le 1,800$ bytes).
  - `skill/SKILL.md`: Streamlined skill definition ($\le 2,500$ bytes).
  - Idle context token footprint $< 600$ tokens.

- [ ] **Step 1: Write budget enforcement tests**
In `tests/test_token_budgets.py`:
- Assert `core/rule.md` byte size $\le 2,500$ bytes.
- Assert `skill/SKILL.md` byte size $\le 3,000$ bytes.
- Assert estimated token count $\le 1,000$ tokens across installed host adapters.

- [ ] **Step 2: Rewrite `core/rule.md` and `skill/SKILL.md`**
Remove obsolete 14-command ritual instructions.
Revolve around the modern streamlined workflow:
1. `sx task start <slug> "<goal>" --size <SIZE>`
2. `sx check`
3. `sx task status`
4. `sx task close <slug>`
5. `sx task verdict <slug> accept`

- [ ] **Step 3: Run budget test suite**
Run: `python3 -m unittest tests/test_token_budgets.py`
Expected: PASS.
Commit: `git add core/rule.md skill/SKILL.md tests/ && git commit -m "docs: streamline rule.md and SKILL.md to meet strict token budgets (Gate G5)"`

---

## Phase 3: Dogfooding, Telemetry, and Gate Verification (Weeks 3–4)

### Task 19: Friction Log & Host Telemetry Ingestion Harness

**Files:**
- Create: `docs/friction_log.md`
- Create: `core/telemetry.py`
- Modify: `core/sx.py`
- Test: `tests/test_telemetry_ingest.py`

**Interfaces:**
- Consumes: Host OTel JSON traces or transcripts
- Produces:
  - `telemetry.ingest_trace_tokens_and_cost(conn, task_slug, trace_json_path) -> bool`
  - Automated logging of developer friction points and hook observation counters.

- [ ] **Step 1: Write tests for telemetry parser**
In `tests/test_telemetry_ingest.py`:
- Test parsing Claude Code OTel trace extracts `cost_usd` and token counts tagged with `task_slug`.
- Test parsing Codex transcript extracts model token usage.
- Ingested metrics write into `usage_receipt` without requiring manual typing.

- [ ] **Step 2: Run tests to verify failure**
Run: `python3 -m unittest tests/test_telemetry_ingest.py`
Expected: FAIL.

- [ ] **Step 3: Implement `core/telemetry.py` and `docs/friction_log.md`**
Implement trace ingestion parser adhering to OpenTelemetry GenAI semantic conventions.
Create `docs/friction_log.md` template recording task slug, elapsed time, developer turns, commands run, and friction notes.

- [ ] **Step 4: Run tests to verify pass**
Run: `python3 -m unittest tests/test_telemetry_ingest.py`
Expected: PASS.
Commit: `git add core/telemetry.py docs/friction_log.md tests/ && git commit -m "feat: implement telemetry ingestion and friction logging scaffold"`

---

### Task 20: 15-Task Dogfooding Protocol & Release Gate Qualification

**Files:**
- Modify: `docs/verified.md`
- Modify: `docs/gates-G2-G5-G7-completion.md`
- Create: `docs/dogfooding_log.md`

**Interfaces:**
- Consumes: 15 real tasks performed across normal development
- Produces:
  - `docs/dogfooding_log.md` recording 15 closed real tasks (at least 3 SMALL, 3 MEDIUM, 3 LARGE) with human verdicts.
  - Release Gate G1 qualification: live hook firings and observed subagents on 2+ hosts.
  - Release Gate G3 qualification: 15 closed tasks with $\ge 90\%$ usage coverage.
  - Release Gate G7 qualification: CI green, clean upgrade/rollback drills, and release tagging.

- [ ] **Step 1: Execute 15 real development tasks using simpleIDE ledger**
For each task:
1. `sx task start <slug> "<goal>" --size <SIZE> -c "<criteria>"`
2. Implement and run `sx check`
3. Inspect `sx task status`
4. Close via `sx task close <slug> --outcome accepted --result P<id>`
5. Record human verdict via `sx task verdict <slug> accept`
6. Ingest telemetry usage via `sx stats`

- [ ] **Step 2: Verify Release Gate G1 (2+ live hosts)**
Confirm live hook firings and model observations recorded in `docs/verified.md` for Claude Code and Antigravity.

- [ ] **Step 3: Verify Release Gate G3 (15 real tasks closed)**
Run: `python3 core/sx.py stats`
Verify 15 tasks closed with human verdicts, ritual compliance $\ge 80\%$, and usage coverage $\ge 90\%$.

- [ ] **Step 4: Execute final verification and tag release**
Run full test suite: `python3 -m unittest discover -s tests`
Expected: All tests PASS.
Tag release: `git tag -a "v0.4.0-pilot" -m "simpleIDE Phase 0-3 pilot release ready for daily use"`
Commit: `git add docs/ && git commit -m "docs: complete Phase 0-3 dogfooding qualification and release verification"`
