# Q2-CONSUMER-INVENTORY task packet

Task ID: `Q2-CONSUMER-INVENTORY`

Objective: Enumerate and verify every selected-input reader so the ledger records each consumer's full-mode behavior, selected-mode behavior, and remaining gap.

Scout seat: `explore` with Composer 2.5 Fast, read-only. Final analysis and ledger authorship: GPT-5.6 Sol orchestrator.

Owned output path:
- `mark 2/handoff/ORCHESTRATOR-LEDGER.md`

Read-only search scope:
- `mark 2/src/mark2/**/*.py`
- `mark 2/src/mark2/resources/schemas/*.json`
- `mark 2/tests/**/*.py`

Search symbols and contracts:
- Calls to `selected(`
- Readers of `input_manifest_ref`
- Readers of `input_snapshot_ref`
- Readers/callers of `task_inventory`
- All runtime references to v3 contracts, especially `change-plan/v3`, `worker-task/v3`, `tool-receipt/v3`, and `checkpoint/v3`

Invariants:
- This task is read-only except for the append-only ledger and this packet.
- A scout summary is only a location aid; the orchestrator must confirm behavior in current code.
- Do not infer dependency closure from owner declarations.
- Do not classify a full-inventory fallback as valid selected behavior.
- Unselected paths must remain unobserved, not reported as observed.
- Historical reports and generated manifests are not behavior evidence.
- Do not mutate tests, schemas, code, generated files, state, baselines, receipts, or release evidence.

Required source excerpts:
- `mark 2/src/mark2/inputs.py:14-149`
- Every matching call site found in the read-only search scope, with enclosing function names.
- Corresponding v3 schema required fields where the runtime reads or writes the contract.

Acceptance checks:
- Exhaustive workspace searches for each named symbol/field/contract produce a reconciled file/function list.
- Every production reader is opened and behavior-confirmed by the orchestrator.
- The append-only ledger contains a consumer table with: file, function, full-mode behavior, selected-mode behavior, and gap.
- Scope audit shows only the ledger changed after this packet baseline and `NEXUS_UNCHANGED`.

Scout return format:
- One row per production consumer: file, function, matched symbol/field/schema, and concise observed branch behavior.
- Separate schema declarations, tests, generated indexes, and historical/documentation mentions from production readers.
- List ambiguous/dynamic reads requiring orchestrator confirmation.
- No edits and no behavior claims beyond inspected source.
