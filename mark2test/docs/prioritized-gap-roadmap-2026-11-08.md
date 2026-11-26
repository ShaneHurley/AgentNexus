# Prioritized gaps and solutions — Mark 2 testing folder

## Scope and interpretation

Active implementation: `/Users/shurley/Documents/AgentNexus/mark2test`. `mark 2` remains a comparison and historical-installation source. This is a ranked engineering roadmap, not a claim of implemented fixes or a frozen implementation specification.

The checkout is being edited concurrently. Compared with the preceding readiness review, `controller.py`, `run`, `continue`, and controller tests now exist. The new controller explicitly selects durable authorization. The old four gaps therefore need updating: version selection remains unresolved; durable policy needs public-path integration and compatibility tests; request measurement is underway but inconsistent; the unified workflow now needs correctness and completion work.

Evidence below combines source inspection, prior pinned test results, and new isolated function/SQL probes. No new full-suite pass or live qualification is claimed. A runtime-integrity rejection occurred during concurrent edits. Pure-function probes substituted only a deterministic resource hash and synthetic data; they did not authorize or execute real work.

Priority: **P0** blocks trusting daily results; **P1** needed for a usable small-task pilot; **P2** expands everyday value; **P3** follows demonstrated demand. Difficulty: **1** localized/simple; **2** small change with edge cases; **3** several components; **4** substantial behavior and integration; **5** broad architecture and validation. Difficulty includes meaningful verification. Rankings are engineering judgments, not measured delivery estimates. High priority does not mean it must run before every independent lower-ranked task.

## Ranked work

### 1. Prevent unsupported completion claims — P0, difficulty 4/5

**Evidence:** `controller.make_compact_plan` falls back to `py_compile` for Python or `print('OK')` otherwise, with absence of `Traceback` as its default expectation. It asserts a negative-control description without executing one. `create_alignment` marks every criterion satisfied using the pool of passed receipts. `--auto-align` exposes that behavior. `_format_result` marks both ACCEPTED and SIMULATED as accepted and calls both certified. The placeholder check and blanket alignment were reproduced in isolated function probes; the simulation conflation is source-confirmed.

**Solution:** require a requirement-specific verification method for every criterion. If unavailable, return NEEDS_VERIFICATION with a precise missing input; preserve the task. Treat compilation as syntax evidence only. Retain actual negative-control results where applicable, and require a separate substantive alignment judgment or a narrowly defined deterministic criterion evaluator. Map each criterion to its own supporting observations. Report simulated completion separately and keep `accepted=false` for it. No extra model call is necessary for objectively evaluable exact-text criteria.

**Done when:** a command that merely prints OK, a syntactically valid wrong answer, a mismatched receipt, and a simulated result cannot produce a real accepted completion; a genuine behavior regression passes on the correction and fails on the defect. Owners: controller, verification, acceptance boundary, public controller tests.

### 2. Repair automatic continuation and expose durable policy consistently — P0, 2/5

**Evidence:** controller checkpoint discovery selects `artifact` and filters `event` as SQL columns. `Store` defines events as `seq,event_id,task_id,body`. The query reproduces `no such column: artifact`. Existing checkpoint metadata lives in JSON and the continuations table. The new public path supplies durable policy, but offers `strict_wall_clock`, while authorization expects `strict_execution_window`.

**Solution:** centralize checkpoint resolution in the existing continuation layer. Parse saved metadata, select a checkpoint matching current task revision/epoch, and use its artifact reference. Normalize the public strict policy to each existing internal contract deliberately. Persist run configuration and original operation key so Continue needs only project/task, while revalidating provider eligibility and existing authority.

**Done when:** a fresh process can continue without a manually supplied checkpoint; repeated Continue cannot duplicate effects; cancellation and unknown effects remain blocked; strict and durable policies behave as advertised; delayed acceptance consumes no new inference. Owners: controller, continuation, CLI, diagnostics.

### 3. Admit the actual provider request — P0, 3/5

**Evidence:** dispatch measures a separate preflight Invocation reserving at most 4,096 output tokens, then constructs the actual Invocation with 8,192. Additional bindings are added after the early measurement. New envelope measurement therefore does not yet establish equivalence to the dispatched request.

**Solution:** prepare one immutable semantic request with a digest and full output reserve, measure its actual serialized prompt and output-schema envelope, and send those same bytes. Keep operational journal/deadline handles separate from semantic payload. If admission adds semantic bindings, establish them deterministically before measurement or remeasure before inference. Keep estimated token usage distinct from observed provider usage.

**Done when:** boundary, Unicode/escaping, large schema, tool-result, and maximum-output tests prove the measured and transmitted representations match and that oversize requests launch no inference. Owners: dispatch, provider base/adapter, prompt renderer, journal binding tests.

