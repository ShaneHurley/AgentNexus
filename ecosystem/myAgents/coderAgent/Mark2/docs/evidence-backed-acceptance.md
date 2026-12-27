# Evidence-Backed Acceptance & Intent Alignment

This document specifies Mark 2's evidence-backed completion model (Mark 2 Acceptance v3). It eliminates unverified completions, generated pass templates, forged test-count claims, and simulated acceptance certification.

---

## 1. Core Principles

1. **No Invented Verification**: The runtime never invents default commands, methods, oracle claims, or passing control results.
2. **Missing-Verification Preservation**: When a verification bundle is missing or empty, `run()` halts immediately at `NEEDS_VERIFICATION` without performing provider inference, authorization, or workspace modifications. The task is preserved in SQLite with an exact actionable next step.
3. **Bounded Evidence Admission**: Only qualifying observations can satisfy criteria:
   - Independently observed file state (`file_equals`, `file_sha256`, `file_absent`).
   - Recognized test runner executions (`pytest`, `unittest`) with actual non-zero test counts and clean exit codes.
   - Syntax compilation (`py_compile`) and stdout marker checks (e.g. `print('OK')`, `stderr_absent`) are diagnostic or smoke checks only; they cannot establish criterion satisfaction.
4. **Current-Packet Alignment / v2**: Acceptance closeout requires a valid `alignment/v2` document referencing the current packet ref, original request hash, diff, explicit rationale, and qualifying receipt references with observation indexes.
5. **No Automatic PASS Alignment**: Generated alignment templates are strictly `BLOCKED`. Submitting a `BLOCKED` template to `accept()` is rejected (`ALIGNMENT_FAILED`). `auto_align=True` generates a blocked template for operator review but never constructs a `PASS` verdict.
6. **Honest Simulation Outcome**: A task involving simulated providers or mock workers terminates as `SIMULATED` with `accepted: false` and `simulated: true`. Only genuine non-simulated runs meeting all evidence requirements reach `ACCEPTED` with `accepted: true`.

---

## 2. Compact Verification Bundle (`compact-verification/v1`)

Verification bundles supply criterion-specific checks and methods:

```json
{
  "schema": "compact-verification/v1",
  "checks": [
    {
      "id": "C-01",
      "argv": ["python", "-B", "-c", "pass"],
      "cwd": ".",
      "timeout_seconds": 10,
      "expected_exit_code": 0,
      "method_refs": ["V-01"],
      "required_inputs": ["value.txt"],
      "environment": { "kind": "local", "image": null },
      "expectations": [
        {
          "kind": "file_equals",
          "path": "value.txt",
          "value": "expected content\n"
        }
      ]
    }
  ],
  "methods": [
    {
      "id": "V-01",
      "criterion_id": "AC-01",
      "behavior_under_test": "value.txt contains expected content",
      "method_kind": "exact_text",
      "oracle_source": {
        "kind": "user_requirement",
        "ref": "task:AC-01",
        "hash": "sha256:..."
      },
      "required_inputs": ["value.txt"],
      "fixture_or_environment": "disposable snapshot",
      "expected_observation": "expected content\n",
      "counterexample_or_negative_control": "mismatch fails exact equality",
      "coverage_limits": ["exact content match"],
      "independence_level": "requirement_based"
    }
  ]
}
```

### Observation Types & Strength

- `file_equals`, `file_sha256`, `file_absent`: Qualified observations capturing exact post-check workspace state.
- `test_count_min`: Requires recognized test runners (`pytest`, `unittest`). Forged test-count stdout printed via `python -c` is rejected during plan validation (`VERIFICATION_REQUIRED`).
- `stdout_contains`, `stderr_absent`: Diagnostic observations; they provide supplementary diagnostics but cannot serve as qualifying evidence for criterion satisfaction.

### Compatibility & Negative Controls

- **Compatibility Limits**: Checks relying on custom test harnesses or stdout markers require either an independently observed file expectation or a recognized `unittest`/`pytest` wrapper. Broader pluggable runner adapters remain deferred to Gap 10.
- **Negative Controls**: Descriptions in `counterexample_or_negative_control` represent planned challenges, not executed proof. Actual negative-control execution must be established by retained experiment/check receipts (as demonstrated in `scripts/smoke_change.py`).

---

## 3. Two-Stage Intent Alignment (`alignment/v2`)

When serial worker execution completes, the task halts at stage `AWAITING_ALIGNMENT`.

### Exporting the Alignment Packet

Run the `alignment-packet` CLI command to inspect the candidate diff, qualifying receipts, and draft template:

```sh
mark2 alignment-packet --project . --task <task-id> --json
```

The output contains:
- `packet_ref`: Content hash of the frozen alignment packet.
- `packet`: Includes `diff_ref`, `source_refs`, and `eligible_criterion_evidence` mapping each criterion to eligible receipt refs and qualifying observation indexes.
- `alignment_template`: A draft `alignment/v2` document with verdict `BLOCKED`.

### Authoring `alignment/v2`

The operator or authorized alignment checker evaluates the changes against the original request and authors an explicit alignment document:

