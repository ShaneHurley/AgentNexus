# Nexus Librarian

**Using the three local agent repositories?** [Run the agents and switch components](docs/AGENTS_GUIDE.md) · [Build assignments and test results](oversight/BUILD.md)

**1.1.0 development build** for disposable, non-confidential projects. Public release is pending. [First test on a real project](docs/guides/FIRST_TEST.md) · [Try the new features](docs/guides/RELEASE_ONE.md) · [Documentation](docs/README.md)

Search a codebase or document folder, recover the latest project handoff and open the source passage behind an answer. Nexus Librarian runs as a local command line tool or a workspace-scoped MCP server. Each registered root gets its own SQLite catalog. The same installation can serve multiple projects, regardless of their language or build system.

## Get started

Extract the ZIP into a shared tools folder or a subfolder of your codebase. Use CPython 3.12. The reference platform is Apple silicon macOS with a local filesystem and SQLite FTS5. The read-only runner also targets Linux with descriptor-relative POSIX access. This ZIP was verified on macOS.

From the extracted nexus-librarian directory, run the synthetic demo.

```sh
python3.12 scripts/deploy.py --demo
```

The launcher can also be run as `sh librarian.sh` when an extractor drops executable mode. Enable `--trusted-office` during registration only for PDFs and Word documents you trust. Search and scans report grouped skips when Office parsing is disabled or inputs are unsupported.

The installer creates a private virtual environment in the toolkit and installs hash-pinned dependencies. Initial setup uses a Python package registry. Cataloging, retrieval, filing previews and MCP run locally. Setup can also use a pre-populated wheelhouse with `--wheelhouse /path/to/wheels`. Use `--tokens` during setup to fetch and verify the small tokenizer vocabulary if you need exact token budgets.

When you have selected a folder for a supervised trial, register and scan it explicitly.

```sh
python3.12 scripts/deploy.py "/absolute/path/to/project" --name project --scan
./librarian.sh search "retry timeout" --workspace project
./librarian.sh map --workspace project
```

Choose a distinct name for each root. One workspace cannot contain another workspace. Keep Librarian state outside every source root. The installer excludes the toolkit subtree automatically when it runs inside a registered project. If a path contains a symlink, use the physical path printed by `pwd -P`. Each command operates on its explicit `--workspace`. The map command prints the path to a generated Markdown index.

## Upgrade from an earlier release

Use a verified backup and an isolated application home for the first upgrade. [Migration and rollback](docs/migrations/MIGRATION_0.3.2.md). This build upgrades the catalog to schema 19. See the development guide for restore and permission changes. Take a backup with the old release first. Project read access now needs a grant.

## Pick up where you left off

Create a local JSON file `handoff.json` from this example. Relative references must be indexed and current.

```json
{
  "project": "project",
  "goal": "Measure retry behavior before updating the implementation",
  "done": "Compared the proposal with the current implementation",
  "decision": null,
  "blocker": "The timeout has yet to be measured",
  "next": "Measure the timeout in the local test fixture",
  "refs": ["docs/retries.md", "src/relay.py"]
}
```

```sh
./librarian.sh handoff --file handoff.json --key session-01 --workspace project
./librarian.sh context --task "Resume retry behavior" --recipe continuation \
  --budget 8192 --meter bytes --workspace project
./librarian.sh context --task "Earlier retry timeout work" --recipe reuse \
  --budget 8192 --workspace project
```

Use `get DOCUMENT REVISION --chunk CHUNK` to open a cited span, `expand PACKET --focus TEXT --budget 8192` to explore adjacent evidence, and `related DOCUMENT` to find exact copies and reviewed links. Find other recipes with `context --help` or in the operator guide. Partial packets still contain usable evidence and return exit 7.

## Tasks

A handoff may also carry `task_id`, `status` (`open`, `blocked`, `done` or `abandoned`), `event`, `expected_event`, `reason` and `governed_by`. The `handoff` command prints `task_id`, `event_id`, `recorded_as` and `head_event`.

- The first handoff for a task creates it.
- A later handoff without `expected_event` is kept as a note. It does not change what a resuming agent is told.
- To change a task, give `task_id` and the current `expected_event`. If another writer got there first the command returns a conflict.
- A blocked task takes no new next step until it is unblocked. A closed task needs `"event": "reopen"` and a `reason`.
- `governed_by` lists the files the next step rests on. With an approved review on one of them the step reads `catalog_validated`, otherwise `candidate`.

```sh
./librarian.sh task-show project retry-task --workspace project
./librarian.sh check-task project retry-task EVENT_ID --workspace project
```

`check-task` revalidates a task just before you act on it. It returns the eligibility and reasons, and `authorization: not_evaluated`. It grants no permission, and it cannot stop a change made after it returns.

## Record a test run

Librarian never runs your tests, so no report satisfies the tests slot in this release. A report is kept as your statement, and a failing one stays visible as an obligation.

