# Make coderAgent your one coding front door

You have **five coding systems in `coderAgent/`** that overlap heavily, and **seven supporting systems that should stay outside it**. AgentNexus stays the hub that wires things together, Librarian stays the search tool that reads `coderAgent/`, and `coderAgent/` becomes the home for coding systems, coding documents and the map that explains them. The move into `coderAgent/` left old paths behind; those were fixed on 2026-12-26 (see below). The descriptions come from reading files; tests were run afterward on a copy, offline, on Linux.

Paths are relative to `~/Documents/Newcoding/`. Sources appear in parentheses.

## The map

| Type | System | What it does | Where it lives | State |
|---|---|---|---|---|
| **Coding orchestrator** (runs the models) | Daily-Coder | Many-role pipeline with human plan approval | `myAgents/coderAgent/Daily-Coder` | Most complete pipeline |
| | Mark3 | Drives your Codex, Claude and Antigravity tools; job queue | `myAgents/coderAgent/Mark3` | Newer half experimental |
| **Coding gatekeeper** (checks the work) | Mark2 | Grants permissions, runs checks, decides acceptance | `myAgents/coderAgent/Mark2` | Internal candidate; rebuild it |
| **Project ledger** (records the work) | simpleIDE | Goals, criteria, checks and lessons per project | `myAgents/coderAgent/simpleIDE` | Core works offline in past tests; live use partly unproven |
| **Experiment** | sxMark2 | Job graph that survives the master process exiting | `myAgents/coderAgent/sxMark2` | Dormant prototype |
| **Hub** | AgentNexus | Runs multi-model recipes, connects everything | `AgentNexus` | `./nexus` starts again |
| **Catalog and search** | Librarian | Indexes and searches folders | `myAgents/Librarian` | Development build |
| **Documentation writers** | AI-Documenter | Short lookup notes for AI | `myAgents/AI-Documenter` | Librarian plugin |
| | Human-Documenter | Guides and diagrams for people | `myAgents/Human-Documenter` | Librarian plugin |
| **Research** | Research-Forge | Evidence-first research pipeline | `myAgents/Research-Forge` | Mock by default; live not ready |
| **Prompt pack** | Browser-Agents | Text you paste into browser chats | `myAgents/Browser-Agents` | Nothing to launch |
| **Writing voice** | myVoice | Helps AI write like you | `mySkills/myVoice` | Built, not calibrated |

**One naming trap:** `idemark2` is an alias for **Mark3**. It is not Mark2 (`Mark3/agents/ide/scripts/idemark2`).

## Coding systems (inside coderAgent)

Commands below start from `myAgents/coderAgent/` unless noted. Only `./nexus --help` has been tried.

### Daily-Coder

**What it is.** An orchestrator that calls models itself. **How it works:** it sizes a request, researches and plans, waits for you to approve the plan, then implements, tests, reviews and documents. It has 16 roles, and a SQLite database is the only record of truth (`Daily-Coder/README.md`).

**Run it** (from `Daily-Coder/`):

```sh
python3 -m daily_coder doctor
python3 -m daily_coder run --request "..." --repo /path --provider mock
```

Live runs need `--live` and stored keys, then `approve` and `resume`.

**Key folders:** `daily_coder/` (code), `agents/` (roles), `config/`, `skills/`, `tests/`, `docs/`. **Depends on:** AgentNexus's shared `agent-core` package, and `keyring`. **State:** the most feature-complete pipeline, with about 300 tests (not run). GitHub pull request creation is missing.

### Mark2

**What it is.** A strict gatekeeper for coding work. **How it works:** your coding tool proposes the plan and patches; you authorize them; Mark2 limits the permissions, runs the checks and decides whether the task is accepted. Each target project gets its own `.mark2/state.sqlite3` (`Mark2/docs/architecture.md`).

**Run it** (from `Mark2/`): `python3 bootstrap.py inspect --project /path --json`. Full tasks use `mark2 run` and `mark2 continue`, which need an installed build (`Mark2/README.md`).

