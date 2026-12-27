# Upgrade & Rollback Guide — 0.3.2 (Schema 14)

## Before upgrading
Take a verified backup with your current installation, then open the workspace with `0.3.2`:

```sh
./librarian.sh backup --output /absolute/path/to/backup-pre-032 --workspace <name>
```

The `upgrade-backups/` copy made during the upgrade still holds the old text. Remove it only when you no longer need it.

## What changes
Opening a schema 6–13 workspace with `0.3.2` first runs `backup_attempt()` as in `0.3.1`. It then applies the missing migrations in order inside `BEGIN IMMEDIATE`. New in `0.3.2`:

- `014.sql`: no table change. It is one migration step that only records schema 14.
- The upgrade step re-redacts text that earlier versions stored in clear (`privacy.scrub_stored`). This covers prefixed, quoted and URL-embedded secrets. Redaction rewrites rows, so the upgrade then runs `compact` to clear the old bytes. If a reader blocks `compact`, it stays pending until you run it.

Earlier migrations still apply (see [MIGRATION_0.3.1.md](MIGRATION_0.3.1.md) and [MIGRATION_0.3.0.md](MIGRATION_0.3.0.md)).

Registry rows for the workspace move to schema 14 with the catalog.

## After upgrading
Run these once and check the output:

```sh
./librarian.sh scrub --workspace <name>
./librarian.sh compact --workspace <name>
```

`scrub` re-redacts stored text, withdraws history versions that hold a secret and cleans the catalog files. It does not touch `upgrade-backups/`, exports or source files. Those copies still hold the old text until you remove them.

## Forget
Forget is off unless the workspace was created with `init --allow-forget`. Switch it on for an existing workspace:

```sh
./librarian.sh enable-forget --reason "<why>" --workspace <name>
```

Preview, then apply with the id the preview returned:

```sh
./librarian.sh forget path <file> --project <project> --workspace <name>
./librarian.sh forget path <file> --project <project> --workspace <name> --preview-id <id> --reason "<why>"
```

Targets are `document`, `revision`, `path` or `project`. A forget advances the policy epoch, so project grants must be issued again. A purge that reports `pending` has denied access but has not removed the bytes yet. Close other users of the workspace and run `compact`.

## Rollback
`rollback_upgrade` accepts only a plain backup folder name (no path separators, no `..`, no symlinks). It stages the catalog, registry and policy first, keeps a copy of the current state, then swaps them and restores the current state if a swap fails.

**Rollback is refused** when text was forgotten, or redaction rules changed, after the backup was taken. A backup older than a forget would undo it. The restored copy is redacted with the current rules. Files left in `upgrade-backups/` are not.

To keep changes made since the upgrade, export them before rolling back:

```sh
./librarian.sh export-since-upgrade --output /absolute/path/to/since-upgrade.json --workspace <name>
```

Restoring an older backup into a clean home:

```sh
LIBRARIAN_HOME=/absolute/path/to/clean-home ./librarian.sh restore \
  --from /absolute/path/to/backup-pre-032 --rebind-root /absolute/path/to/source --workspace <name>
```

`restore` rejects files the manifest does not list, a changed `policy_epoch` or `policy_state`, and a missing history digest when the catalog has history tables.

## Access after upgrading
Project read access needs a grant. An empty grant table denies every tool. Issue grants before you start the MCP server:

```sh
./librarian.sh grant-project <project> default --workspace <name>
```

A workspace created before `0.3.2` needs the same command. A folder with no project subfolders has no project to grant yet. Register it first with `project-root . <name>`. See [AGENT_INTEGRATION.md](../guides/AGENT_INTEGRATION.md).
