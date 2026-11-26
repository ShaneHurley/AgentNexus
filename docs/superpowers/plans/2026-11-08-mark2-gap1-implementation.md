# Mark 2 evidence-backed acceptance implementation plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use `superpowers:executing-plans` to implement this plan inline, task by task. Use one writer and no subagents for this handoff. Checkbox steps track completion.

**Goal:** Prevent weak checks, generated intent judgments, and simulation from producing unsupported acceptance.

**Architecture:** Keep the existing authorization, gateway receipts, snapshot checks, orchestration, and independent-review gates. Add conservative criterion-evidence admission and a separately authored `alignment/v2` bound to current runtime evidence. The controller prepares inputs/drafts; only final acceptance decides success.

**Tech stack:** Python 3.10+, existing jsonschema and pytest, SQLite/artifact Store; no new dependency or inference service.

**Spec:** [evaluation and design](2026-11-08-mark2-gap1-evaluation.md). Read it once before implementation.

**Additional-worker integration:** [compact integration supplement](2026-11-08-mark2-compact-integration-supplement.md) reconciles the supplied R06/R07/controller guide with current source. Preserve Tasks 1–26 and their existing progress. Its S1–S8 tasks verify already-written semantic-context work, repair final-request admission, and extend the existing demonstration tests after the overlapping writer finishes. Gap 1 and the combined compact workflow have separate completion gates.

## Global constraints

- Repository root: `/Users/shurley/Documents/AgentNexus`; implementation root: `mark2test/`.
- Edit only the files named below under `mark2test/`, plus the explicit additional file allowlist in the linked integration supplement when executing S1–S8. Update plan progress and append validation evidence under `docs/superpowers/plans/evidence/2026-11-08-mark2-gap1/` as needed.
- Preserve all unrelated/concurrent edits. `mark2test/` was untracked at audit time; a Git commit ID alone does not identify its bytes.
- No changes to `mark 2/`, installed distributions, existing `.mark2` task stores, shared bridge, launchers, provider settings, or CI. The supplement adds only bounded R06/R07 source work (including roadmap gap 3); other roadmap gaps, especially task-ID-only continuation in gap 2, remain separate.
- No paid/live inference, provider qualification, destructive cleanup, branch integration, or publication.
- Never bypass `validate_resources`, monkeypatch acceptance to pass, edit persisted receipts, or relabel simulated providers as real.
- Missing evidence blocks acceptance. Do not weaken a criterion, expected value, assertion, review requirement, or failure-retention rule to pass tests.
- Existing terminal reports remain readable and immutable. New acceptance requires v2 alignment; an old installation remains responsible for its pinned historical tasks.
- A schema, a count of tests, or a nonempty rationale does not prove semantic correctness. Preserve the explicit host-review trust boundary.
- `counterexample_or_negative_control` describes a planned challenge. It never proves the challenge ran.

## Locked design choices

### Evidence policy

Add these functions to `src/mark2/verification.py` (all paths below are relative to `mark2test/`):

```python
def command_kind(argv: list[str]) -> str:
    """Return syntax, tests, or other; recognize only documented exact forms."""

def qualifying_observation_indexes(check: dict) -> list[int]:
    """Indexes of observations that may support a criterion; no pass inference."""

def evidence_kind(check: dict) -> str:
    """Return syntax, criterion, or smoke for reporting and coverage."""
```

Recognition rules are intentionally bounded:

- Recognize Python executable basenames matching `python(?:[0-9]+(?:\.[0-9]+)*)?`.
- Permit only `-B`, `-I`, `-s`, `-S`, `-E`, `-u` before `-m`. Module `py_compile`/`compileall` means `syntax`; module `pytest`/`unittest` means `tests`.
- Executable basename exactly `pytest` or `py.test` means `tests`.
- Everything else means `other`. Never use substring matching against the entire command or inspect arbitrary code with a model.
- For `syntax`, qualifying indexes are always empty. This policy intentionally requires a separate behavioral/exact-data check even if someone adds extra expectations to a compile command.
- Otherwise, `file_equals`, new `file_sha256`, and `file_absent` qualify as runtime observations; `test_count_min` qualifies only for recognized `tests` commands.
- `stdout_contains`, `stderr_absent`, and exit status never independently qualify. A no-op command accompanied by a real runtime `file_equals` observation is valid exact-data verification; the observation, not the command, is the oracle.
- `evidence_kind` is `syntax` for syntax commands, `criterion` when indexes are nonempty, otherwise `smoke`.
- Even qualifying observations need explicit methods and substantive alignment. Recognized test execution is not proof of test relevance.

Both `planning.validate_plan` and final acceptance require at least one qualifying check for **each** criterion through `check.method_refs -> method.criterion_id`. Supplemental syntax/smoke checks remain allowed if qualifying coverage exists; they still must pass when declared required. Never add their receipts to criterion evidence.

`file_sha256` uses an existing normalized relative `path` and `value='sha256:' + 64 lowercase hex digits`; `observe` compares it with `digest(path.read_bytes())`. Missing files produce a failed observation. Path confinement and source-mutation protections remain in force. Extend the seven embedded check schemas listed in Task 3 together; resource pins prevent older installations silently accepting this extension.