**Key folders:** `src/mark2/` (code and roles), `scripts/`, `tests/`, `docs/`, `handoff/`, `dist/` (built copies). **Depends on:** `jsonschema`, Codex for live work, Docker for isolation. It does not import AgentNexus code. **State:** self-described "internal implementation candidate". Its November 8 roadmap lists top-priority flaws, including claiming completion from placeholder checks; whether later work fixed them is unverified (`Mark2/docs/prioritized-gap-roadmap-2026-11-08.md`).

### Mark3

**What it is.** A plain Python scheduler that drives the coding tools you already have installed. No model does the scheduling.

**How it works.** `mark3 "task"` picks a tool based on remaining quota and opens it. The queue (`add`, `run`, `keep`, `drop`) gives each job its own Git copy and changes your branch only when you keep the result. A newer "lean" flow (scout, plan, build, witness, review) is partly built and not yet piloted (`Mark3/agents/ide/mark3/README.md`).

**Run it:** `python3 Mark3/agents/ide/scripts/mark3 doctor`. Your usual `mark3` shortcut may still point at an old location.

**Key folders:** `agents/ide/scripts/` (code; `mark3lib/` is the newer half), `agents/ide/mark3/` (roles, safety hook), `schemas/`, `benchmarks/`. **Parts that live elsewhere:** its instructions are in `AgentNexus/.agents/skills/mark3/`, its settings in `AgentNexus/core/hosts/manifest.toml`, and its records in `~/.mark3/` and each project's `.mark3/`. **State:** its 156 tests pass.

### simpleIDE

**What it is.** A lightweight record book you install into a project. **How it works:** `sx.py` stores goals, success criteria, check results and lessons in `.simpleide/project.db`, and adds short rules and helper roles to your coding tool. You confirm the check commands, and tasks close only with evidence (`simpleIDE/README.md`).

**Run it:** `python3 simpleIDE/install.py --target /path --tools codex,cursor --dry-run`.

**Key folders:** `core/`, `agents/`, `skill/`, `tests/`, `docs/`. **Depends on:** standard Python, SQLite, Git and your coding tool. **State:** self-contained; 121 tests recorded passing before the move. Testing inside real coding tools is incomplete.

### sxMark2

**What it is.** An offline experiment in finishing a job after the main AI session has ended. **How it works:** a small job graph uses fake workers and made-up costs, with no model calls. **Run it:** `python3 sxMark2/demo.py`. **Key files:** `pilot.py`, `routing.py`, `PLAN.md`, `comparison/`. **Depends on:** Python 3.10 or later.

**State:** dormant since early December. Its `comparison/` folder holds a small Mark2 versus simpleIDE test: both passed all 229 hidden cases and Mark2 used 25.6% fewer total tokens, mostly cached ones, with one trial per difficulty level (`sxMark2/comparison/README.md`).

## Supporting systems (stay outside)

### AgentNexus

**What it is.** The hub. **How it works:** `./nexus` reads recipes from the sibling folder `Orchstrations/` (spelled that way), and Python runs the steps while models think and build. Results go to a `nexus/<run>` branch and nothing is pushed (`AgentNexus/core/nexus.py`). **Run it** (from `AgentNexus/`): `./nexus run NAME "goal" --dry-run`. **Key folders:** `core/`, `gui/` (dashboard), and `core/agents/ide/` (the bridge to Daily-Coder, Mark2 and Research-Forge). A related Docker sandbox sits at `Newcoding/workshop/`. **Depends on:** Mark3's code. **State:** `./nexus --help` starts.

### Librarian, AI-Documenter and Human-Documenter

Librarian is a local search catalog that also runs the two documenters. It can index `coderAgent/` while only reading it (from `myAgents/Librarian/`):

```sh
./agents index "/Users/shurley/Documents/Newcoding/myAgents/coderAgent"
./agents find "/Users/shurley/Documents/Newcoding/myAgents/coderAgent" "words"
```

The index is stored inside Librarian. It **skips hidden files and anything under folders named `archive`, `history`, `reviews`, `backups` or `releases`** (`myAgents/Librarian/engine/source.py`). It needs Python 3.12, depends on AgentNexus for its `nexus` command, and is meant for non-confidential projects.

