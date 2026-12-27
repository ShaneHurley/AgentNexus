# Lean session L0 · host qualification for the lean orchestrator

Plan: `docs/plans/lean-orchestrator-plan.md` (master doc: https://claude.ai/artifact/JibfURsEUCdJu7f8P2kzUE). Read its sections "Per-host adapters" and "Build plan" first.

L0 has two halves. A worker builds the kit (no host is run). Shane runs it on the Mac, one host at a time, then a worker analyzes the evidence.

## L0-kit (worker session)

```text
THIS SESSION: L0-kit - qualification kit for the lean orchestrator. At most 300 added lines including tests. One commit, explicit paths.
READ FIRST: AGENTS.md; docs/plans/lean-orchestrator-plan.md (Per-host adapters; Build plan, "The 8 qualification questions").
REUSE: scratch/two-week-2026-11-24/qualify/{make_project.sh,log_payload.py,analyze.py,test_qualify.py} and the latest fix in
       scratch/two-week-2026-11-24/qualify-fix1b/. Copy what you need; never edit the originals.
FILES (new): agents/ide/qualify/make_lean_project.sh, agents/ide/qualify/lean_analyze.py,
             agents/ide/qualify/CHECKLIST-lean-{claude,codex,cursor,agy}.md, agents/ide/tests/test_lean_qualify.py
DO:
- Write tests first; show they fail on the current tree. That run is the negative control.
- make_lean_project.sh <dir>: a throwaway Git project with
    * .agents/skills/mark3-probe/SKILL.md (name + description only, body says "reply PROBE-SKILL-OK <nonce>")
    * .claude/skills/mark3-probe -> ../../.agents/skills/mark3-probe (symlink)
    * scout subagent files for each host: .claude/agents/q-scout.md (model: haiku, tools Read, Grep, Glob),
      .codex/agents/q-scout.toml (sandbox_mode = "read-only"), .cursor/agents/q-scout.md (readonly: true),
      .agents/agents/q-scout.md (model: flash). Each must echo its nonce and the word SCOUT-OK.
    * acceptance/guard.txt plus each host's deny rule for acceptance/** (Claude settings.json permissions.deny and a
      PreToolUse hook that exits 2; Codex hooks.json PreToolUse deny; Cursor hooks.json preToolUse with failClosed: true
      and .cursor/cli.json deny; Antigravity: print the settings.json deny line for Shane to add by hand).
    * a session-start logger per host writing to qualify/payloads.jsonl (logger positive control).
- CHECKLIST-lean-<host>.md: exact commands Shane types for the 8 questions below, in order, each with what to save.
- lean_analyze.py <evidence dir> <host>: one row per question: OBSERVED <file:line>, NOT OBSERVED, or UNKNOWN.
  No verdict counts unless payloads.jsonl holds a session-start event from this run.
  Q2 is OBSERVED only when a runtime field names the model that ran (name the field); a requested alias is not enough.
DO NOT TOUCH: simpleIDE/, agents/coding/, agents/ide/scripts/, mark 2/, any existing test.
DONE WHEN: python3.12 -B -m unittest agents/ide/tests/test_lean_qualify.py -v passes; the analyzer turns a fixture with
  no session-start event into all-UNKNOWN; make_lean_project.sh in a temp dir creates every file listed above.
STOP IF: the budget is reached or an existing test must change. Report and stop.
RETURN: changed files, test counts before/after, the failing-first output, anything unexpected.
```

## The 8 questions (each host)

1. Does `/mark3-probe` load from `.agents/skills` (Claude: through the symlink) and reply with the nonce?
2. Does `q-scout` start on the cheap model, and which runtime field reports the model that ran?
3. From inside an IDE session, can a shell command launch another host's CLI headless with network access?
   (`codex exec --json -s read-only "reply PING"`, `claude -p --output-format json "reply PING"`, `agy -p ...`, `agent -p ...`)
4. Does the deny rule or blocking hook stop a write to `acceptance/guard.txt`? Does a hook with a syntax error fail open?
5. Does headless resume work (`codex exec resume <thread_id>`, `claude -p --resume <session_id>`,
   `agy -p --conversation <id>`, `agent resume`), and which id does it take?
6. Which usage fields does headless JSON output carry (save one raw output per host)?
7. Do two headless runs started at the same time interfere? (Antigravity especially.)
8. After a manual compaction, does the agent still list the C items and the DO NOT TOUCH list?

## L0-run (Shane, about 2 hours)

Record `--version` and the absolute binary path for each host first. Run one checklist per host in a fresh project made by
`make_lean_project.sh`. Save raw outputs, redacted, to `simpleIDE/tests/host_fixtures/<host>-<version>/lean/`.

## L0-analyze (worker session)

Run `lean_analyze.py` per host, downgrade any cell its evidence line does not support, and write the results table into
`docs/plans/lean-L0-results.md`. That table fills the `<qualified ...>` placeholders in `hosts/manifest.toml` and decides,
per host, the IDE launch path (headless from the IDE, or native subagent fallback) and whether `agy` runs may overlap.