### Compact verification input

Create packaged `schemas/compact-verification.v1.json` with exactly:

```text
schema: const compact-verification/v1
checks: nonempty array copied from change-plan/v2 checks schema
methods: nonempty array of verification-method/v1 fields EXCEPT
         schema, snapshot_ref, result_receipt_refs
additionalProperties: false on all new objects
```

Keep all existing bounds/closed nested definitions. The host supplies meaning, oracle reference/hash, negative-control description, and criterion mapping. The controller only adds `schema='verification-method/v1'`, `snapshot_ref=started['base_snapshot']`, `result_receipt_refs=[]`. It does not infer any semantic field.

Add `verification: dict | None = None` to `run` and `make_compact_plan`, and `--verification-file` to CLI Run. Reject mixing this bundle with `checks`, `methods`, `check_command`, or `expectations`. Existing Python `checks` plus fully bound `methods` remain supported after validation. Keep `--check-command` parseable for compatibility, but a command alone yields missing-verification guidance. For the legacy Python shorthand, require explicit expectations and exactly one method with ID `V-01`; do not generate that method. Multi-criterion users supply the bundle/full checks.

Missing checks, methods, expectations, or qualifying criterion coverage returns `status=stage=NEEDS_VERIFICATION`, `completion_state.accepted=false`, exact `missing_verification` entries, and the preserved task ID. Persisted task state remains `READY`; this is a presentation state, not a database migration. Do not authorize, invoke a provider, apply patches, or generate a default plan. To complete that preserved task, use existing `plan --file` and `authorize`, then Continue; do not promise that Continue can bind a new unbound bundle in this patch.

### Alignment contract and packet

Create `src/mark2/alignment.py` with:

```python
def alignment_packet(store, task_id: str, *, allow_expired: bool = False) -> dict: ...
def alignment_template(store, task_id: str, *, allow_expired: bool = False) -> dict: ...
def validate_alignment(store, task_id: str, judgment: dict,
                       evidence: dict[str, list[str]], *,
                       allow_expired: bool = False) -> dict: ...
```

These signatures describe new functions to implement, not existing APIs. Reuse `review.review_packet(..., max_bytes=192000, allow_expired=...)` to obtain actual diff, policy-permitted sources, methods, input scope, and current check observations. Do not call a reviewer, change `review.py`, or relax its normal 48,000-byte review limit. Add `purpose='intent_alignment'`, project/task ID, original request/hash, interpretation, steering version, cancellation epoch, and criterion-specific eligible receipt/observation mappings. Do **not** add wall time, task revision, remaining budget, authorization expiry, or random IDs to the packet: pure rereads and delayed closeout must remain stable. Immutable receipt IDs/timestamps already in the reused review packet remain unchanged. Preserve the existing packet's plan hash and snapshot. Hash and retain the final bounded packet with `Store.artifact`; return `{'packet': packet, 'packet_ref': ref}`. Check the final serialized size against 192,000 bytes; fail `ALIGNMENT_CONTEXT_OVERFLOW` without truncating decisive evidence. Translate only review-packet size failures to this alignment error; preserve policy/source failures. Draft-generation callers derive `allow_expired` from the same existing grant/closeout policy predicate used by acceptance, so delayed closeout still works without permitting expired execution.

Packaged `alignment/v2` is a closed object with these required fields:

```text
schema: alignment/v2
packet_ref: sha256 reference
original_request_hash: sha256 reference
steering_version: nonnegative bounded integer
verdict: PASS | PARTIAL | BLOCKED
unresolved_issues: unique array of strings, max 128, each 1..4000 characters
criterion_results: array, 1..128 entries, each exactly:
  id: 1..100 characters
  status: satisfied | blocked | deferred
  evidence: array, 0..128 entries, each exactly:
    receipt_ref: sha256 reference
    observation_indexes: unique array of integers, 1..128 items, each 0..127
  rationale: null or string 1..4000 characters
  source_refs: unique array of sha256 refs, 0..128
  limitations: unique array of strings, 0..128, each 1..4000 characters
```

Runtime validation, beyond JSON Schema:

1. Reject v1 for new acceptance with `ALIGNMENT_VERSION_REQUIRED`; leave the old schema available to read historical data.
2. Resolve `packet_ref` from immutable storage and compare it byte-for-byte to the freshly rebuilt packet. Also verify request hash and steering version.
3. Require exactly one result per current criterion: compare both IDs and lengths, and reject duplicate IDs/duplicate receipt entries, including entries with different other fields.
4. PASS requires all statuses satisfied, no unresolved issues, nonblank rationale, at least one allowed current source/diff citation, and at least one evidence entry per criterion.
5. Every receipt must belong to that criterion's eligible final evidence. Every cited observation index must exist, qualify under the check definition, and have `passed is True`. A stderr-only index cannot certify a criterion even if another observation in that check is meaningful.
6. Source citations may use only the actual packet's `diff_ref` and `source_refs`; never trust a model-supplied allowed list. For deleted files, the actual diff is valid source evidence.
7. PARTIAL/BLOCKED and drafts never authorize acceptance. Missing, stale, unrelated, malformed, or failed evidence raises a specific alignment error.
8. Retain the validated judgment and packet references in the final acceptance report. New reports use `gate_version='mark2-acceptance/v3'`; authorization expiry behavior continues to depend on the grant, not this display version.

