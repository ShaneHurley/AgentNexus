# AgentNexus local workshop

Use AgentNexus as the coordinator. Keep the registered agent projects in the sibling `myAgents` folder. Docker runs a local job queue and selected agent operations. Host IDEs use Nexus MCP and keep their own logins.

## Start and check

Run these from the AgentNexus checkout on this Mac. Docker Desktop must be running. The workshop uses the existing sibling Librarian, documenters, myVoice 4.1.0 and local tokenizer cache.

```sh
./nexus workshop up
./nexus workshop agents
./nexus workshop run doctor
./nexus workshop run lookup 'Callers.think'
./nexus workshop run document 'Callers.think'
./nexus workshop jobs
```

The build needs network access for Python and Git dependencies. The running workshop uses an internal Docker network. A separate gateway publishes only `127.0.0.1:8765`. Selected code, role definitions and shared skills are read-only mounts. The Docker socket and provider login folders stay on the Mac. The API requires the private token under `~/.nexus/workshop/token` except for `GET /health`. Keep this token private. Job inputs, outputs, SQLite catalogs and drafts persist under `~/.nexus/workshop/state` until you remove them. A result path starting with `/state/` maps to this directory. Use non-sensitive queries.

```mermaid
flowchart LR
  IDE[IDE clients] --> MCP[Nexus MCP on Mac]
  MCP --> API[Loopback gateway]
  CLI[Nexus workshop CLI] --> API
  API --> Q[Docker queue and daily scheduler]
  Q --> L[Librarian and documenters]
  Q --> P[Offline checks and planners]
  W[Explicit Mac worker] -->|claim and finish| API
  W --> C[Nexus Callers]
  C --> H[Installed provider CLIs]
  S[Shared skills] --> W
  S --> L
```

## What runs

| Action | Operation | Example query |
| --- | --- | --- |
| doctor | Check local plugins and tokenizer | none |
| lookup | Retrieve cited sections from core, public shared skills, canonical agent files and orchestration instructions | Callers.think |
| ai, human, document | Draft either or both documents from an unambiguous section. Acceptance is separate | Callers.think |
| mark2-inspect | Inspect mounted source metadata using the active mark2test runtime | none |
| mark3-size | Estimate task size and whether a scout is needed | Change core/tool.py |
| daily-route | Select Daily Coder phases | Investigate a concurrency issue |
| sx-pilot | Run the deterministic cross-process recovery demonstration | none |
| forge-plan | Run the Research Forge offline planner | none |
| researcher, plan-prep | Queue a read-only role prompt for a separately started Mac worker | Review how model limits are enforced |

The definitions list is an inventory. Delegate-only roles stay under their parents. The offline checks do not qualify full live builds, provider credentials or unattended write access. Continue using the repository's audited bridge for mutating agent workflows.

## IDEs and model spending

Restart connected clients to refresh MCP discovery. Ask the Nexus **workshop** tool to perform `agents`, `jobs`, an offline action, or `status` with the job ID as its query. It cannot start the paid host worker. Existing Nexus tools such as `ask` and `build` retain their own model and backup settings. If relocating this checkout, inspect `./nexus connect --dry-run` before changing registrations.

The next example queues work, then authorizes **one** provider invocation. Check the queue first. The worker takes the oldest eligible host job. Jobs waiting over 24 hours expire at claim time. No automatic fallback, retries, Opus, or helper calls are enabled for workshop workers. One CLI invocation can use multiple internal model turns. The cap counts invocations, not tokens or dollars.

```sh
./nexus workshop run researcher 'Explain how Nexus limits model calls' --skill claim-auditor
./nexus workshop jobs
./nexus workshop worker --model sonnet --limit 1
./nexus workshop jobs
```

Use `./nexus workshop status JOB_ID` with the ID returned by the run. The worker stages a small copy of core source, AGENTS.md and orchestration instructions, then attaches the canonical role and optional shared skill. This is a context boundary, not an OS sandbox. Use trusted prompts. Other selectable host models are haiku, luna, helium and composer. Their CLIs, login state, read restrictions and quotas differ. Use `./nexus models` before opting in. A failed claim is not automatically reissued. Review interrupted work before retrying.

For a clean Git project, `./nexus run workshop-sonnet "Review the project" --project "$PWD"` runs a single read-only Sonnet step. The regular Nexus runner works from a Git commit. This checkout has uncommitted work, so prefer the workshop worker above for current sources.

## Daily jobs

The following example installs a daily offline health check. Give an IANA zone. UTC is the default. The workshop catches up once if started later on the same date. Missed prior dates are skipped. Run the service at the scheduled time or later that day. Docker Desktop and a running Mac are required. No login item is installed.

```sh
./nexus workshop daily health 09:00 doctor --zone America/New_York
./nexus workshop schedules
./nexus workshop unschedule health
```

A host-role schedule only queues work. `worker --watch --limit 1` waits for one host job then exits. The queue records a failed or interrupted attempt without silently spending another call. `./nexus workshop down` stops the containers and preserves state.

## Native lookup and validation

Use `NEXUS_LIBRARIAN_CMD=auto` for optional evidence on Nexus researcher helper questions or provide the absolute path to the trusted `agents` executable. This also works with a `[librarian]` table and `command = "auto"` in the Nexus model book. `NEXUS_NO_LIBRARIAN=1` disables augmentation. The existing `../myAgents/Librarian/agents nexus` wrapper supplies its own context hook. Empty or unavailable evidence does not prevent a native run.

```sh
python3.12 -B -m unittest discover -s tests/nexus
python3.12 -B -m unittest discover -s agents/ide/tests -p 'test_mark3_lean*.py'
(cd ../myAgents/Librarian && .venv/bin/python -B -m unittest discover -s checks)
../myAgents/Librarian/.venv/bin/python -IB workshop/benchmark.py
python3.12 workshop/migration_preview.py
```

The benchmark replays the first 20 pre-existing questions against the live core Python files, AGENTS.md and the orchestration README. It checks retrieval ranking, not answer accuracy or performance on the full repository. The preview writes only local review artifacts. See [migration review](MIGRATION.md).
