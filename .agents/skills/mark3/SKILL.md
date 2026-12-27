---
name: mark3
description: Finish a coding, debugging, design or review task with checks that prove it, spending as little as possible (ideMark2). Use when the person types /mark3 or asks for Mark 3 or ideMark2.
---
# Mark 3 (ideMark2)

Run `mark3 start --host <this host> "<request>"` first. It prints the task id, the parts C1..Cn and a size. Options in the request: `save` (read only what is needed), `ask` (show the plan and wait), `--small/--medium/--large` (your size wins). No option may drop part of the request or skip a check.

**SMALL:** work alone in this session.
1. If `.mark3/handoff.md` is about this task, continue from it. Read the code involved and search for everything that calls it.
2. Plan in 5 lines or fewer.
3. Write or find a check for each C item and run it before editing. New behaviour must fail first, for the right reason. A refactor uses checks that pass before and after.
4. Make the smallest complete change. Never weaken a check.
5. Run the checks and the area's existing tests. Same problem after two fixes: stop and show the evidence.

**MEDIUM or LARGE:**
1. Scout: run `mark3 scout <id>`. If that cannot launch here, start the `mark3-scout` agent with "Read .mark3/tasks/<id>/scout-brief.json and follow it", then save its reply with `mark3 map save <id>`.
2. Run `mark3 map verify <id>`. Trust only items it marks OK. Treat DRIFT, MISSED and open questions as unknown: check them yourself or ask.
3. Write `.mark3/tasks/<id>/plan.json` (schema in references/plan.md). Briefs follow references/brief.md exactly.
4. Run `mark3 plan check <id>`. Fix what it refuses. Show the person the plan unless the mode is Full Autopilot.
5. For each ready brief: do it yourself, start `mark3-worker` with "Read .mark3/tasks/<id>/briefs/<b>.json and follow it", or run `mark3 dispatch <brief file> --host <other tool>` to use another model family. Never relay a launch through another agent.
6. Run `mark3 witness <id>`. Its verdict decides, not any worker's claim. BROKEN means a check cannot run: stop and tell the person, never retry. Send MEDIUM and LARGE diffs to a different model family for review.

**Design or review tasks:** change no files; answer each C item with file and line.

**Always:** keep `.mark3/handoff.md` under 40 lines and current (no secrets). Never edit `acceptance/`, `.mark3/` or a check's files. Do not commit, push, or run git restore, reset, stash or clean unless asked. Finish with each C item marked done, not done or not verified, with its proof. Never call it complete while a C item is open.
