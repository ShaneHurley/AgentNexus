# Quick Start — CLI & Read-Only MCP

Run from an extracted kit using CPython 3.12. Use a disposable synthetic project until a supervised first trial has been approved.

## Setup

```sh
python3.12 scripts/deploy.py --tokens
./librarian.sh doctor --json
```

For the one-command synthetic rehearsal, run `python3.12 scripts/trial_preflight.py`. The JSON scorecard reports each check and the CLI calls that produced it. A complete pass reports `"passed": 12` and `"total": 12`. Add `--report "$REPORT"` to save a copy to a new path. The rehearsal removes only its temporary project and application home.

## Core 0.3.2 Workflow

Set `FIXTURE` to the canonical absolute path of a disposable project copy. Set `LIBRARIAN_HOME` to a new private location outside the copy. The single-project demo below uses project ID `demo`.

```sh
./librarian.sh onboard "$FIXTURE" --workspace demo --preview
./librarian.sh onboard "$FIXTURE" --workspace demo --mode single --confirm --retain-mib 16
./librarian.sh refresh --workspace demo
./librarian.sh docs build --workspace demo
./librarian.sh lookup "where did we implement user scoring?" --workspace demo --mode auto --budget 4096 --meter bytes
./librarian.sh lookup "resume packaging" --workspace demo --mode resume
./librarian.sh organize --help
```

## Read-Only Stdio MCP

```sh
./librarian.sh grant-project demo default --workspace demo
./librarian.sh serve --workspace demo --transport stdio
```

With no grant the server denies every tool. The grant command above is required before the first call. A folder with no project subfolders needs `project-root . <name>` first. See [AGENT_INTEGRATION.md](AGENT_INTEGRATION.md).

Default MCP exposes read-only lookup, context, map, task-check, and history inspection tools pinned to `--workspace`. Registration, authority reviews, in-place docs publication, waivers, history export/restore, and physical filing are never exposed on the default read-only MCP surface.

## History capture

Preview and confirm the first capture before editing the copy. Set `PREVIEW` to the ID returned by the preview command. Repeat the preview and import after an edit and refresh. Select the two version IDs for the same `rel_path` and set `FROM`, `TO` and `VERSION`. Set `NEW_FILE` to a fresh path outside the project copy.

```sh
./librarian.sh history import demo --workspace demo --preview --json
./librarian.sh history import demo --workspace demo --preview-id "$PREVIEW" --json
./librarian.sh history list demo --workspace demo --json
./librarian.sh history search demo "older decision" --workspace demo
./librarian.sh history show demo "$VERSION" --workspace demo
./librarian.sh history diff demo "$FROM" "$TO" --workspace demo
./librarian.sh history export demo "$VERSION" --workspace demo --output "$NEW_FILE"
./librarian.sh history verify --project demo --workspace demo
```

Check the exported bytes against the original. For another workspace, use the project ID listed by onboarding. See [TRIAL.md](TRIAL.md) for the supervised trial.
