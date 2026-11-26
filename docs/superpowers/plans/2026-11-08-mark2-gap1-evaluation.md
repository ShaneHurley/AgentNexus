# Gap 1 evaluation: unsupported completion claims

Evaluated 2026-11-08. Target: `/Users/shurley/Documents/AgentNexus/mark2test`.
This is an evaluation and proposed implementation specification. No runtime fix was made.

**Later integration note:** The user supplied another worker's compact-controller/R06/R07 guide after this evaluation. The [integration supplement](2026-11-08-mark2-compact-integration-supplement.md) records which recommendations already exist, which require follow-up, and which remain separate roadmap work. The original reproduction evidence below is historical; this note does not re-certify the other worker's subsequent implementation.

## Verdict

**Confirmed, including actual false acceptance. P0 is justified.**

The runtime has substantial integrity controls, but those controls can faithfully execute and retain a check that proves almost nothing. The compact controller then manufactures the separate intent judgment that was intended to catch this problem.

| Isolated experiment | Actual outcome on audited source |
|---|---|
| Require `value.txt == "new\n"`; gateway writes `WRONG\n`; compact default check | `print('OK')` passes; `accept(..., alignment=create_alignment(...))` returns `ACCEPTED` |
| Require `calc.add(2, 3) == 5`; gateway writes a function returning `999` | `py_compile` passes; the same acceptance path returns `ACCEPTED` |
| Public `controller.run`, fake worker writes wrong text, `auto_align=True` | `status=SIMULATED`, `completion_state.accepted=true`, next action says “Task complete and certified” |
| Same public workflow with `auto_align=False` | Stops at `AWAITING_ALIGNMENT`, `accepted=false` |

The manual cases executed real local gateway writes and checks in disposable projects, with no provider calls. They establish offline false acceptance, **not live-provider certification**. The public controller cases used the existing explicitly simulated `TrackingWorker`. No production project, installed runtime, historical task, or real provider was used.

## Exact causes

Line numbers describe the frozen audit; use the named functions if later edits move them.

1. `mark2test/src/mark2/controller.py:80–108`, `make_compact_plan`: defaults to compilation or `print('OK')`, with only absence of `Traceback` as its expected observation. It also silently fills missing expectations on supplied checks.
2. `controller.py:110–160`: invents intermediate existence/compilation checks and method metadata. It labels the oracle requirement-based by hashing the command, and asserts “unmodified codebase fails check” without having run that experiment. Methods are assigned to the first criterion.
3. `controller.py:249–269`, `create_alignment`: defaults to PASS, marks every criterion satisfied, and copies the entire pool of passed receipts to every criterion. Its non-PASS branch emits `unsatisfied`, which is not allowed by `alignment/v1`.
4. `controller.py:481–494` and `578–591`: both Run and Continue invoke this function when `auto_align=True`.
5. `mark2test/src/mark2/verification.py:10–42`, `observe`: faithfully records the configured expectations, but `stderr_absent` alone is not evidence of requested behavior.
6. `mark2test/src/mark2/acceptance.py:120–136`, `_accept`: maps any qualifying passed check to its method's criterion and accepts a v1 PASS containing receipt references. It cannot distinguish the generated alignment from a substantive assessment. A nonempty negative-control description is treated as an admissibility condition, not checked as an executed experiment.
7. `controller.py:325–342`, `_format_result`: uses the same success wording and `accepted=true` for ACCEPTED and SIMULATED.
8. `mark2test/tests/test_compact_controller.py:107–108`: the happy-path test explicitly expects simulated completion to count as accepted. It does not challenge the default checks with incorrect output.

## Existing protections that must remain

- Auto-alignment is opt-in; both Python API defaults are false, and CLI uses an opt-in flag.
- Missing criteria already fail `planning.validate_plan` / final criterion coverage checks. Do not describe multi-criterion plans as automatically accepted today: automatic generation typically fails coverage instead.
- Receipt contents, command hashes, final snapshots, authorization, actual writes, completed work items, retained failures, and unrelated receipt citations are already checked.
- Independent code review remains required for high-risk and larger work. Intent alignment cannot replace it.
- `acceptance.live_provider_certified` and `diagnostics.actionable_status` already distinguish real acceptance from simulation. The public controller disagrees with them.
- The package already documents that arbitrary test semantics require human/host judgment. A more elaborate JSON schema cannot remove that trust assumption.

## Recommended design

Use a conservative two-part gate: **runtime-checked observations plus separately authored, evidence-bound intent assessment**. Do not add another autonomous model call or attempt to prove arbitrary programs correct.

