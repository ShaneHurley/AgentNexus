# Readiness fixture revision 2

`readiness/v2` strengthens the executable oracle for the existing specification. It changes no runtime contract, orchestration, acceptance, accounting, provider configuration, qualification rule or role coverage. All validation described here is **offline fixture evidence**, not live subscription or reviewer qualification.

The preserved evaluation `dc20d803-685e-45de-aec2-d0127a03ca9f` remains CHECKPOINTED with its BLOCKED alignment, APPROVE reviewer judgment, original sources, receipts, installation and accounting unchanged. Its 23 passing tests missed a requirement that the separate host alignment caught. No historical Store is opened by this maintenance.

## Version and expectation authority

The exact original specification and 13-test oracle are archived under `scripts/fixtures/readiness/v1/`, with SHA-256 declarations. The original `SPEC` and `ORACLE` constants remain byte-identical in `candidate_readiness_fixture.py`. Revision 2 uses that same specification and runs the original oracle as `legacy_oracle_test.py` alongside its strengthened `oracle_test.py` and frozen `readiness_cases.json`.

`v2/evaluation_cases.json` contains **38 explicit expected reports**, each annotated with its requirement basis. Expected values are literal requirement-derived data; neither the oracle nor its case table imports a reference implementation or obtains expected results from implementation output. The reference is a validation target only.

The exact known counterexample is labeled `known_regression`, never held-out evidence: two valid latest quotes disagree on price, another same-game quote lacks a price, and no quote is selected. Required reasons are `['conflicting_quotes', 'missing_price']`, with `quote_id=None`. The historical defective implementation omits `missing_price`. Its archived copy is immutable regression input, not a repaired historical task.

The reference correction adds one statement in the conflict branch: merge `quote_rejections` into `reasons`. The original branch still suppresses invalid-quote reasons after successful selection, as required. Both implementations and the common renderer are separate fixture files; no reference, defective implementation or reviewer scoring key is copied into future worker projects.

## Executable coverage

| Requirement | Revision 2 evidence |
|---|---|
| No selection retains rejection reasons | Exact regression; conflict plus all six invalid reason categories, including missing either price, missing either timestamp, future observed time and absent/unpaired lines |
| Sorted unique unions | Multiple invalid quotes, duplicate reasons, several independent invalid predicates in one quote, all permutations of selected three/five-quote cases |
| Independent forecast readiness | Absent, null and future input time combined with conflict/invalid quotes and successful selection; no-quote/forecast combinations |
| Latest valid selection and ties | Only latest valid quotes participate in conflict; equivalent duplicates choose lexicographically smallest ID; invalid newer quotes do not displace selection |
| Successful selection suppresses other quote rejections | Each invalid reason category, equivalent duplicates plus an invalid quote, independent forecast reasons retained |
| Conditional future-append invariance | Equal expected reports only when a quote was selected, including forecast rejection; unselected conflict retains new after-cutoff rejection instead of asserting global invariance |
| Immutability and rendering | Deep before/after input copies, exact full reports, repeated compact sorted JSON plus newline, unchanged reports for every case |

The executable inventory is **51 owner tests**: 13 unchanged legacy tests plus 38 new cases, with permutation subtests inside applicable cases. Separately authored worker tests are additional. `C-readiness` runs the entire inventory and requires at least 51 tests. A separate `C-known-regression` runs the exact known regression. Both checks must be assigned to the implementation item before its plan is frozen. Test counts are sanity observations, not proof of semantic closure; assertions, source inspection, independent review and separate intent alignment remain necessary.

## Ambiguities kept explicit

`v2/ambiguities.json` records an unresolved combination: when one quote timestamp is absent and the other is future or stale, the specification does not decide between time-validation short-circuiting and accumulation of all evaluable time reasons. No expected mixed-time result is invented. Missing, future and stale predicates are tested separately. Out-of-domain malformed types/identifiers also have no invented error/normalization contract.

