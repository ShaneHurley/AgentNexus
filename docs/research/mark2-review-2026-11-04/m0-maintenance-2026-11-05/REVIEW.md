# Independent unfavorable review and single-wave dispositions

Reviewer: separate `independent_m0_review` host agent, requested gpt-6.1-sol/high; provider-confirmed identity unavailable. Read-only, no nested agents or mutations. It inspected the actual baseline-relative diff first, original requirements/amendment and raw checks. Its frozen verdict was **REVISE**, not PASS. Reviewed pre-correction source is preserved in candidate-1, reviewed-candidate-1.diff and reviewed-candidate-1-files.json. Final actual-m0.diff and changed-functions.json identify the correction result.

## Frozen findings from the independent review

1. **P2 — Metering initialization can leak the workspace lease.** dispatch.py called provider.configuration()/store.artifact() after acquiring __workspace__, before try/finally. Either failure strands that lease until its 240-second expiry. Move throwing initialization inside the protected lease lifetime and prove no invocation/admission/retained lease on configuration or artifact failure.
2. **P2 — Valid Unicode intent can make risk assessment fail validation.** routing.py ASCII-escaped up to 1,500 source characters into the immutable v1 evidence field (max 4,000). The read-only reproduction `'é' * 1490 + ' auth'` produced a 9,091-character reason and CONTRACT_INVALID instead of high risk. Bound the serialized explanation and preserve source/span; test Unicode/control characters/long paths/match beyond snippet.
3. Required regression: historical author ROUTE_DOWNGRADE must be exercised through a fresh complete task/plan flow, not only Runtime.start.
4. Required regression: observation failure must follow an actual committed operation with retained result and no replay; directly calling best_effort is insufficient.

Review evidence at its close: R02 108 passed; R03 77 passed/1 excluded, refined 26 passed; R10 38 passed; candidate-1 Docker 21 passed/664 excluded. Missing-image/restricted-process selection correctly BLOCKED with zero execution. Full offline/installed/Python-version/final-identity gates were pending then. Reviewer explicitly required retained dispositions and final lane evidence after the one correction wave, rather than a fresh open-ended review cycle.

## Dispositions — one correction wave

| Item | Actual correction | Observed verification |
|---|---|---|
| Lease cleanup | Throwing configuration/artifact initialization moved inside try/finally; ordinary pre-admission failure leaves no new invocation and releases ownership | test_metering_setup_failure_releases_workspace_without_admission[configuration/artifact] |
| Unicode evidence bound | Normalized excerpt around match, original UTF-8 source hash, normalized span/excerpt offset, bounded matched text, ensure_ascii=False and explicit serialized-size check; no risk downgrade | test_long_encoded_explanation_retains_match_and_source_identity (Unicode/control/long prefix); test_long_unicode_sensitive_path_explanation_is_bounded |
| Historical author path | Fresh authored fixture now submits/authorizes low-risk plan and dispatches an eligible simulated implementer; a separate real-sensitive one-line fixture cannot lower its plan risk | test_fresh_author_fixture_no_longer_hits_historical_route_downgrade; test_one_line_sensitive_task_cannot_weaken_intake_risk |
| Committed effect | Actual Gateway patch is committed, then timing observer raises; changed bytes, final receipt and complete invocation remain | test_timing_failure_after_committed_patch_preserves_receipt_and_no_replay |
| Alignment clarification | Preserved inventory record is distinct from current workspace equality; source drift is reported with no execution command | test_changed_source_is_reported_separately_from_saved_inventory |

correction-focused.xml: 175 passed; correction-status.xml: 39 passed. Final candidate-2 suites also execute these cases. Corrections and checks are author dispositions; they do not turn the original reviewer verdict into an invented PASS. Independent original-intent alignment is separately retained in ALIGNMENT.md. No second open-ended source review was commissioned. Runtime qualification remains separate.
