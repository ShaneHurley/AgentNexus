# Interrupted provider calls: evidence and offline recovery

The pre-journal transport kept stdout/stderr only in memory. Timeout, cancellation, overflow or a parsing error could discard identifiers and terminal output while the temporary directory was removed. The durable admission remained, but there was no response evidence with which to reconcile it. This repair captures future calls; it cannot reconstruct evidence that was never retained.

## Private invocation journal

Supported runtime Codex dispatch now creates a private journal after durable admission and before starting provider diagnostics/inference. Its binding includes project/task/run, exact operation key and epoch, admitted argument hash and request reference, serialized invocation hash, provider configuration/route references, exact plan/grant and original installation reference. Every durable journal head is a content-addressed artifact anchored by an immutable runtime event. A caller-imported JSON file is not accepted as proof.

Capture records UTC timestamps, process start/PID/exit status and local termination requests, observed thread/turn/request identifiers, protocol event types, byte counts and hashes. It preserves response material only when it has the exact supported envelope shape and matches the frozen role or advertised tool schema. Unsupported JSON commentary, malformed data and unexpected payload fields retain diagnostic hashes, not their bodies. Reasoning events contain type metadata only. Stderr contains counts/hash only. Detected credential-bearing response material is omitted and makes recovery unavailable. Legitimate terminal response/proposed file contents remain sensitive private artifacts; public CLI evidence reports expose references rather than response contents.

Per-call capture is bounded: one million observed transport bytes, 512,000 bytes per line, 256 protocol events and 128,000 bytes per journal head. Exceeding capture bounds is explicit and blocks reconciliation. Snapshots and lifecycle records are durable before temporary-directory cleanup. A process or host crash can leave an open prefix; it is diagnostic evidence, not a complete recovery proof.

Evidence is retained for timeout, local cancellation, nonzero process exit, output overflow and parser failure. Persistence failure stops ordinary dispatch, is reported in the error and uncertain invocation record, and blocks trusting an earlier prefix. If the database itself is unavailable, the previously admitted unresolved operation remains the safety boundary; failures are never treated as permission to replay.

Direct low-level transport tests/callers without a bound runtime task have no task journal. The supported CLI runtime path supplies one. Diagnostic `--version`/login-status probes are not model invocations and do not retain their raw outputs in invocation evidence.

## Supported commands

```sh
mark2 provider-evidence --project PATH --task ID --operation-key 'provider:EXACT_KEY'
mark2 reconcile-provider --project PATH --task ID --operation-key 'provider:EXACT_KEY' --source OPERATOR_AUTHORITY_REFERENCE
```

Both commands are local. They perform no inference, network lookup, provider resume or gateway effect. The bridge forwards them normally: `ide-bridge daily-coder mark2 --cwd PATH -- provider-evidence ...`. Use the task's original compatible installation. This maintenance prepares a replacement separately; it does not update an active installation in place.

`provider-evidence` reports available metadata without settling the invocation. Local termination, silence, missing history, incomplete events, malformed responses or `turn.failed` do not prove that a request was rejected before remote acceptance. A complete invalid-role response can establish that output was observed while still being insufficient for safe proposal recovery. Unknown outcomes and reservations remain explicit.

`reconcile-provider` requires explicit operator authority and a runtime-anchored, closed, bounded journal with an observed terminal completion. It verifies exact task/operation/request/configuration/route/installation/admission bindings and unchanged plan, grant, policy, intent and source. It reuses the full Codex protocol parser and live dispatch's role, tool and independent-review provenance validation. Identifier conflicts, persistence failures, omitted sensitive payloads, truncated captures, stale sources and missing journals reject recovery.

A valid terminal response followed by a local hang can be reconciled. Accounting becomes known only through that explicit validated-proof operation: the reservation remains recorded with its original amount and becomes **settled**, the consumed operation is **not refunded**, and the original unknown-outcome event remains in history. This is not releasing an unknown reservation based on process termination. Other unresolved operations keep the task uncertain; cancellation and scope suspension remain authoritative. Otherwise the task stops at `CHECKPOINTED`, rather than becoming runnable automatically.

