# Migrate a disposable catalog to 0.2.2

Keep your previous archive and a verified catalog backup before upgrading. Use a private application home (`0700`) and a disposable copy of the original source for evaluation.

## Schema 4 upgrade

The first time 0.2.2 opens a workspace written by 0.1.0, 0.2.0 or 0.2.1, it saves a copy of the old catalog beside it (`catalog.v<N>.sqlite`) and upgrades to schema 4 in a transaction. Map folders keep the `views/v3-{generation}/` name.

Schema 4 adds a history of project aliases and an index on file hashes. Aliases that exist at upgrade time are carried over. Aliases removed under 0.2.1 were deleted then and cannot be recovered.

## Backup and isolated restore

```sh
./librarian.sh restore --from /path/to/backup --check --workspace <name> --json
./librarian.sh restore --from /path/to/backup --rebind-root /path/to/source --workspace <name> --json
```

Restore into a new, empty private application home. Backups from schemas 1 to 4 are accepted.

## What changes after upgrading

- Stored context packets expire. Build fresh ones.
- Test results recorded earlier can show as stale in projects that have version files such as `.python-version`, or files over 100 MiB. Record them again after a run.
- Run `librarian scan --full` if you suspect a non-text file was rewritten without its size or modification time changing.

To go back, restore the pre-upgrade backup into another empty application home with the old release. A 0.2.2 catalog cannot be opened by an older release.