### 4. Make runtime selection unambiguous — P1, 3/5

**Evidence:** README and bridge fallback still select `mark 2`; copied Candidate-5 launchers inside testing point to original-folder interpreters. Both source generations use package version 0.1.0.

**Solution:** build a new immutable installation from testing; use an explicit installation selector for new work; report actual package path, build ID, and resource/runtime hashes in doctor/status. Update the testing quickstart. Preserve old installations for pinned active tasks. Change the shared bridge selector only in a separately scoped integration change.

**Done when:** invocations from different working directories select the declared testing build, and old tasks still resolve their original runtime. Never repair copied environments by changing their historical pins. Owners: installations, packaging, CLI; shared bridge integration separately.

### 5. Test the active source automatically — P1, 2/5

**Evidence:** repository `.github/workflows/mark2.yml` watches and tests only `mark 2/**`. A workflow nested inside `mark2test/.github` is not the repository-root workflow. The prior audit also demonstrated concurrent source changes invalidating test evidence. The crash test hardcodes the folder name.

**Solution:** add an explicit testing-folder CI job and path filter, import-path assertions, resource/projection validation, and separate offline/installed/Docker evidence lanes. Build and test one immutable source snapshot per release. Make fixtures resolve their own package root, and isolate fake-provider dispatch locks in shared test setup.

**Done when:** a testing-only regression fails CI, imports cannot come from the old folder, an unrelated-path checkout passes supported tests, and reports identify the exact source/build hash. This requires an explicit root-workflow integration edit outside testing.

### 6. Finish the new run/continue contract — P1, 4/5

**Evidence:** the controller now exists but still requires paths, criteria, route/config files and meaningful checks from callers. Its automatic method generation binds checks to only the first criterion. It creates a new task before submitting a supplied fully bound plan. Its default checks are local while run defaults to Docker. Its generic decision text does not establish that consequential design choices are resolved.

**Solution:** give the host a compact, versioned proposal contract containing scope, decision, criteria, methods and checks. Bind that proposal to the newly created task once; retain support for an already bound plan on an existing task through a distinct path. Enforce complete criterion coverage, coherent work-item checks and environment agreement. Limit automatic plan synthesis to explicitly supported mechanical cases. For other tasks, obtain a substantive host judgment before execution.

**Done when:** the actual CLI handles a one-file fix, a two-file change, multiple criteria, a host-supplied proposal, a missing check, and a high-risk request with accurate results. Fake-provider Python helper tests alone are insufficient. Depends on 1–3; integrates 4, 7 and 9.

### 7. Provide guided setup and preflight — P1, 3/5

**Evidence:** inspect, setup preview/apply, doctor, route qualification and provider configuration exist as separate pieces. Current diagnostics commonly return operator instructions. The public workflow requires caller-supplied configuration files.

**Solution:** add one setup flow that records the selected installation, supported host/provider configuration and verification environment, with visible changes. Before a run, check project identity, configuration pins, auth/quota eligibility, writable scope, usable verification and sufficient context/budget. Return a specific corrective action for each missing prerequisite. Reuse existing setup and authority boundaries; do not silently install tools, switch billing, or manufacture qualification.

**Done when:** a fresh repository reaches ready state through the documented flow, and missing auth, stale executable, missing Docker and absent route produce clear setup actions before expensive work.

### 8. Add bounded diagnosis and repair — P1, 4/5

**Evidence:** the serial coordinator retains failed checks and stops for DIAGNOSE/PARTIAL; runtime budgets and repeated-operation guards already exist. A complete automatic failure-attribution and repair workflow is not established.

**Solution:** classify failures as implementation, verification, environment, provider or scope problems using retained evidence. Permit a configurable small number of repairs inside approved scope/budget, each requiring a changed hypothesis or new observation. Recheck changed code; do not retry unchanged failures until green. Known pre-dispatch rejection may permit a bounded retry after its cause clears. Unknown remote outcomes stay fenced until supported reconciliation.

**Done when:** an ordinary bug can be repaired once and verified, a preexisting failure is labeled, an environmental outage preserves work, and repeated/unknown failures stop with a precise next action.

### 9. Discover scope and assess complexity from repository evidence — P1, 4/5

**Evidence:** selected inputs require exact owner-reviewed paths; full capture has 50,000-file/256-MB bounds. Routing relies substantially on path count and lexical risk rules. Empty-path compact plans fail validation.

**Solution:** perform bounded read-only discovery of relevant symbols, callers, tests, config and project rules; produce a proposed scope with reasons and unresolved dependencies. Reuse selected-input expansion when evidence reveals more files. Combine existing risk rules with substantive host assessment of trust boundaries, data changes and concurrency. Unknown scope should trigger investigation, not default low-risk classification.

