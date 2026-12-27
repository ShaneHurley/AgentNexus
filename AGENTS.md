# Project agents (IDE)

This repository ships a full roster of **delegate-only** specialists plus **six user-facing orchestrators**. Invoke the six below directly; parents delegate everything else.

**Operator guide (per-IDE setup):** [`core/agents/ide/README.md`](core/agents/ide/README.md)  
**Architecture:** [`docs/ide-agents/ide-agent-pack.md`](docs/ide-agents/ide-agent-pack.md)  
**Personal skills:** [`docs/personal-skills/README.md`](docs/personal-skills/README.md)

## User-facing agents (invoke these)

| Agent | Purpose |
|-------|---------|
| **deep-research** | Eight-phase evidence research; sole invoker of lane subagents |
| **research-messenger** | ASSEMBLE / ECOSYSTEM / COMBINED packets; exactly 17 handoffs |
| **plan-prep** | Planning context report (Glean-first when MCP configured) |
| **use-master** | Master DAG dispatch + bridge; no native file edits |
| **daily-coder** | Bridge-only parent — `ide-bridge daily-coder` for mutating runs |
| **researcher** | Read-only codebase recon (Daily Coder researcher projection) |

There is **no** `/daily`, `/career`, or seventh orchestrator. Student/career workflows use on-demand skills in [`core/agents/shared/skills/`](core/agents/shared/skills/).

## Other agents, on any model

The `nexus` tool runs the person's own agents (`myAgents/`) on Codex, Claude, Antigravity or Cursor models, and switches company when one runs out. Use its `agent` tool for those, `ask` for a second opinion and `build` for a change in a separate copy. Guide: [`docs/agents.md`](docs/agents.md).

## Where files live

| IDE | Path |
|-----|------|
| Cursor | `.cursor/agents/<name>.md` (and user skills under `~/.cursor/skills`) |
| VS Code Copilot | `.github/agents/<name>.agent.md` — Agents dropdown |
| Claude Code | `.claude/agents/<name>.md` — `/agents` |

Generated from `core/agents/ide/canonical/` — do not edit projections by hand. Run `python core/agents/ide/scripts/sync_ide_agents.py` after canonical changes.

## Audited writes

Daily Coder and Research Forge missions use **`ide-bridge`** (see [`core/agents/ide/bridge/README.md`](core/agents/ide/bridge/README.md)); PolicyGateway and their approval gates remain authoritative. Codex may edit Nexus source, tests, and configuration directly for repository maintenance when the user requests it. Do not manually set `IDE_BRIDGE_ACTIVE` to gain write access. Personal career writes use `personal-store` with visible diff + confirmation (soft-confirm).