`alignment_template` supplies BLOCKED, one blocked row per criterion, empty evidence/source refs, null rationale, empty limitations, and `unresolved_issues=['A separate intent assessment is required.']`. The packet carries candidate evidence; the template never labels it sufficient. `create_alignment(..., verdict='BLOCKED')` becomes a compatibility wrapper; explicitly requesting PASS/PARTIAL raises `ALIGNMENT_JUDGMENT_REQUIRED`.

`auto_align=True` now only exposes the packet/draft at `AWAITING_ALIGNMENT`; it never invokes `accept` with a generated judgment. The existing explicit `alignment` argument remains usable. If both are supplied, use the explicit judgment and never replace it.

### Completion output

```python
completion_state['accepted'] = (status == 'ACCEPTED')
completion_state['simulated'] = (status == 'SIMULATED')
```

ACCEPTED action: `Task accepted; inspect the recorded evidence and limitations.`
SIMULATED action: `Simulation finished; no real-task acceptance is claimed.`
Preserve reports for both statuses. Add a simulation limitation to new SIMULATED reports; keep `provider_live_certified=False`. Do not add terminal historical records to accepted history or change the stored status vocabulary.

## Test/command discipline

Run commands from `mark2test/` using `/Users/shurley/Documents/AgentNexus/.venv/bin/python`. After **each runtime/schema edit**, regenerate the local source manifest before running tests:

```sh
PYTHONDONTWRITEBYTECODE=1 ../.venv/bin/python scripts/generate_projections.py
PYTHONDONTWRITEBYTECODE=1 ../.venv/bin/python -m pytest -q -p no:cacheprovider --lane offline --tb=short tests/test_verification_strength.py
```

Replace the last test path with the task's named test file or exact node. Do not rerun the entire suite after every small edit. A red test must fail on the intended assertion, not because of stale integrity hashes, a missing import, or unavailable private dispatch state. Keep tests under the selected root; assert `mark2.__file__` before broad runs. The audit used a frozen copy; freeze a new copy for final verification rather than borrowing its hash.

## Ordered tasks

### Task 1 — Capture a baseline and add reusable test inputs

**Files:** create `tests/gap1_helpers.py`; read `tests/conftest.py`, `tests/test_compact_controller.py`, `scripts/source_tree_hash.py`.

- [x] Record source hash and current status; make a disposable copy for baseline execution.
- [x] Run existing compact-controller/runtime tests and record exact results. Do not repair unrelated baseline failures.
- [x] Add `exact_bundle(path='value.txt', expected='new\n', criterion_id='AC-01')` returning the compact bundle described above. Use `C-01`, `V-01`, an exact `file_equals` expectation, explicit requirement-derived method fields, and command `[sys.executable, '-B', '-c', 'pass']`.
- [x] Method oracle: `kind='user_requirement'`, `ref='task:'+criterion_id`, hash `digest(expected.encode())`; description says mismatched contents fail, without claiming a control ran.
- [x] Add `assert_no_execution(store, task_id)`: assert no authorizations, tool receipts, or provider invocations exist for the task.

**Gate:** helper import compiles; schema validation is tested in Task 6 after that schema exists. No product changes here.

### Task 2 — Capture the actual false-success regressions before changing behavior

**Files:** create `tests/test_completion_claims.py`; read the saved `reproduce_gap1.py` audit artifact.

- [x] Port the two manual audit cases using existing `project`, `Runtime`, `Gateway`, `make_compact_plan`, `create_alignment`, and `accept`; assert that wrong text/wrong arithmetic cannot reach ACCEPTED.
- [x] Port the public simulated-worker case; assert `accepted is False` and no certified wording.
- [x] Keep a control with `auto_align=False` asserting `AWAITING_ALIGNMENT` and false acceptance.
- [x] Run this file on unchanged runtime, record the expected failures, then keep these tests while implementing the repair. Once no verification is admitted, assert the precise early rejection as well as no acceptance.

```python
# The vulnerable public path currently fails these two assertions.
assert result['completion_state']['accepted'] is False
assert 'certified' not in result['next_action'].lower()
```

### Task 3 — Add independently observed file-hash checks

**Files:** `src/mark2/verification.py`, `src/mark2/planning.py`; create `tests/test_verification_strength.py`; modify schemas `change-plan.v2.json`, `change-plan.v3.json`, `worker-task.v1.json`, `worker-task.v2.json`, `worker-task.v3.json`, `worker-task.v4.json`, `worker-task.v5.json` under `src/mark2/resources/schemas/`.

