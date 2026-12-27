# ideMark2 (command: `mark3`, alias `idemark2`)

Plan: `docs/plans/lean-orchestrator-plan.md`. No scheduler is a language model. Code: `agents/ide/scripts/mark3lib/`. Tests: `agents/ide/tests/test_mark3_schemas.py`, `test_mark3_lean.py`, `test_mark3_lean_cli.py`.

| Command | Does |
| --- | --- |
| `mark3 start "<goal>" [--small/--medium/--large] [--host H]` | task id, C1..Cn, pre-size, writes `scout-brief.json` |
| `mark3 scout <id>` | runs the cheap read-only scout headless (a model call) |
| `mark3 map save <id>` / `map verify <id>` | validate and save a map from stdin; re-run every search with no model, report DRIFT/MISSED/size |
| `mark3 plan check <id>` | validate `plan.json`, prove each check (BROKEN / NON-DISCRIMINATING / WRONG-REASON), freeze `acceptance/<id>/` in its own commit, queue briefs |
| `mark3 brief validate <file>` | the seven brief rules |
| `mark3 dispatch <brief> [--host H]` | validate, pick host, launch in a Git copy, collect one commit, write the receipt |
| `mark3 witness <id> [--node N]` | verdict PASS / FAIL / BROKEN; refuses changed checks, conftest.py, pytest.ini and similar |
| `mark3 hosts gen [--check]` | per-host agent files and Claude deny rules + protect hook from `hosts/manifest.toml` |
| `mark3 qualify <host>` | records what a real host reports; UNOBSERVED stays UNOBSERVED |
| `mark3 metrics` | token coverage per convention, cache flags |

Built and tested: contracts, validator, sizer, map verifier, SQLite scheduler core (states, caps, leases, repair rounds), plan check, witness, four host adapters, receipts, prompt prefixes, host generation, qualify probe.
Not yet done: `mark3_queue.py` still runs its own JSON job files (the SQLite scheduler is not wired into `mark3 run`); automatic review after PASS; the `sx` ledger link; `mark3 keep` closing the ledger; model slugs for Codex, Antigravity and Cursor in `hosts/manifest.toml` (empty until `mark3 qualify` has run on the real tools); the cache experiment; the pilot.
