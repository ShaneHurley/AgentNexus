# Capacity, timings and checked boundaries

`mark2 budget --project PATH --task ID` reports capacity without granting authority or calling a model. It works at intake, after plan submission and after authorization. `scope_status` distinguishes those stages. An unplanned zero count means no approved work has been defined; its delivery/check estimates remain unknown.

## Evidence categories

- Remaining operations and the persisted UTC deadline are enforced task ceilings. Runtime preparation is inside that deadline. Work the host performed before `start` remains unmeasured; coordinators should record intake before expensive investigation.
- `known_gateway_operation_floor` counts at least the still-required writes, current/future final checks and required reviewer invocation. Additional reads, diagnosis, retries and orchestration can increase the actual work. A lower bound fitting capacity never proves the task fits.
- `fresh_worker_protocol_minimum` and `fresh_serial_protocol_minimum` describe new assignments. A worker requesting a mutation needs a tool-proposal response and a final response. Saved responses can reduce future calls, so these values do not decide the necessary remaining-operation fit.
- Check timeout sums are configured ceilings. The substantial-cycle reference allocation follows the outline's 15/10/40/25/10 percent timeboxes for investigation, planning, implementation, verification and closeout. They are neither forecasts nor a hard end-to-end guarantee. XS/S do not acquire a mandatory phase allocation or extra delegate.
- Low/likely/high elapsed estimates remain null without calibrated evidence. Host research/decision/planning and human or idle waits remain explicitly unknown. No model call fills in missing telemetry.

## Observed intervals

`phase-observation/v1` preserves entry/exit plan, snapshot, revision and epoch; monotonic wall elapsed time; success/failure category; and the result artifact. Runtime-controlled intake, plan validation, packet construction, serial workers, integration checks, independent review, checkpointing and acceptance closeout are observed. Failed attempts remain in totals.

Per-phase totals can overlap nested intervals and must not be added as exclusive effort. Aggregate values cover all runtime-indexed finished observations; the latest 256 immutable references and unfinished records are returned with omission counts. A missing finish record does not prove a process remains alive. An explicit observer-storage failure preserves the authoritative operation result and leaves the timing gap visible. It cannot convert an accepted task or committed checkpoint into an execution failure.

Acceptance retains a UTC span since intake, including possible human/idle time. Its immutable timing summary describes report construction; the active closeout observation can finish afterward. Query `budget` for that later observation. Neither diagnostic timing nor a few fixture results calibrate model latency or promote a default route.

## Checked work-item boundaries

At the serial item bound, `milestone/v1` distinguishes `CHECKED_WORK_ITEM_BOUNDARY` from `PRESERVED_PARTIAL`. It requires completed approved items, the actual current source snapshot and passing current assigned checks. Empty selections, missing checks and stale check receipts cannot become checked boundaries.

The report preserves actual criterion/check evidence, unverified items, remaining approved work, every criterion's pending final judgment, and final review/alignment/acceptance gates. `overall_accepted` is always false. A checked unit does not prove a semantically complete feature; coherence must come from the reviewed plan. Automatic capacity-based selection of a multi-item milestone still requires a separately reviewed grouping and calibrated capacity evidence.

## Granularity proposals

```sh
mark2 granularity --file PLAN.json
mark2 granularity --file PLAN.json --coalesce W-1 W-2 W-3
```

The read-only advisor identifies same-role linear chains without intermediate assigned-check barriers. It suppresses grouping across role/check/branch boundaries. Expected savings remain unknown until measured. The optional coalescing command returns a deep-copied, validated, unsubmitted plan with combined ownership and preserved check/dependency relationships. It does not modify the existing plan, work-item state or grant.

Review semantic coherence and preserved partial work before submitting a replacement plan and recording a fresh exact authorization. Topology alone is not evidence that grouping improves accepted outcomes. This tool provides an explicit proposal seam; measured grouping benefits and automatic milestone selection remain open validation work.
