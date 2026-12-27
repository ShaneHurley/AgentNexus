# Plan (mark3.plan/1)

`.mark3/tasks/<id>/plan.json`: `schema`, `task_id`, `route` (solo|scouted|team), `question` ("" when nothing is open),
`checks[]` each `{id, command, files[{path,content}], expect_fail, kind}` and `briefs[]` (mark3.brief/1 objects).
`kind` is `new-behaviour` (must fail on the base commit and print `expect_fail`) or `refactor` (must pass before and after).
`mark3 plan check <id>` refuses: BROKEN checks (exit 2), NON-DISCRIMINATING, WRONG-REASON, unknown check ids, overlapping writes.
Team route only when write lists are disjoint.
