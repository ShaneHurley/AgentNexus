# Your agents: the `.nexus` file

A folder is an agent when it has a file ending in `.nexus` in it. Agents live in `myAgents/`. Nexus looks there every time, so there is no list to keep up to date. Move, copy or delete the folder and Nexus follows.

It skips hidden folders and `workspace`, `runs`, `dist`, `build`, `archive`, `venv` and `node_modules`, because those hold copies and output.

## Commands

| Command | What it does |
| --- | --- |
| `./nexus agents` | Lists every agent, any mistakes, and folders with no `.nexus` file yet |
| `./nexus agents show writing-studio` | Settings, extra parts, and what is sent to a model |
| `./nexus agents run planner "goal" --project ~/x --model sol` | Runs it. Without `--model` it uses its own first choice |
| `./nexus agents run writing-studio/email "..."` | Runs one of its extra parts |
| `./nexus agents run plan-reviewer "..." --compare opus,sol,carbon` | The same task to several models at once. `all` means every model that is ready |
| `./nexus agents test planner` | Its offline test, if it has one. Calls no model |
| `./nexus agents test planner --live --compare all` | Says hello as that agent through every ready model. One small call each |
| `./nexus agents set planner models=sol,opus` | Changes `models`, `team`, `skills`, `access`, `enabled`, `name` or `about` |
| `./nexus agents run planner "..." --skill my-voice/email` | Lends it a skill for one run |
| `./nexus keep-going` | Leave it open: it carries on runs that ran out of credits or crashed |
| `./nexus agents new ~/Documents/Newcoding/myAgents/thing` | Writes a starter file |

## The two kinds

**Prompt agents** are instructions a model reads. Every model gets the same words, so any model can be any agent. Antigravity also gets a short note at the end about avoiding commands that need approval.

```toml
nexus   = 1
id      = "planner"
about   = "Turns a goal into small, checkable steps."
instructions = ["AGENT_MESSAGE.md"]
access  = "read"               # write: it changes a copy and leaves a branch
models  = ["opus", "sol"]      # optional: first choice, then stand-ins from another company
variants = "variants/*/AGENT_MESSAGE.md"   # optional: extra parts, named by the *
```

**Program agents** are commands that already do their own work. Nexus starts the command and passes the model in, if the program can take one.

```toml
nexus = 1
id    = "human-documenter"
about = "Writes a guide from one section of a project."
run   = ["./human-doc", "{project}", "{task}", "--writer", "{model}"]
test  = ["python3.12", "-m", "unittest"]
where = "agent"                # or "project": which folder it starts in
tools = ["codex", "claude"]    # optional: the only programs it can use

[commands]                     # optional: extra parts
offline = ["./human-doc", "{project}", "{task}"]
```

| Word | Becomes |
| --- | --- |
| `{task}` `{project}` | What you typed, and the project folder |
| `{model}` `{tool}` | The model's name in `models.toml`, and its program (codex, claude, agy, cursor) |
| `{speak}` | A command the program can call as its model. It takes one JSON request and gives one JSON reply |
| `{agent}` `{python}` | The agent's folder, and AgentNexus's own Python |

If the command has no `{model}`, `{tool}` or `{speak}`, Nexus refuses `--model` instead of ignoring it.

## Teams: agents that use other agents

```toml
team = ["plan-prep", "plan-reviewer"]
```

A prompt agent with a team can hand parts of its work to those agents, up to 3 at once and 6 in a run. Each one runs on its own models. If you didn't choose any for it, Nexus picks a different company from the one that asked. The answers go back to the first agent, which finishes the job. It works the same in every IDE, because Nexus does the sending. Team members only read, and can't start teams of their own.

## Skills: know-how any agent can borrow

A skill is a folder with a `SKILL.md` or a `.nexus` file, in `mySkills/` or `AgentNexus/core/agents/shared/skills/`.

```toml
skills = ["my-voice", "claim-auditor"]    # my-voice/email sends only that part
```

## When something runs out or breaks

| What happens | What Nexus does |
| --- | --- |
| A model runs out of credits | The next model on the list takes over, from another company |
| It dies halfway through a change | The next one gets the same half-finished files and is told so |
| Another run or IDE starts | It already knows which wallet is empty and doesn't try it for 30 minutes |
| Every model is out | It saves the half-finished work and pauses. `./nexus go RUN` or `./nexus keep-going` carries on |
| The Mac or Nexus stops | `./nexus keep-going` picks the run up again from the saved files |
| A builder can't change files | The next try goes to a different program |

An agent's own `models` come first. Your `backups` in `models.toml` always come after them.
`keep-going` never touches a run you stopped or one waiting for your yes, and gives up after 12 tries.

A chat you have open inside an IDE can't be moved by Nexus. Only runs that Nexus starts carry on by themselves.

## In a recipe

A thinking or building step can name a prompt agent. It brings its instructions, and its models if you list none.

```toml
[[step]]
id    = "plan"
agent = "planner"
say   = "Plan this."
team  = ["plan-reviewer"]     # optional; the agent's own team is used if you leave this out
```

## From an IDE

Codex, Claude Code, Cursor and Antigravity get one tool, `agent`, that runs any prompt agent on any model. IDEs can't start program agents; those run only from your terminal.

## Safety

- Finding agents never starts anything.
- Instructions can only come from your agent folders, AgentNexus or skill folders, never from `.env` files.
- A prompt agent sees your project only when you name it with `--project`, and works on a copy.
- A program agent runs with your own permissions, like any command you type.

Code: `core/roster.py`. Tests: `Newcoding/tests/AgentNexus/agents` and `Newcoding/tests/AgentNexus/nexus`.