**Done when:** a small real repository task can start from a request without a user file list; missing dependencies trigger explicit expansion; unselected/private files remain inaccessible. Do not claim universal semantic dependency closure.

### 10. Support project test systems and meaningful baseline failures — P1, 4/5

**Evidence:** `verification.observe` recognizes pytest/unittest execution counts and explicitly requires adapters for other runners. General method relevance and complete attribution of preexisting failures remain limited.

**Solution:** add a versioned verification adapter interface, beginning with the Python and JavaScript runners used in your projects. Discover candidate commands read-only, then run only authorized checks. Retain baseline and final results, actual executed cases, target behavior and known unrelated failures. Support custom behavior probes without pretending their output is a standard runner report.

**Done when:** pytest and the selected JavaScript runner reject empty suites, irrelevant commands and misleading exit-zero output; a preexisting unrelated failure is not reported as a new defect or silently discarded.

### 11. Qualify a fresh installation on representative work — P1, 4/5

**Evidence:** historical live evidence is pin-specific; the current source has changed. The benchmark catalog is unfrozen and diagnostic. Previous full-suite evidence excludes live/installed/Docker lanes.

**Solution:** after 1–10's minimum small-task scope is integrated, freeze a new build and verify it outside this checkout. Run a bounded authorized pilot on roughly 10–20 representative small tasks, including restart, failure and changed-workspace cases. Record acceptance quality, interventions, all observed usage and evidence limitations. Define acceptable quality before results are observed.

**Done when:** the same installed public path repeatedly delivers independently checked useful results in real repositories. Pilot success licenses the tested slice, not every language or task size.

### 12. Make medium/large work coherent — P2, 5/5

**Evidence:** dependency graphs, serial ownership and milestone evidence already exist; representative accepted larger features/refactors remain missing. Generic one-work-item-per-file planning does not model interfaces or integration risks adequately.

**Solution:** plan around coherent changes and interfaces, with per-milestone criteria, dependency ordering, bounded context and final integrated verification. Retain one writer for overlapping files initially. Add isolated parallel writers only after merge and combined-verification behavior is proven.

**Done when:** a multi-module feature and a substantial refactor survive interruption, preserve unrelated dirty work, and pass interface/invariant tests at the integrated snapshot. Build on the existing core rather than creating additional task stores.

### 13. Establish economical defaults — P2, 3/5

**Evidence:** usage/evaluation machinery exists, but the benchmark manifest makes no savings claim; host planning and failed attempts must be included or explicitly unknown.

**Solution:** compare matched tasks with equal requirements, tools and verification against your normal workflow. Measure total observed tokens per accepted result, defects, retries, latency and intervention. Start collecting data during the pilot; promote cheaper routes only where quality holds. Avoid extra planning/sizing calls when the host already supplies adequate judgments.

**Done when:** a retained paired comparison supports the chosen defaults; failures, abandoned work and missing usage are visible. Model-price or provider recommendations require a separate current-source check when choosing those models.

### 14. Add a simple interface over the proven workflow — P2, 3/5

**Evidence:** the present CLI primarily emits JSON and exposes pipeline details. The new controller provides useful result fields but is still under development.

**Solution:** first add readable terminal output; then a small desktop/browser interface with repository selection, request, plan/approval when required, current stage, diff, check results, Pause, Continue and Cancel. Use the same controller/state and status distinctions. Keep raw JSON as an advanced view.

**Done when:** you can complete and resume a normal task without editing configuration/plan JSON or reconstructing a transcript. A lightweight interface preview can happen early; reliable interactive behavior depends on 1–8.

### 15. Expand hosts, platforms and providers deliberately — P3, 4/5

**Evidence:** existing documentation limits qualification to specific installations/hosts; Windows and broad host/provider coverage are unqualified. Some process/lock behavior is OS-specific.

**Solution:** publish a tested support matrix. Start with your actual Mac/IDE/provider combination, then add contract suites and installed end-to-end fixtures per new platform or provider. Detect unsupported capabilities during setup and preserve the manual path. Keep billing and qualification explicit.

**Done when:** each advertised combination passes installation, execution, verification, pause/resume and recovery tests. This is not required to establish value on your current machine.

## Delivery order

1. **Trustworthy foundation:** 1–3. In parallel scheduling terms, 4–5 are independent work packages, but this roadmap does not launch agents or implementation.
2. **Usable small-task path:** 6–10, bounded to your initial project types. Integrate the relevant prerequisite pieces before claiming the controller complete.
3. **Daily-pilot gate:** 11; begin 13's accounting during this pilot. Target one request, meaningful checked output, and recoverable saved state.
4. **Broader product:** 12 and 14 according to actual task demand; 15 after the primary environment is dependable.

The immediate recommendation is to finish and review the controller already being written, with the P0 negative cases as explicit gates. The earlier frozen offline suite does not establish correctness of these new controller changes.
