# Nexus Librarian 0.2.4 release assessment

**Built, not signed off.** The builder ran the checks below. The final GO or NO-GO belongs to a separate reviewer working from a fresh extraction of the shipped ZIP. Until then: supervised, read-only trials on disposable, non-confidential copies only. Autonomous or confidential use is NO-GO. Physical filing, Office parsing and watch stay off.

Environment: macOS (arm64), CPython 3.12, offline product. All tests used disposable sources.

## Checks

| Check | 0.2.3 | 0.2.4 |
| --- | --- | --- |
| `unittest discover -s tests` | 91 | 100 |
| New Round 8 gates (`repair_checks/round8`, builder-written) | 12 fail, 16 error, 2 known on unchanged 0.2.3 code | 27 pass, 3 known gaps |
| Round 3, Round 5 and original frozen gates (unchanged files) | pass | pass |
| Round 4 reproductions | 15 of 15 | 14 of 15 (R4-14 checks the old view version; see DECISIONS.md) |
| `verify_release.py` | 12 commands exit 0 | 14 commands exit 0; full deployment still blocked |
| Upgrade and restore | from 0.1.0 to 0.2.2 | from 0.1.0 to 0.2.3 |
| Migration and rollback proof against released 0.2.3 | | 10 checks pass |

The baseline gate numbers come from the gates as first written. Two were corrected afterwards, before any review (DECISIONS.md). Round 6 and Round 8 probe scripts print observations, not verdicts; their output is in `round6-probes.json` and `round8-probes.json`.

## Round 8 findings

| ID | Status | Change |
| --- | --- | --- |
| N23-01 | repaired | A next step that rests on a superseded file is withheld. |
| N23-02 | repaired | Test failures are tracked per suite and environment. A pass elsewhere does not clear them. |
| N23-03 | claim removed | No report resolves a failure or satisfies tests. Trusted runner receipts are planned for 0.3.0. |
| N23-04 | repaired | A partial run is reported as partial. |
| N23-05 | repaired | A blocked task shows its blocker, not a next step. |
| N23-06 | repaired | A closed task reopens only by an explicit event with a reason. |
| N23-07 | repaired | Task choices carry ids, status and checkpoint. |
| N23-08 | repaired | A review cannot revive a replaced file. Revival is explicit. |
| N23-09 | repaired | An edited obsolete file reads `requires_review`. Edit plus rename is not detected. |
| N23-11 | repaired | A handoff reference no longer makes a file belong to a project. |
| N23-14 | repaired | Future run times are refused. |
| N23-15 | repaired | A step with no reference is not delivered. |
| N23-13 | partly | Size and change time are compared. Dirty tracking is planned for 0.2.5. |
| N23-18 | partly | Indexes added for the new records; the rest is planned for 0.2.5. |
| N23-19 | partly | Links can be revoked and ownership is separate from reference. Authenticated approval is not built. |
| N23-20 | partly | New gates assert outcomes. No independent real-task pilot or host gate yet. |
| N23-10, 12 | open | Planned for 0.4.0. |
| N23-16 | open | No redaction or host action gate. Planned for 0.3.0. |
| N23-17 | open | Planned for 0.3.1. |

## Scale

Same script and corpus design as 0.2.3. Times are p95 unless stated, from `evaluation.json`.

| Files | Scan | Search | Context | Broad search (median) |
| ---: | ---: | ---: | ---: | ---: |
| 100 | 0.23 s | 3.9 ms | 6.9 ms | 7 ms |
| 1,000 | 0.29 s | 3.6 ms | 6.1 ms | 21 ms |
| 10,000 | 1.58 s | 3.3 ms | 5.6 ms | 188 ms |
| 100,000 | 27.78 s | 3.8 ms | 5.6 ms | 2866 ms |

The synthetic held-out set recovered 40 of 40 required spans with no invalid citations.

## Limits

See `KNOWN_ISSUES.md`. The most important: secrets and instructions in files reach the agent; `check_task` cannot stop a later change; an agent with a shell can use the command line; the new gates have no independent approval; time saved on real work is unmeasured.
