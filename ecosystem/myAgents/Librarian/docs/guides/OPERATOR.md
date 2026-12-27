# Operator guide

## Workspace and state

Use CPython 3.12 and a local filesystem that supports SQLite WAL, POSIX directory descriptors and atomic rename. Keep state under a private directory owned by your account. The default is `~/Library/Application Support/NexusLibrarian` on macOS and `~/.local/state/nexus-librarian` on Linux. Set `LIBRARIAN_HOME` to an absolute private directory to isolate a trial or use a separate state volume. The installer writes only the extracted toolkit until a demo or explicit registration is requested.

Do not register the filesystem root, your home directory, nested registered roots, or a folder containing Librarian state. Initialization binds the folder's device and inode. If the root is replaced, commands refuse current reads. For a deliberate move or recovery, check a catalog backup in a fresh application home and rebind to a folder with matching current source hashes. Use the new application home for the restored workspace.

Policy is selected at initialization. A manually edited policy file stops reads. For a different policy, use an independent application home or a new imported copy. Only enable `--trusted-office` on a root whose Word and PDF inputs you trust. Word coverage includes body paragraphs and top-level table cells. It omits headers, notes and embedded media. PDF coverage is extracted page text. Encrypted, image-only and malformed files are reported separately where detected. Two workers handle trusted Office inputs with a bounded queue. Each parser process applies time, archive and resource limits, strips its environment and denies Python network and subprocess dispatch. On macOS the kernel also confines each parser process: no file writes, no network, no child processes, and file reads only for its runtime and parser code. Plain-text parsing runs in its own worker, confined with no file reads at all. Other platforms have no OS sandbox.

## Project grants

The read-only MCP server reads nothing until you grant projects on the local machine. An empty grant table denies every tool.

```sh
./librarian.sh grant-project <project> default --workspace <workspace>
```

A folder with no project subfolders has no project to grant. Name the whole folder first with `project-root . <name>`. A forget advances the policy epoch, so grants must be issued again. See [AGENT_INTEGRATION.md](AGENT_INTEGRATION.md).

## Privacy: forget, scrub and compact

Forget is off unless the workspace was created with `init --allow-forget`. Turn it on for an existing workspace with `enable-forget --reason TEXT`. Preview a forget first, then apply it with the preview id and a reason. A forget that reports `pending` needs `compact` once other users of the workspace have closed. `scrub` re-redacts stored text. Run it once after upgrading to `0.3.2`. Rollback is refused after a forget or a redaction-rule change. Details are in [MIGRATION_0.3.2.md](../migrations/MIGRATION_0.3.2.md) and [PRIVACY_AND_LIMITATIONS.md](PRIVACY_AND_LIMITATIONS.md).

## Search and continuity

On a fresh root, run `scan --wait`, then `status` and `audit`. The supported code and document extensions are listed in the extraction module. Supported text uses strict UTF-8 with an optional BOM. Hidden entries, credential-like names, private-key file extensions, symlinks, hard links and common build or dependency folders are excluded. Sensitive content in ordinary authorized documents can enter the catalog. Choose the root and review coverage accordingly.

Every current result reopens selected originals and checks content hashes. A stale exit 5 means you should run `scan --full --wait` before trusting search or context. Newly created files are discoverable after a scan. `scan` without `--wait` queues a job, and `run-job ID` or an enabled watcher processes it. An opt-in watcher can be started with `watch` after init with `--enable-watch`. It polls every 30 seconds, coalesces changes and reconciles all hashes on startup and at least daily while active.

Context recipes are `reuse`, `continuation`, `current_state`, `onboard`, `implement`, `debug`, `research`, `adversarial_review` and `historical`. Evidence coverage marks missing and conflicting slots. Questions containing only generic terms can return a project choice instead of a guess. Confirm an approval on a specific current revision with the local CLI command `review DOC REV --authority approved --reason TEXT`. Record a human-observed result using `observe DOC REV --command TEXT --environment TEXT --result TEXT`. The observation command records supplied text, and never executes the command being described. `relate REV REV --relation RELATION --basis TEXT` records a reviewed relationship.

Use `--retain-mib N` at init for historical source bytes. Current-only workspaces still retain catalog metadata, historical extracted chunks and recorded packets in the private database. Historical retrieval only returns verified retained bytes. Snapshot quota exhaustion or corruption generates a history gap. Retention has no automatic pruning.

Commands accept `--json`. Exit codes are 0 success, 2 invalid, 3 denied, 4 missing, 5 stale or conflict, 6 unavailable, 7 usable partial data and 8 internal failure. Use `doctor --json` for capability checks, and `reindex` to reconstruct FTS from the catalogue's revision-bound chunks.

## Filing preview

The inbox is `docs/inbox`. The preview renames generic Markdown or text names using their titles. At initialization a local operator can provide `--filing-rules FILE` with a JSON object such as `{"relay":"docs/inbox/reviewed"}`. Each destination must already be a safe inbox subdirectory. The rule can match a reviewed project or the first inbox subfolder. Known inbound Markdown or handoff references, collision candidates and unsafe paths are blocked. References outside the catalog remain unknown. The local CLI and MCP transport expose preview only.

