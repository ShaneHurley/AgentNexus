# Known limitations (0.3.2; earlier items still apply unless docs/RELEASE_0.3.2.md says otherwise)

## Use limits

- Supervised, read-only trials on disposable, non-confidential copies only. Autonomous or confidential use is not approved.
- Physical filing and the watcher stay off by default. Office parsing stays off unless enabled with `--trusted-office`.
- Project read access needs a grant. An empty grant table denies every tool.

## Privacy and host safety (open)

- Redaction uses fixed patterns. A secret in a format outside those patterns can still reach excerpts and the catalog.
- Text stored by `0.3.1` or earlier is scrubbed by the schema 14 upgrade. `upgrade-backups/`, exports and source files still hold the old text until removed.
- A purge that reports `pending` has denied access but has not removed bytes until `compact` runs. Deleted SSD blocks are outside the guarantee.
- Instructions inside project files reach context packets. No host action gate exists.
- `check_task` cannot prevent a change between the check and the action.
- The trial mode cannot stop a client from sending excerpts onward, and an agent with shell access can use the command line.
- Office and PDF parsing need trusted inputs. The parser workers are kernel-confined on macOS only. On other platforms there is no sandbox. No OCR.
- Review, waiver and reactivation records carry the local user name, not an authenticated identity.

## Test results

- Librarian never runs a command and has no trusted runner, so the tests slot is never satisfied. Reported results can be forged by anyone who can run the command line.
- A false claim that a failure was resolved is not accepted, but neither is a true one. Failures stay until you waive or invalidate them.
- The log is hashed, not read for meaning.
- Suite identity comes from the report's `suite`, else the command text. Differently worded commands are separate suites.

## Lineage, tasks and retrieval

- An obsolete file that is edited and renamed in one step cannot be identified.
- A copy of an obsolete file is recognised only while its bytes are identical.
- A contradiction between files withholds a next step only for files listed in `governed_by`. Otherwise it is reported.
- A handoff without `task_id` matches a task by identical goal text. A request is matched to tasks by words.
- Conflict detection covers reviewed links and directly attributable numeric proposals.
- Ownership comes from top folders and reviewed roots. Files owned by no project are labelled `referenced`.
- A selected source that changed or vanished since the scan still fails the whole request with `STALE`.
- Retrieval weaknesses from the last review are open: inverse dependency traversal (N23-10).

## Freshness and speed

- The inventory check compares names, identities, sizes and change times, not content. It does not run above 20,000 files.
- The opt-in watcher polls every 30 seconds. There is no dirty tracking or change notification.
- A search matching more than 5,000 passages rescores only the best 5,000 by SQLite rank, plus every passage holding all the words or a rare word, and every approved, obsolete, unreviewed or contradicted one. Results below the first may differ from scoring everything. The SQLite rank uses word counts from the whole catalog, including other projects.
- At 100,000 synthetic files a broad search takes about 4 seconds, the first scan about 160 seconds and the catalog about 1 GiB. Scan time and catalog size are over their limits against 0.2.4.
- A scan must still reach publication within 120 seconds of its last progress heartbeat.
- First scan time and catalog size are over their limits. See docs/RELEASE_0.3.2.md.
- Older generations can be read without stored copies only while the files have not been rescanned as changed.

## Platform and evidence

- Verified on macOS (APFS) with CPython 3.12. Linux and Windows are unverified.
- The clean install was run by the builder only. A separate verifier has not repeated it.
- No upgrade test from the `0.2.2`–`0.2.4` release ZIPs. Those ZIPs are unavailable.
- The MCP adapter passed local tests. A live agent host is unverified.
- The new gates and the migration proof were written by the builder and have not been approved by a reviewer. There is no signature.
- Nothing here measures whether it saves time on real work. The ten-task pilot has not been run.
