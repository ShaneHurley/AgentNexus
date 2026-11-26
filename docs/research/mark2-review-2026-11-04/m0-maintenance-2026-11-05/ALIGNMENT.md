# Independent original-intent alignment

Assessor: separate read-only `m0_alignment` host agent; requested gpt-6.1-sol/high, provider-confirmed identity unavailable. No suites independently rerun by assessor. It read the complete mission/amendment, frozen plan, baseline-relative diff, correction cases, review dispositions and final raw evidence. The following is its final evidence-only assessment, retained by the maintenance parent.

**Verdict: ALIGNED with the authorized external M0 maintenance scope.** No implementation-alignment blocker remains within the frozen criteria. This is an evidence-only original-intent assessment, not Mark 2 acceptance, live qualification, or a post-correction code-review PASS.

“TESTED” below means observed test evidence; the assessor did not independently rerun the suites.

| Criterion | Status | Observed evidence |
|---|---|---|
| External maintenance; R01 → R02 → R03 → R10 only | REVIEWED_ONLY | Frozen plan, final diff/inventory and closeout remain within the selected scope. |
| Preserve unrelated dirty/untracked work | TESTED | No baseline path missing or unexpectedly modified; final inventory hashes match current files. |
| Preserve installation, authority and historical evidence | TESTED | Independently rehashed 1,102 protected installation/handoff files and 26 historical databases: zero mismatches. HEAD/branch unchanged; staged diff empty. |
| Explicit lanes and exclusion accounting | TESTED | Final runs collect 694 cases; offline/environment selection reports selected/excluded counts. |
| Offline without Docker prerequisites | TESTED | Python 3.10 and 3.12 each: 655 passed, 39 excluded, zero skipped/errors, exit 0. |
| Selected Docker/installed/process execution | TESTED | Docker 21 passed; installed transport 17 passed; process inspection 1 passed; matching JUnit and exit 0. |
| Missing prerequisites cannot produce skip-green | TESTED | Missing image and bundle each explicitly BLOCKED, exit 4, zero executed. |
| CI Python matrix and pinned Docker preparation | REVIEWED_ONLY | Workflow preserves 3.10/3.12 and explicit digest preparation. Hosted Actions execution remains unobserved. |
| R02 benign author words and sensitive inflections/paths | TESTED | Positive/negative, separators, mixed evidence, one-line sensitivity and explicit higher-risk cases pass. |
| R02 fresh historical ROUTE_DOWNGRADE regression | TESTED | Corrected fresh authored task submits/authorizes its plan and dispatches an eligible simulated route; true-sensitive downgrade remains rejected. |
| R02 bounded explanations | TESTED | Correction cases cover Unicode, control characters, long prefixes/paths and preserved source identity. |
| R03 admission, disposition and failed-attempt metering | TESTED | Success, rejected tools/output, invalid JSON, partial/unknown timeouts and recovery cases retain evidence. |
| R03 idempotency and accounting/execution separation | TESTED | Duplicate ingestion, append correction and journal fallback cases preserve exactly-once totals without settling uncertain execution. |
| R03 unknowns, subsets and host attribution | TESTED | Partial/null aggregates, cache/reasoning subset semantics, estimates and separately attributed host observations are covered. |
| R03 committed effect survives telemetry failure | TESTED | Corrected case commits an actual patch, injects observer failure, and retains changed bytes, receipt and completed invocation. |
| R10 actionable persisted states and failures | TESTED | Status matrix covers terminal/nonterminal states, blockers, parser-backed commands, lease/budget/checkpoint boundaries and unknown-effect refusal. |
| R10 preserved records versus current workspace | TESTED | Source-drift correction reports workspace_current=False, WORKSPACE_STALE and no execution command. |
| Side-by-side candidate and installed imports | TESTED | Candidate-2 installation, 113 installed semantic cases and complete DISTRIBUTION_VERIFIED evidence establish installed imports without checkout-path substitution. |
| Resources, projections and compatibility | TESTED | Resource/projection checks pass; schema-1 storage and legacy-reader/recovery cases remain covered; no database migration. |
| Independent unfavorable review and one correction wave | REVIEWED_ONLY | Original REVISE retained; two source findings and required regressions have named corrections and targeted/final verification. No replacement reviewer PASS is claimed. |
| Qualification proposal and M1 preparation | REVIEWED_ONLY | Separate bounded proposal remains unexecuted. M1 contains correct scope, methods and proposed finite limits; no M1 execution occurred. |
| Actual host episode tokens, credits and cash | UNVERIFIED | Closeout preserves unknowns. Simulated usage is not the maintenance bill. |
| Live qualification/general coding quality | UNVERIFIED | No live inference or held-out general reliability result. Existing expired/under-covered production authority remains unchanged. |

All completed final wrappers report unchanged source `sha256:1ba070e34b6492c443a6460b8153363fcbd10b894d7728d5c5ef33c17afeee69`.

Candidate-2 wheel: `e6a1351c2ef72f6243eda41ff77b41127e923419cdba5cb35bd29812000c356e`; runtime: `1a48d4b535672b0a33aa2bc962c9b460691e03b38cf2fea26a7266ab22140228`; resources: `e101826905bea08adf21e75a285fd7f7f9e418101494422ab91d956e383466f4`.

The initial failed integrity-drift run and restricted-process blocker are retained and dispositioned, not counted as passes. Final required local lanes completed successfully. Remote CI, actual host billing, live qualification and promotion remain separate unresolved assurance claims; none may be inferred as passed or zero-cost from M0.
