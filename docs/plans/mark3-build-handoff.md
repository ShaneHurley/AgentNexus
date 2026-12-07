# Mark 3.1 · builder handoff

7 December 2026 · Session 01 ready · implementation has not started under this guide.

- **Checkout** — /Users/shurley/Documents/AgentNexus. Design inventory used base 211e0521796acdd6c1d74896af0167f635570180 plus uncommitted local work. Capture fresh status and scoped hashes before the first edit.
- **Next action** — Start the interactive Antigravity command in the [build guide](mark3-build-guide.md). Present the Session 01 diff/test scope and implement after operator approval.
- **First observable result** — A candidate with no changes that still violates the user's criterion cannot close as verified. An unchanged candidate which meets all mandatory criteria can. Verify through the normal direct entry point.
- **Evidence available** — Two seeded public-grader calibrations, three regression examples, eight legacy pilot tests and three selected reviewed-prototype tests. The [release review](../reviews/mark3-consultation-review.md) records their limitations.
- **Gate status** — Public benchmark calibrated. G0 remains open for direct no-op acceptance and the five-task field pilot. All managed, host and comparative product gates remain open. No builder session or managed run was launched in preparing this design. Inspect live state independently before any future managed operation.
- **Return record** — Append date, session, base/dirty digest, scope, changed files, tested candidate, exact commands/outcomes, pending criteria/grants/exposure, next action and rollback. Keep previous entries so later sessions can reconstruct decisions.

---

## 2026-12-07 · Session 01 · direct acceptance and baseline (G0)

- **Checkout & revision:** `/Users/shurley/Documents/AgentNexus`, branch `agentnexus/context-lookup`, `HEAD` `211e0521796acdd6c1d74896af0167f635570180`.
- **Preserved unrelated dirty files (SHA-256):**
  - `agents/coding/daily-coder-ecosystem/daily_coder/live_benchmark.py`: `29c5fdd23695855f053286e7cf48c75c14e61f734d3e44ddc6ac31216b960441`
  - `agents/coding/daily-coder-ecosystem/tests/test_live_benchmark.py`: `e87ad339c3b5e574a4a47bda07bc356b9f9651b8acac717067aa0e3d70cccbe8`
- **Session 01 changed/added files (SHA-256):**
  - `agents/coding/daily-coder-ecosystem/schemas/change_plan.schema.json`: `c78e5ed6f7457eb3275bc5835649c6842fc52406937874041769ef84d1543aa0`
  - `agents/coding/daily-coder-ecosystem/daily_coder/acceptance.py`: `9e999634793d1451bd917b54dcf4683a0f9490b7a82f2316927fdc367e8dd180`
  - `agents/coding/daily-coder-ecosystem/daily_coder/orchestrator.py`: `93af8b4d82070b1dd587ea37f3757f101518362648a4f49d248ea711f7b4e11b`
  - `agents/coding/daily-coder-ecosystem/tests/test_mark3_direct_acceptance.py`: `785252f37c324cc505a2be2a4d920797c169e1331786fb989fd2cd8b645f5207`
- **Inventory-only files (unchanged in Session 01):**
  - `agents/shared/agent-core/agent_core/isolation.py` — **Dotfile inventory note:** the runner currently excludes dot-prefixed names, including both root `.env` and benign `.editorconfig`. If a task depends on an excluded file, that criterion is reported as unverified. Manifest-pinned dotfile support is deferred to Session 04.
  - `agents/coding/daily-coder-ecosystem/daily_coder/workflow.py` — XS routing inventoried only.
  - `agents/coding/daily-coder-ecosystem/daily_coder/policy.py` — command/test restrictions inventoried only.
