# Nexus Librarian implementation status

Copy this file to BUILD_STATUS.md in the project root once. Preserve existing progress.

Next unverified phase is P00. Read the manual and run the fixture self-test first.

| Phase | Manual section | Scope | Minimum proof | State | Report |
| --- | --- | --- | --- | --- | --- |
| P00 | §05 | Workspace scaffolding | Fixture self-test, FTS probe and package imports | pending | — |
| P01 | §05 | Policy, root binding and migrations | --through 1 plus overlap and migration tests | pending | — |
| P02 | §06 | Inventory | T01–T04 scanner cases and T10 path tests | pending | — |
| P03 | §07 | Extraction and publication | --through 3 and T05 | pending | — |
| P04 | §08 | Search and freshness | --through 4 and T06 | pending | — |
| P05 | §09 | Session records and decisions | --through 5 and authority tests | pending | — |
| P06 | §10–12 | Reuse and continuation | --through 6 and T07–T09 | pending | — |
| P07 | §13 | Human reading views | --through 7 and link checks | pending | — |
| P08 | §14 | Jobs and maintenance | T13 and watcher reconciliation | pending | — |
| P09 | §15 | AI client | T16 and scripts/client_demo.py | pending | — |
| P10 | §16 | Filing preview | --through 10 and rule checks | pending | — |
| P11 | §17–18 | Physical filing on fixtures | T11 and T12 on a supported test volume | pending | — |
| P12 | §19 | Backup, privacy and cost | T10, T14 and T15 | pending | — |
| P13 | §20–23 | Evaluation and handoff | Final command suite and release verdict | pending | — |

## Verification log

Append one entry per attempt. Preserve failing results and point to later repairs.

- Phase, time, state and operator
- OS, Python, revision or tree digest, lockfile and policy digests
- Changes and evidence paths
- Commands, exit codes, test counts, failures and skips
- Outstanding risk, blocked dependencies and smallest reproduction
- Next specific action and command
