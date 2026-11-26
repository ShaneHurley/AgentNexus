# Q3-C-REJECTION-MATRIX revision 1

Reviewer verdict: `REVISE`.

Additional owned path:
- `mark 2/tests/test_orchestration.py`, limited to replacing its legacy manually injected selected task fixture with the accepted authoritative selected start/approval path required by the new invariant.

Required corrections:
1. `require_plan_inputs` must validate the current exact `input-approval/v1` artifact and lineage for every selected plan submission and authorization.
2. Add real transition tests for missing, corrupt, and stale approvals. At least one must remove approval only after valid plan submission and prove `authorize` rejects without a grant or task/budget/epoch change.
3. Revert the nonessential `selection()` error normalization and retain the existing `ARTIFACT_MISSING` error for a missing declaration artifact.
4. Preserve all original Q3-C packet invariants and checks. Do not broaden production or test ownership further.
