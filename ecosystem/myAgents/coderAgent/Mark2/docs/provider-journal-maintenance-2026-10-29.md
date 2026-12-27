# Provider evidence maintenance — October 29, 2026

Result: **future interrupted provider calls now retain bounded private evidence and have an offline, exact-proof reconciliation path. Historical task `5b28a67a-f86c-41ee-876b-67d572712a6d` remains unrecovered and unchanged.** No live inference, candidate evaluation, route promotion or basketball retry occurred.

The diagnosed gap was in `CodexCLIProvider._run`: stdout/stderr existed only in memory and disappeared on timeout/cancellation/error as the process and temporary directory were cleaned up. The durable admission and uncertain reservation survived without response evidence.

The new journal binds the exact task, run, operation, request, provider configuration, route, plan/grant, epoch and installation. Private immutable artifacts and runtime journal events retain process lifecycle, timestamps, observed provider IDs, protocol types, counts/hashes and schema-filtered response material. Reasoning bodies, raw stderr, credentials detected in payloads, unsupported JSON commentary and arbitrary diagnostic fields are omitted. Incomplete, malformed, oversized, mismatched or persistence-failed captures cannot settle uncertainty.

Supported commands:

```sh
mark2 provider-evidence --project PATH --task ID --operation-key 'provider:EXACT_KEY'
mark2 reconcile-provider --project PATH --task ID --operation-key 'provider:EXACT_KEY' --source OPERATOR_AUTHORITY_REFERENCE
```

These are local evidence operations, not provider lookup or retry commands. Reconciliation reuses the existing protocol parser and dispatch's role/tool/reviewer validation. An exact valid terminal response followed by a hang can be recovered as `RECOVERED_RESPONSE_ONLY`. Its proposed tools remain quarantined and normal worker replay rejects it. Explicit proof-based settlement preserves the reservation record/amount and never refunds the consumed operation; other unknown operations and cancellation/suspension remain authoritative. No automatic task continuation or effect execution is introduced.

The pinned `codex-cli 0.164.0-alpha.11.1` help confirms that `--ephemeral` does not persist session files; this transport also removes its per-call SQLite/log directory. No supported durable remote outcome lookup is established for that configuration. `thread/read` is documented stored-history access, not proof of a remote outcome after ephemeral teardown. No recovery command was invented to query by Mark 2's local operation key. See [detailed recovery limits and future-evaluation prerequisites](provider-recovery.md).

## Changed files

- `src/mark2/provider_journal.py`: bounded private stream capture, filtering and evidence summaries.
- `src/mark2/providers/base.py`, `providers/codex_subscription.py`: invocation sink and durable lifecycle/protocol capture through cleanup and failure.
- `src/mark2/dispatch.py`, `state.py`: journal binding, explicit persistence failures, preserved uncertainty and shared response validation.
- `src/mark2/recovery.py`, `cli.py`: offline proof checks, response quarantine and supported commands.
- `tests/test_provider_journal.py`: 27 deterministic subprocess/recovery/privacy regressions.
- `scripts/verify_distribution.py`: installed-wheel command and fake-process recovery regression outside the source checkout.
- `docs/provider-recovery.md`, `quickstart.md`, `troubleshooting.md`, `candidate-qualification.md`: semantics, limits and separate future authority.
- Regenerated `resources/runtime-integrity.json` and `resources/manifest.json`.

## Verification

| Check | Evidence |
|---|---|
| Full runtime regression with pinned Docker | **423 passed**, zero skips, 133.65 seconds |
| Relevant provider/journal/recovery/authority regression | **106 passed** |
| Bridge regression | **4 passed** |
| Fake subprocess matrix | No output, partial events, terminal response then hang, malformed output, nonzero exit, cancellation, overflow, invalid schemas, conflicting IDs, sensitive/unsupported JSON, persistence failures, missing legacy journals and bounded event spam |
| Offline recovery | Exact valid terminal proof only; mismatched task/key/request/configuration/epoch/installation and stale/missing/incomplete evidence reject; recovered tools never execute; invocation replay rejects; debit never refunded |
| Packaging | Installed wheel commands and one full fake-process recovery/CLI regression outside checkout; source archive; two actual pinned-Docker acceptance fixtures and expected diagnostic-negative fixture |
| Static/resources | Compilation, Ruff `E9,F63,F7,F82`, 95 packaged assets, deterministic integrity/projection checks, scoped whitespace |
| Independent review | Privacy finding corrected with exact envelope and frozen role/tool schema filtering; final review: no remaining actionable findings |
| Preservation | **2,225 historical bundle entries byte-for-byte unchanged**; all qualification resources equal their preserved installed originals |

Initial maintenance test iterations exposed a sandboxed `ps` permission issue and fake-provider effort/acceptance expectation mistakes. They were corrected and rerun, not counted as live evidence. The separate verification record retains these dispositions.

## Separate replacement installation

```sh
"/Users/shurley/Documents/AgentNexus/mark 2/dist/provider-journal-repair-20261029/venv/bin/mark2" --help
```

Bundle: `mark 2/dist/provider-journal-repair-20261029/`. `installation.json` records exact launcher arguments and hashes; `verification.json`, `regression.log`, `distribution.log` and `preservation-before.json` retain check evidence. The new environment was installed from an internal wheel and separate offline dependency wheelhouse, then inspected from `/tmp` without Nexus source on its import path. No existing installation was overwritten or project selected.

- Resource hash: `sha256:124122c6ec76573c3fbd88701e9b7c4e215b5d7ff36b85221d007a2d53c96c3f`.
- Runtime hash: `sha256:1455d4e024299398327baa52a7c15ed78c4ddfbc473df3a2fc720ea012815185`.
- Installed wheel SHA-256: `0263f8d2d7fdb10dfaec06605df5508715d05b0d669ad1d500f904207e740eab`.
- Source tree hash: `sha256:641e8ca8342cf3e8bab2a64817d017c127363b1b5838a1ac2649dc64744a7818` (src/scripts/tests; documentation excluded).

The historical installation still has its original resource/runtime hashes, task, unknown invocation and reservation. This new build cannot manufacture missing historical evidence and was not used to reconcile that task.

A future candidate evaluation requires **new explicit human authorization acknowledging the old unresolved exposure**, a new disposable project/task and operation identities, separately bounded usage, a separately selected installation, frozen final provider configuration and matching context evidence, current subscription eligibility, an exact authorized candidate plan/oracle, independent review and separate intent alignment. Both attempts must remain in the qualification ledger. New work cannot settle, erase or conceal the old unknown, and maintenance authority does not authorize that future live work.
