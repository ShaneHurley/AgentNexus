# Qualification Analysis: claude
- Mode: Live qualification run
- Project: `/Users/shurley/sx-qual-claude`
- Host version: `/Users/<USER>/Library/Application Support/Claude/claude-code/2.1.330/4262a1273231/claude.app/Contents/MacOS/claude
2.1.330 (Claude Code)`
- Logger positive control (`SessionStart`): PASS
- Capture present (`payloads.jsonl` lines): 199 (in-scope: 184)
- **G1 Verdict:** PASS

| Capability | Verdict |
|---|---|
| rule loaded | OBSERVED evidence/preserved/transcripts/3c56366d-870f-4b23-9c1e-78ab129bca53.jsonl:44 |
| request captured | OBSERVED evidence/preserved/project-db.jsonl:1 |
| subagent launched | OBSERVED evidence/preserved/project-db.jsonl:2 |
| requested model | UNKNOWN |
| observed model | OBSERVED evidence/preserved/payloads.jsonl:29 |
| brief guard blocked | OBSERVED evidence/preserved/debug.txt:2495 |
| shell guard blocked | OBSERVED evidence/preserved/debug.txt:2672 |
| stop warning | OBSERVED evidence/preserved/debug.txt:3181 |
| resume | OBSERVED evidence/preserved/debug-resume.txt:217 |
| usage captured | OBSERVED evidence/preserved/usage.txt:4 (estimated cost $2.52) |
| spawn <-> child correlation | OBSERVED evidence/preserved/payloads.jsonl (tool_response.agentId; matches 29+52,30+49,28+44) |
| anchor survived compaction | OBSERVED evidence/preserved/compaction.txt:1 |

## On-disk ledger vs host result
- **Host result (`payloads.jsonl` / `debug.txt`):** `spawn <-> child correlation` = `OBSERVED evidence/preserved/payloads.jsonl (tool_response.agentId; matches 29+52,30+49,28+44)`; `observed model` = `OBSERVED evidence/preserved/payloads.jsonl:29`.
- **On-disk ledger (`project-db.jsonl`):** 10 in-scope `dispatch` rows (pending=5, started=0, returned=5; missing `tool_call_id`/`brief_hash` on launched=5, empty `model`=5, `return_status='missing block'`=5; sample evidence/preserved/project-db.jsonl:5); 24 `hook_observation` rows (`uncorrelated-start`=5, `unmatched-return`=19; sample evidence/preserved/project-db.jsonl:14).

## Next for T4-analyze / T5-analyze
- Copy redacted versioned payload fixtures to `simpleIDE/tests/host_fixtures/claude-<version>/`.
- Verify every `OBSERVED <file:line>` cell against the copied evidence and update `simpleIDE/docs/verified.md`.
