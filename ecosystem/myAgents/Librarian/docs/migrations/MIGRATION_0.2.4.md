# Upgrade a disposable catalog to 0.2.4 (schema 6)

Use a private application home (`0700`) and a disposable, non-confidential copy of the source.

## Before upgrading: make the rollback source

With your **0.2.3** installation:

```sh
./librarian.sh backup --output /absolute/path/to/before-0.2.4 --workspace <name>
```

This is the only supported way back. 0.2.3 cannot open a schema 6 catalog.

## Upgrade

The first 0.2.4 command on a workspace upgrades it in one transaction. Each attempt first writes its own verified copy of the catalog, registry and policy to `workspaces/<name>/upgrade-backups/<migration id>/`. If the upgrade is interrupted, the disk fills or the copy fails, the catalog stays at schema 5.

```sh
./librarian.sh migration-report --workspace <name> --json
```

Read the report: open test obligations, tasks that need review, files now superseded, and expired packets.

## What changes

- Old passing test reports are your assertions. Old failing ones become open obligations.
- A done task stays done, even if a note followed it. Ambiguous task identity is marked `requires_review`; history is kept.
- A file that a review had revived over a recorded replacement is superseded again. Use `reactivate` or `revoke-link`.
- Stored packets expire. Unfinished plans and jobs are invalidated.
- Updating a task now needs `task_id` and `expected_event`; without them a handoff is a note.
- `propose_reorganization` needs `--allow-register` on the MCP server.
- The inventory level `metadata_reconciled` is now `metadata_checked`.

## Rollback

Restoring the old backup discards everything recorded after the upgrade. Export it first, with 0.2.4:

```sh
./librarian.sh export-since-upgrade --output /absolute/path/to/since-upgrade.json --workspace <name>
```

The export is for your reference; nothing imports it. Then, with your **0.2.3** installation and a new, empty application home:

```sh
LIBRARIAN_HOME=/absolute/path/to/new-home ./librarian.sh restore \
  --from /absolute/path/to/before-0.2.4 --rebind-root /absolute/path/to/source --workspace <name>
```

Source files must still match the backup, or the restore refuses.

## Proof

`repair_checks/round8/gates/migration_proof.py --old-zip <released 0.2.3 ZIP>` runs the upgrade, the interruption, full disk, failed backup and concurrent cases, the rollback with the released 0.2.3 program, and a second upgrade.
