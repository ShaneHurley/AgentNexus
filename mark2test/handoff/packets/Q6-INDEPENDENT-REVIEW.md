# Q6 independent review close, handoff refresh, source-hash reconciliation

Task ID: `Q6-INDEPENDENT-REVIEW`

Objective: Close the missing Q6 independent review of the final provider qualification and acceptance changes, refresh stale next-agent instructions, and make the validation-report source-tree hash reproducible.

Author seat: GPT-5.6 Sol / Cursor Grok 4.6 orchestrator.
Reviewer seat: Claude Opus 5.5 medium was quota-unavailable (auto-switched to Grok; discarded). Claude Sonnet and Gemini launches also auto-switched to Grok and were discarded. Composer 2.5 completed the different-family review with verdict ACCEPT.

Owned paths:
- `handoff/packets/Q6-INDEPENDENT-REVIEW.md`
- `handoff/START-HERE.md`, `handoff/NEXT-AGENT-PROMPT.md`, `handoff/ORCHESTRATOR-LEDGER.md`, `handoff/FILE-INDEX.md`
- `scripts/source_tree_hash.py`, `scripts/smoke_change.py`
- post-gate docs that record the review/hash (`docs/validation-report.json`, `docs/implementation-status.md`, `CHANGELOG.md`)
- live-acceptance hygiene note only; do not rewrite historical preflight JSON

Invariants:
- Do not treat a Grok auto-fallback as independent review of Grok-authored work.
- Do not mutate historical preflight observations; catalog expansion after that preflight stays labeled.
- `provider_live_certified` remains computed; smoke fixtures must report the accept() value, not a hardcoded constant that could hide a future true.
- Source-tree hash formula must reproduce both the Q5 historical value from commit `391240a` and the current tree.
- Do not start M2 in this packet. A01 remains the next product proof.

Acceptance checks:
- Independent different-family review of Q6 qualification/acceptance recorded with findings disposition.
- START-HERE / NEXT-AGENT-PROMPT no longer instruct F823 or unfinished selected-input work.
- `python scripts/source_tree_hash.py` matches `docs/validation-report.json` `source_tree_hash`.
- Focused smoke/live-certified tests still pass.
