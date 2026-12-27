# Design your own orchestration

An orchestration is one file here. It says who thinks, who criticises, who builds and how much freedom they get.
Plain Python keeps the order, so no tokens are spent on managing.

| Command | What it does |
| --- | --- |
| `./nexus models` | Shows what is ready right now. Calls no model |
| `./nexus test` | A tiny real check in a practice project. About six small calls |
| `./nexus run astra-opus-helium "goal" --dry-run` | Shows who would do what. Starts nothing |
| `./nexus run astra-opus-helium "goal" --project ~/Documents/basketball` | Starts it on that project |
| `./nexus go RUN --say "use the existing parser"` | Carries on, with a note from you |
| `./nexus show RUN` | Shows what happened |
| `./nexus stop RUN` | Stops it and keeps the work |
| `./nexus list` | Shows your runs |

## The two kinds of step

**A thinking step** reads and answers. It can change nothing.

```toml
[[step]]
id    = "ideas"
panel = ["opus", "carbon", "sol"]   # all asked at once; none sees another's answer
who   = ["sonnet"]                  # stand-ins if one is out
sees  = ["plan"]                    # earlier answers it gets to read
say   = "What to do, in plain words."
```

Use `who` alone for one answer: first choice, then the backups. Thinking steps that don't need each other run at the same time.
Add `makes = "jobs"` to the step whose answer gets built.

**A building step** makes one worker per piece.

```toml
[[step]]
id     = "build"
each   = "replan"                   # the step that made the jobs
who    = ["helium", "luna"]         # cheap first
harder = ["sol", "opus"]            # used when the first try fails
review = ["carbon", "opus"]         # reads each piece as soon as it is built
```

## Freedom

| Level | What happens |
| --- | --- |
| `watch` | Pauses before every step |
| `plan` | Pauses once, before anything is built |
| `build` | Never pauses. The result waits on its own branch |
| `land` | As `build`, then moves your branch forward, only if every piece had a test and a review and passed |

Nothing is ever pushed.

## Running out

Each model in `models.toml` spends from a pool. When a pool runs out, the next model in the list takes over the same half-finished
files, and nobody asks that pool again for 30 minutes. **Backups must come from a different pool.** Helium and Carbon share
Google's, so Carbon is not a backup for Helium.

## Cheap researchers

Any agent can ask up to three questions instead of guessing. The models under `[helpers]` answer them, then the agent is asked again.
Set `helpers = false` on a step to turn that off, or `lookups` under `[limits]` to cap it for the whole run.

## From inside an IDE

`./nexus connect` adds Nexus to Claude Code, Codex, Cursor and Antigravity, so any of them can start the others.
`./nexus connect --dry-run` shows what it would change, and `--remove` takes it out. Restart each IDE afterwards. Then just say it:

- "Use nexus to ask Opus and Carbon what's wrong with this plan."
- "Have nexus get Helium to build this, and show me the change."
- "Run my astra-opus-helium orchestration on this goal."

| Tool | What it does |
| --- | --- |
| `ask` | One or more models answer a question about your project. They change nothing. |
| `build` | Another model makes a change in its own copy. You get a branch, never a surprise edit. |
| `run` | Starts one of the orchestrations in this folder. |
| `check` | Shows how a run is going, or its answer. |
| `continue` | Carries on after a pause. |

The models see your unsaved work. Secret-looking files and new files over 1 MB stay out. An IDE can never choose `land`.
Limits on what IDEs start are under `[ide]` in `models.toml`.
