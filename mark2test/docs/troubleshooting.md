# Diagnostics and recovery

| Code / condition | Action |
|---|---|
| `PROJECT_BINDING` | Use `mark2 rebind --project PATH --preview`; apply its exact reviewed transaction to archive copied state and create a new UUID with empty authority/history. |
| `REBIND_PENDING` / `REBIND_IN_PROGRESS` | Finish the original saved rebind ID/hash. Its ignored archive contains the durable recovery plan; competing transactions cannot replace it. |
| `TASK_INSTALLATION` / `INSTALLATION_SELECTION` | Run `mark2 installation --project PATH --task ID` for an existing task, or omit `--task` for the new-task default. Use the returned launcher arguments. |
| `INSTALLATION_CHANGED` / `INSTALLATION_HASH` | Restore the preserved version bytes or review a separate versioned installation. Never regenerate hashes to make an active task inherit changed code. |
| `PRIVATE_TRACKED` / `PRIVATE_EXPOSED` | Stop private-state creation. Review Git tracking/ignore rules; no tracked data is deleted automatically. |
| `SETUP_STALE` | Inspect changed inputs and generate a new preview. Applying another hash is not a repair. |
| `SETUP_CONFLICT` | Preserve edited host blocks. Compare current, prior and proposed content explicitly. |
| `INFERENCE_CONTEXT_UNQUALIFIED` | Metadata and inference pins or source context do not match a packaged verified case. A metadata observation alone is insufficient; a different HOME, CODEX_HOME, catalog, effort, or executable does not inherit another pin's qualification. |
| `QUOTA_LIMITED` / `QUOTA_UNKNOWN` | Preserve the same checkpoint. Every required window and explicit backend ordinary-usage permission must recover through a fresh read; reset timestamps do not establish eligibility. |
| `AUTH_INTERACTIVE_REQUIRED` | Finish the supported CLI sign-in if required, then retry the same checkpoint with fresh metadata. No credential export or method conversion is required. |
| `AUTH_CHANGED` / `ACCOUNT_UNKNOWN` | Preserve old pins. Use status recovery keys for current human task-wide reassessment; unknown identity is never inferred. |
| `DECISION_CHOICE` / `DECISION_INCOMPLETE` | Resolve and store the complete decision artifact before plan approval; a digest label cannot replace design contents. |
| `PACKET_INTENT` / `PACKET_DESIGN` | Rebuild the worker card from the approved item and frozen decision; preserve the exact objective, invariants and local-choice bounds. |
| `WORKSPACE_STALE` | Inspect actual changes, preserve unrelated work, and replace only affected plan/authority pins. |
| `DEPENDENCY_PENDING` | Finish and record the predecessor work item. A valid DAG alone does not permit out-of-order writes. |
| `POLICY_STALE` | Project restrictions changed after authorization. Reassess before effects. |
| `ISOLATION_REQUIRED` | Select a pinned Docker check, or explicitly opt into local unisolated checks before authorization. |
| `RECONCILIATION_REQUIRED` / `UNCERTAIN` | Never blindly retry. `mark2 reconcile --task ID --operation-key KEY` can prove a committed patch. For newly journaled provider calls, inspect `provider-evidence` and use explicit `reconcile-provider --source AUTHORITY_REFERENCE` only with sufficient exact terminal proof. Recovered requests remain quarantined; missing or incomplete evidence keeps the reservation uncertain. See [provider recovery](provider-recovery.md). |
| `REFERENCE_DENIED` / context overflow | Repair recipient-specific read grants or split the task. Preserve protected intent and authority fields. |
| `REVIEW_PROVENANCE` | Imported reviewer flags cannot prove independence. Use a distinct runtime-recorded qualified reviewer invocation with access to the actual diff. |
| `CHECK_FAILED` | Inspect retained stdout/stderr and method applicability. Empty/skipped/flaky runs and changed copied inputs cannot prove completion. |
| Codex version mismatch | Keep inference disabled. Qualify the exact installed binary, catalog and tool-denial behavior before adding a version; changing a version string alone is insufficient. |
| Worker unavailable | No image pull or installation is implicit. Record the missing prerequisite and use a supported explicit path. |

`doctor --metadata-only` runs no repository-provided scripts, inference, login or Docker worker. `doctor --probe-worker IMAGE@sha256:...` is explicit image metadata inspection. Actual container execution is a separate gateway check.

No daemon or automatic wake is installed. Checkpoint output contains a working manual resume command. Unknown quota reset windows remain unknown; a new chat does not replenish shared allowance. Cancelling increments the epoch before any new dispatch.


## Task-specific actionable status (external M0 maintenance)

`mark2 status --project PROJECT --task TASK` returns `actionable-status/v1`.
The legacy status list remains available and includes per-task diagnostics.
A successful status command means the diagnostic read succeeded; inspect
`task_accepted` and the preserved task status separately.

`next_safe_action` contains a pinned read-only argv, an exact artifact/operator
requirement, or explicit `NONE`. Unknown operations always require evidence
inspection, never blind inference retry. Cancellation, lease ownership, finite
budget, installation identity, checkpoint freshness and original-intent
alignment remain authoritative. A checkpoint action lists preflight requirements;
it does not promise that continuation is currently eligible. Missing Docker,
route, oracle, context or alignment evidence produces a distinct blocker when
observed by the CLI. Later status derives only durable/current records, not a
forgotten historical error.

`usage` covers the whole task episode, including rejected and uncertain provider
attempts. `known_partial_totals` and category coverage distinguish known counts
from exact totals. Cached input and reasoning output are not added a second time.
Byte/token estimates, reported tokens, observed cash, estimated credits, included
allowance and externally attributed host observations remain distinct. Metering
cannot reconcile execution, refund uncertain exposure or authorize replay.

Old tasks retain their exact installation pins. Restore the original immutable
installation if its bytes are missing; do not rehash a modified installation.
New externally maintained candidates require their own qualification and promotion
decisions. These maintenance checks are not Mark 2 acceptance or live qualification.
