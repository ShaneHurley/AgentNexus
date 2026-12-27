# Q4-B1-CONTEXT-HISTORY-ANSWERS task packet

Task ID: `Q4-B1-CONTEXT-HISTORY-ANSWERS`

Objective: Make task-scoped CLI context/history and read-only answers preserve exact selected-input authority without observing unselected present or absent paths.

Author seat: GPT-5.6 Sol orchestrator (Sol-high authority and versioned-contract work).

Owned implementation paths:
- `mark 2/src/mark2/context.py`
- `mark 2/src/mark2/history.py`
- `mark 2/src/mark2/runtime.py`
- `mark 2/src/mark2/cli.py`
- additive schemas under `mark 2/src/mark2/resources/schemas/` only as required
- `mark 2/tests/test_selected_context_history.py`

Orchestrator-only generated outputs and records are outside the author diff: resource integrity/manifest files, this packet, and the append-only ledger.

Invariants:
- Existing project-wide/full context and history behavior remains available and keeps its full-inventory meaning.
- A context/history request bound to a selected task reads only exact selected paths, returns explicit current manifest/generation/outside-unobserved scope, and never tests absence or presence of an unselected path.
- Read-only selected answers cite only selected, current, present source bytes and bind the answer plus any persisted history fact to the exact current manifest/snapshot authority.
- Old answer/history contracts remain readable. New selected fields use additive schema versions; do not mutate old schema versions or historical facts.
- Expansion makes prior selected context/answer authority stale; no full-inventory fallback or owner-declaration dependency claim is permitted.
- No skip/xfail/suppression/assertion weakening; no generated-file hand edits; no live/provider/account action.

Required source excerpts:
- `context.py:130-175` — current project-wide full context/profile path.
- `history.py:15-84` — fact write/revalidation and direct absence probes.
- `runtime.py:271-301` — read-only answer source reads and history write.
- `cli.py:19-95,245-278` — command arguments and context/history dispatch.
- `inputs.py:24-40,104-138` — exact manifest/selection/inventory/scope authority.

Implementation contract:
1. Add optional task binding to context/history CLI and `fresh_context`. Full/project-wide calls remain unchanged; selected calls use only `task_inventory`, exact selected path authority, scoped repository mapping, and selected-safe history lookup.
2. Extend history lookup with an explicit allowed-path boundary so facts naming any unselected present or absent path are ineligible before filesystem probing.
3. Add an additive selected answer contract carrying exact manifest/snapshot refs. Full tasks retain answer/v1; selected tasks require the new version and reject unselected/stale sources before reading them.
4. Persist selected answer history with additive exact input-scope authority. Retain old facts as readable only where their source set fits current authority; never rewrite them.
5. Test with large/unreadable unselected surroundings and monkeypatched full inventory/forbidden path probes.

Acceptance checks:
- Valid selected CLI context/history and answer complete with exact manifest/snapshot/scope fields and no full-inventory call.
- Unselected answer sources, stale manifest/snapshot, and selected history facts naming unselected present or absent paths fail or remain ineligible without probing those paths.
- Expansion invalidates old selected answer/context authority; new generation succeeds.
- Existing full context/history and answer/v1 focused tests pass unchanged.
- Projection generation/check, resource validation, Ruff, and focused CLI/history/runtime tests pass with zero skips.

Return format:
- Changed paths and one summary per path.
- Commands with exit codes and verbatim tail output.
- Deviations, unavailable checks, and next action.
- Do not declare Q4 or the system complete.
