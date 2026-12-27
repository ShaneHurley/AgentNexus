# Migrate a disposable catalog to 0.2.1

Keep a copy of your existing 0.1.0 or 0.2.0 archive and a verified catalog backup before upgrading. Use a private application home (`0700`) and a disposable copy of the original source for evaluation.

## Schema 3 upgrade and map re-render

When Nexus Librarian 0.2.1 first opens a v1 (0.1.0) or v2 (0.2.0) workspace, it applies Schema 3 transactionally (`PRAGMA user_version = 3` in `catalog.sqlite` and `schema_version = 3` in `registry.sqlite`). On `map` or view generation, 0.2.1 renders generation maps under `views/v3-{generation}/` so stale `v2-{generation}` maps from 0.2.0 are superseded without mutating old snapshots.

## Backup and isolated restore

1. Validate an existing 0.1.0 or 0.2.0 backup before restoring:
   ```sh
   ./librarian.sh restore --from /path/to/backup --check --workspace <name> --json
   ```
2. Restore into a new, empty private application home with an explicit `--rebind-root`:
   ```sh
   ./librarian.sh restore --from /path/to/backup --rebind-root /path/to/source --workspace <name> --json
   ```
3. Verify `search`, `context`, and `map` on the restored workspace. Both 0.1.0 and 0.2.0 backups upgrade to Schema 3 on restore and render `views/v3-{generation}/INDEX.md`.

## Notes and invalidation

- Unscoped packets, execution plans, approvals, and unfinished registration jobs expire or are invalidated during upgrade or restore.
- Completed registration receipts remain available.
- Existing test observations that depend on changed `requirements.lock`, dependencies, or unselected stale handoff references are flagged as stale rather than reported as current verification.
