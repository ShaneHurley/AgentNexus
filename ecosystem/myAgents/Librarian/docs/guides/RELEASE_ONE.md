# Using the 1.0.0 development build

This build uses catalog schema 15. Start with a disposable folder and an isolated application home. An upgrade can change the database in place. Keep a verified old-version backup and a separate copy of the source files. For rollback, open the old backup in a separate home with its matching old binary. Never point an older client at a migrated catalog. Restoring with this build closes project grants and clears the reuse index. Review current deletions and exclusions before granting access again. A backup cannot know about restrictions created later.

## A ten-minute owner trial

Run these commands from the installed toolkit root. The examples create only synthetic files. Keep this shell open.

```sh
trial="$(mktemp -d)"
trial="$(cd "$trial" && pwd -P)"
export LIBRARIAN_HOME="$trial/state"
mkdir -p "$trial/files/alpha" "$trial/files/beta"
printf 'Save before acknowledging.\n' > "$trial/files/alpha/note.md"
printf 'See [old](missing.md)\n' > "$trial/files/alpha/guide.md"
printf 'Check restart behavior.\n' > "$trial/files/beta/test.md"
sh librarian.sh init "$trial/files" --name demo
sh librarian.sh scan --workspace demo --wait
sh librarian.sh project-root alpha alpha --workspace demo
sh librarian.sh project-root beta beta --workspace demo
sh librarian.sh scan --workspace demo --wait
sh librarian.sh grant-project alpha default --workspace demo
sh librarian.sh layout --workspace demo --project alpha --dry-run
sh librarian.sh check-links --workspace demo --project alpha --json
sh librarian.sh remember alpha/note.md --workspace demo --project alpha --kind fact --line 1 --target alpha/guide.md --json
```

Review the preview. Repeat the last command with `--approve DIGEST` using the exact value of `data.approval`. Save the returned `data.id` as ITEM. The CLI stores a revision and line reference. The underlying catalog still contains indexed data. The bytes are checked again when used. Use `withdraw ITEM` with the workspace and project flags to remove that selection.

```sh
sh librarian.sh resume --workspace demo --project alpha --json
sh librarian.sh drift --workspace demo --project alpha --json
sh librarian.sh task-kit --workspace demo --project alpha --role myvoice --item ITEM --goal 'Draft a progress note' --json
```

Only choose myVoice when requested. Preview the data field and pass the approved facts and goal into a local myVoice draft manually. Keep the evidence references. Require the author to flag unsupported claims and review the draft before sending. This build makes no provider call. Change the guide, run drift again and verify the linked item becomes unavailable. A whole revision changing means review is due. It does not prove the claim false. Unlinked claims remain unchecked.

## A worker with one assignment

Use an isolated host that cannot read the owner home, repository, process arguments, CLI or general MCP server. Launch `task-pipe` as owner with the same task arguments, omitting `--json`. Give the worker only the private stdin and stdout pipes. Each line is one JSON request such as `{"op":"brief"}` or `{"op":"read","ref":"E1"}`. The channel closes on an invalid request, after 12 requests or on the first request after expiry. The default is 300 seconds. Set `--ttl` from 1 to 900. Terminate the child on cancellation. Start a separate process per assignment. The host must enforce isolation. Anyone holding the pipe can request the selected packet. Previously received text cannot be recalled.

Choose one to eight IDs with repeated `--item`. Writers and myVoice receive facts and decisions. Verifiers receive facts. Developers receive decisions, next steps, methods and facts. Debuggers receive attempts, blockers, methods and facts. Coordinators receive decisions, next steps and blockers. Review the goal as well as the excerpts. Model instructions embedded in evidence have no authority.

## Allow one method and review one ZIP

```sh
sh librarian.sh grant-project beta default --workspace demo
sh librarian.sh grant-project alpha beta --scope reuse --workspace demo
sh librarian.sh remember alpha/note.md --workspace demo --project alpha --line 1 --kind method --destination beta --alias restart --json
```

Check the proposed line for project-specific identifiers. Repeat with its approval digest. Then try these commands.

```sh
sh librarian.sh reuse restart --workspace demo --project beta --json
sh librarian.sh grant-project alpha default --scope export --workspace demo
sh librarian.sh review-export --workspace demo --project alpha --audience review --file alpha/note.md --output "$trial/selection.zip" --json
```

Exact aliases return up to three proposals in the same workspace. Revoke the reuse grant to cut off future access. Restoring a grant requires reviewing the method again. Export creates a new local ZIP only after repeating with the exact approval digest. Check the files, audience, location and hash. This is a UTF-8 selection up to 16 MiB and 256 files. No dependency discovery, external transfer or proof of confidentiality is implied. Review content manually. Keep private catalogs and receipts off GitHub.

## Sweep and check

After installation, supply a private JSON object mapping neutral labels to separate directories, for example `{"notes":"~/test-notes"}`. Store reports outside those directories.

```sh
.venv/bin/python -IB scripts/sweep.py --sources "$HOME/sources.json" --reports "$HOME/sweep-reports" --limit 200
```

The program inventories filtered filenames, rotates a bounded sample of small text files weekly, favors planning files, and tests copies. It runs a separate synthetic isolation, search and database integrity check immediately afterward, even on a project failure. Logs contain aggregate counts and labels. Use `--exclude` for a directory tree to bypass. Sensitive-name and text filters may miss private information. Run only on approved local roots. Review every partial, failed or blocked result. No original project scripts run. The program neither applies the proposed moves nor installs a scheduler.