1. Require explicit checks, expected observations, and criterion-specific methods. Missing verification returns `NEEDS_VERIFICATION` with the existing task preserved and no authorization/inference/writes. A small `compact-verification/v1` input lets the CLI supply these before runtime identities exist.
2. Initially allow criterion evidence from independently observed exact file contents/hashes/absence, or recognized pytest/unittest execution with positive case counts. Compilation, output markers, exit zero, and absence of errors remain supplemental diagnostics. Custom behavior checks can be placed in a real pytest/unittest test. This deliberately conservative compatibility change avoids interpreting arbitrary command strings as proof.
3. Validate structural coverage when submitting the plan and enforce the same rule again at final acceptance. A recognized test runner/count still requires substantive review of relevance; it is not semantic proof.
4. Replace automatic PASS with a blocked alignment draft. Add `alignment/v2` referring to a bounded runtime-built packet of original intent, current steering, actual diff, sources, methods, and current criterion evidence. Require a per-criterion explanation, relevant source/diff citation, and specific passed observation indexes. Reject v1 for new acceptance in this runtime. Preserve reading of historical terminal reports and original installations.
5. Keep `--auto-align` as a deprecated compatibility flag that can prepare a blocked draft, but never approves it. Supplying a real v2 judgment remains the explicit closeout step.
6. Report `accepted` only for ACCEPTED and expose a separate `simulated` boolean. Preserve the SIMULATED terminal status and its records.
7. Prove the repair with deliberately incorrect text, syntactically valid wrong arithmetic, irrelevant checks, missing criteria, mismatched/stale receipts, and simulation, alongside corrected positive controls.

**Negative controls:** the existing method description is a planned counterexample, not execution evidence. Stop synthesizing it, retain actual failing baseline receipts in regression tests, and never label an unexecuted control as observed. Requiring automatic mutation testing or executing a baseline for every possible task is outside this repair. The final report must explicitly distinguish a proposed counterexample from a recorded experiment.

**Trust boundary:** a dishonest host can still author a misleading semantic assessment. This repair removes automatic unsupported promotion and strengthens what the runtime can verify. It does not claim that nonempty rationale text proves honest review or that passing tests prove all possible behavior.

## Alternatives considered

- Only change the simulation boolean / remove `--auto-align`: inexpensive containment, but leaves weak verification admission and the unstructured acceptance boundary. Insufficient for closing all of gap 1.
- **Recommended:** explicit verification, conservative observable evidence, separately authored v2 alignment, negative regression tests. Reuses existing authority and receipt machinery; no extra inference required by the runtime.
- Automatic semantic judge plus automatic mutation tests for every task: substantially larger provider, budget, and sandbox work. Not necessary to remove this defect and cannot guarantee semantic truth either.

## Evidence and validation

Frozen source: `/private/tmp/mark2-gap1-audit-5ndb1l_o`.

- Source tree hash: `sha256:d3c0bab709d125f2ba589178cff40dc641fb8827f23d237f154899c540f0a1ba`.
- Resource hash: `sha256:9873eb23313305101977e38767c2670907a1fdbe47505721aa7f790dd0993732`.
- Runtime hash: `sha256:7bf692e468ad490d3eaaeb951bd17a4516797923f4668fe18dcbd78b46e851a9`.
- 264 source/script/test files copied and byte-checked against the source before and after copying. The copied runtime's integrity validation passed without regeneration or monkeypatching.
- Focused existing suite: `tests/test_compact_controller.py` and `tests/test_runtime.py`: **70 passed, 1 failed** under the sandbox. Failure: fake-reviewer subprocess could not obtain its private dispatch state. The **one failing case passed** when rerun with the required access. This is not a claim of one uninterrupted 71-pass run or a full-suite pass.
- Reproduction script: `evidence/2026-11-08-mark2-gap1/reproduce_gap1.py`.
- Recorded outputs: `evidence/2026-11-08-mark2-gap1/reproduction-results.json`.
- Audited file hashes: `evidence/2026-11-08-mark2-gap1/audit-snapshot.json`.

At handoff validation, concurrent edits had changed `src/mark2/providers/codex_subscription.py`, `src/mark2/resources/manifest.json`, and `src/mark2/resources/runtime-integrity.json` relative to the snapshot. The controller, acceptance, planning, verification, and audited tests still matched their recorded hashes. The test results above apply to the frozen snapshot; they are not a new qualification of the concurrently edited working tree.

To rerun the saved script, copy it into the root of a matching disposable source snapshot and run that snapshot using the repository virtualenv Python with `-I -B`. It imports that root's `src` and `tests` explicitly. The script intentionally demonstrates the vulnerable behavior; after the repair, turn its cases into rejection assertions instead of expecting these results to remain unchanged.