- **Offline gate commands & outcomes:**
  1. `python3.12 -B benchmarks/mark3/benchmark.py self-check --seed 1207` (cwd: repo root) → exit `0`, 8/8 cases `calibration=pass` (75 observations).
  2. `python3.12 -B -m unittest discover -s benchmarks/mark3 -p test_grader.py -v` (cwd: repo root) → exit `0`, `Ran 1 test in 2.103s — OK`.
  3. `python3.12 -B -m unittest discover -s sxMark2 -p test_pilot.py -v` (cwd: repo root) → exit `0`, `Ran 8 tests in 0.962s — OK`.
  4. `(cd simpleIDE/tests && python3.12 -B -m unittest -v test_delivery_ledger.DeliveryLedger.test_1b1_single_check_and_missing_check)` → exit `0`, `Ran 1 test in 1.339s — OK`.
  5. `(cd agents/coding/daily-coder-ecosystem && /Users/shurley/Documents/AgentNexus/.venv/bin/python -m pytest tests/test_mark3_direct_acceptance.py -v)` → exit `0`, `27 passed in 17.30s`, `0` skips (offline private ordinary-file git fixtures via `Orchestrator(..., live=True)` with `agent_core.isolation.IsolatedWorkspaceRunner` and deterministic mock provider; `docker` was not invoked, and no paid execution occurred).
  6. `(cd agents/coding/daily-coder-ecosystem && /Users/shurley/Documents/AgentNexus/.venv/bin/python -m pytest -q)` → exit `0`, `332 passed, 44 subtests passed in 162.64s`, `0` skips.
  7. `(cd simpleIDE/tests && python3.12 -B -m unittest discover -s . -q)` → exit `0`, `Ran 121 tests in 117.303s — OK`.
  8. `.venv/bin/python -m pytest agents/ide/tests/ -q` (cwd: repo root) → exit `0`, `47 passed in 10.64s`.
  9. `.venv/bin/python -m ruff check agents/coding/daily-coder-ecosystem/daily_coder/acceptance.py agents/coding/daily-coder-ecosystem/daily_coder/orchestrator.py agents/coding/daily-coder-ecosystem/tests/test_mark3_direct_acceptance.py` → exit `1` (`0` errors in `acceptance.py` and `test_mark3_direct_acceptance.py`; `1` pre-existing `F821 Undefined name Any` at `orchestrator.py:1247`).
- **Results:**
  - **Session 01 offline gate — PASS**
  - **Five-task product baseline — OPEN (0/5)** (pending task selection and consent for any paid execution; `G0` remains open).
- **Next action & rollback:** Supply 5 everyday direct tasks with consent to close the `G0` product baseline, or proceed to Session 02 (`one owner per fact and safe migrations (G1)`). To roll back Session 01 changes while preserving unrelated edits: `git checkout -- agents/coding/daily-coder-ecosystem/daily_coder/acceptance.py agents/coding/daily-coder-ecosystem/daily_coder/orchestrator.py agents/coding/daily-coder-ecosystem/schemas/change_plan.schema.json` and remove `agents/coding/daily-coder-ecosystem/tests/test_mark3_direct_acceptance.py`.

---

## 2026-12-07 · Session 01b · strict-criteria opt-in, mixed regression checks, and no-op repair routing

- **Changes:**
  - `agents/coding/daily-coder-ecosystem/daily_coder/orchestrator.py`: added `strict_criteria: bool = False` on `Orchestrator`, persisted `strict_criterion_binding` in `acceptance_policy` per run (off by default), injected `CRITERIA_BINDINGS` (`C1..Cn`) for `planner` in strict runs, validated criterion links in `_gate()` after `PLAN` in strict non-research runs, and routed `TEST_EXECUTE`/`ACCEPTANCE` repair to `PLAN` (clearing prior plan approval) when `change_units` is empty.
  - `agents/coding/daily-coder-ecosystem/daily_coder/acceptance.py`: required linked checks for all `C1..Cn` in strict non-research runs even when no command declares `"criteria"`, allowed plain regression checks beside linked ones, and marked `criteria_verified` false when `verification_commands` is empty in non-research runs.
  - `agents/coding/daily-coder-ecosystem/daily_coder/cli.py`: added `run --strict-criteria` flag.
  - `agents/coding/daily-coder-ecosystem/agents/planner/prompt.md`: documented `CRITERIA_BINDINGS` (`{"argv": [...], "criteria": ["C1"]}`) in strict mode.
  - `agents/coding/daily-coder-ecosystem/tests/test_mark3_direct_acceptance.py`: added the three Session 01b tests (`test_01b_*`) and updated `test_runtime_binding_validation_rejects_invalid_bindings_and_criteria` to allow mixed linked + plain regression checks.