- [x] Add `file_sha256` to all seven embedded expectation-kind enums; do not delete any existing enum member or change bounds.
- [x] Extend `observe` with actual confined file-byte hashing, not a stdout hash comparison.
- [x] Extend `validate_plan` path-expectation handling to include it and require `re.fullmatch(r'sha256:[a-f0-9]{64}', value)`.
- [x] Test correct bytes, wrong bytes, missing file, malformed hash, escaped path, and a check attempting to modify its own inputs.

```python
expectation = {'kind': 'file_sha256', 'path': 'value.txt', 'value': digest(b'new\n')}
# Actual observation must fail for b'WRONG\n', even if stdout prints the expected hash.
```

**Gate:** focused new observation cases and existing `test_runtime.py` schema/path cases pass.

### Task 4 — Separate diagnostic checks from criterion observations

**Files:** `src/mark2/verification.py`, `tests/test_verification_strength.py`.

- [x] Implement the three policy helpers exactly as specified above.
- [x] Cover Python module/flag forms, pytest executable, fake runner names, `python -c` printing `1 passed`, `py_compile`, `compileall`, and stderr/output-only checks.
- [x] Keep `observe` pass/fail calculation separate from evidence strength; a syntax check can truthfully pass without proving behavior.

```python
assert evidence_kind(compile_check) == 'syntax'
assert qualifying_observation_indexes(compile_check) == []
assert evidence_kind(print_ok_with_stderr_only) == 'smoke'
assert qualifying_observation_indexes(exact_file_check) == [0]
```

**Gate:** classifications depend on exact argv/expectations, never criterion keywords or worker assertions.

### Task 5 — Require meaningful structural coverage before plan admission

**Files:** `src/mark2/planning.py`, `tests/test_verification_strength.py`, relevant early-rejection assertions in `tests/test_runtime.py`.

- [x] After existing identity/method-reference validation, derive qualifying criterion IDs from qualifying checks.
- [x] Require equality with all criterion IDs; raise `VERIFICATION_REQUIRED` with sorted missing criterion IDs in error details.
- [x] Require `file_equals`/`file_sha256` paths in `check.required_inputs`. Require `file_absent` paths in `plan.scope`, covered by its baseline/current inventory, but **not** in `required_inputs`: `workers.base.materialize` intentionally rejects missing required inputs. Preserve confinement/project-policy checks and the deletion-only test.
- [x] Test syntax-only, smoke-only, one of two criteria missing, unknown methods, duplicates, and syntax plus an actual qualifying check.
- [x] Update old weak-only rejection cases to expect plan rejection where that is now the correct earlier boundary; retain separate runtime empty/failed/source-mutation cases using admissible checks.

```python
covered = {methods[mid]['criterion_id'] for c in checks.values()
           if qualifying_observation_indexes(c) for mid in c['method_refs']}
require(covered == set(criteria), 'VERIFICATION_REQUIRED',
        'Each criterion needs observable verification',
        missing_criteria=sorted(set(criteria) - covered))
```

### Task 6 — Define the small unbound verification bundle

**Files:** create `src/mark2/resources/schemas/compact-verification.v1.json`; create `tests/test_compact_verification.py`; use `tests/gap1_helpers.py`.

- [x] Build the schema by copying the existing check schema and method schema with only the three runtime-owned fields removed; use closed nested objects and nonempty arrays.
- [x] Validate `exact_bundle()` with `contracts.validate(bundle, 'compact-verification/v1')`.
- [x] Reject extra task IDs, snapshots, schema fields inside method templates, receipt refs, unknown keys, and missing oracle/observation/counterexample descriptions.
- [x] Regenerate assets and check that the new schema is packaged and hash-verified.

**Gate:** callers can provide verification without predicting task IDs or baseline hashes.

### Task 7 — Remove invented checks and method claims from plan construction

**Files:** `src/mark2/controller.py:make_compact_plan`; `tests/test_compact_verification.py`.

- [x] Add the `verification` keyword and enforce mutually exclusive input paths.
- [x] Deep-copy user-provided objects. Bind only the three runtime method fields for bundle methods.
- [x] Delete default `print('OK')`, automatic compilation, default stderr expectations, command-string method-kind guessing, first-criterion assignment, and fabricated negative-control text.
- [x] Missing legacy shorthand inputs raise `VERIFICATION_REQUIRED`; malformed/conflicting bundle inputs keep precise validation errors rather than being silently repaired.
- [x] Verify caller objects remain byte-for-byte unchanged and every explicit criterion mapping survives.

```python
methods = [{**m, 'schema': 'verification-method/v1',
            'snapshot_ref': base_snapshot, 'result_receipt_refs': []}
           for m in copy.deepcopy(verification['methods'])]
```

### Task 8 — Preserve an actionable task when verification is missing

**Files:** `src/mark2/controller.py:run,_format_result`; `tests/test_compact_verification.py`.

- [x] Start the task once, then catch only missing/insufficient-verification errors around compact-plan preparation/submission.
- [x] Return the prescribed presentation status, task ID, missing fields/criteria, and concrete `plan --file`/`authorize` recovery guidance before authorization.
- [x] Initialize `_format_result`'s `view` on the no-authorization path; it is currently only assigned in the authorized branch.
- [x] Add default empty `missing_verification` output for ordinary results; preserve all existing fields.
- [x] Assert the stored task remains READY and `assert_no_execution` holds even when authority/routes/provider_factory were supplied.

