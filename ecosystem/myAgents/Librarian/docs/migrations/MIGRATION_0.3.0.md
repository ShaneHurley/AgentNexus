# Upgrade & Rollback Guide — 0.3.0 (Schemas 6–12)

## Before Upgrading
Create a verified backup using your existing installation before opening a catalog with `0.3.0`:

```sh
./librarian.sh backup --output /absolute/path/to/backup-pre-030 --workspace <name>
```

## Upgrade and compatibility (Schemas 6/7 → 8 → 9 → 10 → 11 → 12)
Opening a workspace with `0.3.0` runs `backup_attempt()` first (saving `catalog.sqlite`, `registry.sqlite`, and `policy.json` under `workspaces/<name>/upgrade-backups/<id>/`), then applies `007.sql`–`012.sql` sequentially inside `BEGIN IMMEDIATE` transactions:
- `008.sql`: seeds `policy_epochs`, `projects`, and `component_roots`.
- `009.sql`: backfills `member_intervals` from `members`/`generation_files` preserving exact historical equivalence, and populates `active_chunks_fts`.
- `010.sql`: adds `md_objects`, `md_versions`, `md_heads`, `md_search`, `md_publications`, `docs_manifests`, and `virtual_collections`.
- `011.sql`: adds the `active_chunks(rev, path)` index.
- `012.sql`: interval-backed membership (`interval_manifests`, `legacy_members`, `members`/`visible_members` views).
- Derived packet caches are invalidated (`expiry=0`) and each migration step is logged in `migrations`.

Inspect the latest migration report:

```sh
./librarian.sh migration-report --workspace <name> --json
```

## Rollback & Clean-Root Restore
Export any post-upgrade records before restoring an older backup:

```sh
./librarian.sh export-since-upgrade --output /absolute/path/to/since-upgrade.json --workspace <name>
```

To restore a verified backup into a fresh, empty `LIBRARIAN_HOME`:

```sh
LIBRARIAN_HOME=/absolute/path/to/clean-home ./librarian.sh restore \
  --from /absolute/path/to/backup-pre-030 --rebind-root /absolute/path/to/source --workspace <name>
```

Restoring rebuilds FTS indexes (`chunks_fts`, `active_chunks_fts`, and `md_search` excluding forgotten/deindexed versions) and verifies `PRAGMA integrity_check` and `PRAGMA foreign_key_check`.
