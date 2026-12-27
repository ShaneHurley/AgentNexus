# Lean session L1 · contracts and validator

Plan: `docs/plans/lean-orchestrator-plan.md`, section "Contracts" (master doc: https://claude.ai/artifact/JibfURsEUCdJu7f8P2kzUE).
L1 needs no host and no model call. It can run before L0 finishes.

```text
THIS SESSION: L1 - contracts and validator. At most 400 added lines including tests. One commit, explicit paths.
READ FIRST: AGENTS.md; docs/plans/lean-orchestrator-plan.md (Contracts; Component specs, "Modules and line budgets").
FILES (new):
  schemas/mark3.brief.v1.json, schemas/mark3.result.v1.json, schemas/mark3.scoutmap.v1.json,
  schemas/mark3.plan.v1.json, schemas/mark3.receipt.v1.json            (JSON Schema draft 2020-12, additionalProperties false)
  agents/ide/scripts/mark3lib/__init__.py, agents/ide/scripts/mark3lib/schemas.py   (<= 220 lines, standard library only)
  agents/ide/tests/test_mark3_schemas.py
  agents/ide/tests/fixtures/mark3/  (one valid example per schema, copied from the plan; one invalid brief per rule)
FILES (edit): agents/ide/scripts/mark3  - add only the subcommand `mark3 brief validate <file>` (<= 15 lines), which
  prints "ok" and exits 0, or prints each problem on its own line and exits 1.
DO:
- Write the tests first and show they fail on the current tree. That run is the negative control.
- schemas.py: validate(kind, obj) -> list of problems (empty means valid). Hand-written checks for types, required
  fields, enums and additionalProperties; no jsonschema dependency. The .json schema files document the same shape.
- Brief rules, each with one failing fixture and one test that names the rule:
  1 FILES.write is a subset of FILES.read and matches no DO_NOT_TOUCH glob (fnmatch, "**" spans folders)
  2 DONE_WHEN holds only "check:<id>" entries (existence of the ids is checked later, in plan check)
  3 DO is one paragraph of at most 120 words
  4 budget.tokens <= size cap: SMALL 25000, MEDIUM 120000, LARGE 250000
  5 within a plan, two briefs with overlapping FILES.write must name each other in needs   (validate_plan)
  6 needs forms no cycle                                                                   (validate_plan)
  7 role scout or reviewer requires FILES.write == []
- Receipt: token fields may be integer or null; a test proves 0 is never substituted for null.
- Result: status in done, blocked, stopped; every claim has a non-empty proof command.
DO NOT TOUCH: agents/ide/scripts/mark3_queue.py, simpleIDE/, agents/coding/, mark 2/, any existing test.
DONE WHEN: python3.12 -B -m unittest agents/ide/tests/test_mark3_schemas.py -v passes;
  python3.12 -B -m unittest discover -s agents/ide/tests -p 'test_mark3*.py' -v passes with the old count plus the new tests;
  `agents/ide/scripts/mark3 brief validate agents/ide/tests/fixtures/mark3/brief-valid.json` prints ok and exits 0.
  Fail control: a brief whose FILES.write is ["acceptance/x.py"] is accepted on the current tree and refused after.
STOP IF: the budget is reached, an existing assertion must change, or the same failure survives two fixes.
RETURN: changed files, test counts before and after, the failing-first output, anything unexpected.
```

After the commit, run the Claude review command from the plan's "Build plan" section with `L<n>` set to `L1`.