```json
{
  "schema": "alignment/v2",
  "packet_ref": "sha256:<packet-hash>",
  "original_request_hash": "sha256:<request-hash>",
  "steering_version": 0,
  "verdict": "PASS",
  "unresolved_issues": [],
  "criterion_results": [
    {
      "id": "AC-01",
      "status": "satisfied",
      "evidence": [
        {
          "receipt_ref": "sha256:<check-receipt-hash>",
          "observation_indexes": [0]
        }
      ],
      "rationale": "Observation 0 confirmed exact file content matches AC-01 requirement.",
      "source_refs": ["sha256:<diff-hash>"],
      "limitations": []
    }
  ]
}
```

### Validation Rules at `accept()`

`accept()` validates:
1. `packet_ref` matches the current repository and task state.
2. Every planned criterion has an entry in `criterion_results`.
3. Each cited `receipt_ref` belongs to `eligible_criterion_evidence` for that criterion.
4. Each cited `observation_index` is qualifying and passed.
5. Non-empty `rationale` explaining how the observations satisfy the criterion.
6. Verdict must be `PASS` (or `PARTIAL` when explicitly permitted); `BLOCKED` raises `ALIGNMENT_FAILED`.

---

## 4. Executable CLI Walkthrough

Below is an end-to-end executable example using the Mark 2 CLI:

```sh
# 1. Prepare verification bundle (outside project root to preserve workspace)
cat << 'EOF' > /tmp/verif.json
{
  "schema": "compact-verification/v1",
  "checks": [
    {
      "id": "C-01",
      "argv": ["python", "-B", "-c", "pass"],
      "cwd": ".",
      "timeout_seconds": 10,
      "expected_exit_code": 0,
      "method_refs": ["V-01"],
      "required_inputs": ["value.txt"],
      "environment": { "kind": "local", "image": null },
      "expectations": [
        { "kind": "file_equals", "path": "value.txt", "value": "new\n" }
      ]
    }
  ],
  "methods": [
    {
      "id": "V-01",
      "criterion_id": "AC-01",
      "behavior_under_test": "exact content check",
      "method_kind": "exact_text",
      "oracle_source": { "kind": "user_requirement", "ref": "task:AC-01", "hash": "sha256:01ba4719c80b6fe911b091a7c05124b64eeece964e09c058ef8f9805daca546b" },
      "required_inputs": ["value.txt"],
      "fixture_or_environment": "disposable snapshot",
      "expected_observation": "new\n",
      "counterexample_or_negative_control": "mismatch fails",
      "coverage_limits": [],
      "independence_level": "requirement_based"
    }
  ]
}
EOF

# 2. Run with verification bundle (halts at AWAITING_AUTHORIZATION)
mark2 run --project . \
  --objective "Update value.txt" \
  --criterion "value.txt contains new" \
  --path value.txt \
  --verification-file /tmp/verif.json \
  --json

# 3. Authorize plan
mark2 authorize --project . \
  --task <task-id> \
  --plan-hash <plan-hash> \
  --source "human:operator" \
  --execution-mode local \
  --json

# 4. Perform patch via Gateway operation
cat << 'EOF' > /tmp/patch_args.json
{
  "path": "value.txt",
  "before_hash": "sha256:...",
  "content": "new\n"
}
EOF

mark2 operation --project . \
  --task <task-id> \
  --key op-write \
  --role implementer \
  --item W-1 \
  --tool patch.apply \
  --arguments-file /tmp/patch_args.json \
  --json

# 5. Execute check
mark2 check --project . \
  --task <task-id> \
  --key op-check \
  --check-id C-01 \
  --json

# 6. Complete work item
mark2 complete-item --project . \
  --task <task-id> \
  --item W-1 \
  --json

# 7. Generate alignment packet
mark2 alignment-packet --project . \
  --task <task-id> \
  --json

# 8. Accept with explicit v2 alignment
mark2 accept --project . \
  --task <task-id> \
  --alignment-file /tmp/alignment.json \
  --json
```

## Transport Preparation and Admission (R07)

Mark 2 enforces exact wire envelope admission prior to remote dispatch:
1. **PreparedWire Transport Representation**:
   Before admission, the final semantic request is bound to its exact parameters (including `max_output_tokens=8192` reserve, model-visible bindings, and output schema). A `PreparedWire` representation is created once by `Provider.prepare_wire`, attached to the `Invocation`, and measured via `measure_envelope`.
2. **Stale Envelope Protection**:
   If an invocation's model-visible fields are mutated after preparation, `REQUEST_ENVELOPE_STALE` is raised before subprocess launch. The subprocess receives the exact serialized prompt text and writes the exact output schema text prepared during admission.
3. **Advisory Reviewer Growth Forecast**:
   For plans requiring independent review, `forecast_reviewer_growth` is surfaced additively as `reviewer_forecast` with explicit `forecast_status='estimate'`. If a required baseline artifact is missing or corrupted, status is reported as `unknown` with a diagnostic warning, never assumed to be zero.

## Workflow Readiness Scope and Known Limitations

- **Demonstrated**: XS/S routine coding flows with exact verification, genuine local acceptance, honest simulation, and preflight wire admission.
- **Gap 1 Fixed**: Defect in unsupported completion claims resolved. Missing verification halts unexecuted with `NEEDS_VERIFICATION`; weak/synthetic stdout checks cannot satisfy criteria; BLOCKED alignment templates are rejected; SIMULATED terminal state has `accepted: false`.
- **R07 Closed**: Model-facing requests are measured with the full 8,192 reserve and all metadata bindings before admission, using the exact prepared wire representation.
- **Gap 2 Pending**: Interruption recovery using task ID alone without explicit configuration/arguments depends on gap 2 durable checkpoint discovery.

