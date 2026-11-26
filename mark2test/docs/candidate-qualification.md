# Candidate subscription qualification

Production `select_route` continues to reject missing, expired or mismatched qualification. A candidate is evaluated separately in a new disposable project; never edit a production route's roles, sizes, risks or efforts to admit an evaluation.

Freeze the final executable/version/hash, model, catalog absolute path/hash, and each required effort configuration **before** collecting context or inference qualification. A copied catalog has a different transport configuration even when its bytes are identical. Keep the configuration files and their hashes with the evidence. A new host, account-source context, executable, catalog location or effort requires matching context evidence; qualification is not a universal portability claim.

```sh
mark2 candidate-init --project NEW_EMPTY_FIXTURE --source HUMAN_AUTHORITY
```

This initializes an empty, dedicated fixture store. It refuses existing content and cannot convert a production project. Add bounded synthetic fixture sources, start an appropriately sized/risked task, submit its exact plan, then freeze candidates before plan authorization:

```sh
mark2 candidate-authorize --project FIXTURE --task ID --file CANDIDATE.json --source HUMAN_AUTHORITY
mark2 authorize --project FIXTURE --task ID --plan-hash HASH --source HUMAN_AUTHORITY --execution-mode docker
```

`candidate-evaluation/v1` contains `project_id`, `task_id`, `plan_hash`, an offset-aware `expires_at` within two hours, `routes` and `provider_configs`. Candidates must have no `qualification` field. Each route declares one exact effort, subscription billing, explicit quota buckets and a context ceiling at most 40,000 estimated tokens. The configuration map is keyed by route ID and contains the same exact provider JSON accepted by production dispatch. The runtime derives coverage from the submitted plan's actual roles, size, risk and required reviewer effort. Extra routes/efforts and implicit fallback are rejected. Optional `negative_control_keys` names only explicitly expected baseline check failures; those keys are exempt from promotion failure gates only on the plan's original base snapshot.

The fixture must require a distinct independent reviewer and pinned Docker checks. Use existing `packet`, `worker`, `dispatch`, `orchestrate`, `check`, checkpoint/resume and acceptance commands. The candidate lane retains normal plan/grant, policy, source, billing, quota, installation, leases, cancellation, budget and unknown-outcome protections. It binds the provider configuration and candidate manifests exactly. Changing plan, intent, policy or runtime invalidates evaluation authority; expired authority does not renew itself.

```sh
mark2 candidate-report --project FIXTURE --task ID
mark2 candidate-promote --project FIXTURE --task ID --source HUMAN_REVIEWED_EVIDENCE_AUTHORITY
```

Acceptance of a candidate fixture always reports `provider_live_certified: false`. A separate `candidate_execution_verified` records whether the fixture satisfied the live worker/Docker predicate. Reporting lists required and actually tested coverage, every provider attempt, failures/unknown outcomes, retained check receipts and acceptance reference. Successful terminal outputs are required for every derived role slice. Tool requests, partial results and schema validity alone cannot qualify a responsibility. A clean export requires actual acceptance, separate intent alignment and runtime-proven independent review. Unexpected failed checks, rejected reviews, failed/blocked outputs and unknown provider outcomes prevent promotion; preserve them and diagnose a separate evaluation rather than deleting/relabeling attempts.

Promotion is a separate explicit operator action. It exports new production route records for exactly the successfully tested role/size/risk/effort slices and preserves old records. It does not install them globally, overwrite a qualification, alter an active task pin, or infer an untested role/effort/size.

Two distinct clocks govern candidate evaluation and production eligibility:
1. **Evaluation permission**: bounded at <= 7200 seconds, set only by `candidate-evaluation/v1` `expires_at`, and checked by `authorize` and `frozen`. This authority blocks candidate dispatch and promotion after expiry; no command or promotion path can extend it.
2. **Qualification evidence validity**: new qualification objects minted on promotion use schema `qualification-evidence/v1` and receive a fixed 604800-second evidence TTL (`EVIDENCE_TTL_SECONDS`). The promotion clock sets `evidence_issued_at` at promotion time and `evidence_expires_at = evidence_issued_at + 604800` seconds (timezone-aware UTC). Production `select_route` trusts `evidence_expires_at` for eligibility, retaining `evaluation_expires_at` purely for audit lineage. Production route selection is blocked after `evidence_expires_at` passes.

