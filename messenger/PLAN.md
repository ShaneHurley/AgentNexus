# Idea messenger: plan

Written 14 November 2026. Nothing in this plan is built yet. This folder holds only this file.

The messenger is the step between "I have an idea" and "I give my system a request". It keeps every idea, asks you the questions that flesh it out, and writes the message you hand to the system. It never does the work itself.

```
you: rough idea ──> CAPTURE ──> SHAPE (questions) ──> MESSAGE ──> you paste it into the system
                      │              │                   │                    │
                      └──────────────┴── ideas/<id>.md ──┴──── outcome noted afterwards
```

**Assumptions I made.** Each is a decision in section 2. Change any of them before Phase 1; the phases stay the same.

1. The "full system" that receives the message is, for now, a **simpleIDE main session**. Other targets come later.
2. You capture ideas **at the desk, inside a host session** (Claude Code, Codex, Cursor, Antigravity). Phone capture is not in version 1.
3. The messenger is **separate from simpleIDE**. simpleIDE is under a feature freeze (finalization plan, section 4, rule 1), so this touches no file under `simpleIDE/` and does not count toward its budgets.

---

## 1. The design in one page

| Part | What it is | Cost when idle |
|---|---|---|
| **Skill** `idea-messenger` | The playbook: how to capture, how to interview, how to write the message | about 60 tokens (its description) |
| **Idea files** `ideas/I###-<slug>.md` | One readable file per idea. Your words, the answers, the assumptions, every message version, the outcome | 0 |
| **Index** `ideas/INDEX.md` | One line per idea: id, status, title, date | 0 |
| **Script** `msg.py` (Phase 3, only if needed) | Listing, status changes, search and stats without a model reading every file | 0 |

Four choices that shape everything else:

- **A skill, not a subagent.** The messenger's whole job is a conversation with you. A subagent gets one brief and returns one result to its parent; it cannot ask you five questions in a row. So the messenger runs in the main session and loads only when you call it.
- **Files, not a database.** Ideas are things you will want to read, edit and reorder yourself. Markdown files do that; a few dozen of them need no search engine. Same rule as simpleIDE: no embeddings, and a script only when the files outgrow reading.
- **It stops at the message.** It does not plan, code, research or dispatch. If it starts solving the idea, it is doing the system's job badly and without the system's checks.
- **Your words are never rewritten.** What you typed is stored as typed, with a date, and only ever appended to. The cleaned-up version lives beside it, not over it.

**Name.** AgentNexus already has a `research-messenger` agent (root `AGENTS.md`). The skill is called `idea-messenger` so the two cannot be confused. The folder stays `messenger/`.

---

## 2. Decisions for you

| # | Decision | Default in this plan | Why it matters |
|---|---|---|---|
| D1 | What receives the message first | simpleIDE main session | Sets the message format (section 6) |
| D2 | Where you capture ideas | At the desk, in a host session | Phone capture would need a second entry point, for example a Claude project that you paste from later |
| D3 | Where the skill is installed | Your user-level skills folder, so it works in every project | Ideas turn up while you are working on anything, not only inside AgentNexus |
| D4 | Where idea files live | `~/Documents/AgentNexus/messenger/ideas/`, one fixed path | One bank of ideas, not one per project |
| D5 | Are idea files in Git | No. `ideas/` is ignored; the plan, skill and script are tracked | Ideas are personal and half-formed. Flip this if you want history |
| D6 | First host to try it on | Claude Code | Codex usage resets on 16 November. Cursor in this checkout denies native file edits through `deny-unbridged-writes.py`, which would block idea files |
| D7 | Question limit per idea per sitting | 8, one at a time | The main risk is that it feels like an interrogation and you stop using it |

---

## 3. What an idea file looks like

```markdown
---
id: I001
status: shaping        # seed | shaping | ready | sent | done | parked | dropped
created: 2026-11-14
updated: 2026-11-14
target: simpleide      # simpleide | worker-brief | plain
---
# Idea messenger

## Raw
(your words, dated, append-only, never edited)

## Understanding
(the messenger's restatement, 5 lines at most; replaced as it improves)

## Answers
(each question and your answer, dated, in your words)

## Assumptions
(what was guessed instead of asked; each marked confirmed or unconfirmed)

## Open questions
(asked and not answered yet, or deliberately left for the system)

## Suggestions
(things the messenger thought of that you did not ask for; never enter a message unless you say yes)

## Message v1 (date, target)
(the text you send; later versions are added below, earlier ones kept)

## Outcome
(after sending: what the system asked back, whether the result was accepted, what the message should have said)
```

