# Implementation prompt — Mark 2 gap 1

Copy the following prompt into the coding model's chat. It references the complete local plan, so the model does not need this evaluation conversation or the whole roadmap.

```text
Implement the confirmed unsupported-completion defect in:
/Users/shurley/Documents/AgentNexus/mark2test

This is repository maintenance. I authorize implementing and testing the
concrete design in these two files:
/Users/shurley/Documents/AgentNexus/docs/superpowers/plans/2026-11-08-mark2-gap1-evaluation.md
/Users/shurley/Documents/AgentNexus/docs/superpowers/plans/2026-11-08-mark2-gap1-implementation.md

Also integrate the additional worker's reconciled requirements from:
/Users/shurley/Documents/AgentNexus/docs/superpowers/plans/2026-11-08-mark2-compact-integration-supplement.md

Read these once. Resume the first unchecked task in the existing 26-task
plan; preserve checked-off work and other workers' edits. After the base
writer finishes, execute supplement S1–S8 in order using one writer and
no subagents. Use the executing-plans skill inline if available.
The design is selected; do not reopen brainstorming or ask me to approve
it again. Continue through the base batches and supplement unless a concrete blocker
prevents safe progress. Follow platform permission requirements normally.

The defect was reproduced with real local checks in disposable projects:
- WRONG text reached ACCEPTED via default print('OK') plus generated PASS.
- A function returning 999 instead of 5 reached ACCEPTED via py_compile.
- Simulated controller completion was labeled accepted and certified.
- auto_align=False correctly stopped at AWAITING_ALIGNMENT.

Implement exactly this behavior:
1. Require explicit criterion-specific checks, methods and observations.
   No invented default commands, methods, oracle claims, or control results.
   Missing evidence preserves the task and returns NEEDS_VERIFICATION
   before authorization, provider inference or writes.
2. Add the compact-verification/v1 input and --verification-file.
   Bind only runtime-owned method fields; preserve supplied semantics.
3. Admit criterion evidence only through the plan's bounded policy:
   independent file equality/hash/absence observations or recognized
   pytest/unittest execution with real counts. Syntax and smoke checks
   remain diagnostic. Counts still require review for semantic relevance.
4. Add current-packet alignment/v2 with explicit per-criterion rationale,
   source citations, relevant receipts and passed observation indexes.
   Generated templates are BLOCKED. auto_align never creates a PASS.
5. Enforce this again at accept(), preserving all existing authority,
   independent review, snapshot, failure retention and uncertainty gates.
6. Only ACCEPTED sets accepted=true. SIMULATED is a separate terminal
   outcome, accepted=false, with no certification wording.
7. Add wrong-implementation negative tests, corrected positives, actual
   CLI subprocess tests, fixture migrations and the specified docs.
8. Verify existing R06 decision/exclusion serialization tests rather than
   rebuilding that repair. Close R07's remaining 4,096/8,192 reserve and
   changed-payload mismatch using the existing measurement API and the
   supplement's shared prepared transport representation.
9. Extend the six existing compact-controller scenarios. One logical
   worker assignment may need two provider turns. Preserve real API names,
   COMPLETE work-item status, ROUTE_CONTEXT errors, and existing usage fields.

Scope and precautions:
- Edit only files named in the plan/supplement under mark2test, plus plan
  progress and evidence. Preserve unrelated edits. Do not edit mark 2,
  installed runtimes, existing task stores, shared bridge, CI or other gaps
  beyond the explicitly scoped R06/R07 integration.
- Do not use live/paid providers, qualify models, publish, or deploy.
- Do not weaken tests, expected results, review gates or resource integrity.
- Keep original installations/historical reports intact. New runtime
  acceptance requires v2 alignment; historical terminal reports stay readable.
- Do not claim that a schema/rationale proves honest review. Do not claim
  a negative control ran unless an actual retained receipt establishes it.
- Token estimates are not exact token counts. The existing reviewer forecast
  remains advisory; actual reviewer payloads require final admission.
- Task-ID-only interruption recovery remains gap 2; do not claim that
  explicit-checkpoint/config continuation proves it works automatically.

Work efficiently:
- Read only the current task's files and relevant tests after initial plan
  reading. Do not repeatedly scan the repository or redo the audit.
- Write the specified regression before its repair and record the intended
  red result. Run focused tests between changes, broad tests at closeout.
- After source/schema changes, regenerate resources with the existing
  scripts/generate_projections.py; never patch hashes manually.
- Use /Users/shurley/Documents/AgentNexus/.venv/bin/python, assert the
  imported mark2 path, and freeze a final source snapshot for broad tests.
- The audit had 70 passes and one sandbox dispatch-lock failure; that one
  passed with the needed access. Use isolated fake-provider lock fixtures.
  Do not interpret a sandbox/private-state error as a semantic test failure.
- Update checkboxes after each task. If the inspected code differs from
  the audit, reconcile the smallest relevant difference; do not overwrite
  concurrent work or invent a different design.
- If blocked, report the exact task, command, error and preserved state.
  Never substitute a weaker acceptance rule to finish.

Finish with changed files, red-to-green regression evidence, exact test
counts, source/resource/runtime hashes, compatibility limits and any
remaining failures. Do not say gap 1 is fixed until all nine release
conditions in the plan hold. Report supplement S1–S8 and remaining gap 2
limitations separately; do not convert gap 1 completion into a claim of
complete daily-workflow readiness. No commit/push or new PR is requested.
```

For interrupted execution, reuse the same prompt with this final sentence:

```text
Continue from the first unchecked task; inspect the saved progress and
current file hashes before acting, and do not restart completed batches.
```
