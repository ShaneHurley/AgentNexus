# Migrate a disposable catalog to 0.2.3

Keep your previous archive and a verified catalog backup before upgrading. Use a private application home (`0700`) and a disposable copy of the original source for evaluation.

## Schema 5 upgrade

The first time 0.2.3 opens a workspace written by 0.1.0 to 0.2.2, it saves a copy of the old catalog beside it (`catalog.v<N>.sqlite`) and upgrades to schema 5 in a transaction. Schema 5 adds the typed run report to recorded test results, and an index on revisions.

## Backup and isolated restore

```sh
./librarian.sh restore --from /path/to/backup --check --workspace <name> --json
./librarian.sh restore --from /path/to/backup --rebind-root /path/to/source --workspace <name> --json
```

Restore into a new, empty private application home. Backups from schemas 1 to 5 are accepted.

## What changes after upgrading

- Stored context packets expire. Build fresh ones.
- Test results recorded earlier become assertions. They are still shown, but the tests slot is no longer satisfied by them. Record the run again with `--report` and `--log`.
- Test results can show as stale in projects with `.env` or other listed configuration files.
- Old versions that had come back because their replacement was deleted are labelled `superseded` again. Record a new `review` to restore one.
- Coverage that came only from a folder name now reads `candidate`, not `satisfied`.
- Test fingerprints use a key kept beside the catalog. It is not part of backups, so after a restore recorded results show as stale.

To go back, restore the pre-upgrade backup into another empty application home with the old release. A 0.2.3 catalog cannot be opened by an older release.