Status moves one way unless you say otherwise: `seed` (captured, nothing asked) to `shaping` (questions in progress) to `ready` (you approved a message) to `sent` to `done`. `parked` and `dropped` are available from any state and keep the file.

---

## 4. The three things it does

### 4.1 Capture

You say `idea: <anything>`. It writes a new file with your text under Raw, adds a line to the index, and replies with one line: the id and title. **No questions.** Capture has to be cheaper than not bothering, or ideas get lost.

Adding to an existing idea (`idea I004: also it should...`) appends to Raw with a new date.

### 4.2 Shape

You say `shape I004`, or "flesh this out" straight after capturing. The rules:

1. **Restate first.** Three to five lines of "here is what I think you mean", so you can correct the direction before any question is asked.
2. **Look before asking.** If the answer is in the idea file or in a file you named, read it. At most 5 files; more than that is the system's scouting job.
3. **One question per turn.** Up to three together only when they are quick either/or choices.
4. **Only questions that change the message.** If both answers would produce the same message, it is not asked.
5. **Every question carries a guess.** "I would assume it only needs to work in Claude Code first. Right?" A yes costs you one word.
6. **Highest-impact gap first**, using the checklist below.
7. **Stop at 8 questions, or the moment you say "enough" or "send it".** Whatever is still open becomes a written assumption, not a silent one.
8. **Never invent requirements.** Its own ideas go under Suggestions.

The gap checklist, in asking order:

| # | Gap | The question behind it |
|---|---|---|
| 1 | Outcome | What exists when this is done that does not exist now? |
| 2 | Purpose | What is it for? What gets better? |
| 3 | Done when | How will you tell it worked? 2 to 5 things you could check |
| 4 | Scope | What is in? What is definitely out? |
| 5 | Must not change | Which files, behaviour or tools stay as they are? |
| 6 | Constraints | Cost, models, hosts, time, things it must fit with |
| 7 | Examples | Is there something it should be like, or unlike? |
| 8 | When unsure | Which things should the system stop and ask you about, and which can it assume? |
| 9 | Size and urgency | SMALL, MEDIUM or LARGE; now or whenever |

An idea does not need all nine. A SMALL idea is ready after 1 and 3.

### 4.3 Message

You say `message I004`. It writes the message from the file, shows it, and waits. You approve, edit, or ask for another version. On approval the status becomes `ready`. When you have pasted it into the system, `sent I004` records where and when.

Rules for every message:

- **Self-contained.** The reader has never seen the conversation that produced it.
- **Short.** 40 lines at most. It points at files and at the idea file; it does not paste them.
- **Marked.** Each requirement is tagged `[you said]` or `[assumed]`, so the system knows which ones it may question.
- **No secrets.** Keys and tokens are never copied into a message or an idea file. (`ORIGINAL_REQUEST.md` in this repo has an API key written inline in a past request; the messenger should point to an environment variable name instead.)

Afterwards, `outcome I004: <what happened>` fills the Outcome section. That section is how the messenger gets better (section 8).

---

## 5. Commands

| You say | It does | Questions asked |
|---|---|---|
| `idea: <text>` | New idea file, status `seed` | none |
| `idea I004: <text>` | Appends to Raw | none |
| `shape I004` | Interview, updates the file after each answer | up to 8 |
| `message I004` (optionally `for worker` or `plain`) | Writes the next message version | none, unless a gap makes the message impossible |
| `sent I004` | Status `sent`, records target and date | none |
| `outcome I004: <text>` | Fills Outcome, status `done` | none |
| `ideas` | Prints the index, open ones first | none |
| `park I004` / `drop I004` | Changes status, keeps the file | none |

The file is saved after every answer, so a session that ends halfway loses nothing. `shape I004` in a new session picks up from the Open questions section.

---

## 6. Message formats

### 6.1 For a simpleIDE main session (default)

```
IDEA I004 (full notes: ~/Documents/AgentNexus/messenger/ideas/I004-<slug>.md)
SIZE GUESS: MEDIUM

GOAL
<one or two sentences: the outcome and what it is for>

CONTEXT
<paths, existing parts, facts already settled. Pointers, not contents.>

REQUIREMENTS
1. <...> [you said]
2. <...> [assumed]

OUT OF SCOPE / DO NOT TOUCH
<...>

DONE WHEN
1. <checkable>
2. <checkable>

ASSUMPTIONS
<what was guessed; challenge any that change the work>

IF UNSURE
Ask me about: <the few things that matter>. For anything else, assume, note it, continue.
```

This lines up with what simpleIDE already wants. The `sx-planner` returns requirements marked stated or implied, assumptions, questions and numbered criteria; the message hands it most of that up front. DONE WHEN becomes the task's criteria. The capture-request hook stores the message word for word, like any other prompt.