Legacy qualification objects containing `expires_at` and lacking schema `qualification-evidence/v1` retain existing selector behavior: production selection evaluates `expires_at` directly, leaving historical routes expired.

Account observations remain a third independent clock: `auth-observation/v1` observations expire after 120 seconds and are never lengthened by qualification evidence.

One representative fixture is bounded evidence, not a population success rate, proof of semantic dependency closure, or qualification for every task. A fixture qualifies only its exact tested role, size, risk, and effort slices. Requested model/effort remain distinct from independently confirmed inference identity. Neither clock can be extended by command or configuration.

## Account-source witness

```sh
mark2 qualify-context --project FIXTURE --provider-config FINAL_PROVIDER.json --route-file CANDIDATE_ROUTE.json --source HUMAN_AUTHORITY
```

This performs pinned executable/catalog checks, supported login-status and sanitized account/quota reads. It preserves observed denied eligibility. It compares the metadata source context with the inference transport's fixed ChatGPT settings and exports an exact, reviewable context case and evidence. It creates no model request and changes no authentication, installation or qualification resource. Review and package the case/evidence separately before live candidate inference. A metadata witness establishes no model entitlement or task qualification. Existing context cases must be retained unchanged.

Prepare a separate immutable installation after maintenance and context-resource updates. Build an internal wheel/archive, install its declared dependencies into a new environment, and run all qualification fixtures through that installed launcher outside the source checkout. Preserve original active installations. Update a project's new-task selection only through `upgrade` preview and exact transaction apply. Relocation requires new absolute configuration references and matching qualification; Python/platform and account prerequisites remain explicit.

An old unknown outcome is never settled by creating another task. A separately authorized future evaluation must acknowledge and preserve predecessor exposure, receive separate usage/plan authority and remain visible beside it. See [provider evidence and recovery](provider-recovery.md#historical-unknown-and-a-separate-future-evaluation) for exact prerequisites. Maintenance of the runtime alone does not authorize that live evaluation.

See [implementation submission and verification](implementation-verification-handoff.md) for worker-result/v2, explicit pending verification, restart/recovery semantics, legacy contract limits and candidate completion gates.

See [reviewer judgment and runtime provenance](reviewer-provenance.md) for review-judgment/v1, bound-review/v1, exact acceptance proof and completed-response rejection accounting. Raw judgment and runtime bindings are separate; historical invalid reviews remain invalid.

## Explicit readiness fixture revision

Future readiness evaluations use **readiness/v2**, preserving the original specification and historical oracle. See [revision, coverage and offline evidence](readiness-fixture-v2.md). Freeze its public cases before inference; the conflict-plus-missing-price counterexample is known regression evidence, not held-out evidence. Assign both `C-readiness` (51 owner tests plus worker tests) and `C-known-regression` to the implementation item before plan freeze. Tests and reviewer approval still require separate host alignment to actual intent; mixed missing/future timestamp reason precedence remains an explicitly excluded ambiguity. Offline reference validation and prepared reviewer challenges confer no live qualification.

The subsequent [readiness/v3 packaging transport probe](readiness-fixture-v3.md) repairs the worker case-table envelope but exposes an aggregate reviewer-packet overflow. New readiness live execution now requires an exact passing installed-runtime transport report; the current v3 report is BLOCKED. Do not use v2 again or treat worker-only success as full fixture readiness. All public semantic cases and exclusions remain unchanged.

The current fixture packaging is [readiness/v4](readiness-fixture-v4.md): readable literal defaults and explicit per-case deltas decode to the full unchanged v2/v3 object. New live fixture execution requires explicit v4 selection and matching successful installed-runtime transport evidence for worker envelopes, accumulated context and the complete reviewer packet, with representative output headroom and preserved v2/v3 negative controls. This gate is offline evidence only; qualification/acceptance requirements remain unchanged.

Current implementer assignments use [runtime-owned submission provenance](implementation-provenance.md): worker-task/v5, implementation-judgment/v1 and bound-submission/v1. Legacy v4/v2 schemas and validation remain unchanged. A complete admitted invocation and current Gateway source/receipt proof are required before coordinator verification. Recovered responses stay quarantined; no rejected/unknown result is replayed or refunded. New runtime/schema/instruction bytes require a separate installation and fresh readiness/v4 transport evidence before separately authorized live use.
