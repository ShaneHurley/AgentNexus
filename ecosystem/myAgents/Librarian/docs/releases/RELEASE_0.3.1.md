# Release Notes — 0.3.1 (Schema 13)

`0.3.1` replaces the unreleased `0.3.0` candidate. It keeps `0.3.0` scope and fixes the defects found in three independent read-only audits. It is **not** a production release: see "Still open".

## Security and isolation
- One grant contract (`scope.require_project_grant`): grants are bound to the policy epoch, fail closed once any grant exists, and onboarding now creates the owner grants.
- `project_map`, `related`, review pages and the MCP server no longer leak other projects, revoked projects, or secret filenames; one revoked project no longer denies calls for an authorized one.
- `forget_events` of every target type (project, document, revision, path, version, content key) are enforced in SQL, in derived indexes and after `backup`/`restore`.
- `scan` passes the workspace policy to extraction, so custom canaries are redacted before storage.
- `history_export` refuses to write raw bytes that match an active redaction rule; `--redacted` writes redacted bytes.
- Upgrade rollback rejects path traversal and swaps files atomically; `restore` rejects unlisted files and a tampered policy epoch.
- The Office parser worker runs the same package as its parent, scans PDFs recursively for scripts and actions, rejects backslash paths in DOCX archives, counts real decompressed bytes, blocks fork/spawn/dlopen and file writes, and is watched by a parent-side memory limit (macOS has no working `RLIMIT_AS`).
- Physical filing stays disabled: `moves.execute` and `recovery.recover` now refuse to run unless the workspace policy enables moves.

## Correctness
- Pinned context packets are keyed on whether their generation is still the latest.
- `lookup(mode="reuse")` ranks identifier matches by term coverage instead of path order; case-collision, `resume` (task ids vs technical tokens such as `utf-8`) and `compare` (duplicate operands) are fixed.
- Plain-prose file mentions (for example `src/rank.py` in a handoff note) are surfaced as untrusted `reusable_part` candidates; they never gain authority.
- Obligation coverage guards, project-scoped limits, task-kind inference and stale-reference handling are tightened.
- Job crashes no longer leave a job in `running`; interrupted refresh journal rows are closed on recovery.

## Performance
- Schema 13 makes exact identifier search independent of catalog size (round-5 `R5-13`: 3.5x at 20k files in `0.3.0`, about 1.0x now).

## Gate changes
- `N23-12` (identifier words match camelCase code) and `N23-16` (secrets are redacted in excerpts) are deliberate improvements. The pinned round-8 gates that asserted the old limitation are dropped from `verify_release.py --only`; `tests/test_v031_n23.py` asserts the new behaviour. `repair_checks/round8/SHA256SUMS` is unchanged.

## Still open (not fixed in 0.3.1)
- Different-family reviewer sign-off (`E01`), live AgentNexus host test (`E02`) and the real-copy pilot (`E03`).
- Production operator identity/approval service, process isolation for plain-text parsing, and physical filing (`physical_filing: false`).
- 100k-file scan time, catalog size and memory are not reduced relative to `0.3.0`; only exact-identifier search was fixed.
- `docs publish` with several projects still writes to one `docs/` folder; existing in-place `docs/` pages stay blocked.
- `simulate_relocation_on_clone` still switches `LIBRARIAN_HOME` for the duration of the call.
- Task review flags set by imported legacy handoffs stay sticky after an unblock (a pinned `R03` test requires this).
- `lookup` still raises `insufficient_budget` for `compare`, `resume` and `related` instead of shrinking the page.
