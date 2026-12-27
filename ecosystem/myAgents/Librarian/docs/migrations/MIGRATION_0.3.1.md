# Upgrade & Rollback Guide — 0.3.1 (Schema 13)

## Before upgrading
Take a verified backup with your current installation, then open the workspace with `0.3.1`:

```sh
./librarian.sh backup --output /absolute/path/to/backup-pre-031 --workspace <name>
```

## What changes
Opening a schema 6–12 workspace with `0.3.1` first runs `backup_attempt()` (catalog, registry and policy under `workspaces/<name>/upgrade-backups/<id>/`) and then applies the missing migrations in order inside `BEGIN IMMEDIATE`. Everything from `0.3.0` still applies (`007.sql`–`012.sql`, see [MIGRATION_0.3.0.md](MIGRATION_0.3.0.md)). New in `0.3.1`:

- `013.sql`: adds `symbols(normalized_symbol, rev)`, `symbols(lower(raw_symbol), rev)` and `member_intervals(rev, from_g)` so exact identifier lookups start from the symbol index and no longer scan every visible member. No data is rewritten.
- Derived packet caches are invalidated, because sealed packets now include whether their generation is still the latest.

## Rollback
`rollback_upgrade` accepts only a plain backup folder name (no path separators, no `..`, no symlinks). It stages the catalog, registry and policy first, keeps a consistent copy of the current state, then swaps catalog, registry and policy (in that order) and restores the current state if any swap fails.

```sh
./librarian.sh export-since-upgrade --output /absolute/path/to/since-upgrade.json --workspace <name>
```

Restoring an older backup into a clean home is unchanged:

```sh
LIBRARIAN_HOME=/absolute/path/to/clean-home ./librarian.sh restore \
  --from /absolute/path/to/backup-pre-031 --rebind-root /absolute/path/to/source --workspace <name>
```

`restore` now also rejects: files in the backup that the manifest does not list, a changed `policy_epoch`/`policy_state` (schema 8+), and a missing history digest when the catalog has history tables.
