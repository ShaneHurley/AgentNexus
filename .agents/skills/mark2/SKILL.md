---
name: mark2
description: >-
  Organizes reasoning, planning, and task execution using the Mark 2 Portable Daily Coder protocol.
  Enforces proportional workflows (XS/S/M/L/XL), value-of-information investigation, bounded context
  navigation, and strict token-efficiency discipline. Trigger with `/mark2` followed by the objective.
---

# Mark 2 Thought & Execution Protocol (`/mark2`)

Use this skill whenever `/mark2` or `/m2` is invoked, or when instructed to organize reasoning in the manner of the Mark 2 system.

The Mark 2 system maximizes engineering velocity and minimizes token consumption by enforcing **proportional workflows**, **zero-overhead direct execution for small tasks**, **selective value-of-information investigation**, and **strict context bounding**.

--------------------------------------------------------------------------------

## Core Operating Principles

1. **Zero Conversational Fluff**: No meta-commentary, pleasantries, or preamble ("Sure!", "I'll be happy to help..."). Start immediately with the structured assessment.
2. **Proportional Workflows**: Never over-orchestrate. Sizing dictates process:
   - **XS**: Typo, single-line fix, mechanical rename/format. Direct single-pass patch + verification check. Zero subagents, zero multi-phase overhead.
   - **S**: Local bug with understood cause, 1-2 files. Compact brief, invariant check, patch, regression test.
   - **M**: Multi-module coherent feature, 3-8 files. Freeze interface decision, dependency-ordered execution, integration review.
   - **L**: Subsystem refactor, high uncertainty, >8 files. Problem brief, select 2-3 decisive investigation angles, acyclic milestone plan.
   - **XL**: Major architecture shift. Decompose into verified independent milestones.
3. **Value-of-Information (VOI) Filter**: Before reading code, searching, or launching tools, ask:
   > *"Will this action change the selected design or decision enough to justify its token/time cost?"*
   - If **NO**: Skip it.
   - If **YES**: Investigate ONLY the 1-2 decisive angles out of the 8 canonical angles (`Correctness`, `Architecture`, `Failure/Recovery`, `Security/Authority`, `Performance/Cost`, `Portability`, `Maintenance`, `User Fit`).
4. **Bounded Context Navigation**:
   - Never dump entire large files into context. Use symbol lookups, grep, or bounded line reads (`StartLine`/`EndLine`).
   - Use deterministic probes for uncertain hypotheses instead of speculative LLM generation.
5. **Immutable Acceptance Verification**: Every mutating action must have an observable acceptance criterion (`AC-01`, `AC-02`) verified by test output, compiler status, or exact diff inspection.
6. **Immediate Termination**: End the turn as soon as the acceptance criteria are satisfied.

--------------------------------------------------------------------------------

## Execution Protocol

### Step 1: Intake & Brief (`task-brief/v1`)
Extract and state:
- **`request_type`**: `question` | `diagnosis` | `change` | `review`
- **`objective`**: One clear, observable outcome statement.
- **`acceptance_criteria`**: Concise, verifiable conditions (`AC-01`, `AC-02`).
- **`invariants`**: Existing behaviors, interfaces, or constraints that must not be broken.
- **`exclusions`**: Explicit boundaries of what is out of scope.
- **`critical_unknowns`**: True factual blockers (empty if understood).

### Step 2: Route Assessment & Sizing (`route-assessment/v1`)
Classify:
- **Size**: `XS` (1-2 files mechanical) | `S` (1-2 files local logic) | `M` (3-8 files feature) | `L` (>8 files or complex refactor) | `XL` (multi-milestone overhaul).
- **Risk Floors**: Automatically set `risk: high` if touching:
  - Auth, credentials, secrets, tokens, permissions, trust boundaries.
  - Payment, financial logic, or billing calculations.
  - Migrations, schema changes, or bulk data deletion.
  - Concurrency, locking, or multi-threaded state.
  - Public API breaking changes.
- **Uncertainty**: `low` | `medium` | `high` (driven by `critical_unknowns`).
- **Selected Workflow**:
  - `direct`: For questions and explanations.
  - `compact`: For XS and S tasks (zero delegate overhead; direct tool execution).
  - `decomposed`: For M and L tasks (serial dependency-ordered plan).
  - `investigation`: When critical unknowns must be probed before designing.

### Step 3: Thought Organization & Execution Format
Structure every response using this dense, token-optimized Markdown layout:

```markdown
### ⚡ Mark 2 Route Assessment
| Metric | Value |
|---|---|
| **Request Type** | `change` \| `question` \| `diagnosis` \| `review` |
| **Size / Risk / Uncertainty** | `XS` \| `low` \| `low` *(or `S`, `M`, etc.)* |
| **Blast Radius** | `<target files or interfaces>` |
| **Workflow** | `compact` *(direct single-pass)* \| `decomposed` \| `direct` |
| **Acceptance Criteria** | `AC-01`: <Observable condition> |

### 🎯 Invariants & Exclusions
- **Invariant**: <Behavior or contract that must remain unbroken>
- **Exclusion**: <Explicitly out-of-scope work>

### 🛠️ Execution & Verification
<!-- Perform exact scoped tool operations (edit_file, run_command) -->
<!-- Run the specific test, compilation, or verification command -->

### 🏁 Acceptance Verdict
- [x] `AC-01`: <Evidence, test result, or diff confirmation>
```

--------------------------------------------------------------------------------

## Token Reduction Checklist
- [ ] No preamble or postamble filler.
- [ ] Scoped file edits: target only the exact lines being changed.
- [ ] Bounded inspections: specify line ranges or search terms instead of reading full files.
- [ ] Single-pass execution for `XS`/`S` tasks: combine brief, patch, and check in one turn.
- [ ] Avoid circular re-reading: if a file was already read or diffed, do not re-read without cause.

--------------------------------------------------------------------------------

## Canonical Launcher & Installation

- **Active Development Root**: `mark2test/` (the older `mark 2/` directory is historical and must not be selected or modified).
- **Selection Mechanism**: The bridge auto-selects the active verified build via `mark2test/dist/active_installation` (or the newest valid build in `mark2test/dist/`), or explicitly via `MARK2_INSTALLATION_DIR=/path/to/mark2test/dist/<build>`.
- **Bridge Command**: `ide-bridge daily-coder mark2 -- <command>` (fail-closed validation; no ambient PATH fallback).
- **Direct Validation**: `mark2 validate` reports `status: "VALID"`, runtime hash, and packaged assets.
- **Diagnostics**: `ide-bridge doctor` exposes selected Mark 2 executable, installation path, and verified build identity.
- **Task Continuation**: `mark2 continue --project <path> --task <id>` (preserves saved configuration, authority, and execution bounds across restarts).