The retained operator-side engine is exercised with synthetic approval and a macOS SDK wrapper. A production operator identity and approval service remain deployment prerequisites. A quiescent exclusive inbox and independent source backup are needed for any future live filing trial.

## Backup and removal

Use a new backup path outside application state and every source root. Restrict access to the ZIP, state and backups when they contain your material. On restore, use an empty private `LIBRARIAN_HOME`, run the integrity check, and then explicitly rebind to a trusted matching root. The check stages a copy and verifies database, manifest and source identities. It performs no publication. The rebind rebuilds FTS, expires interactive packets and invalidates prior filing approvals and unfinished jobs. It preserves saved handoffs and historical evidence that passed checksum validation.

Stop background processes before uninstalling. Remove the MCP client entry and delete the extracted toolkit to remove the software. If you deliberately want to remove its local catalog and have a backup as needed, remove only the selected application home. That directory contains the workspace registry, catalogs and retained historical evidence. Source roots are separate.

Local source files are treated as evidence. MCP clients receive the excerpts they request and control whether those excerpts go to an external model. The application has no external model provider. [SQLite FTS5](https://www.sqlite.org/fts5.html) · [MCP Python SDK](https://github.com/modelcontextprotocol/python-sdk) · [pypdf extraction guide](https://pypdf.readthedocs.io/en/stable/user/extract-text.html)


## Project continuity in 0.2.0

Review a nested project root with \`project-root PATH PROJECT\` and a phrase alias with \`project-alias ALIAS PROJECT\` from the local CLI. Explicit project filters accept known IDs and reviewed aliases. Artifact registrations provide descriptive revision-level associations within the existing workspace. Follow printed citation commands with the generation intact. A map cursor is valid only for the snapshot and filter that issued it.

Observed test results can take one or more `--dependency PATH` flags. Lockfiles, build manifests and listed hidden configuration files in the project and at the workspace root are included even then. Without the flag the tested set is the indexed project when the test's assignment is unambiguous, and the workspace otherwise. New relevant inputs or incomplete verification can make the observation historical. Reconcile stale sources and record a new observed run. Historic generated Markdown remains a snapshot. See the README for `--report` and `--log`.

## Reading context packets (0.2.4; unchanged in 0.3.1 and 0.3.2)

Every packet says `mode: restricted_trial`. Use this release only for supervised, read-only trials on disposable, non-confidential copies.

A saved next step is delivered only when `task.eligibility` is `catalog_validated` or `candidate`.

| Eligibility | Meaning | Next step shown |
| --- | --- | --- |
| `catalog_validated` | An approved file in `governed_by`, all references current | Yes |
| `candidate` | Current, but nothing approved governs it, or a reference has no owning project | Yes, labelled |
| `requires_review` | A reference is superseded, edited after replacement, moved from approval, or in another project | No |
| `unverified` | No references | No |
| `stale` | A reference changed, is missing or cannot be read | No |
| `conflicted` | Competing replacements, or governing files disagree | No |
| `blocked` | The task is blocked; the blocker is shown | No |
| `closed` | Done or abandoned | No |

Coverage is `satisfied` for an approved file or a current saved step. It does not mean the step is approved; read `task.eligibility`. The tests slot is never satisfied in this release.

| Gap or field | Meaning |
| --- | --- |
| `choose_task` | Several tasks match. Name one `task_id` in the request. |
| `next_requires_review`, `task_blocked` | The saved step is withheld. `task-show` displays it to you. |
| `conflicting_claims`, `competing_authority`, `conflicting_replacements` | Authority or content is disputed. |
| `possible_lineage` | A new file took the path of an obsolete one. It cannot govern until reviewed. |
| `supersession_requires_review`, `supersession_link_broken` | A replacement was edited or is missing. |
| `content_matches_superseded_revision` | A copy of an obsolete file was left out. |
| `risks` (field) | Unresolved and recently decided test failures. |
| `failing_test_result`, `partial_test_run`, `waived_test_failure`, `unverified_test_execution`, `tests_not_run` | The test record does not show a pass. |
| `inventory_stale` | Files were added, removed or changed since the last scan. Scan again. |
| `noncurrent_generation`, `no_open_task` | Older snapshot; nothing left to resume. |

`inventory.level` states what was checked: `unknown` (no comparison), `metadata_checked` (names, identities, sizes and change times match the last scan), `selected_content_verified` (only the cited files were re-read) or `changed_since_scan`. None of them is a full content check of the folder.

The filing preview stays within \`docs/inbox\`. The eligible generic names are untitled, new and document with a Markdown or text extension. Rules such as \`{"relay":"docs/inbox/reviewed"}\` must be configured at initialization. A stale or incomplete dependency inventory requires reconciliation. Preview cannot clear dependencies outside the authorized inventory.
