# Agents, tests and workshop (gathered copy)

The working versions live beside this repo, in `../myAgents`, `../Orchstrations`, `../workshop` and `../tests/AgentNexus`. `tools/publish.sh` copies them here so a clone has everything. Edit the working versions, not these.

After cloning into a folder named `AgentNexus`, put them back where Nexus looks:

```sh
rsync -a --ignore-existing --exclude=/README.md ecosystem/ ../
./nexus agents
```

## What to test

| Agent | Offline test |
| --- | --- |
| librarian | `./nexus agents test librarian` |
| daily-coder | `./nexus agents test daily-coder` |
| simpleide | `./nexus agents test simpleide` |
| ai-documenter, human-documenter | `./nexus agents test ai-documenter` (needs Python 3.12) |
| research-forge | `./nexus agents test research-forge` |
| mark3 | `python -m pytest ../myAgents/coderAgent/Mark3/agents/ide/tests` |
| mark2 | `python -m pytest ../myAgents/coderAgent/Mark2/tests` |
| sxmark2 (switched off) | `python3 -B ../myAgents/coderAgent/sxMark2/test_pilot.py` |
| Prompt agents (planner, code-crafter, reviewers and others) | No offline test. `./nexus agents test planner --live` makes one small call |
| Nexus itself | `python -m pytest ../tests/AgentNexus/nexus ../tests/AgentNexus/agents` |

## Left out on purpose

`mySkills/myVoice` (private writing samples), run history, databases, `.env` files, virtual environments and build output. The list is in `tools/publish.sh`.