```python
assert result['status'] == result['stage'] == 'NEEDS_VERIFICATION'
assert store.task(result['task_id'])['status'] == 'READY'
assert result['completion_state']['accepted'] is False
assert result['missing_verification']
```

### Task 9 — Expose explicit verification through the real CLI

**Files:** `src/mark2/cli.py:parser,execute`; `tests/test_compact_verification.py`.

- [x] Add `run --verification-file PATH`; load JSON once and pass `verification=`.
- [x] Describe `--check-command` as legacy/incomplete without explicit verification metadata; keep it parseable.
- [x] Reject `--verification-file` combined with `--check-command` or `--plan-file` before a provider call.
- [x] Test parsed execution with a valid bundle, missing file/invalid JSON, no verification, and command-only invocation.

**Gate:** the CLI can prepare a legitimate plan; missing verification is visible without a traceback or false success.

### Task 10 — Remove fake intermediate checks from multi-file compact work

**Files:** `src/mark2/controller.py:make_compact_plan`; `tests/test_compact_verification.py`, `tests/test_compact_controller.py`.

- [x] Delete the `extra_checks` loop entirely.
- [x] Keep the existing serial file ownership/dependency chain. Assign no invented checks to intermediate items and all explicit supplied checks to the final item; global final verification still runs after all writes.
- [x] Do not choose intermediate checks by array position or duplicate the first check.
- [x] Test a two-file/two-criterion bundle: exactly the supplied checks/methods, W-1 checks empty, W-2 owns final checks, and only final-snapshot evidence can certify both criteria.

```python
item_checks = [] if i < len(paths) - 1 else [c['id'] for c in checks]
```

**Gate:** file existence/compilation is not synthesized as proof just to advance work items.

### Task 11 — Build shared criterion-specific receipt mappings

**Files:** `src/mark2/evidence.py`; create `tests/test_criterion_evidence.py`.

- [x] Add `criterion_evidence(store, task_id, body, plan) -> dict[str, list[dict]]`.
- [x] Consume `check_states`; only current passed states with a receipt and qualifying observations participate. Read the immutable receipt/details through Store.
- [x] Return each criterion's rows as `{'check_id': str, 'receipt_ref': str, 'observation_indexes': list[int]}`; retain only actually passed qualifying indexes. Include every criterion key, with an empty list when unsupported.
- [x] Map through explicit methods; never broadcast all receipts to all criteria. Sort output by criterion and check ID for stable hashing.
- [x] Test unrelated, stale, failed, probe-purpose, simulated, and syntax-only receipts; two different criteria must receive only their own receipts unless an explicit shared method mapping warrants sharing.

**Gate:** this helper is usable by alignment packets; final acceptance still performs its existing stricter final gate and compares against its independently checked receipts.

### Task 12 — Add the versioned substantive alignment schema

**Files:** create `src/mark2/resources/schemas/alignment.v2.json`; create `tests/test_alignment_evidence.py`.

- [x] Encode the contract above with closed objects, bounds, and null rationale permitted only structurally (semantic PASS checks come next).
- [x] Preserve `alignment.v1.json` unchanged for historical readers.
- [x] Validate a BLOCKED draft and an explicit PASS fixture; reject extra identities, invalid refs, unsupported statuses, and empty observation-index arrays.
- [x] Regenerate packaged resources before schema tests.

**Gate:** malformed judgments fail ingress; a schema-valid draft still cannot pass acceptance.

### Task 13 — Build bounded current-intent packets and blocked drafts

**Files:** create `src/mark2/alignment.py`; `tests/test_alignment_evidence.py`.

- [x] Implement `alignment_packet` and `alignment_template` as specified, reusing the policy-aware review packet and Task 11 mapping.
- [x] Include the original request plus steered interpretation, not merely criterion IDs or generated summaries.
- [x] Test stable packet hashes across rereads, updated hashes after relevant source/check/steering changes, selected-input scope, denied-source rejection, and 192,000-byte overflow.
- [x] Assert every generated template is BLOCKED with blocked criterion statuses and no populated semantic assessment.

```python
draft = alignment_template(store, task_id)
assert draft['verdict'] == 'BLOCKED'
assert all(r['status'] == 'blocked' and r['rationale'] is None
           for r in draft['criterion_results'])
```

### Task 14 — Reject stale, copied, incomplete, and unrelated alignments

**Files:** `src/mark2/alignment.py:validate_alignment`; `tests/test_alignment_evidence.py`.

- [x] Implement packet resolution/recomputation, request/steering binding, exact criterion coverage, and duplicate identity checks.
- [x] For every evidence entry, validate criterion membership, indexes, qualifying kind, and actual passed observations.
- [x] Require source/diff references to be in the runtime packet. Invalid source/index/receipt errors use `ALIGNMENT_EVIDENCE`; changed packet uses `ALIGNMENT_STALE`.
- [x] Test another task's packet, old plan/snapshot, changed epoch, wrong criterion receipt, index out of range, stderr-only index, and duplicated criterion IDs with differing payloads.