AI-Documenter turns a source section into a compact note you accept or reject. Human-Documenter turns one into a guide, diagram and suggested comment, using myVoice. Run them with `./ai-doc` or `./human-doc <project> <query>`. Both are code-oriented, but they are plugins of Librarian, so leave them beside it (`myAgents/Librarian/registry/locations.toml`).

### Research-Forge, Browser-Agents and myVoice

**Research-Forge** runs general research in staged "waves" (`python -m research_forge doctor`), depends on `agent-core`, and is not ready for live research (`myAgents/Research-Forge/docs/IMPLEMENTATION_STATUS.md`). **Browser-Agents** is a set of paste-in prompts for coding, research and daily tasks; AgentNexus looks for it at its current place. **myVoice** is your writing system, run with `bin/voice --help` from `shane-voice-v4.0/`; it contains personal writing and should not be bundled with code.

## Where you are reinventing the wheel

| Job | Built separately in |
|---|---|
| Plan, build, check, review loop | Daily-Coder, Mark2, Mark3, `nexus` recipes, simpleIDE (as rules) |
| Role definitions | Daily-Coder (16), Mark2 (17), simpleIDE (5), Mark3 (3) |
| Task records | A separate store in every coding system, plus `nexus` runs and the workshop queue |
| Surviving a dead session | sxMark2, `nexus go`, Mark3 queue |

**Recommendation:** treat **Mark3 plus `nexus` as your main path**, because `nexus` already builds on Mark3 (`AgentNexus/core/callers.py`). Keep simpleIDE for per-project records. Freeze new features in Daily-Coder and Mark2 until you know which of them you use, and label sxMark2 "experiment". This is a judgement about overlap, not a finding about quality: nothing was tested, and the files do not show which you use day to day.

## The path fix (2026-12-26)

AgentNexus, the Docker workshop file, the Mark3 and Daily-Coder lookups, the Python environment's path files and the affected tests now point at `myAgents/coderAgent/`. Research-Forge did not move.

**Checked on a copy:** `./nexus --help` failed before and starts now. The test failures match, name for name, what the same code gives in the old folder layout. Those leftover failures are 15 in Daily-Coder, 6 in the shared core, 5 in Mark2, 3 in simpleIDE (the copy lacked Git history), 1 in the path library (plus 3 errors) and 1 in the bridge tests. Some may come from testing on Linux rather than your Mac.

**Still for you, on the Mac:**

1. Rebuild Mark2, whose built copies hold old paths: `python3 scripts/build_release.py --internal` in `Mark2/`.
2. Restart the Docker workshop so it picks up the new mounts.
3. Check your `mark3` shortcut and any installed skills outside `Newcoding/`; they could not be reached.
4. Commit the move in AgentNexus. Until then, avoid `git checkout`, `reset` or `clean` there, and note the five systems are no longer tracked by it.

Backups from before the fix are in `MISC/AgentNexus/Backups/path-fix-20261226/`.

## Where new files go

Layout. `README.md` and `AGENTS.md` are in place; `docs/` and `experiments/` are proposed and not created yet:

```text
myAgents/coderAgent/
  README.md      this guide (for people)
  AGENTS.md      short AI entry point: the map and the rules below
  docs/          coding notes, designs and decisions that span systems
  experiments/   new trials
  Daily-Coder/  Mark2/  Mark3/  simpleIDE/  sxMark2/
```

Ask these in order and stop at the first yes:

1. **Is it a secret, runtime record or build output?** Leave it where the tool puts it. Never put secrets in documents.
2. **Is it the product you are building with these agents?** Put it in `Newcoding/projects/`.
3. **Does it serve research, writing or daily tasks as well as coding?** Keep it outside `coderAgent/`.
4. **Does it belong to one coding system?** Put it in that system's folder.
5. **Is it a new experiment?** Use `experiments/`.
6. **Otherwise, is it about coding?** Use `docs/`.

Some coding material stays outside for now because tools expect it there: the bridge and role definitions in AgentNexus, the Mark3 skill, `Orchstrations/`, the coding slice of Browser-Agents and the two documenters. Link to these from the map instead of moving them. After the fixes, the Mark3 design documents in `AgentNexus/docs/plans/` and `docs/architecture/` are good candidates for `coderAgent/docs/`; check for references first. Leave existing system folders in place, including sxMark2, since another move means more path repairs.