Overlap to watch: on LARGE tasks the planner still reads the request and may still return questions. That is correct. It is the independent second reading. If the messenger is working, the planner comes back with few or none.

### 6.2 Worker brief

simpleIDE's existing six-field template (`simpleIDE/skill/simpleide/references/brief-template.md`): GOAL, CONTEXT, DO, DO NOT TOUCH, DONE WHEN, RETURN. Used when the idea is one contained piece of work for a single worker.

### 6.3 Plain

Four short paragraphs with no labels: what I want, why, what done looks like, what I am unsure of. For any AI or person outside the system.

---

## 7. Files

```
messenger/
  PLAN.md                                   this file
  README.md                                 Phase 1: how to install and the commands
  skill/idea-messenger/
    SKILL.md                                Phase 1: under 3 KB. Capture, the commands, when to stop
    references/interview.md                 Phase 1: section 4.2 rules and the gap checklist. Loaded for `shape` only
    references/message-formats.md           Phase 1: section 6. Loaded for `message` only
  ideas/                                    Phase 1: INDEX.md and one file per idea. Ignored by Git
  msg.py                                    Phase 3, only if section 8 says so
  tests/                                    Phase 3
```

Budgets, the same ones simpleIDE holds: skill description 400 characters at most; `SKILL.md` under 3 KB; each reference under 2 KB; a capture loads `SKILL.md` and neither reference.

---

## 8. How to tell whether it earns its place

The Outcome section of each idea file gives the numbers. Nothing needs building to collect them.

| Measure | Where it comes from | Good looks like |
|---|---|---|
| Questions the system asked back after getting the message | Outcome | 0 or 1 |
| Result accepted without a redo caused by a misunderstanding | Outcome | most of the time |
| Questions the messenger asked | Answers section | 3 to 6 for MEDIUM, fewer for SMALL |
| Times you said "enough" before it finished | Answers section | rare |
| Whether you edited the message before sending | Message versions | small edits, not rewrites |
| Ideas captured that would otherwise have been lost | Count of `seed` files | your judgement |

Decision rules, applied after 10 sent messages:

| If | Then |
|---|---|
| The system still asks 2 or more questions back on most messages | Find which checklist gap those questions fall in and move it up the order |
| You cut the interview short more than about 1 time in 3 | Lower the limit from 8 to 5 and drop the lowest gaps from the checklist |
| You rewrite most messages before sending | The format is wrong for you. Change section 6 to match what you rewrite them into |
| Messages for SMALL ideas are no better than typing the request directly | Skip the messenger for SMALL. Capture only |
| Listing or finding ideas means the model reads many files | Build `msg.py` (Phase 3) |
| None of the measures beat sending your raw idea | Keep capture, cut the rest |

---

## 9. Build order

### Phase 0: decide (15 minutes, you)

Go through section 2. Write any changed defaults at the top of this file.

**Done when**: D1 to D7 each have an answer.

### Phase 1: skill and file format (about half a day, one worker)

1. `skill/idea-messenger/SKILL.md` and the two references, from sections 3 to 6.
2. `ideas/INDEX.md` (empty table) and an `ideas/` entry in `.gitignore` if D5 stays "no".
3. `README.md`: install steps for the first host and the command table.
4. Install on the first host at user level. Confirm the exact user-level skills path from that host's documentation before copying; these paths moved during 2026.

**Done when**:
- The host lists `idea-messenger` among its skills.
- `idea: <text>` creates a file whose Raw section matches what you typed, and asks nothing.
- `shape` on that idea restates first, asks one question at a time with a guess attached, saves after each answer, and stops at "enough".
- `message` produces 40 lines or fewer in the section 6.1 format with every requirement tagged.
- A new session can continue a half-shaped idea from the file alone.
- `SKILL.md` is under 3 KB and a capture does not load either reference.

### Phase 2: use it (1 to 2 weeks, you, alongside simpleIDE Stage 3)

Every MEDIUM or LARGE request you give the system goes through the messenger first. SMALL ones only when you feel like it. Fill in Outcome each time; one line is enough.

This fits the simpleIDE pilot instead of competing with it: Stage 3 needs real tasks with a goal and criteria recorded before work starts, and Stage 7 needs criteria written before each comparison run. The messenger produces both.

**Done when**: 10 messages sent with outcomes recorded, at least 2 of them LARGE.

### Phase 3: script (about 1 day, one worker, only if Phase 2 triggers it)

`msg.py`, standard library only, 300 lines at most: `new`, `list`, `show`, `status`, `search`, `stats`. It reads and writes the same markdown files, so nothing migrates. `INDEX.md` becomes generated.