**Gate:** a handcrafted PASS cannot bypass mechanical evidence checks.

### Task 15 — Require an actual per-criterion assessment and record limitations

**Files:** `src/mark2/alignment.py:validate_alignment`; `tests/test_alignment_evidence.py`.

- [x] Require PASS/all satisfied/no unresolved issues, nonblank rationale, nonempty allowed source refs, and evidence for each criterion; fail `ALIGNMENT_FAILED` for unmet semantic fields.
- [x] Accept BLOCKED/PARTIAL as schema-valid inputs but never as acceptance; do not transform them into PASS.
- [x] Store only validated judgments for acceptance and return judgment/packet artifact refs to the caller.
- [x] Test null/whitespace rationale, source-free PASS, unresolved issues, PARTIAL/BLOCKED, and explicit two-criterion assessment.

**Trust note:** do not implement a string-length “quality score” or claim this proves honest human review. The host must actually compare the supplied sources, observations, and request.

### Task 16 — Enforce the new rule at final acceptance, including low-level entry points

**Files:** `src/mark2/acceptance.py:_accept`; `tests/test_completion_claims.py`, `tests/test_alignment_evidence.py`.

- [x] Keep all existing authority, receipt, work-item, snapshot, retained-failure, provider-provenance, and independent-review gates.
- [x] Continue requiring every declared check to pass; add to `evidence` only checks with qualifying observations. Assert complete criterion coverage again.
- [x] Replace the v1 alignment block with `validate_alignment(..., evidence, allow_expired=is_v2)`.
- [x] Save `alignment_ref`, `alignment_packet_ref`, and `verification_policy='criterion-observations/v1'`; emit new gate version v3.
- [x] Add the limitation: `Negative-control descriptions are planned challenges; execution is established only by retained experiment/check receipts.` Do not claim all controls were executed.
- [x] Keep the existing terminal `accept` early-return path unchanged so old immutable reports are not rewritten.

**Gate:** direct `accept`, CLI accept, Run, and Continue share the same final policy; old v1 PASS is rejected for new closeout.

### Task 17 — Remove automatic PASS from Run and Continue

**Files:** `src/mark2/controller.py:create_alignment,run,continue_task`; `tests/test_completion_claims.py`.

- [x] Replace `create_alignment` with the BLOCKED-only compatibility wrapper.
- [x] Remove both second `run_serial` calls that submit generated alignment.
- [x] At `AWAITING_ALIGNMENT`, expose `alignment_packet_ref` and `alignment_template` in result fields when auto-align is requested; preserve the actual stage/status.
- [x] Preserve supplied explicit v2 alignment and permit a later explicit Continue to close out without repeating completed provider work/checks.
- [x] Test Run and Continue, auto-align true/false, explicit alignment plus auto flag, and a repeated Continue with no new judgment.

**Gate:** generated artifacts never contain a PASS/satisfied claim; provider call counts do not grow during draft generation.

### Task 18 — Separate simulation from real acceptance everywhere this controller reports it

**Files:** `src/mark2/controller.py:_format_result`; `src/mark2/acceptance.py` report limitations; `tests/test_completion_claims.py`.

- [x] Apply the exact accepted/simulated booleans and distinct action strings in the locked design.
- [x] Annotate the compact result's existing check entries with `evidence_kind` from the frozen check definition (`syntax`, `smoke`, or `criterion`); do not rewrite immutable receipts or alter check pass/fail status. Load the approved plan when necessary rather than classifying command output.
- [x] Preserve terminal simulated reports, receipt inspection, and usage totals.
- [x] Add an explicit simulation limitation to new SIMULATED reports without changing real check observations or evidence tier.
- [x] Test ACCEPTED, SIMULATED, AWAITING_ALIGNMENT, NEEDS_VERIFICATION, and WAITING_APPROVAL presentation. Match `diagnostics.actionable_status.task_accepted` where applicable.

**Gate:** simulated completion stays terminal but can never set a real acceptance boolean.

### Task 19 — Provide a usable CLI path for preparing the alignment evidence

**Files:** `src/mark2/cli.py`; `tests/test_alignment_evidence.py` and create `tests/test_completion_cli.py`.

- [x] Add `alignment-packet --project PATH --task ID --json` to parser/dispatch, requiring a task ID.
- [x] Return the packet, its artifact reference, and the BLOCKED template. This creates content-addressed artifacts only, not task transitions, authorization, inference, or checks.
- [x] Update Run/Continue `--alignment-file` help to describe current-packet v2 judgments, and `--auto-align` help to say draft-only/deprecated.
- [x] Test the command using the actual CLI subprocess and verify read-only task/budget/provider state before/after.

**Gate:** a user/host can inspect the exact evidence and author the next alignment file without internal Python calls.

### Task 20 — Migrate existing test alignments without teaching production to auto-approve

