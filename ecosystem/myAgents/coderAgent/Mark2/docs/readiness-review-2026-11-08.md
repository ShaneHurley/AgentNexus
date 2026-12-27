# Mark 2 testing-folder readiness review — 2026-11-08

## Assessment

`mark2test` is the active, more advanced implementation. Its direction supports the requested all-in-one coding agent, but a dependable everyday entry point is still unfinished. The next product milestone should be one small coding task moving from a request to a checked result, with reliable continuation and clear runtime selection.

This review compared `mark2test` against `mark 2`, examined the actual testing-folder implementation, and used offline tests and disposable fixtures. The pasted conversations were background, not additional execution instructions. No live model calls, route promotion, global installation changes, or source-code fixes were performed by this review.

## Folder comparison

At the start of the review, excluding generated builds, distributions, environments, caches, and private project state:

- 297 files were identical.
- 26 existing files differed.
- 7 files existed only in `mark2test`.
- No source/document/test files existed only in `mark 2` under those exclusions.

The additions were the prompt renderer; authorization/v2, candidate-evaluation/v2, and rendered-context/v1 schemas; and three test modules for prompt rendering, delayed closeout, and durable continuation. Existing changes primarily affected runtime authority, active-time accounting, provider outcomes, continuation, execution, and evidence binding.

README, quickstart, implementation-status documentation, CLI implementation, and the benchmark manifest were identical between the folders at the initial comparison. Thus the implementation has advanced more than its entry points and documentation. Counts above predate the concurrent edits described below and this review file.

## Verified progress

- Resource validation and deterministic projection checks passed on the initial source and again after the concurrent renderer repair.
- The existing IR-3 accounting probe passed all three cases: successful inference charged its 12 simulated seconds; an unknown outcome retained its time charge and UNCERTAIN state; renewal preserved the existing omitted execution policy.
- An initial reviewer-envelope probe reproduced omission of the decision choice, rationale, and explicit exclusions. Concurrent edits added these fields to the renderer and its hash bindings. A fresh probe against the frozen updated source retained all three sentinel values in the final serialized prompt.
- A separately frozen recheck of the updated prompt-rendering tests and durable-continuation suite passed **51 tests**, with zero failures/skips. This included the hard-crash accounting case.

These checks establish specific offline behavior. They do not establish live provider eligibility, universal coding ability, or token savings.

## Remaining gaps, in practical order

### 1. Ordinary launch paths can execute the old version

The testing-folder README still uses `python "mark 2/bootstrap.py"`. The bridge selects `mark2` from PATH, otherwise falls back to `mark 2/bootstrap.py`. No `mark2` executable was found on PATH in the review environment.

More subtly, `mark2test/dist/daily-blocker-repair-20261105/candidate-5/venv/bin/mark2` explicitly launches the interpreter under `mark 2/dist/...`. Running its read-only `validate` command returned the old installation's 106 assets and runtime hash `sha256:c3a6173807fb49e0644facc5c83c40fd958f85ff752010271dac08232f1053f9`. The updated testing source contains 109 assets and a different runtime hash.

**Required outcome:** one documented launcher selects a fresh installation built from `mark2test`, reports its path/build identity, and preserves existing tasks' original installations. A copied `dist` directory is not an updated installation.

Evidence: `README.md:10`; `../agents/ide/bridge/ide_bridge/mark2.py:32`; the copied Candidate-5 launcher and installation metadata.

### 2. Durable continuation is not selected by ordinary CLI authorization

`Runtime.start` defaults the task to `durable_active_budget`, but `Runtime.authorize` only adds that policy to the grant when explicitly supplied. The CLI has no execution-policy option and forwards neither execution nor closeout policy. A disposable fixture authorized through the actual CLI parser/handler produced:

```json
{
  "task_execution_policy": "durable_active_budget",
  "grant_schema": "authorization/v2",
  "grant_execution_policy": null,
  "grant_closeout_policy": null
}
```

Authority enforcement requires the explicit grant policy for durable execution. Consequently a normal user does not automatically receive the pause/resume behavior proved by Python tests that explicitly select it.

**Required outcome:** the supported public workflow deliberately selects the intended policy under existing user authority, with public-entry-point tests for pause, restart, remaining budget, cancellation, and delayed acceptance. Preserve strict legacy contracts and unresolved-operation safeguards.

Evidence: `src/mark2/cli.py:69`, `src/mark2/cli.py:308`, `src/mark2/runtime.py:213`, and `src/mark2/authority.py:41`.

### 3. Final-request admission was incomplete in the tested snapshot; follow-on edits are underway

`dispatch.context_tokens` estimates separately serialized components plus a fixed envelope allowance. The provider later constructs the actual envelope with `serialize_codex_prompt`. Those are different representations. In the updated offline fixture, admission estimated 1,697 tokens, while applying the same bytes/4 heuristic to the serialized prompt yielded 1,840. Neither number is a measured tokenizer count.

