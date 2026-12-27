# Design: Standalone `ideMark2` Skill with Gemini API Runner

## Intent & Why

Create a brand-new, standalone `ideMark2` skill at `.agents/skills/idemark2/` that pairs the deterministic verification gates of `ideMark2` (`mark3`) with a Gemini 4 API runner (`google-genai` Interactions API). This gives users an out-of-the-box `ideMark2` workflow powered by Gemini models without modifying the existing `.agents/skills/mark3/` skill or `agents/ide/scripts/mark3lib/`.

## Goals, Non-Goals, and Anti-Goals

- **Goals:**
  - Create `.agents/skills/idemark2/SKILL.md` and supporting `references/` for the `ideMark2` protocol (`C1..Cn` parts, `SMALL`/`MEDIUM`/`LARGE` sizing, `map verify`, `plan check`, frozen `acceptance/<id>/` checks, `witness` verdict, and `.mark3/handoff.md`).
  - Provide `scripts/gemini_runner.py` using the `google-genai` (`>= 3.8.0`) Interactions API (`client.interactions.create`) with Gemini 4 tier mapping:
    - `cheap` (scout) → `gemini-3.5-flash-lite`
    - `mid` (worker) → `gemini-4-hydrogen`
    - `smart` (reviewer) → `gemini-4-carbon`
  - Enforce brief and role constraints in the runner (e.g., `scout` and `reviewer` must have empty `FILES.write`, bounded `FILES.read` loading, structured JSON output matching `mark3.scoutmap/1` or `mark3.result/1`).
  - Include offline unit tests (`agents/ide/tests/test_idemark2_runner.py`) using a mocked `google-genai` client.
- **Non-Goals:**
  - Modifying `.agents/skills/mark3/`, `agents/ide/scripts/mark3lib/`, or `hosts/manifest.toml`.
  - Using deprecated Gemini models (`gemini-2.5-*`, `gemini-2.0-*`, `gemini-1.5-*`) or the deprecated `google-generativeai` SDK.
  - Implementing remote sandbox execution (Gemini Managed Agents).
- **Anti-Goals:**
  - Weakening `ideMark2` gates (skipping `map verify`, `plan check`, or `witness`, or letting `scout`/`reviewer` write files).
  - Treating model output as proof of completion instead of `mark3 witness` exit status.

## Constraints

- Python `google-genai >= 3.8.0` and `GEMINI_API_KEY` environment variable for live API calls.
- `interactions.create` options (`system_instruction`, `generation_config`, `response_format`) are interaction-scoped and must be passed per call.
- Read-only roles (`scout`, `reviewer`) never modify files; `worker` edits are governed by `FILES.write` and verified by `mark3 witness`.
- Never edit `acceptance/`, `.mark3/`, or `schemas/` during task execution.

## Approaches Considered

1. **Standalone `idemark2` skill + Gemini API runner (Chosen):** New `.agents/skills/idemark2/` with `SKILL.md`, `references/`, `scripts/gemini_runner.py`, and unit tests. Uses Gemini 4 models directly via `google-genai` while keeping `mark3` CLI gates intact.
2. **Pure instruction & CLI wrapper skill (Rejected):** New `SKILL.md` driving `idemark2` CLI and host subagents only. Does not use `/gemini-api-dev`.
3. **Gemini Managed Agents skill (Rejected):** Runs `antigravity-preview-09-2026` on `v1beta` remote sandboxes. Higher latency/cost and duplicates local Git-copy isolation.

## Architecture & Components

### Directory Layout

```text
.agents/skills/idemark2/
├── SKILL.md
├── references/
│   ├── contracts.md
│   └── gemini-tiers.md
└── scripts/
    └── gemini_runner.py
agents/ide/tests/
└── test_idemark2_runner.py
```

### Component Responsibilities

- **`.agents/skills/idemark2/SKILL.md`:**
  - Defines when to trigger (`/idemark2` or `ideMark2` requests).
  - Walks through `mark3 start --host <host> "<request>"` (or `idemark2 start`), `SMALL` solo flow vs. `MEDIUM`/`LARGE` scout → `map verify` → `plan check` → worker → `witness` → cross-family review flow.
  - Documents how to invoke `scripts/gemini_runner.py` for `scout`, `worker`, or `reviewer` roles when using Gemini API execution, and enforces `C1..Cn` proof-based reporting.
- **`.agents/skills/idemark2/references/gemini-tiers.md`:**
  - Documents tier-to-model mapping (`cheap` → `gemini-3.5-flash-lite`, `mid` → `gemini-4-hydrogen`, `smart` → `gemini-4-carbon`), `google-genai >= 3.8.0` Interactions API usage, and `GEMINI_API_KEY` requirement.
- **`.agents/skills/idemark2/references/contracts.md`:**
  - Concise reference for `mark3.scoutmap/1`, `mark3.plan/1`, `mark3.brief/1`, and `mark3.result/1` contracts.
- **`.agents/skills/idemark2/scripts/gemini_runner.py`:**
  - CLI: `python3 .agents/skills/idemark2/scripts/gemini_runner.py --role <scout|worker|reviewer> --brief <brief.json> [--out <output.json>] [--dry-run]`
  - Validates brief constraints (role matches `brief.role`, `scout`/`reviewer` have `FILES.write == []`, `DO` <= 120 words).
  - Reads `FILES.read` from disk (relative to repo root, rejecting path traversal outside repo).
  - Calls `genai.Client().interactions.create(...)` with the tier's Gemini model, `system_instruction`, `store=False`, and `response_format` JSON schema (`mark3.scoutmap/1` for `scout`, `mark3.result/1` for `worker`/`reviewer`).
  - Prints/writes validated JSON output and usage metadata.
- **`agents/ide/tests/test_idemark2_runner.py`:**
  - Tests tier-to-model mapping, read-only enforcement for `scout`/`reviewer`, path-traversal rejection, `--dry-run` prompt/payload assembly, and mocked `interactions.create` response parsing.

## Left to the Builder

- Exact CLI argument flags and helper functions inside `scripts/gemini_runner.py`.
- Exact wording and formatting of `SKILL.md` and `references/` files, as long as all `ideMark2` rules and Gemini 4 model IDs are preserved.