**Files:** `tests/conftest.py`; call sites in `tests/test_runtime.py`, `test_orchestration.py`, `test_budgeting.py`, `test_history_context.py`, `test_selected_evidence_propagation.py`, `test_docker_acceptance.py`, `test_review_provenance.py`, `test_submission_provenance.py`, `test_delayed_closeout.py`, `test_durable_continuation.py`, `test_allowances.py`, `test_candidates.py`, `test_verification_handoff.py`, `test_qualification_lifetime.py` (all under `tests/`).

- [x] Change the fixture helper to `alignment(store, started, receipt)`, constructing an explicit v2 fixture judgment from a current packet. Keep this helper test-only.
- [x] Its rationale must name the fixture's known expected outcome and observation; bind source refs and only qualifying indexes. Do not import a production auto-PASS helper.
- [x] Update every named call site mechanically; inspect `rg -n 'alignment\(' tests` to catch concurrent additions before editing beyond this list.
- [x] Preserve intentional invalid/stale evidence cases: malformed evidence must still reach and fail the relevant gate rather than being silently corrected by the helper.
- [x] Update the delayed-closeout report-version assertion to v3; rerun expired-grant/delayed-closeout tests to prove no new inference, budget renewal, or execution is required.

**Gate:** existing authority/provenance/continuation tests keep their original behavioral purpose.

### Task 21 — Migrate legitimate fixture checks and smoke scripts

**Files:** `scripts/smoke_change.py`, `scripts/candidate_readiness_fixture.py`, `scripts/check_readiness_transport.py`; tests `test_smoke_behavior.py`, `test_readiness_fixture_v4.py` and schema-related expectations in `test_readiness_fixture_v2.py`/`test_readiness_fixture_v3.py` only if needed.

- [x] In both seed-check builders, retain the existing command but add one runtime `file_sha256` expectation per frozen file using its actual expected digest. Do not change any frozen oracle, case, or specification bytes.
- [x] In the two scripts that currently construct `alignment/v1` (`smoke_change.py`, `candidate_readiness_fixture.py`), construct explicit v2 judgments for their fixed known fixture criteria only. Cite actual observed checks and source/diff evidence; do not make a generic production approval factory.
- [x] Keep `smoke_change.py`'s real failing baseline receipt and subsequent passing behavior receipt; its output continues exposing both refs.
- [x] Keep transport-only seed checkpoint behavior in `check_readiness_transport.py`; do not introduce acceptance there.
- [x] Verify fixture script generation, schema checks, and offline smoke behavior. Do not run live candidate evaluation. Docker lanes require their real existing prerequisites.

**Gate:** large exact files are verified through runtime bytes, without loosening the 20,000-character file-equality value limit or altering frozen fixture data.

### Task 22 — Align diagnostics and role contracts with the new judgment

**Files:** `src/mark2/diagnostics.py`, `src/mark2/dispatch.py:ROLE_OUTPUT`, `src/mark2/orchestration.py:successful_submission`, `src/mark2/resources/roles/alignment-checker.md`, `tests/test_actionable_status.py`.

- [x] Change new alignment instructions/required artifacts to `alignment/v2`; add exact corrective messages for the new verification/alignment error codes.
- [x] Handle both `ALIGNMENT` and `AWAITING_ALIGNMENT` as requiring intent assessment in diagnostics.
- [x] Set alignment-checker output contract to v2 and update orchestration's recognized result schema. Do not add automatic alignment-checker dispatch or conflate it with independent code review.
- [x] In role instructions require comparison of actual request, diff, sources, and specific observations; explicitly state that checks alone do not establish intent satisfaction.
- [x] Test the diagnostic required artifact and generated command grammar.

**Gate:** no new-work instruction advertises v1 alignment or automatic approval.

### Task 23 — Prove wrong implementations fail and corrected implementations pass

**Files:** `tests/test_completion_claims.py`, `tests/test_compact_controller.py`, `tests/gap1_helpers.py`.

- [x] Convert compact happy paths to explicit bundles and explicit later v2 alignment. Simulated-worker paths must end SIMULATED with accepted false.
- [x] Add a real local, no-provider acceptance test with the correct exact output and an explicit fixture assessment; it must reach ACCEPTED, provider_live_certified false.
- [x] Add `calc.py` plus a preexisting `test_calc.py` unittest with inputs `(2,3)->5`, `(-2,3)->1`, `(0,0)->0`. Use `python -B -m unittest -q test_calc` and `test_count_min=3`.
- [x] Run the approved test against subtraction and constant-999 defects; assert actual check failure and preserve receipts. Apply `return a+b` through Gateway, rerun, author explicit alignment, and assert acceptance.
- [x] Test print-OK/stderr-only, forged test-count output via `python -c`, syntactically correct wrong code, two criteria with only one covered, swapped criterion receipts, stale snapshot, and a failed observation index.
- [x] Keep high-risk reviewer requirements intact; isolate the fake provider's dispatch state using the established temporary-lock fixture pattern from `test_review_provenance.py`, never a real provider or shared user lock.

**Gate:** each negative fails at the intended boundary and the corresponding genuine positive succeeds.

### Task 24 — Exercise the actual public CLI without live providers

