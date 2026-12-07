---
name: mark3
description: Finish one coding, debugging, design or review task in this session, with checks that prove it. Use when the person types /mark3 or asks for Mark 3.
---
# Mark 3

Work in this one session. Do not start subagents or other engines unless the person asks.

**Options in the request**
- `save`: read only what the task needs and keep replies short.
- `fast`: run independent checks at the same time.
- `ask`: show the plan and wait before editing.
- Default: make routine choices yourself. Ask only if the answer changes the result, or the step deletes data, spends money, or touches anything outside this project.
- No option may drop part of the request or skip a check.

**Steps**
1. List every part of the request as C1, C2 and so on, in the person's own words.
2. If `.mark3/handoff.md` exists and is about this task, continue from it.
3. Read the code involved and search for everything that calls it.
4. Give a plan of 5 lines or fewer.
5. Write or find a check for each C item. Run them before editing.
   - New behavior must fail first, for the right reason.
   - If it already passes, confirm the check can fail, then say nothing needs changing.
   - A refactor uses checks that pass both before and after.
6. Make the smallest complete change. Never weaken a check to make it pass. If a check is wrong, explain why before changing it.
7. Run the checks again, plus the existing tests for that area.
8. If the same problem survives two fixes, stop and show the evidence.

**Design or review tasks:** change no files. Answer every C item, with the file and line or source behind it.

**Big tasks:** finish one usable piece at a time. Quota can run out without warning, so for anything bigger than a one-file fix, write `.mark3/handoff.md` before the first edit and update it after the checks fail, after each change and after the checks pass. Keep it under 40 lines, with no passwords or keys. Include the request, C items done and not done, files changed, check commands and results, and the next step.

**Finish with:** each C item marked done, not done or not verified, with its proof. Then list the files changed and any risk. Never call it complete while a C item is open.

Keep the person's existing edits. Do not commit, push, or run git restore, reset, stash or clean unless asked.