Recovered output and tool requests are stored as **quarantined response artifacts**. The settled invocation is labeled `RECOVERED_RESPONSE_ONLY`; normal worker replay rejects it. No recovered tool request runs automatically, and this result cannot stand in for a successful worker/reviewer result or route qualification. An operator must inspect the proposal; any later effect/inference needs explicit current authority and a separately accounted operation identity. Repeating reconciliation returns the same proof without execution or another accounting change.

## Outcome lookup limits

The pinned executable is `codex-cli 0.164.0-alpha.11.1`, SHA-256 `50ab38ba21d0d9f8346f32f41848382f15b556190f3c7a07e885a4fb73e379c8`. Its `exec --help` says `--ephemeral` does not persist session files. This adapter uses that flag plus per-call temporary `sqlite_home` and `log_dir` directories.

The [official app-server documentation](https://learn.chatgpt.com/docs/app-server#read-a-stored-thread-without-resuming) describes `thread/read` as reading stored thread data by thread ID. It does not establish a durable remote outcome lookup for a torn-down ephemeral `exec` call. Mark 2's operation key is local; it is not a documented remote inference idempotency or outcome-lookup key. A temporary schema directory found on this host did not have matching exact-version provenance, so it was not used to certify additional pinned capabilities.

No supported durable remote outcome lookup has been established for this configured transport. This repair adds no such command. `exec resume`, a new turn, changing from ephemeral to persistent operation, or a fresh request is not an outcome lookup and is not invoked as recovery. An absent thread cannot be interpreted as remote rejection.

## Historical unknown and a separate future evaluation

Task `5b28a67a-f86c-41ee-876b-67d572712a6d`, its original installation, unknown provider key/reservation and qualification evidence remain unchanged. It has no journal from this implementation. Do not backfill invented terminal evidence, run the new reconciler against it as if its installation matched, delete rows or return its reserved allowance. The historical attempt remains unresolved unless sufficient independently reliable evidence becomes available through a genuinely supported path.

An irrecoverable old attempt need not be relabeled successful or rejected to authorize different future work. **A new bounded candidate evaluation requires a separate explicit human request**, which this maintenance does not provide. That authorization must:

1. Acknowledge the old task/key and outstanding unknown subscription exposure, and explicitly authorize additional bounded usage without pretending to settle it.
2. Name a new disposable project/UUID/task, new stable operation identities, an independent evaluation objective and separate operation/time allowances. Do not clone the old in-flight request and call it recovery.
3. Select a new separately prepared installation with journal capture. Preserve the old installation and evidence. Freeze final executable, catalog location/hash, model and each intended effort configuration before matching context qualification or inference.
4. Review a frozen candidate plan, owner-reviewed source coverage and applicable oracle/negative controls; obtain the exact plan and candidate-evaluation authorities. Candidate routes remain separate from production eligibility, with only the plan's required roles/size/risk/efforts.
5. Recheck current supported subscription/account/quota eligibility at dispatch, including applicable windows and known exposure. No authentication change, API fallback or quota-reset credit is implicit.
6. Record predecessor references and both attempts in the qualification ledger. All new outcomes, including failure or uncertainty, remain visible and separately accounted. Independent live review and separate intent alignment are still required before acceptance or any explicit production qualification export.

No live inference, new candidate evaluation, route promotion or basketball retry is authorized or performed by this maintenance. The separate basketball task still requires its complete genuine route coverage before retry.

See [implementation submission and verification](implementation-verification-handoff.md) for worker-result/v2, explicit pending verification, restart/recovery semantics, legacy contract limits and candidate completion gates.

See [reviewer judgment and runtime provenance](reviewer-provenance.md) for review-judgment/v1, bound-review/v1, exact acceptance proof and completed-response rejection accounting. Raw judgment and runtime bindings are separate; historical invalid reviews remain invalid.

Current implementer assignments use [runtime-owned submission provenance](implementation-provenance.md): worker-task/v5, implementation-judgment/v1 and bound-submission/v1. Legacy v4/v2 schemas and validation remain unchanged. A complete admitted invocation and current Gateway source/receipt proof are required before coordinator verification. Recovered responses stay quarantined; no rejected/unknown result is replayed or refunded. New runtime/schema/instruction bytes require a separate installation and fresh readiness/v4 transport evidence before separately authorized live use.
