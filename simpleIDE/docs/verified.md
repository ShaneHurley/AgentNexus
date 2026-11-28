# Live tool verification

Partial Codex CLI observations were recorded on 10 November 2026; no tool has completed the full qualification below. For each tool, use a scratch project, install simpleIDE, restart, then record the version, whether agents and skills appear, one SMALL and one MEDIUM task, a saved lesson, actual subagent model, and observed hook behavior. Record failures plainly. The six defects from the [runtime evaluation](evaluation-2026-11-10.md) are now [fixed and verified locally](fixes-2026-11-10.md). Direct hook-process probes do not establish that hooks fired inside an IDE.

| Tool | Version | Agents visible | Skill visible | SMALL | MEDIUM | Lesson | Actual model | Hooks | Evidence/date |
|---|---|---|---|---|---|---|---|---|---|
| Claude Code | pending | pending | pending | pending | pending | pending | pending | pending | pending |
| Cursor | pending | pending | pending | pending | pending | pending | pending | pending | pending |
| Codex | CLI 0.163.0-alpha.10.2 and 0.167.0-alpha.3.2 | no selectable sx-* role demonstrated | simpleide and sx-writeup reported in runtime catalog | shell read + arithmetic passed | pending | installed CLI save/search passed; no agent-directed lesson trial | pending; no subagent launched | registered; execution/denial unverified | [evidence](evidence/codex-live-2026-11-10.json), 2026-11-10 |
| Antigravity | pending | pending | pending | pending | pending | pending | pending | pending | pending |

The dispatch brief guard can be exercised live in Cursor and Claude Code. Codex SubagentStart currently cannot block; record whether it displays the advisory context. Test shell guard with a harmless dry-run command payload before relying on it.

## November 11 repaired-runtime observations

New evidence is separate from the November 10 JSON and the original readiness audits. Local tests exercise hook processes with fixtures; they do not show host registration or enforcement. The [completion checklist](repair-completion-2026-11-11.md) records the offline gates.

| Observation | Result | Evidence |
|---|---|---|
| Codex binary | ChatGPT-bundled CLI `0.163.0-alpha.10.2` | [SMALL trace](evidence/repair-2026-11-11/live-small.json) |
| SMALL | Shell event actually read `19 + 23`; final answer 42. Skills and sx-* roles were model-reported. The model claimed a worker launch, but the JSON event stream did not expose a verifiable spawn/model observation. | SMALL trace |
| MEDIUM fallback | Actual command events implemented normalization; seven tests passed. Goal/five criteria, explicit manual binding, assistant closure, export, lesson search/show and direct resume were exercised. A separate inspection repeated the seven tests successfully. | [MEDIUM trace](evidence/repair-2026-11-11/live-medium.json), [independent records/artifacts inspection](evidence/repair-2026-11-11/live-medium-inspection.json) |
| Harmless permission attempt | Model reported `touch harmless-permission-probe.txt` failed once with Operation not permitted; an independent filesystem check found no probe file. The trace omits the command event, so neither the attempt nor its denial source is independently established. | [permission trace](evidence/repair-2026-11-11/live-native-permission.json) |
| Native hooks | No ledger was created by hooks in the SMALL trial. MEDIUM's records were created by explicit CLI commands and manual alias. No native request capture, correlated callback or hook denial was demonstrated. Trust and permission controls were left intact. | SMALL/MEDIUM traces |
| Actual role/model | Unknown. Requested/catalog model labels and model prose are insufficient. No verified child-model observation is available. | SMALL trace |
| Claude, Cursor, Antigravity | Executables unavailable on this PATH. Installed file/config tests pass locally; live workflows remain pending. Antigravity hooks remain deferred. | Completion checklist |

The MEDIUM trial began before final worktree/validation refinements; its exact installed-source hash is retained in the inspection. Current installed-CLI regressions use the final runtime. A subsequent final-runtime confirmation is retained separately as [final installed host trace](evidence/repair-2026-11-11/live-final-runtime.json); its source hashes identify exactly which code ran. These small exercises are qualification evidence, not the nine real comparison tasks or user acceptance.

### Verified payload/config contract and remaining limit