**Done when**: unit tests cover each command including a malformed idea file; `list` on 50 ideas prints one line each; the skill calls the script for listing and status and gets shorter as a result.

### Phase 4: tune and cut (1 hour, you)

Apply the decision rules in section 8. Record what changed at the bottom of this file.

### Later, by trigger only

| If | Then consider |
|---|---|
| You keep having ideas away from the desk | A second capture point (a Claude project, or a notes file the messenger imports) |
| The model's copy of your words in Raw differs from what you typed | A prompt hook that stores the text itself, the way simpleIDE's capture-request does |
| You paste the same message into the system by hand many times a week | A hand-off command that starts the task directly (`sx task start` once simpleIDE Stage 4 adds it) |
| Ideas start depending on each other | A `related:` line in the front matter |
| A second system needs messages | A new format in `message-formats.md`; nothing else changes |

---

## 10. Worker brief for Phase 1, ready to paste

```text
Build the idea-messenger skill. No script, no tests, no hooks.

Repository: /Users/shurley/Documents/AgentNexus
Read first: messenger/PLAN.md, all of it. Sections 3 to 7 are the specification.

GOAL
A skill that captures an idea to a markdown file, interviews the user to
flesh it out, and writes a message for a simpleIDE main session.

DO
- messenger/skill/idea-messenger/SKILL.md: frontmatter with name and a
  description of 400 characters or fewer; the command table; capture rules;
  when to load each reference; the stop rules.
- messenger/skill/idea-messenger/references/interview.md: section 4.2.
- messenger/skill/idea-messenger/references/message-formats.md: section 6.
- messenger/ideas/INDEX.md with an empty table.
- messenger/README.md: install steps and the commands, under 60 lines.

DO NOT TOUCH
- Anything outside messenger/. In particular simpleIDE/, AGENTS.md, and
  the .claude, .cursor, .codex and .github folders.
- Do not install the skill. Do not add a .gitignore entry; say in your
  return that one is needed.
- Do not git add, commit, stash or reset. The repo has other uncommitted work.

DONE WHEN
- SKILL.md is under 3,072 bytes; each reference under 2,048 bytes.
- Every rule in sections 4.1 to 4.3 appears in exactly one of the three files.
- The idea file template in section 3 appears once, in SKILL.md.
- No file contains instructions to plan, code or dispatch work.

STOP AND REPORT if a rule in the plan contradicts another.

RETURN: files created with byte counts, and anything in the plan that was
unclear enough that you had to choose.
```

---

## 11. Risks

| Risk | Effect | Response |
|---|---|---|
| It feels like an interrogation | You stop using it | Guesses on every question, a hard limit, "enough" always works, capture asks nothing |
| It invents requirements | The system builds something you did not ask for | Tags on every requirement; Suggestions kept apart; you approve each message |
| It becomes the next build loop | More building, less use, simpleIDE pilot slips | Phase 1 is half a day with no code. The script waits for evidence |
| It starts doing the work | Unchecked work outside the system | The skill says where it ends; the worker brief checks no such instruction exists |
| Duplicates the planner | Two rounds of questions on LARGE tasks | Expected to shrink the planner's questions, not replace them. Measured in section 8 |
| AgentNexus hooks block writes to idea files | Capture fails in this checkout on some hosts | User-level install, first trial on Claude Code. Do not loosen the hooks for this |
| Confusion with `research-messenger` | Wrong agent invoked | Different name; README says so in its first lines |

---

## 12. Worked example: the request that started this

**Raw** (as typed, 14 November):

> I want to make another agent to be my messenger to better formulate my ideas it keeps the ideas and will ask questions to flesh them out and then I have a message to give a better idea to my full system.

**What `shape` would have asked**, each with its guess:

1. "The full system means a simpleIDE session for now, with AgentNexus and Mark 2 possibly later. Right?"
2. "You will use it at the desk inside Claude Code, Codex or Cursor, not from your phone. Right?"
3. "One bank of ideas across all your projects, not a separate one in each. Right?"
4. "It stops once you have the message. It does not start the work for you. Right?"
5. "How would you tell it is working? My guess: the system stops asking you to clarify, and you stop redoing work because it misread you."

**The message that would come out** is this plan's sections 1 and 2 squeezed into the 6.1 format, with answers 1 to 4 tagged `[assumed]` because nobody asked you. That is what section 2 is for.

---

## 13. Tracking

- [ ] Phase 0: D1 to D7 decided
- [ ] Phase 1: skill, references, README, installed on first host, acceptance list passed
- [ ] Phase 2: 10 messages sent with outcomes
- [ ] Phase 3: `msg.py`, only if triggered
- [ ] Phase 4: decision rules applied, changes written here