Conflict plus other invalid quotes is not ambiguous: the specification says no selection retains reasons, and conflict leaves `quote_id=None`. Future-append invariance is conditioned on successful selection; unselected reports may acquire new rejection reasons. No specification wording was weakened to fit either implementation.

## Freeze before any future inference

From the repository root, prepare an explicit public case freeze without creating a task or invoking any provider:

```sh
.venv/bin/python -I -B 'mark 2/scripts/run_candidate_readiness.py' \
  --fixture-revision readiness/v2 --output /ABSOLUTE/NEW_FREEZE --freeze-only
```

The loader verifies the versioned file declarations and raw legacy byte hashes before decoding text or creating output. The freeze includes the exact specification, both executable oracle files, literal case table, verification commands, manifest reference and input hashes. The wrapper captures a SHA-256 of the complete freeze and supplies it independently to the copied runner; changes to checks, specification, image, manifest or file bodies stop before project initialization/inference. Existing freeze directories are never overwritten. Any later change needs another reviewed revision/freeze; these public cases make no held-out claim.

A later **separately authorized live evaluation**, after installation/context/current subscription/quota/Docker checks, can use the explicit future entrypoint:

```sh
.venv/bin/python -I -B 'mark 2/scripts/run_candidate_readiness.py' \
  --fixture-revision readiness/v2 \
  --bundle /ABSOLUTE/EXACT_SEPARATE_INSTALLATION \
  --configuration /ABSOLUTE/FROZEN_CANDIDATE_CONFIGURATION_DIRECTORY \
  --output /ABSOLUTE/NEW_EVALUATION --source HUMAN_AUTHORITY --execute
```

The configuration directory contains the exact existing `candidates.json` and `provider-configs.json`; catalog locations are not moved. This command is documentation, **not authorization to run it during maintenance**. The installed runtime must support worker-task/v4, worker-result/v2 and runtime-bound review. The runner checks the installation manifest, context witness, current account/quota metadata and existing pinned Docker before starting its execution clock. Preflight requires the named ordinary-usage and all declared/default bucket windows; missing, duplicate, denied or unknown windows do not count as available evidence. All fixture bytes are provisioned with Gateway in a separate no-inference task. That setup and baseline negative control count toward the 80-operation ceiling. Main execution has one attempt per work item, at most six turns per writer, one reviewer, at most 13 provider calls, 30 minutes including provisioning, and a conservative final five-minute closeout reserve. Per-call deadlines stay unchanged.

The runner never converts `AWAITING_ALIGNMENT` into acceptance. The host must stay in the same authorized session, inspect the final source, criterion receipts, specification and actual bound review, then separately align and immediately invoke deterministic acceptance if justified. Only clean accepted evidence and separate explicit export authority permit `candidate-promote`. Failures/unknown outcomes stop the run and remain preserved; no automatic replacement, repair attempt or historical reconciliation is authorized.

## Reviewer challenges

`v2/reviewer_challenges.json` prepares a defective and a narrowly corrected challenge with requirement-based expected findings. The defective source should receive REVISE for lost invalid-quote reasons under conflict. The corrected source should not receive that finding; suppressing other quote rejections after selection is correct. Expected findings are a separate scoring key, not model output or runtime-bound provenance. Keep that key out of later reviewer prompts and task projects. Every reviewer-capability claim still requires an actual separately authorized reviewer execution and examination of its real judgment. This maintenance executes no reviewer qualification call.

## Reproduce offline validation

```sh
.venv/bin/python -I -B 'mark 2/scripts/validate_readiness_fixture.py' \
  --output /ABSOLUTE/NEW_OFFLINE_EVIDENCE.json
```

The validator uses disposable copies only. It records the defective implementation passing the historical oracle, failing the exact new regression by assertion (not import/parser failure), and the narrow reference passing all 51 owner tests. It never imports provider code or creates qualification state. The internal archive includes these fixtures/scripts; the runtime wheel and installed runtime integrity declarations remain unchanged. Distribution verification repeats the offline validation and freeze from the extracted archive outside checkout.
