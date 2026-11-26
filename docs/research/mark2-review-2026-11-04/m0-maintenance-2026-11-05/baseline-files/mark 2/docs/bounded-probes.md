# Bounded decision experiments

An experiment records evidence for a later decision. It never authorizes an implementation, certifies a provider, promotes a route or substitutes for independent review. `probe/v1` remains a run/skip planning contract. Executable `probe/v2` adds an exact approved check, source snapshot, zero model/cash allowance and numeric decision boundaries.

The [schema-valid example](examples/probe.v2.json) is a template, not executed evidence. Replace its zero hashes with the actual snapshot from `start` and `mark2.util.digest(check)` for the exact check object. Its declared fresh output file is optional: omit output paths if the command only emits stdout. The fixture must match the real question; a constant toy metric proves protocol behavior only.

## Freeze before running

1. Start a dedicated proportional measurement task with the actual decision question and measurement criterion. Freeze the bounded command, method, required inputs, existing digest-pinned Docker image and validity expectations in its change-plan/v2. Existing fixture inputs need ownership but no required writes; keep implementation work in a later separately approved plan.
2. Construct probe/v2. Its machine `measurement_spec` controls evaluation; prose thresholds explain the same bounds. `lower_is_better` requires success_boundary < failure_boundary; `higher_is_better` requires success_boundary > failure_boundary. The gap is inconclusive. JSON observations use one root numeric key; elapsed-time observations use `json_key: null` and measure worker process time. Total experiment wall time is separately recorded and bounded across attempts.
3. Import the probe, then reference the returned hash in decision/v2.probe_refs. Resolve that measurement choice, preserve the frozen invariants and store the decision. Submit the exact plan with that decision reference and record the existing human authorization. Files containing proposals should live outside the target repository to preserve its baseline.

```sh
mark2 artifact --project PATH --file PROBE.json
mark2 artifact --project PATH --file DECISION.json
mark2 plan --project PATH --file MEASUREMENT_PLAN.json
mark2 authorize --project PATH --task ID --plan-hash HASH --source AUTHORITY_REFERENCE --execution-mode docker
mark2 probe --project PATH --task ID --file PROBE.json --execute --source AUTHORITY_REFERENCE
```

`artifact` imports a validated JSON proposal into the content-addressed store and returns its hash. It does not submit a plan, create a grant, execute a command or accept a task. `mark2 probe --file PROBE.json` validates relevance and thresholds without execution.

## Execution and evidence

The gateway derives diagnostic classification from the frozen decision/check binding. Ordinary `check` cannot bypass it. A registered canonical attempt pins the definition, source snapshot, plan, epoch and original deadline. It reuses the exact authorization, operation budget, leases, cancellation handling and durable receipts used by ordinary gateway checks.

Dedicated measurement plans have no original-source patch grant and cannot require original writes; a later implementation needs a separate reviewed plan. The Docker worker copies only project-permitted inputs, mounts them read-only, disables networking and grants writable file mounts only for declared fresh disposable output files. Existing files, aliases, nested/conflicting outputs and excluded paths are rejected. Container `/tmp` scratch is disposable and is not a persistent project effect. No image pull, credential mount, model call or API fallback occurs. Local unisolated execution cannot satisfy this experiment boundary.

Probe-result/v1 retains the immutable specification, actual check receipt, parsed metric, verdict, decision text, elapsed wall time and repeat lineage. Stdout/stderr survive temporary-workspace cleanup. Malformed, deeply nested, duplicate-key, nonfinite, Boolean, oversized or missing numeric observations cannot yield PASS. Failed protocol checks and forbidden effects remain failures. Cancellation, truncation, uncertain execution or exceeded time cannot certify a hypothesis. Shutdown cleanup retains its separate bounded allowance even when the command deadline expires.

Diagnostic receipts are excluded from implementation dependency and acceptance checks. Later implementation plans must obtain their own current verification evidence. Measured worker time includes the worker process/CLI boundary, so a fixture observation alone does not establish model latency or general speed improvements.

## One explicit measurement repair

PASS, FAIL and a valid numeric observation in the inconclusive interval cannot be rerun as a measurement repair. A current but missing/invalid observation can receive one explicit probe-repair/v1 artifact containing the exact prior_result_ref, observed_defect, repair_action, scope_limits and authority_source. The question, fixture, command, thresholds, decision mapping and original total time allowance stay fixed. A changed protocol requires a separately reviewed experiment, not an altered repeat.

```sh
mark2 probe --project PATH --task ID --file PROBE.json --execute --source AUTHORITY_REFERENCE --repair-file REPAIR.json
```

Repeated inconclusive results return to planning. Completed attempts recover from their saved receipts even after the execution deadline without dispatching again or changing a timely outcome. An unknown invocation remains unresolved and cannot acquire a replacement operation key.
