# Reviewer judgment, runtime provenance and rejected completions

The default model output is `review-judgment/v1`: only `schema`, `verdict`, `findings` and `evidence_refs`. The model supplies judgment and citations. It supplies no reviewer/author IDs, independence flags, task/plan/snapshot bindings or runtime-bound approval.

The runtime builds `bound-review/v1` separately. It records the actual admitted operation and reviewer context, all known author contexts and their independently checked separation, exact plan/grant/installation/epoch, current snapshot and runtime-built source/diff/check packet. Its `judgment_ref` identifies the raw unchanged model judgment; `response_ref` identifies the immutable output/tool envelope; `invocation_ref` identifies the immutable invocation record before the bound-reference link is added. These are distinct artifacts. The actual completed invocation and immutable provider-result event link the bound artifact atomically. Nothing overwrites a raw response to manufacture provenance.

Acceptance verifies the bound artifact against the actual completed non-simulated reviewer invocation, exact admission arguments/request/event, immutable response/judgment/invocation evidence, all author contexts and the current diff/source/check packet. It then requires approval/resolved findings and separate intent alignment. A caller-created artifact, copied approval, changed packet, stale snapshot, self-review or `independent: true` alone is insufficient. Read-only alignment-source reads do not change the review packet; changed source or current check evidence does.

`dispatch` returns raw `output` plus a separate `bound_review`; its record has `judgment_ref` and `bound_review_ref`. `orchestrate` caches the bound artifact and returns it through `review_ref`. Pass that artifact's JSON to `accept --review-file` alongside a separately authored `--alignment-file`; raw judgment alone cannot authorize acceptance. Candidate reporting requires the successful bound reviewer record and the accepted independently reviewed/aligned fixture before a clean explicit export. It retains rejected attempts even when their raw text says APPROVE.

## Completed response rejected by validation

`REJECTED_RESULT` means a completed response was durably observed but its proposed result failed validation. It does **not** mean the provider rejected the request before acceptance. Recording it requires all of the following:

- The live provider call returned an output, then the explicit result-validation phase failed.
- Its runtime-anchored latest journal is closed, bounded and complete, with a retained terminal response and no capture omission or evidence-persistence failure.
- Exact project/task/run/operation/epoch/request/plan/grant/configuration/route/installation bindings match the immutable admission evidence.
- The full supported protocol parser successfully reparses the captured invocation, and its output, tool proposals, provider request ID and reported usage exactly equal the returned response.
- Existing ownership/lease/epoch/authority checks still hold while rejection and accounting commit atomically.

The raw rejected response and proof remain private immutable artifacts. The consumed operation stays consumed: the existing reservation becomes settled at its original amount, with no increment/refund of the remaining allowance. The task remains stopped/checkpointed, or retains cancellation/suspension/other unresolved uncertainty. A same-key invocation raises `PROVIDER_RESULT_REJECTED`; it does not replay inference or tool requests. No automatic replacement call is authorized. The CLI exposes the known disposition and proof references; `provider-evidence` reports operation/result/reservation status without response bodies.

Missing/incomplete journals, parser failure, output overflow, omitted sensitive/invalid-schema material, mismatched capture, generic process/state errors and persistence failures remain conservative uncertainty. `remote_acceptance: accepted`, a terminal marker or token counts alone are insufficient. In particular, the privacy filter deliberately omits role-schema-invalid or sensitive payloads; without retained complete reparseable evidence this repair cannot classify them as proven rejected completions. This is a bounded supported proof path, not blanket exception relabeling.

The same exact capture/binding/protocol proof is reused for explicit offline recovery. A recovered judgment remains `RECOVERED_RESPONSE_ONLY` in quarantine and creates no bound review, work-item completion, acceptance, tool execution or qualification. A terminal response followed by a hang remains on that explicit quarantine path; it is not automatically settled by live dispatch.

## Legacy and historical limits

The existing code-review/v2 schema and old installations are unchanged. An explicit low-level reviewer packet selector `{"review_contract":"code-review/v2"}` retains strict legacy validation, including exact old identity fields and independence value. A legacy wrong-ID response is rejected; the runtime never strips or rewrites its bad fields into a valid new judgment. Legacy raw acceptance ingress can resolve only an already recorded runtime-bound legacy invocation. New default calls must return the new judgment-only contract.

No historical evaluation is reconciled or reinterpreted. Tasks `5b28a67a-f86c-41ee-876b-67d572712a6d`, `4c1a0d8b-f00d-47b1-95cb-ba6f30c1cced` and `293c9966-ec03-459c-8eef-890540db7ab4`, their reservations, journals, qualifications and original installations remain unchanged. Future tasks use a separately prepared installation; active tasks continue through their pinned launcher.

Offline fake-provider subprocess and pinned-Docker fixtures verify these gates; they are not live subscription qualification. Another live evaluation needs separate explicit bounded usage authority acknowledging retained exposure/attempts, fresh project/task/operation IDs, final frozen provider configurations with matching context evidence, current eligibility/all applicable quota windows and pinned Docker. Exact role/size/risk/effort coverage, valid final bound review, separate alignment and actual acceptance remain necessary before any expressly authorized narrow candidate export. This maintenance authorizes no live inference, historical reconciliation, route promotion, global activation, basketball retry or M2-completion claim.
