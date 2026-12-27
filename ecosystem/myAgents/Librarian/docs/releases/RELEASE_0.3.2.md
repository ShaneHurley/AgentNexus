# Release Notes — 0.3.2 (Schema 14)

`0.3.2` is a candidate release. It builds on `0.3.1` and adds privacy controls, a stricter access gate and a parser sandbox. It is **not** signed off and not a production release. See "Status" and "Still open".

## Status
- Candidate, **not signed off**. No independent review, no signature, no SBOM or provenance.
- Clean install from the frozen package: run by the builder, install and installed checks pass.
- Installed speed: first scan time and catalog size are **over their limits** (see below).
- Upgrade test from the `0.2.2`–`0.2.4` release ZIPs: **not run**. Those ZIPs are unavailable.

## Privacy
- Redaction covers prefixed, quoted and URL-embedded secrets. Examples are `DB_PASSWORD=`, JSON `api_key`, YAML `client_secret`, passwords in URLs and `aws_secret_access_key`. `0.3.1` stored these in clear.
- The whole source is redacted before it is chunked.
- Schema 14 scrubs text that earlier versions stored unredacted. See [MIGRATION_0.3.2.md](../migrations/MIGRATION_0.3.2.md).
- Purge removes text from the catalog files, not only from the main tables. A purge that a reader blocks reports `pending` until `compact` runs.
- Forget can be enabled on an existing workspace with `enable-forget --reason`. The change is recorded in an audit event.
- Forget has CLI preview and apply: `forget` with `--preview-id` and `--reason`. A selection that changed is refused.
- `scrub` re-redacts stored text and cleans the catalog files. `compact` finishes purges that were pending.
- Rollback refuses to restore a backup taken before a forget or a redaction-rule change.

## Access
- Empty grants deny everything. The MCP server denies every tool until a grant exists.
- Registration checks the artifact's project, the declared project and every reference, both when queued and when applied. An unknown project can no longer be created through MCP.
- `project-root . <name>` covers a folder that has no project subfolders.
- `grant-project` recovers a workspace created before `0.3.2`. See [AGENT_INTEGRATION.md](../guides/AGENT_INTEGRATION.md).

## Parsing
- Plain-text parsing runs in a worker process confined by the macOS kernel. The worker is denied file reads, file writes, network access and child processes. It reads its input from its pipe only.
- Office and PDF parser workers use the same confinement.
- On other platforms no kernel sandbox is applied. Those platforms are unverified in any case.
- Damaged history copies are reported as damaged. They are no longer treated as already captured.
- Cleanup cut short during a forget, scrub or upgrade finishes the next time the workspace opens.

## Correctness and performance
- Gap handling for unanswerable questions is fixed. Parser hang and diff problems are fixed. Budget trimming is corrected.
- Identifier splitting is cached. Reviewed roots and tables are looked up once per sync.
- Search matching more than 5,000 passages is narrowed by SQLite rank before rescoring (see KNOWN_ISSUES).

## Still open (not fixed in 0.3.2)
- First scan time and catalog size limits. A repeat of the clean install and speed runs by a separate verifier.
- Upgrade test from the `0.2.2`–`0.2.4` release ZIPs.
- Independent review from a reviewer of a different model family, and the GO decision.
- Signed provenance and SBOM. 100k-file scan time, catalog size and memory parity.
- Production operator identity and approval service. Physical filing stays off (`physical_filing: false`).
- OCR is not supported.
- Windows and Linux are unverified.
- The ten-task pilot has not been run.

## Speed at 100,000 files

Installed packages of `0.3.2` and `0.2.4` on the same machine, synthetic files, 5 warm-up and 30 measured queries of each kind. The machine carried some other load. No gate is closed: a separate verifier has not repeated this.

| Measure | 0.3.2 | 0.2.4 | Limit | Result |
| --- | --- | --- | --- | --- |
| Exact path, p95 | 11 ms | 6.8 s | 8.5 s | met |
| Identifier, p95 | 2.8 s | 9.7 s | 12.2 s | met |
| Broad, median | 3.6 s | 9.3 s | 4.7 s | met |
| Peak memory, first scan | 254 MiB | 325 MiB | 406 MiB | met |
| First scan | 158 s | 45 s | 56 s | **not met** |
| Catalog size | 1044 MiB | 402 MiB | 604 MiB | **not met** |

Peak memory is the librarian process; the parser process is separate. The wanted file was in the first three results in every path and identifier query, on both versions. The first broad query of a new process took up to 8.5 s once and about 3.7 s otherwise.

First scan and catalog size are over because `0.3.x` also stores a current-passage index and a symbol index, and keeps passage text more than once. Meeting these limits needs a change to the database design.