- **Failing-then-passing results for the three new tests:**
  - Before fix (`pytest tests/test_mark3_direct_acceptance.py -k test_01b -v`): `3 failed` (`TypeError` on `strict_criteria=True` for `test_01b_strict_plain_argv_covering_only_c1_cannot_complete` and `test_01b_strict_linked_check_plus_plain_regression_check_completes`; `AssertionError: 'FAILED' == 'WAITING_HUMAN'` for `test_01b_noop_failing_check_repairs_to_plan_with_approval`).
  - After fix (`pytest tests/test_mark3_direct_acceptance.py -v`): `30 passed in 23.78s` (all 3 `test_01b_*` tests passed).
- **Full suite:** `(cd agents/coding/daily-coder-ecosystem && /Users/shurley/Documents/AgentNexus/.venv/bin/python -m pytest -q)` → exit `0`, `335 passed, 44 subtests passed in 158.04s`.
- **Docker / live execution:** Live tests used `agent_core.isolation.IsolatedWorkspaceRunner` (temp-directory isolation) with deterministic offline `ScriptedDirectProvider`; the `docker` command did not run, and no paid runs occurred.
- **Known limit:** `"A check that can never fail is still accepted. Fix this before relying on COMPLETE."`
- **Results:**
  - **Session 01 offline gate: superseded by 01b**
  - **Session 01b offline gate — PASS**
  - **Five-task baseline: OPEN (0/5)**
- **Next action:** `"Independent review by Codex or Claude"`. Session 02 stays on hold.

---

## 2026-12-07 · Session 01c · noop_check_failed halt, _gate() error string fix, and runner clarification

- **Changes:**
  - `agents/coding/daily-coder-ecosystem/daily_coder/orchestrator.py`: removed empty-`change_units` `PLAN` repair + approval deletion from `_repair()`; instead, when `self.live` and `phase == "TEST_EXECUTE"` and the plan has `change_units == []`, `_repair()` halts immediately before `DIAGNOSE` with reason `"noop_check_failed"`, message `"The plan said nothing needs changing, but its check failed. The problem is still there. Start a new run."`, and `failed_commands`; fixed `_gate()` to return `c_errors` directly instead of `"; ".join(c_errors)`.
  - `agents/coding/daily-coder-ecosystem/tests/test_mark3_direct_acceptance.py`: updated `test_01b_noop_failing_check_repairs_to_plan_with_approval` and `test_live_early_check_failure_stops_before_acceptance` to assert `FAILED` with `reason == "noop_check_failed"`, 1 `planner` call, 0 `failure_diagnostician` calls, and preserved approval row; added `test_01c_gate_returns_criterion_entries_error_string_directly`.
- **Verification:**
  - `(cd agents/coding/daily-coder-ecosystem && /Users/shurley/Documents/AgentNexus/.venv/bin/python -m pytest tests/test_mark3_direct_acceptance.py -v)` → exit `0`, `31 passed in 23.83s`.
  - `(cd agents/coding/daily-coder-ecosystem && /Users/shurley/Documents/AgentNexus/.venv/bin/python -m pytest -q)` → exit `0`, `336 passed, 44 subtests passed in 158.31s`.
- **Known limits:**
  - `"A check that can never fail is still accepted."`
  - `"Strict mode is off by default and not available through ide-bridge."`
- **Results:**
  - **Session 01c offline gate — PASS**
  - **Five-task baseline: OPEN (0/5)**
- **Next action:** `"Operator runs five direct tasks. Session 02 on hold."`