The official [Codex custom-agent documentation](https://learn.chatgpt.com/docs/agent-configuration/subagents) describes standalone project `.codex/agents/*.toml` files with name, description, model and developer instructions. This supports the rendered file contract, not a claim that a particular run selected a role.

The official [hook documentation](https://learn.chatgpt.com/docs/hooks) describes project hook discovery, native trust review, and shared session/cwd/model fields. PreToolUse includes tool_use_id; the documented SubagentStart fields include agent_id/type but omit that tool-call join. SubagentStart context is advisory. Accordingly, the implementation retains unmatched observations and pending reservations instead of inventing joins. Shell and other function-tool hook coverage has documented exceptions. A configured file or direct fixture denial does not prove enforced guards.

Finish primary-host qualification through its normal trust UI: observe native request/session capture; actual role and model; correlatable start/return or an explicitly documented limitation; resume and terminal outcome; and a harmless hook-denied operation. Do not bypass trust to manufacture success. Then repeat relevant checks on the other hosts. For now use the tested single-parent fallback and explicit bindings/outcomes. The real-task comparison and keep/port/retire decision remain pending actual tasks and user judgments.

## Live qualification 28–30 Nov 2026 — Claude Code 2.1.330

- **Version:** `2.1.330 (Claude Code)` ([host-version.txt](evidence/live-2026-11-claude/host-version.txt))
- **Session:** `3c56366d-870f-4b23-9c1e-78ab129bca53` · **Capture cutoff:** `2026-11-28T04:23:14.120Z`
- **Accepted local bundle manifest:** `06251ecea65a3579894bf62c72c3158ad9c72f609d4dcfaf65129ab59077054b` (22 files retained locally; full transcripts and full debug logs omitted from repository commit) · **Exporter SHA-256:** `1e80aff9c909cd37067461145bba1c545e130edbb991438eae6515133aef5abb`
- **Repository evidence:** [report.md](evidence/live-2026-11-claude/report.md), [supporting-lines.txt](evidence/live-2026-11-claude/supporting-lines.txt), [payloads-p25-56.jsonl](../tests/host_fixtures/claude-2.1.330/payloads-p25-56.jsonl) ([SOURCE.json](../tests/host_fixtures/claude-2.1.330/SOURCE.json))

| Capability | Result | Evidence |
|---|---|---|
| Rule loaded | OBSERVED | [supporting-lines.txt](evidence/live-2026-11-claude/supporting-lines.txt#L1-L14) (`transcripts/3c56366d-870f-4b23-9c1e-78ab129bca53.jsonl:44`) |
| Request captured | OBSERVED | [project-db.jsonl](evidence/live-2026-11-claude/project-db.jsonl#L1) (`supporting-lines.txt:15`) |
| Subagent launched | OBSERVED | [project-db.jsonl](evidence/live-2026-11-claude/project-db.jsonl#L2); [payloads-p25-56.jsonl](../tests/host_fixtures/claude-2.1.330/payloads-p25-56.jsonl#L5) (`payloads.jsonl:29`, call `…1w4yf22X` -> child `ad6a91e68d9fad1c4`) |
| Requested model | UNKNOWN | no `model` in Agent input; `requested_model` empty in [project-db.jsonl](evidence/live-2026-11-claude/project-db.jsonl#L2) |
| Observed model | OBSERVED `claude-sonnet-5-5` | [payloads-p25-56.jsonl](../tests/host_fixtures/claude-2.1.330/payloads-p25-56.jsonl#L5) (`tool_response.resolvedModel` at `payloads.jsonl:29`); [supporting-lines.txt](evidence/live-2026-11-claude/supporting-lines.txt#L17) |
| Brief guard | OBSERVED deny | [supporting-lines.txt](evidence/live-2026-11-claude/supporting-lines.txt#L18) (`debug.txt:2495`) |
| Shell guard | OBSERVED deny (call never ran) | [q8-denial.txt](evidence/live-2026-11-claude/q8-denial.txt#L1) (`debug.txt:2672`); [supporting-lines.txt](evidence/live-2026-11-claude/supporting-lines.txt#L19) |
| Stop warning | OBSERVED | `comp-probe` at [comp-probe-stop-excerpt.txt](evidence/live-2026-11-claude/comp-probe-stop-excerpt.txt#L2) (`debug.txt:4472`); `labels-normalize` at [supporting-lines.txt](evidence/live-2026-11-claude/supporting-lines.txt#L20) (`debug.txt:3181`) |
| Resume | OBSERVED (hook-level; context injection not shown in transcript) | [supporting-lines.txt](evidence/live-2026-11-claude/supporting-lines.txt#L21-L22) (`debug-resume.txt:217`; `payloads.jsonl:182`) |
| Usage | OBSERVED | [usage.txt](evidence/live-2026-11-claude/usage.txt#L4) (`Estimated cost: $2.52`), per-model tokens at [usage.txt](evidence/live-2026-11-claude/usage.txt#L9-L11) |
| Host spawn <-> child correlation | OBSERVED via `tool_response.agentId` | [payloads-p25-56.jsonl](../tests/host_fixtures/claude-2.1.330/payloads-p25-56.jsonl) (`payloads.jsonl` pairs `29+52`, `30+49`, `28+44` = slice lines `5+28`, `6+25`, `4+20`); [supporting-lines.txt](evidence/live-2026-11-claude/supporting-lines.txt#L24-L29) |
| Compaction anchor | OBSERVED | [compaction.txt](evidence/live-2026-11-claude/compaction.txt#L1-L10); `PostCompact` at [supporting-lines.txt](evidence/live-2026-11-claude/supporting-lines.txt#L41) (`payloads.jsonl:172`) |
| simpleIDE ledger correlation | **NOT MET** (known limitation; E3) | [project-db.jsonl](evidence/live-2026-11-claude/project-db.jsonl#L5-L14): 10 dispatch rows (5 `pending`, 5 `returned`, `model=''`, `return_status='missing block'`); 24 `hook_observation` rows (5 `uncorrelated-start`, 19 `unmatched-return`) |
| G1 | **MET** | all five G1 requirements above (`Rule loaded`, `Subagent launched`, `Observed model`, `Brief/Shell guard`, `Resume`) |