```sh
./librarian.sh observe DOCUMENT REVISION --command "pytest tests/test_retry.py" \
  --environment "python 3.12" --result "1 failed" \
  --report /tmp/run.json --log /tmp/run.log --workspace project
./librarian.sh obligations --workspace project
./librarian.sh waive OBLIGATION_ID --reason "known flaky, tracked elsewhere" --workspace project
./librarian.sh invalidate OBLIGATION_ID --reason "wrong environment" --workspace project
```

`run.json` holds `outcome`, `exit_code`, `runner`, `started`, `ended`, the counts `collected`, `executed`, `passed`, `failed`, `errors` and `skipped`, and optionally `argv`, `log_sha256`, `attested`, `suite`, `execution_id`, `selection` and `configuration`. When `argv` is given it must be a run of `--command`. A later pass can at most mark an obligation `resolution_claimed`. Waived and invalidated obligations stay listed with their reason. Keep the report and log outside the source folder.

## Change authority

These are command line only. No agent tool offers them.

```sh
./librarian.sh review DOCUMENT REVISION --authority approved --reason "current plan" --workspace project
./librarian.sh relate NEW_REVISION OLD_REVISION --relation supersedes --basis "v2 replaces v1" --workspace project
./librarian.sh revoke-link RELATIONSHIP_ID --reason "linked by mistake" --workspace project
./librarian.sh reactivate DOCUMENT REVISION --reason "replacement was withdrawn" --workspace project
```

A review never restores a superseded file. `reactivate` works only when the replacement is gone. If the replacement still exists, revoke the link first.

## Connect an agent

Export the stdio configuration from the same extracted folder.

```sh
python3.12 scripts/deploy.py "/absolute/path/to/project" --name project --mcp-config
```

Copy the printed MCP server entry into your client's configuration. Its command uses the toolkit's absolute venv Python path. Tools require the configured `workspace_id`. For Python hosts, the included SDK adapter opens a scoped MCP session and returns a typed context request result. The demonstration uses the official SDK over real stdio. [Agent integration guide](docs/guides/AGENT_INTEGRATION.md)

## Preview, back up and remove

Preview generic names in `docs/inbox` and show changes before any filing.

```sh
./librarian.sh organize --scope docs/inbox --dry-run --workspace project
```

Physical filing is disabled in the packaged CLI and MCP server. Separate fixture tests cover native exclusive rename, interrupted operations and rollback on the reference volume.

Create a private catalog backup in a new directory outside every registered root.

```sh
./librarian.sh backup --output /absolute/path/to/new-backup --workspace project
LIBRARIAN_HOME=/absolute/path/to/new-state ./librarian.sh restore \
  --from /absolute/path/to/new-backup --check --workspace project
LIBRARIAN_HOME=/absolute/path/to/new-state ./librarian.sh restore \
  --from /absolute/path/to/new-backup --rebind-root /absolute/path/to/project --workspace project
```

A catalog backup contains indexed evidence and any explicitly retained snapshots. Keep a separate source backup for file restoration. To remove the toolkit, stop its MCP server and watcher, remove the client's server entry, and remove the extracted toolkit. Removing the toolkit leaves the catalog and originals in place. The operator guide lists the separate state locations and removal steps. [Operator guide](docs/guides/OPERATOR.md)

## Verify the release

Run the verification commands from a synthetic environment after `python3.12 scripts/deploy.py --tokens`.

```sh
.venv/bin/python handoff/acceptance.py --self-test
.venv/bin/python -m unittest discover -s tests -v
.venv/bin/python handoff/acceptance.py --through 10
.venv/bin/python scripts/demo.py
.venv/bin/python scripts/client_demo.py
.venv/bin/python scripts/evaluate.py --suite smoke
.venv/bin/python scripts/evaluate.py --suite scale
.venv/bin/python scripts/verify_release.py --runtime-only   # the shipped ZIP has no reports/ folder; omit the flag only in a full build tree
```

The release evidence covers synthetic projects. Real AgentNexus deployment, Windows, and production filing approval are outside the verified release. Review phase status, measurements and the trial sheet before registering real folders. [Historical release notes](docs/releases/RELEASE_0.3.2.md) · [Trial sheet](docs/guides/TRIAL.md)

## Organize and search a folder

Run `librarian <folder>` to make an explained copy without extra settings. Suggestions in its editable plan appear as labels and have the default action `keep`; change a row's action when you want to leave a file out. The copy includes a `LIBRARIAN/record.json` file with its file descriptions and choices. Files set aside during organization go in the copy's `_archive/` folder.

Use `--plan FILE` to write an editable plan without making a copy, then `--apply FILE` to make the copy from that plan. Use `--stale COPY` to list folder pages that need refreshing, and `--from OLDCOPY` when organizing a source again to reuse choices from an earlier copy. Search the saved records with `--search "words" COPY...`; every word must appear in a file's path, destination, description or label. Search reads the records, so it still finds a file after that file has been deleted from the copy.

```sh
librarian --plan /tmp/folder-plan.json /path/to/folder
librarian --apply /tmp/folder-plan.json
librarian --stale /path/to/folder-organized
librarian --from /path/to/older-copy /path/to/folder
librarian --search "garden spring" /path/to/folder-organized /path/to/other-copy
```