**Required outcome:** admission and dispatch use one prepared request representation, preserve essential semantics, and reject oversized requests before spending on inference, with useful component diagnostics. This is the remaining R07 work.

Evidence: `src/mark2/dispatch.py:412` and `src/mark2/providers/codex_subscription.py:445`.

During finalization, additional concurrent R07 edits appeared in dispatch, review, and the provider interfaces. These changes add envelope measurement and were not included in the frozen suite. One concrete review point in that in-progress change: dispatch constructs a separate preflight invocation with an output reserve capped at 4,096, while the actual invocation below still requests 8,192. Admission must cover the request that will actually be sent, including the same output reserve and any fields added after preflight. The current edits should not be treated as completed R07 verification.

### 4. The easy daily workflow is still a proposed interface

CLI help exposes `start`, `plan`, `authorize`, `worker`, `orchestrate`, `accept`, and several recovery commands. It does not expose the proposed `run`/`continue` workflow. Planning still depends on a host supplying structured decisions/plans, and callers must connect configuration, execution, verification, and acceptance steps.

**Required outcome:** supply a repository and request; receive preflight results, an appropriate plan, authorized execution, meaningful checks, required review, and a result containing the diff, evidence, usage, and next action. Continue should resolve the same durable task without reconstructing a chat or repeating completed effects.

The existing `../docs/plans/mark2-daily-workflow-next.md` describes this product direction appropriately. Its commands remain proposals until implemented and tested through the public entry point.

### 5. Everyday usefulness needs representative evidence

The benchmark manifest remains unfrozen and explicitly makes no savings claim. Historical Candidate-5 evidence belongs to its exact installation. The implementation report still records gaps for representative medium/large tasks and host-driven planning.

**Required outcome:** after the compact workflow and installed release pass, evaluate representative real fixes, small features, tests, and refactors. Measure accepted results, defects, all attempts/reviews, total observed usage, and user intervention. Expand task scope as evidence supports it.

## Meaning of reliable everyday use

Network outages, quota limits, missing setup, and failing project checks can still occur. The product goal should be preserved work, an accurate saved status, bounded recovery, and an understandable next action. A user should not need to manually assemble JSON artifacts or guess which installation is executing.

The recommended sequence is: finish validating the current renderer repair; complete final-request admission; make build selection and durable authorization explicit in the public workflow; deliver the compact daily controller; package and qualify that actual build; then expand coverage and add a thin graphical interface over the same task state.

## Verification provenance

The first full suite ran while another writer changed the schema, renderer, tests, and generated integrity data. Its 539 passes and 249 failures are **not a stable-version result**. Sampled early failures involved the sandboxed dispatch lock; later failures included changing integrity hashes. A further intermediate rerun also encountered that drift and mixed fixture imports. Those runs are not readiness evidence.

The clean audit instead froze the testing source under `/private/tmp/mark2test-readiness-20261108-qbpqpgfa`, explicitly selected its package and tests, and validated its integrity before running offline tests outside the sandbox. Frozen runtime hash: `sha256:1e48aa01e38def14e5cfaed208fdb732ae88ff0abcc51fc21e047ddf46095750`; resource hash: `sha256:deb4d93e973eed4a55b9ecac0a882fffdd173767594838243dac56a1966ddf8b`.

Two new test assertions were subsequently corrected by the concurrent writer: they now recognize the runtime's actual mismatch and missing-artifact errors. The crash fixture also hardcodes a parent folder named `mark2test`; the initially flattened audit copy did not preserve that layout. The 51-test recheck used identical runtime source, the updated prompt tests, and the expected `mark2test` directory layout under `/private/tmp/mark2-audit-recheck-uvf8fijl/mark2test`.

The frozen full suite finished with **789 passed, 3 failed, 39 deselected** in 309.42 seconds. Its three failures were exactly the two assertion mismatches and the relocated crash-test import described above. The subsequent **51 passed** recheck covered all three with identical runtime source. This is a full run plus targeted revalidation, not a claim that a second complete suite was run with the final test assertions. The 39 excluded cases belong to other lanes; Docker, installed-transport, process-inspection, and live-provider qualification are not established by this offline run.

The full-suite and focused logs are retained in `readiness-review-2026-11-08-evidence/`, alongside a compact machine-readable summary. The source checkout's concurrent edits were preserved. Final resource/projection checks passed on the later checkout with runtime hash `sha256:92476e3ce7d8663f7ea389494db202060bf3e538d73853694d3f96a196de7481`, but the full-suite evidence belongs to the earlier frozen hash above. This review does not certify the subsequent provider/dispatch changes. All source paths cited above are relative to the `mark2test` root unless otherwise specified.
