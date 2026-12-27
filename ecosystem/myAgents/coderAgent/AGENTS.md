# coderAgent: entry point for AI

This folder holds the coding-agent systems. Read `README.md` for the full map.

| Folder | Type |
|---|---|
| `Daily-Coder/` | Coding orchestrator with human plan approval |
| `Mark3/` | Coding orchestrator over the Codex, Claude and Antigravity tools (`idemark2` is Mark3, not Mark2) |
| `Mark2/` | Gatekeeper that runs checks and decides acceptance |
| `simpleIDE/` | Per-project goal and evidence ledger |
| `sxMark2/` | Dormant experiment |

Supporting systems live outside: `../../AgentNexus` (hub), `../Librarian` (search), `../Research-Forge`, `../Browser-Agents`, `../../mySkills/myVoice` (a skill, not an agent), `../AI-Documenter`, `../Human-Documenter`.

## Before changing anything
- Paths were re-pointed to `myAgents/coderAgent/` on 2026-12-26. Mark2 still needs a rebuild.
- Do not replace `myAgents/` paths in bulk. Research-Forge did not move.
- AgentNexus Git shows the moved files as uncommitted deletions. Do not run `git checkout`, `reset` or `clean` there.
- Never open or copy `.env` files, `.daily-coder/` folders or key files.

## Where new files go (first yes wins)
1. Secret, runtime record or build output: leave it where the tool puts it.
2. Product being built with these agents: `../../projects/`.
3. Also serves research, writing or daily tasks: keep it outside this folder.
4. Belongs to one system: that system's folder.
5. New experiment: `experiments/`.
6. Other coding material: `docs/`.