**Files:** `tests/test_completion_cli.py`.

- [x] Invoke `sys.executable -B -m mark2` in subprocesses with an explicit tested-source PYTHONPATH; assert imported package location separately. Use disposable projects.
- [x] Case A: Run without verification and with command-only verification returns NEEDS_VERIFICATION; inspect the DB for zero execution.
- [x] Case B: Run with the exact-file bundle reaches authorization/readiness. Use existing CLI operation/check/complete-item commands to perform the fixed fixture; then alignment-packet, an explicitly authored v2 file, and CLI accept must yield ACCEPTED.
- [x] Case C: feed the generated BLOCKED draft directly to accept; it must reject and preserve the nonterminal task.
- [x] Case D: query a genuine simulated fixture result through Continue; accepted remains false and wording remains simulation-specific. Create the simulation through existing fake-worker tests, never by falsely marking a real provider simulated or editing terminal state.
- [x] Assert JSON keys, process exit behavior, artifact references, and absence of provider calls. A command returning exit zero is not itself evidence of task acceptance.

**Gate:** safety is exercised through subprocess CLI boundaries, not only helper calls.

### Task 25 — Document the stricter workflow and regenerate only generated resources

**Files:** `README.md`, `docs/quickstart.md`, `docs/architecture.md`; create `docs/evidence-backed-acceptance.md`; generated `src/mark2/resources/runtime-integrity.json`, `src/mark2/resources/manifest.json`.

- [x] Document missing-verification recovery, the compact bundle, runtime-observed file hashes, syntax/smoke limitations, alignment-packet, explicit v2 closeout, simulation, and the host semantic-review trust boundary.
- [x] Include an executable exact-file example using the actual bundle/CLI grammar; test that example through Task 24.
- [x] State compatibility limits: output-marker-only/custom-runner checks need independently observed file evidence or a recognized unittest/pytest wrapper. Broader runner adapters remain gap 10.
- [x] State that methods' negative-control descriptions are not executed evidence; link to smoke_change's retained negative/positive receipts.
- [x] Run `scripts/generate_projections.py`, then `--check` and `scripts/validate_resources.py`. Do not manually patch generated hashes or modify Nexus agent projections.

**Gate:** docs, CLI help, schemas, role output, and actual behavior agree.

### Task 26 — Freeze and validate the completed change

**Files:** no new product files; append exact evidence/report under the plan evidence directory.

- [x] Run the focused files created above plus compact/runtime/review/selected-input/delayed-closeout coverage once all changes are integrated.
- [x] Freeze a new source snapshot and record its source/resource/runtime hashes. Assert `mark2.__file__` belongs to that snapshot; never accidentally import `mark 2`.
- [x] Run the offline suite once from that fixed snapshot. Record collected/selected/passed/failed counts and any existing environment failures separately. Do not claim unavailable Docker/installed/live lanes passed.
- [x] Re-run resource/projection checks and scoped whitespace validation. Inspect the diff for changed old schema fields, weakened tests, fixture alterations, or edits outside the allowlist.
- [x] Report the red-to-green results for the audit regressions, positive real local acceptance, honest simulation, unchanged independent review, and remaining compatibility limits.
- [x] Mark gap 1 fixed only when every release condition below is met. If an unrelated baseline failure remains, state it explicitly and do not turn a partial suite into a full-pass claim.

## Release conditions

1. Missing verification preserves an inspectable unexecuted task and gives an exact next step.
2. A command that only prints a success marker, a compile-only check, and fake test-count stdout cannot establish criterion evidence.
3. Every current criterion has explicitly mapped, passing, qualifying final observations.
4. No automatic path constructs a PASS/satisfied alignment; BLOCKED templates cannot accept.
5. A v2 assessment is bound to actual intent, current diff/sources/checks, and per-criterion observation references.
6. Wrong text and wrong behavior fail; the corresponding corrections pass; baseline failures remain retained.
7. Independent review, stale-evidence rejection, failure retention, selected-input restrictions, delayed closeout, and uncertain-operation fences remain enforced.
8. SIMULATED always has accepted false; real offline acceptance does not claim live-provider qualification.
9. New CLI paths work in subprocess tests; schemas/resources validate; final evidence identifies exactly which source was tested.

## Execution batches and token budget discipline

- Batch A: Tasks 1–10, explicit verification and early rejection.
- Batch B: Tasks 11–17, evidence mapping and alignment gate.
- Batch C: Tasks 18–22, reporting and compatibility migrations.
- Batch D: Tasks 23–26, adversarial regressions, CLI, docs, final validation.
- Integration follow-up: supplement S1–S8, after the current writer finishes the base plan. Do not restart completed R06 or controller implementations; verify their named gates and repair demonstrated gaps.

Use one lower-cost coding model sequentially. Read this design once, then only the next task's files and relevant test failures. Do not repeatedly rediscover the whole repository, spawn specialist agents, or expand beyond this plan and its explicit supplement. Each checkbox is an action; each task ends with a focused verification gate. Save progress after each batch so a restarted chat can continue from the same plan and source identity.
