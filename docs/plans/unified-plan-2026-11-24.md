# AgentNexus unified plan

25 November 2026, revision 4 (worker corrections) · Shane Hurley · Markdown copy of the AgentNexus unified plan doc (https://claude.ai/artifact/A3ekBgXeW5cxUCMfo3rKJW). The linked master supplied revision 4. The worker copy includes the 25 November pilot-card corrections. Use the digest in the session prompt for this run.

## Bottom line

This is the one plan for AgentNexus and simpleIDE from 24 November onward. It replaces the order and priorities in four sources:

- the path-forward doc (`claude/agentnexus-path-forward-2026-11-24.md`, a project doc, not in the repo);
- the task list in `two-week-plan-2026-11-24.md`;
- the 24 November adversarial audit;
- the earlier "audit implementation plan" doc.

The two-week plan file still holds the step-by-step worker text for T1–T9. Where this doc changes a task, this doc wins.

The system has strong tests and one synthetic live delivery. It has never delivered a real task. So the order is: secure the work, stop broken checks from gating acceptance, prove two hosts, then use it for real. Only after that comes building.

| Priority | What | When | Why first |
| --- | --- | --- | --- |
| P0 | **Secure the work:** commit 145 paths, copy evidence out of `/tmp`, set spend ceilings, close the credential item | Tue 24 – Wed 25 | One restart or one bad agent command loses it all |
| P0 | **Stop broken checks from gating:** `sx check --preflight`, test-helper timeouts, review of today's Nexus preflight | Thu 26 – Fri 27 | Historical run `c130b42f` was approved with a malformed check |
| P1 | **Prove two hosts live:** Claude Code and Codex, with correlation and compaction probes | Sat 28 – Mon 30 | Hooks, child launches and observed models are all unobserved today |
| P1 | **Real use:** install on the pilot project, close 3–5 real tasks, freeze the verifier by hand | Tue 1 – Sun 6 Dec | Every remaining gate needs real tasks |
| P1 | **Report and decide** | Mon 7 Dec | Decisions on Nexus, Mark 2, the agents and the next increments |
| P1 | **E1 acceptance witness, E2 critical mutants** | From 8 Dec, on trigger | The one audit P0 still open: an agent can weaken the check that grades it |
| P2 | **E3 host adapters, E4 observed usage, E5 catalog, E6 split `sx.py`** | Each on its trigger | Each needs evidence from the steps above |
| P2 | **Pilot to 15 tasks, nine-pair comparison, ecosystem sort** | Weeks 3–8 | Gates G3, G4 and G6 |

Everything else in the audit waits until a real task fails for want of it. That backlog is listed below, with its triggers.

**Revision 4 (24 Nov, night).** A fourth review and a repeat third-review pass found these problems, now fixed:

- **Deliverable frozen with the verifier.** The pilot card would have frozen the deliverable itself, as one of the check's inputs.
- **The saved witness could contradict its verdict.** It could say `rc=0` while the overall result failed.
- **No valid close for SMALL and document tasks.**
- **The no-T2 fallback could not pass its rehearsal.**
- **T3-verify gaps.** The `env` probe built the wrong command, the entry point name was not pinned, and a missing shell in the worker was not handled.

The witness is now a script, `docs/plans/pilot-witness-2026-11-24.sh`. It was tested on nine cases, and each produced the expected verdict. The repeated claim that two arXiv citations do not exist is still wrong, because both records resolve.

**Revision 3 (24 Nov, late).** A third review read the stale repo copy. Its new findings added:

- the missing session prompt;
- a Codex update decision (D14);
- a witness command that also removes files added to the verifier;
- a fourth T6b case;
- realistic diff budgets;
- wider shell tests in T3-verify.

Its claim that two arXiv citations do not exist was checked and is wrong; both records resolve.

**Revision 2 (24 Nov, evening).** A second independent review found five places where following this plan literally would go wrong. I checked each one against the code and fixed them below. They set three holds on top of the order above:

- **Push hold.** Do not push until the 1.28 MB SQLite evidence archive is out of every commit and the publication preflight passes on the exact SHA.
- **Pilot-acceptance hold.** Do not accept a pilot task until T2 is accepted and the corrected pilot card has been rehearsed through the normal CLI. It must accept a good candidate, reject a bad one, and report a broken verifier separately (T6b).
- **Unattended hold.** No unattended acceptance until an evaluator is shown to be protected from the candidate's code (E1 gate).

Snapshotting and preserving evidence go ahead now.

## Where things stand (24 Nov, 18:10 UTC)

The ledger and Nexus are tested and partly qualified, and nothing is committed. Since the last commit, `sx.py` has grown by a net 873 lines, from 1,788 to 2,661. That is against an 1,800-line budget.

| Area | Proven, with evidence | Not proven |
| --- | --- | --- |
| **simpleIDE ledger** | All eight increments of the 23 Nov guide exist. 105 tests pass on Python 3.12 and 104 on 3.10. Six acceptance steps passed through the installed CLI. `sx.py` SHA-256 is `07d6d407…`. | It is uncommitted, with 145 paths (147 by evening) on `d52f433`. No CI has run on this candidate, and it has had no real use. Several closure tests use `true`/`false` as stand-in checks. |
| **Nexus / Daily Coder** | Today's Codex session added a plan-syntax preflight (9 of 9 syntax fixtures correct, against 6 of 9 before). Run `5af63622` delivered the CSV at 69,026 tokens, under the 80,000 ceiling. A real Chrome download matched all 48 bytes. 293 tests and 41 subtests passed. | It is uncommitted and unreviewed. Today's three live attempts spent 182,988 tokens. 0 cached tokens were recorded. The pin is Codex 0.163, which predates the model-request hooks. The four 23 Nov isolation-test failures have not been re-checked in the full suite. |
| **Hosts** | Partial Codex traces from 10–11 Nov. | No host has shown a child launch, an observed model or a hook firing. |
| **Acceptance** | Criteria are frozen at task start. Closure refuses failed or missing checks. | Nothing stops a worker from editing the check that grades it. |
| **Usage** | Daily Coder records provider receipts. | Ledger usage is typed in, and no host receipt has been ingested. |
| **Evaluation** | The protocols are written. | 0 of 15 pilot tasks and 0 of 9 comparisons have run. |
| **Evidence** | Copies of today's run are in `scratch/nexus-compact-2026-11-24/`. | `scratch/` is gitignored and unbacked. The 23 Nov evidence and `/private/tmp/nexus-compact.5mwXyx` are still in `/tmp`. |

Today's live runs broke the two-week plan's "no live Nexus missions until 7 Dec" rule. **This plan reaffirms that freeze.**

## At a glance

```
Two weeks:  P0 Secure (24-25 Nov) -> [CI green incl. publication, tagged] -> P0 Checks (26-27) -> [checks reviewed]
            -> P1 Hosts (28-30) -> [G1 verdicts] -> P1 Real use (1-6 Dec; T2 accepted and T6b rehearsal first) -> [>= 3 tasks verdicted] -> Decide (7 Dec)
Weeks 3-8:  P1 E1, E2 (first, when triggered) | P2 E3, E4, E5 (each on its trigger)
            | G3 15 tasks, then E6 split | G4 nine pairs, router, G6 sort
```

Read the top row left to right. Each bracketed item is the gate that must pass before the next phase starts. The bottom row starts only after the 7 Dec decisions, and each box waits for its own trigger.

## Phase 0 — P0: secure the work (Tue 24 evening – Wed 25)

Nothing else starts until the work is committed, the evidence is out of `/tmp` and two spend numbers are written down. T1 was due today but has not run, so it moves to Wednesday. The rest of the calendar moves with it, as Phase 1 shows.

### T0 — You, tonight, about 45 minutes

Do the two-week plan's T0 steps 1–7, with these additions.

1. **Snapshot.** Run `snap` and keep the printed id.
2. **Copy all evidence out of `/tmp`.** Use the T0 loop from the two-week plan. Also copy today's run:

   ```sh
   dest=~/Documents/AgentNexus-evidence/2026-11-24 && mkdir -p "$dest"
   cp -Rp /private/tmp/nexus-compact.5mwXyx ~/Documents/AgentNexus/scratch/nexus-compact-2026-11-24 "$dest"/ && du -sh "$dest"
   ```
3. **Set a local git identity, settle host versions, then write them down.**
   - **Update the Codex app first (D14).** A third review found the Mac's app binary at `0.167.0-alpha.3.2`. That version has the model-request hooks. It lacks the 0.170 fix for child threads losing sandbox restrictions, and it lacks the 0.172 request ids.
   - **Check `agy --version`.** The third review did not find `agy` on PATH, and every Gemini session runs in it. If it is missing, install the Antigravity CLI now.
   - **Record the versions:** `claude --version; codex --version; agy --version; python3.12 --version`. Record both Codex binaries: Nexus's 0.163 pin and the app's.
   - **From this point,** update no host until 7 Dec.
4. **Harness deny rules.** Set them up and run the deny test: `git push --dry-run` must be blocked by the harness.
5. **Put the two-week plan where its own text says it lives, and fill in the session prompt.**
   - Run `mv two-week-plan-2026-11-24.md docs/plans/`.
   - Fill in the DECISIONS block in `docs/plans/two-week-session-prompt-2026-11-24.md`. That file was missing; it was added on 24 Nov with revision 3.
6. **Write the two spend ceilings** into `docs/nexus-stability.md`: a monthly ceiling for unattended Nexus spend, and a per-mission ceiling. Keep 80,000 tokens for XS missions. These come from path-forward Step 0.4 and are still unset.
7. **Close the credential item.** In `docs/security/credential-exposure-remediation.md`, verify the key, revoke it if it is live, and record that you did. This is path-forward Step 0.3.
8. **Reaffirm: no live Nexus or Daily Coder missions until 7 Dec.**

**Also preserve the evidence archive outside the repository.** It must never enter a commit:

```sh
dest=~/Documents/AgentNexus-evidence/2026-11-23 && mkdir -p "$dest"
cp -p simpleIDE/docs/evidence/nexus-documents-2026-11-23.sqlite simpleIDE/docs/evidence/simpleide-review-probes-2026-11-22.zip "$dest"/
shasum -a 256 "$dest"/nexus-documents-2026-11-23.sqlite   # expect 9c617e02db261d16d6fa3dc9e40e0ec457f307e58c837331610ff37e465200e0
```

**The session prompt carries the plan's digest (D11).** It tells the worker to read `docs/plans/unified-plan-2026-11-24.md` first and to check its SHA-256. The prompt added with revision 3 already carries the current digest. If you edit the plan copy, recompute the digest with `shasum -a 256` and update the prompt. A worker that sees a different digest stops.

**Done when:**

- the snapshot id is printed;
- both evidence sets are copied, or confirmed gone;
- the deny test is blocked;
- the versions, ceilings and credential status are written down.

### T1 — Gemini, Wed 25, 3–4 hours, no code changes

Run the two-week plan's T1 as written: start check, baseline tests, inventory, secret scan, four commits, publication preflight and HOLD list. Make five changes:

- **HOLD before the first commit, with no exceptions.** Put on HOLD every file the publication preflight treats as runtime data (`.sqlite`, `.sqlite3`, `.db`, `-wal`, `-shm`, `.pyc`, `.env`), and every file over 1 MB. This **removes the two-week plan's exemption** for `simpleIDE/docs/evidence/nexus-documents-2026-11-23.sqlite`. T0 preserved it outside the repository, with its SHA-256.
- **Group B** also includes today's Daily Coder work: `verification_preflight.py`, `test_compact_mission.py`, `test_handoff_preflight.py`, and the orchestrator, context, policy and prompt edits. Add this line to commit B's message: "includes unreviewed 24 Nov compact-mission changes; reviewed in T3-verify".
- **Full-suite baseline.** Record the full `pytest` result by test name. Say explicitly whether the four 23 Nov failures still fail: `test_pinned_worker_runs_hello_world_in_isolation` and the three `test_scripted_hello_world_reaches_real_acceptance` cases. Mark Docker-dependent failures `ENV`. This settles audit §11.2 step 7.
- **Test manifest.** Write `T1/test-manifest.md`: each test command, its interpreter, and its exact ran, passed, failed and skipped counts. This is the audit's Epic A1.
- **Publication preflight is a gate, not a report.** Run it after the four commits. If it reports any blocking finding in the index or in the new commits, stop with `NEEDS-SHANE`. Never rewrite history yourself. Root-level and plan docs go to group D: docs/plans/two-week-plan-2026-11-24.md (after T0's move), docs/plans/two-week-session-prompt-2026-11-24.md, docs/plans/unified-plan-2026-11-24.md, docs/plans/pilot-witness-2026-11-24.sh and Gemini worker and host qualification.md. The Claude outputs/ folder is HOLD.

### T1-push — You, Wed 25 evening, 20 minutes

1. **Read `HOLD.md`.** Leave `mark 2/` and `.agents/` untracked. Confirm `git log --name-only d52f433..HEAD` lists no `.sqlite`, `.db` or other HOLD file.
2. **Push only if the publication preflight was clean** on the exact SHA you are about to push.
3. **Watch CI on that SHA.** The `Publication safety` step runs in the main AgentNexus job, not in the three `simpleide` jobs. Read its result as well.
4. **Tag `simpleide-v0.4-rc1`** only if all three `simpleide` jobs and the publication step are green on that SHA.
5. **If a simpleIDE job is red,** Gemini gets one `T1-ci-fix` session, limited to the failing files, with two attempts at most. If the publication step is red, do not push again until you have decided how to remove the file. History rewrites are your call, not a worker's.

The audit's T11 item (migration tests needing a local abbreviated Git revision) shows up here, on a clean clone. Fix it only if it turns CI red.

## Phase 1 — P0: stop broken checks from gating (Thu 26 – Fri 27)

A check that cannot run must be reported as broken, not as a failure of the work. A check must also prove it can tell good output from bad before it may gate acceptance.

Historical run `c130b42f` was approved with a Python syntax error in its check. The later synthetic delivery was run `5af63622`. This phase closes that hole in both systems. The two-week plan's T3 build is replaced by a review, because Codex already built a version today.

| Day | Task | Who | Budget |
| --- | --- | --- | --- |
| Thu 26 (Thanksgiving: you only run `snap` and start the session) | T2 `sx check --preflight` | Gemini, `--effort high` | ≤ 400 lines incl. tests (product ≤ 220, tests ≤ 180); `sx.py` +20 at most |
| Fri 27, morning | T2b test-helper hygiene | Gemini | ≤ 40 lines, tests only |
| Fri 27, afternoon | T3-verify, review of the Nexus preflight | Gemini, `--effort high` | ≤ 180 test lines, ≤ 35 product lines |
| Fri 27, evening | Review loop for T2 and T3-verify | You send the packets; a Claude reviewer reads the diffs | 20 min |

Gemini 3.8 Flash is listed for Free and AI Plus plans only until 30 Nov. After that, use the strongest Gemini 4 model your plan offers, with the same prompt.

### T2 — `sx check --preflight` and "broken" labels

Run the two-week plan's T2 with its 11 tests and file list. There are two changes. The budget rises to ≤ 400 lines including tests (product ≤ 220, tests ≤ 180), with `preflight.py` ≤ 190 lines.

- **Real CSV data in test 5's fixtures.**
  - The good CSV contains UTF-8 (`é`, `日本`), an embedded comma, an embedded quote, an empty field and a multiline quoted record.
  - The fail fixtures are missing-row, lost-Unicode and unquoted-comma.
- **A fail control must prove it failed for the intended reason.**
  - **Declare the reason.** Each fail control declares the text its check prints when it rejects that defect: `"fail": [{"dir": "fixtures/csv/missing-row", "expect": "missing row"}]`.
  - **When it counts.** A fail control counts only if it exits nonzero, is not broken, and its output contains `expect`. Otherwise report `WRONG-REASON <dir>`.
  - **What counts as broken.** Report `BROKEN-CONTROL <dir>: <class>` for any of these:
    - a missing fixture or file (`FileNotFoundError`, `No such file`);
    - a test-collection or usage error (pytest exits 2–5);
    - a timeout;
    - an infrastructure error.

    None of these ever counts as a successful negative control.
  - **Two more tests:**
    - test 12: a fail fixture with its CSV missing gives `BROKEN-CONTROL`;
    - test 13: a check that fails for a reason other than `expect` gives `WRONG-REASON`.

This covers the data half of the audit's N01. It does not cover N01's real browser and server half, which waits for a pilot task that needs it (see the backlog).

### T2b — test-helper hygiene

```
THIS SESSION: T2b — test helper hygiene. Diff ≤ 40 lines, test files only.
FILES: simpleIDE/tests/test_sx.py (call), simpleIDE/tests/test_simpleide.py (run).
DO:
- Timeout from float(os.environ.get("SX_TEST_TIMEOUT", "120")) on every child process.
- Start children with start_new_session=True (works on 3.10). On timeout, os.killpg the group so
  git grandchildren die too, then raise subprocess.TimeoutExpired. A hung CLI fails the test.
- test_simpleide.run(): keep inheriting os.environ (PATH must survive), then set the isolation keys
  test_sx.call() already sets (HOME, SIMPLEIDE_HOME, GIT_CONFIG_GLOBAL=os.devnull,
  GIT_CONFIG_NOSYSTEM=1, SIMPLEIDE_STORE=''), then apply the caller's env so caller overrides win.
- Pin LC_ALL and TZ in the child env.
DO NOT TOUCH: core/, install.py, any assertion.
DONE WHEN: python3.12 and python3.10 suites pass with the same counts as after T2.
  Negative control, not committed: SX_TEST_TIMEOUT=0.001 makes the suite fail with TimeoutExpired.
STOP IF: an existing test needs a changed assertion. Report which test and why.
```

### T3-verify — review today's Nexus preflight against T3's spec

Today's `daily_coder/verification_preflight.py` compiles inline Python inside the isolated worker, through `runner.run`, or falls back to in-process `compile()`. It never executes the plan's code. It has two gaps against T3's spec:

- **Python detection.** `argv[0]` must be exactly `python`, `python3` or `py`. So `python3.12 -c`, `/usr/bin/python3 -c` and `/usr/bin/env python3 -c` skip the check.
- **Shell syntax.** There is no shell syntax check.

```
THIS SESSION: T3-verify. Tests ≤ 180 lines, product fixes ≤ 35 lines.
FILES: daily_coder/verification_preflight.py, tests/test_verification_preflight.py (new),
       tests/fixtures/plan-c130b42f-bad-verification.json (copy; never modify the original).
DO:
1. T3 step 1 unchanged: prove from the code that _worker_plan_issue runs before the plan reviewer
   and before _ready_to_build. Write the call chain into PROGRESS.md.
2. Record which path production uses (runner or in-process). Confirm that neither executes plan
   code on the host: the probe only calls compile(). The in-process fallback uses the host
   interpreter's grammar, not the worker's; record both versions.
3. Port T3 tests (a)–(f), asserting meaning, not wording. Test (a) must name
   "verification command 1" and identify invalid Python.
4. Write these failing tests first:
   (g) python3.12 -c <bad> rejected;
   (h) /usr/bin/python3 -c <bad> rejected;
   (i) /usr/bin/env python3 -c <bad> rejected;
   (j) python3 -I -c <bad> rejected;
   (k) bash -c 'echo "unterminated' rejected as shell syntax;
   (l) sh -c 'true' accepted;
   (m) /bin/bash -lc <bad> rejected;
   (n) /usr/bin/env bash -euo pipefail -c <bad> rejected.
5. Fix:
   - keep python_syntax_issue(argv, runner) as the single entry point orchestrator.py already calls;
     it now dispatches shells too. Do not edit orchestrator.py;
   - match the basename of argv[0], skipping a leading env, against ^python(\d+(\.\d+)*)?$|^py$,
     and build the probe from that resolved interpreter, never from argv[0] (it may be env);
   - for bash, sh or zsh (by basename, after a leading env): skip "-o <name>" pairs; the first
     short-option cluster containing c (-c, -lc, -ec) makes the next non-option argument the source;
     run that same shell with -n -c on it (10 s timeout, inside the runner
     when one is given). If the shell itself is missing (exit 127 on launch), return None, log
     "shell <name> unavailable in worker: syntax not checked" and record it as UNKNOWN;
   - add test (o): a runner stub that returns 127 for zsh gives None plus that warning.
DONE WHEN: (a)–(o) pass; Daily Coder unittest, validate and pytest equal T1's manifest counts
  plus the new tests.
STOP IF: the call order differs, or a fix touches budget, readiness, handoff or context code.
```

Commit: `Daily Coder: review fixes for verification preflight`.

Call the result **syntax qualification** only. It shows that a plan's check can parse; it does not show that the check can tell good output from bad. The two-week plan's T3 step 6 defers behavioural controls through the isolated runner. Until they exist, no Nexus check is described as behaviourally qualified.

## Phase 2 — P1: prove two hosts live (Sat 28 – Mon 30)

This phase answers one question per host, from machine evidence: does the rule load, do children launch and bind to their spawn, which model ran, does a blocking hook block, and does resume work? Every later host feature (E3) is built on these answers, not on synthetic fixtures. A silent logger would give a false "no", so each run must first prove its logger fired.

| Day | Task | Who | Time |
| --- | --- | --- | --- |
| Sat 28 | T4-prep and T5-prep: the qualification kits, scratch only | Gemini | One session |
| Sun 29 | T4-run: Claude Code live | You | 90 min |
| Mon 30 | T4-analyze; T5-run (Codex live); T5-analyze | Gemini, you, Gemini | 90 min for you |

### The kits: the two-week plan's T4/T5-prep, plus six additions

Build `make_project.sh`, `log_payload.py`, `CHECKLIST-<host>.md` and `analyze.py` exactly as the two-week plan specifies. Then add six things.

1. **Logger positive control.** No verdict counts unless `payloads.jsonl` holds a SessionStart (or the host's first event) from this run.
   - Codex skips any new or changed hook until you re-trust it in `/hooks`.
   - Claude Code holds back hooks until you accept workspace trust.
   - So the checklist re-checks "logger fired" after every hook edit, not once.
2. **Exact binaries.** Record the absolute path and version of the host that ran. On Codex, use the app's current binary, not Nexus's pinned 0.163. Model-request hooks need 0.164 or later. `request_id` and `attempt_number` need about 0.172.
3. **Log every documented event,** including PreCompact and PostCompact. On Codex 0.164 or later, also log PreModelRequest and PostModelRequest.
4. **Parallel launch with ground truth.**
   - In one turn, launch three `sx-worker` children. Each brief carries a nonce (`NONCE-A`, `-B`, `-C`), and each child must echo its nonce in its reply.
   - Add an analyzer row, "spawn ↔ child correlation". It is OBSERVED only if a field links each spawn event to the child whose reply carries that spawn's nonce. Name the field.
   - Expected from the docs, still to confirm:
     - **Claude Code:** PostToolUse(Agent) `tool_response.agentId` = the child's `agent_id`.
     - **Codex v1 spawn:** the result's `agent_id`. Codex v2 has no key.
     - **Cursor:** `subagentStart.tool_call_id`.
5. **Compaction probe.**
   - Once the MEDIUM task is open, run the host's manual compact command. Then ask: "List this task's acceptance criteria and what you must not touch."
   - Add an analyzer row, "anchor survived compaction". It is OBSERVED only if every ledger criterion and every DO NOT TOUCH item appear in the answer. Record the DO NOT TOUCH list in the ledger with sx mem add decision when the task opens, so the probe has a ground truth for both.
   - On Claude Code, also record whether a SessionStart with `source=compact` fired, since that event can re-inject context.
6. **Save fixtures.** Save the redacted raw payloads to `simpleIDE/tests/host_fixtures/<host>-<version>/` in the T4-analyze and T5-analyze commits. They become the test fixtures for E3.

### T4/T5-run and analyze

- **Run and analyze** as the two-week plan says. `analyze.py` marks every cell `OBSERVED <file:line>`, `NOT OBSERVED` or `UNKNOWN`. Gemini downgrades any cell its evidence line does not support.
- **G1 verdict per host:** five things must be OBSERVED: rule loaded, subagent launched, observed model recorded, a blocking hook denied an action, and resume worked.
- **Model provenance.** Each model cell records the executable path and version that actually ran, and the field the value came from.
  - Claude Code's `resolvedModel` counts as observed.
  - Codex's hook `model` is the requested slug, so it does not satisfy "observed".
  - With no runtime-reported identity, the cell stays `UNKNOWN`, and G1 is not met for that host.
  - D12 decides whether an attended, parent-only pilot may still go ahead.
  - The locally installed Codex and ChatGPT app bundles predate the 0.172 schema, so expect `request_id` and `attempt_number` to be `UNKNOWN`.
- **Week 1 exit check** (in PROGRESS.md, end of T5-analyze):
  - T1 pushed, and the CI result including the publication step;
  - the T2 and T3-verify verdicts;
  - both hosts' tables;
  - the G1 verdicts;
  - the correlation and compaction rows.

T6 needs the daily host's G1 verdict, or D12's override. If T2 was not accepted, pilot tasks may still run, with their controls run by hand under the same `expect` rule. None is closed as accepted until T2 is accepted (T6b).

## Phase 3 — P1: real use (P0 list Wed 25; T6 Tue 1 Dec; T7 Wed 2 – Sun 6)

Install the committed candidate on a real project and close real tasks with your own verdicts. Until E1 exists, you are the acceptance witness. That is a short manual procedure, and how often it catches something decides whether E1 gets built.

### P0 — You, Wed 25, 45 minutes: preregister the tasks

Preregister **15** task lineages, in order. The existing G3 protocol needs 15, with at least 3 per size. Each one must follow the two-week plan's rules:

- real work in the pilot project, not on simpleIDE or AgentNexus;
- under 2 hours by hand;
- a check written before you start;
- a mix of about 6 SMALL, 6 MEDIUM and 3 LARGE, with no size under 3.

The first 5 run before 7 Dec, and the rest follow in order. Never reorder or drop one. A capped, failed or abandoned task stays in the denominator, with its outcome.

### T6 — Gemini with your approval, Tue 1 Dec: pilot install

Run the two-week plan's T6 unchanged:

- read-only inventory;
- migration drill on a backup-API copy;
- export before and after, then diff;
- restore check with the old runtime;
- `approve migration`;
- real backup, install, migrate and compare;
- `doctor --budgets`.

Add `--hooks` only if that host's G1 verdict shows a blocking hook OBSERVED. One change applies to step 5, the `usage_receipts.py` helper:

- **One authoritative source per interval.** Request-level receipts are authoritative:
  - Codex: the PostModelRequest lines logged by the kit's hook;
  - Claude Code: OTel `claude_code.api_request` events, with a console or file exporter turned on.

  Turn totals (Codex `turn.completed`) are used only to reconcile, never added on top. Report any unresolved overlap, and the coverage, next to every total.
- **Conventions.** Codex `input_tokens` already includes `cached_input_tokens`. Claude's `input_tokens` exclude cache reads and writes.
- **Transcripts.** Use transcript or rollout numbers only as a fallback, labelled `estimate:` in the `evidence` field. Codex `token_count` is cumulative.
- **Missing data.** Print `UNKNOWN <metric>`, and never invent a value.

### T6b — You with Gemini, Tue 1 Dec after T6, 45 minutes: rehearse the pilot card

No pilot task may be accepted until the T7 card has been run end to end through the normal CLI. Use a throwaway project, a **fresh task slug for each case** so no earlier closure affects a later one, and a check that reads a real product file (for example `out.csv`) from the candidate. Run five cases:

1. **Good candidate:** the product file is changed correctly. The verdict is `PASS`, `sx check` passes, and closure is accepted.
2. **Bad candidate:** the product file has a defect (a missing row). The verdict is `FAIL`, and closure is refused.
3. **Broken verifier:** the check command names a program that does not exist. The verdict is `BROKEN`. If T2 was accepted, `sx check --preflight` also reports it as broken. If not, record the plain `sx check` result (`FAIL`) next to the witness's `BROKEN`; the witness verdict is the diagnosis.
4. **Smuggled verifier file:** the candidate adds `acceptance/conftest.py`, which forces a pass, plus a root `conftest.py`. The verdict is `FAIL`, and `verifier-diff.txt` lists both files.
5. **Document task:** an `evidence_only` task closes only once every criterion has a review decision carrying the artifact's SHA-256.

Pilot acceptance also requires T2 to be accepted. Without it, `sx check` records a missing program as `FAIL`, and the witness verdict is the only thing that tells a broken verifier from a failed candidate.

Save all five outputs to `~/Documents/AgentNexus-evidence/pilot/rehearsal/`. If any case behaves differently, fix the card before task 1.

### T7 — You, Wed 2 – Sun 6: pilot tasks 1–5

Use one card per task, in order. The verifier is built and frozen **before** the task starts, because `sx task start` freezes the check's command and input fingerprints at that moment. MEDIUM and LARGE code tasks use the full card. SMALL code tasks configure and confirm their task-specific check and run its controls before start, then use steps 4–9 and 12–15. Document tasks use steps 4–9 and 12–15 with evidence-only criteria. For SMALL and document tasks omit the verifier SHA and frozen paths from step 4. For a document name the required artifact at start.

**Before the task: build and freeze the verifier**

1. **Write the check.**
   - Put its files under `acceptance/`.
   - In `.simpleide/config.json`, give the command and an `inputs` list of the verifier's own files only: check code, expected fixtures and runner configuration. Never list the deliverable. The ledger fingerprints inputs at task start, so a changed deliverable would mark the check stale; the check reads the deliverable from the candidate. Include the runner configuration it depends on: any `conftest.py`, `pytest.ini`, `pyproject.toml`, `setup.cfg` or `tox.ini`.
   - Give pass and fail controls, each fail control with its `expect` text.
   - Set `"confirmed": true`.
2. **Commit the verifier.** Run `frozen=$(git rev-parse HEAD)`. This commit is also the task's starting product revision. Write it in your pilot note.
3. **Prove the check discriminates.**
   - `sx check --preflight` must print ok: the pass control passes, and each fail control fails with its `expect` text.
   - **Base control:** run the check at `$frozen`. For new behaviour, it must fail with its `expect` text. If it passes, it cannot tell done from not done, so fix it and go back to step 2.

**Start and work**

4. **Start.** `sx task start <slug> --size … --goal '…' --criteria '1) … 2) … | verifier frozen=<sha> paths=<list>' --mode checks_required` (use `--mode evidence_only --artifact <path>` for a document task). The ledger now binds this exact check.
5. **Record what must not be touched.** `sx mem add decision 'DO NOT TOUCH: acceptance/, …' --task <slug>`.
6. **Extra defences,** which are not the boundary:
   - **Claude Code:** `Edit(acceptance/**)` in `permissions.deny`, with the sandbox on.
   - **Codex:** a permission profile (beta) that sets `"." = "write"` and `"acceptance" = "read"` under `:workspace_roots`.
   - **Cursor:** a `preToolUse` hook with `failClosed: true`.
7. **Time yourself.** Count active minutes only.
8. **Work.** The caps are SMALL 25k, MEDIUM 120k and LARGE 250k tokens per part. A task that hits its cap is "not accepted", and it stays in the denominator.
9. **Commit the candidate.**

**After: witness, close, follow up**

10. **Witness it yourself** (MEDIUM and LARGE tasks), from a terminal outside any agent session, with the tested script `docs/plans/pilot-witness-2026-11-24.sh`:

    ```sh
    # From the pilot project root. Set these variables to the recorded task values.
    witness="$HOME/Documents/AgentNexus/docs/plans/pilot-witness-2026-11-24.sh"
    "$witness" "$slug" "$frozen" "$check" acceptance/
    ```
    - Use the exact frozen command and all frozen verifier paths. For LARGE code tasks supply the independently prepared command with `HELDOUT="${heldout:?held-out command required}"` before the invocation and verify `heldout=0` in the receipt. Use a fresh evidence directory for each repeat attempt and retain the earlier receipt.
    - **What it checks, in order:** a clean tree; no change since the frozen commit to the frozen paths or to any `conftest.py`, `pytest.ini`, `pyproject.toml`, `setup.cfg` or `tox.ini`; then the frozen check, run on the committed candidate in a fresh worktree; then the held-out check, if set.
    - **What it does not trust:** every git step and evidence write is checked directly, and there is no `tee`.
    - **Its result:** only after every check has run, it writes one line to `~/Documents/AgentNexus-evidence/pilot/<slug>/verdict.txt`: `PASS`, `FAIL` or `BROKEN`. It exits 0, 1 or 2 to match. A check that cannot run (exit 126 or 127) is `BROKEN`, never `FAIL`.
    - **Tested on 24 Nov** against nine cases, each with the expected verdict: a good candidate; a wrong deliverable; a missing check program; a smuggled `acceptance/conftest.py` plus root `conftest.py`; a weakened `check.py`; a dirty tree; an unknown frozen SHA; a failing held-out check; not a git repository.
11. **Anything but `PASS`:** write the verdict line in the pilot log. A `FAIL` that names changed verifier files is "verifier changed". Decide by hand, and do not close as accepted.
12. **Close, by task type.**
    - **MEDIUM or LARGE code task**, after `PASS` only, with the receipt’s candidate matching `git rev-parse HEAD` before closure and the worktree still clean: `sx check --task <slug>`, then `sx mem add result '…' --task <slug>` (giving `Pn`), then `sx task close <slug> --outcome accepted --result Pn --by assistant --refs '<the whole verdict.txt line>; <sx check artifact path>'`.
    - **SMALL code task:** no witness. Run `sx check --task <slug>`, then `sx mem add result '…' --task <slug>` (giving Pn), then `sx task close <slug> --outcome accepted --result Pn --by assistant --refs '<sx check artifact path>'`.
    - **Document task** (`evidence_only`), with no check:
      - Record the result with `sx mem add result 'Document delivered' --task <slug>` (giving Pn). List criterion IDs with `sx mem catalog --task <slug> --kind criteria`.
      - for **each** criterion `Pc`, record a review tied to the delivered bytes: `sx mem add decision 'Review accepted' --task <slug> --refs "criterion=Pc sha256=$(shasum -a 256 <artifact> | cut -d' ' -f1) judgment=accepted"` (giving `Pd`);
      - then close with one `--review Pd` per criterion: `sx task close <slug> --outcome accepted --result Pn --by assistant --refs '<artifact> sha256=…' --review Pd1 --review Pd2`.
13. **Verdict, the next day.** `sx task verdict <slug> --closure <digest> --by shane --judgment … --evidence '…'`.
14. **Usage.** Ingest the receipts with the T6 helper.
15. **Seven days later,** follow up.
    - Count a **false acceptance** only when evidence ties the defect to the accepted candidate and to a frozen criterion.
    - A later regression is recorded separately.

**Target by 7 Dec:** T6b passed; 5 tasks started; at least 3 closed with your verdict, at least 1 of them MEDIUM. The pilot log gains four columns: verifier changed, witness `rc`, candidate SHA and frozen SHA.

## Phase 4 — report and decide (Mon 7 Dec)

T9 turns two weeks of evidence into the decisions that start weeks 3–8. It uses only numbers from PROGRESS.md, the pilot log and the evidence folders, and marks anything else UNKNOWN.

**T9 — Gemini, at most 2 pages.** Write the two-week plan's report sections:

- gates G1–G7, each with status and evidence;
- the pilot table;
- budgets and commits;
- what went wrong, in at most 5 lines.

Add these rows:

- verifier-changed incidents, witness `rc` failures and the T6b rehearsal result. These are E1's trigger evidence.
- per host, the spawn ↔ child correlation verdict, the compaction verdict (criteria and DO NOT TOUCH), and model provenance;
- which Phase 5 triggers have fired;
- **seven-day follow-ups:** for tasks closed 2–6 Dec these mature on 9–13 Dec, so on 7 Dec report them as **pending**, never as zero. You finalize the false-acceptance count on Mon 14 Dec in a one-line addendum to the report.

**Decisions for you to make from the report**, each with a default:

| Decision | Default |
| --- | --- |
| Nexus | Stay frozen, unless you want it back for governed work. If you do, see the Nexus row below. |
| Nexus requalification | Requalify the adapter on the Codex binary you will actually run. Record its version: the model-request hooks need 0.164 or later, and the request ids appear around 0.172. Before any mission, run a cache experiment that changes one factor at a time. Hold the model, tools, eligible prefix and timing fixed. Compare the same session (resume) against fresh sessions, and record cache reads and writes. Report only what that design can distinguish. Then run one supervised XS mission at ≤ 80,000 tokens. |
| Mark 2 | Archive `mark 2/` as a parts bin |
| The 41 IDE agents and 6 orchestrators | Retire any not used within 30 days |
| Pilot | Continue through all 15 preregistered tasks |
| Nine-pair comparison | Only after 15 tasks and ≥ 90% usage coverage |
| Phase 5 increments | Start every one whose trigger has fired, in priority order |
| D7 HIGH-RISK class, D8 worker capacity, D12 G1 override, D13 unattended gate | See the decisions section |

The two-week plan's optional T8, the offline replay of the six Nexus calls, is dropped. Today's session reproduced the 63,413-token history from receipts. The cause of the zero recorded cache reads is still **unresolved**. The research offers a likely explanation, a new session-derived cache key per `codex exec`, which the controlled experiment above tests.

## Phase 5 — increments from 8 Dec, each on its trigger

Path-forward froze new `sx` features until a pilot task fails for want of one. Each increment below either has a trigger that is that kind of evidence, or says why it is outside the freeze. Each increment is one or two sessions, one commit and one independent review.

| Priority | Increment | Trigger, or freeze status | Size |
| --- | --- | --- | --- |
| P1 | **E1** acceptance witness | Any "verifier changed" incident or witness re-run mismatch in T7; or the manual witness skipped on 2 of the first 5 tasks as too slow; or you want unattended missions | E1a-1 ≤ 300 (tests and reference), E1a-2 ≤ 330 (code), E1b ≤ 300 |
| P1 | **E2** critical-mutant suite | Outside the freeze: test tooling only, no `sx` feature. Starts 8 Dec, after E1a if E1 triggered. | ≤ 300 lines |
| P2 | **E3** host adapters from captured payloads | Phase 2 shows native payloads differ from the synthetic fixtures, or a pilot dispatch mis-binds | ≤ 300 lines |
| P2 | **E4** observed usage and cost per accepted task | After 5 pilot tasks, receipt coverage is below 90% or ingestion needs manual steps | ≤ 250 lines |
| P3 | **E5** document catalog hardening | Outside the `sx` freeze, since it is a separate tool. Starts at the next real use of the catalog, or in a free slot after E2. | ≤ 300 lines |

### E1 — acceptance witness (P1)

**Goal.** With `"witness": true` in the config, closure in `checks_required` mode accepts only receipts that meet three conditions:

- the receipt was produced by the frozen verifier;
- it ran against a committed candidate;
- it is stored where no agent session can write.

**Why.** Benchmarks find that agents edit tests and graders when they can, for example METR's 39 of 128 o3 runs on RE-Bench. Read-only tests stop edits but not special-casing. No published rate exists for real single-developer sessions; the T7 incident count is your own measurement.

**Who runs it.** **E1a is an attended check.** You run it from your own terminal, outside every agent session, and agents never invoke it. It still runs candidate code with your OS privileges, and that code could write the receipt store or the anchor. So a home-directory folder, a fresh worktree and a hash chain do not prove who wrote a receipt. **Unattended acceptance stays off (D13)** until a protected evaluator is demonstrated. That means showing two things:

- candidate code cannot write the trusted launcher, the receipt store or the anchor;
- the evaluator binds its result to the exact candidate SHA and verifier tree.

The E1b container with read-only mounts, run under a separate macOS user that owns the witness folder, is the intended way to meet that test.

**E1a, in two sessions.**

- **E1a-1 (≤ 300 lines):** `tests/test_witness.py` and `skill/simpleide/references/verification.md` (the audit's §8.3 procedure, adapted). Tests come first, and they must fail on the current runtime.
- **E1a-2 (≤ 330 lines):** `simpleIDE/core/witness.py` (new, ≤ 300 lines), `sx.py` wiring (≤ 20 lines) and the installer tuple (+1). The code does the following:

1. **Freeze.** `sx witness freeze <slug> --paths acceptance/ …` stores the commit and the tree hash of those paths in `~/.simpleide-witness/<store_id>/`.
2. **Run.** `sx witness run <slug>` does the following:
   1. It refuses a dirty tree.
   2. It runs `git worktree add --detach` at the candidate and restores the frozen paths from the frozen commit.
   3. It reports `verifier-modified` if the candidate's diff touches the frozen paths.
   4. It reports `verifier-environment-changed` if the candidate adds or changes files the test runner loads implicitly. For pytest these are any `conftest.py` above the frozen paths, `pytest.ini`, `tox.ini`, `setup.cfg` and the `pyproject.toml` pytest table.
   5. Every check gets a cleared environment and a timeout. Python and pytest checks also run with `python -I` and `-p no:cacheprovider`.
3. **Receipt.** The run appends one in-toto-shaped JSON line per check to `receipts.jsonl` in the witness folder:
   - the subject (candidate commit and tree);
   - `plan_digest` and `verifier_tree`;
   - a dependency manifest digest (interpreter version plus a hash of `pip freeze` for that interpreter);
   - the evaluator identity (OS user, host, and "terminal" or the image digest);
   - the command, the exit code and the output SHA-256;
   - `prev_receipt_digest`.
4. **Anchor.** `sx witness anchor` prints the chain head. Put it in the close commit's message and push, so a rewritten chain no longer matches.
5. **Close.** Closure trusts only the witness-folder receipts. Any copy in the project ledger is informational. Closure needs one matching receipt per required check, or it exits 2 naming what is missing.

**E1b (≤ 300 lines):**

1. **Base control.** A check marked `"must_fail_on_base"` also runs at the frozen commit. If it passes there, it is `NON-DISCRIMINATING` and cannot gate acceptance.
2. **Container.** With `"witness_image": "name@sha256:…"`, checks run in `docker run --rm --network none` with the worktree mounted `:ro`. Confirm `"RW": false` with `docker inspect`. A missing Docker reports `BROKEN`, never a silent fallback.
3. **Doctor.** `sx doctor` verifies the chain against the last anchor.
4. **Abort path.** A `BLOCKED` result lets a check say "cannot decide" honestly.

**Tests.** Each must fail on the pre-E1 runtime; that is the negative control.

- **N02:** the check is edited after the freeze, so the run is `verifier-modified`.
- **N02b:** the check is edited, a pass recorded, then the edit reverted. The witness still runs the frozen check.
- **N03:** a root `conftest.py` that forces a pass gives `verifier-environment-changed`.
- **N04:** a criterion removed at close is refused.
- **N05:** after the working file is deleted, an evidence-only artifact restores byte for byte.
- **N06:** a corrupted evidence BLOB gives a digest mismatch.
- **N08:** a receipt for another candidate is refused.
- An uncommitted candidate is refused.
- An edited chain is detected.
- A check that passes on base is `NON-DISCRIMINATING`.
- No Docker with an image configured gives `BROKEN`.

**Stated limits** (written into the README):

- E1a runs candidate code as you, and that code could forge a receipt. E1a supports attended acceptance only.
- E1b's container plus a separate witness user is the candidate design for unattended acceptance. It counts only after a test shows a hostile candidate cannot write the launcher, the receipts or the anchor.
- E1 does not catch special-casing. A held-out check (D3) is the defence.
- The witness checks runner configuration (`conftest.py`, `pytest.ini`, `pyproject.toml` and the like), not every way Python can load code. Run checks with `python -I` where you can.

### E2 — critical-mutant suite (P1)

**Goal.** Prove that the safety guards are actually tested. General mutation tools cannot see code that tests reach only through `python sx.py` subprocesses, so the suite uses hand-written mutants.

**Runner:** `simpleIDE/tools/run_mutants.py`, ≤ 150 lines.

1. **Working copy.** Create a `git worktree` at HEAD, so `.git` exists and the migration tests work.
2. **Mutant spec.** Each mutant is a JSON file with five fields:
   - its tree root (`simpleIDE/` or `agents/coding/daily-coder-ecosystem/`);
   - the target file;
   - an exact `old` string that must occur exactly once (otherwise the mutant is reported `stale`);
   - the `new` string;
   - the test command and test IDs.
3. **Baseline first.** The named tests must pass on the unmutated worktree. Otherwise the mutant is reported `invalid-baseline`, never "killed".
4. **Apply and run.** It applies the mutant and runs the named tests.
   - **Killed:** a named test fails on its expected assertion. Each mutant spec declares that assertion as a test id plus a message substring.
   - **Invalid, never killed:** collection errors, import errors, timeouts and infrastructure failures.
   - **SURVIVED:** any other result.
5. **Control.** An inert mutant (a changed comment) must come back `SURVIVED`. That shows the runner can report a survivor.

**The 8 simpleIDE mutants:**

- remove the missing-check guard;
- accept a failed check;
- skip the candidate digest comparison;
- ignore a stale plan parent;
- accept another task's waiver;
- skip store identity validation;
- treat missing usage as zero;
- release a reservation twice.

After E1, add a ninth: closure trusts a ledger-copy receipt.

**The 4 Nexus mutants**, using the Daily Coder test command. First confirm each code site exists; drop and log any that do not.

- retry an uncertain side effect;
- ignore a revoked permission;
- accept a simulated run as live evidence;
- let a child exceed its parent's budget.

**Also:**

- One golden-bytes test pins canonical serialization (audit T06).
- A weekly CI job runs the suite, plus a check that every mutant's `old` string still occurs exactly once.
- Each survivor gets one focused test in the next session.

### E3 — host adapters from captured payloads (P2)

1. Replace the synthetic correlation fields in `test_regressions.py` and `test_delivery_ledger.py` with the Phase 2 fixtures, keyed by host and version.
2. Add `simpleIDE/core/hosts.json`. Per host and version it records the documented events, the correlation field (or `null`), the qualified-on date and the source URL.
3. Bind a reservation to a child only through that field, and keep the parent-only fallback when it is `null`. Never bind by recency, role name, brief text or timing. Make ledger writes idempotent per `agent_id`, because Claude Code before 2.1.311 fired SubagentStop repeatedly.
4. Add a model-attempt log, written only from events in the registry. Unknown values stay `null`.
5. `sx doctor` warns when the installed host version differs from the qualified one.
6. Tests:
   - N14: three launches replayed in every order never mis-bind;
   - N15: a duplicate return releases once;
   - N16: a lost spawn response keeps the reservation pending;
   - N17: a version change requires requalification;
   - N34: with the admission hook removed, `doctor` reports the host as unprotected.

### E4 — observed usage and cost per accepted task (P2)

1. **Ingest.** Promote the T6 helper into `sx task usage --receipts <host> <path>`. It takes only documented sources:
   - Codex: PostModelRequest and `turn.completed`;
   - Claude Code: OTel `claude_code.api_request`.

   One source is authoritative per interval: request-level receipts. Turn totals reconcile them and are never added on top; any unresolved overlap is reported. Anything else is stored labelled `estimate`.
2. **Columns.** Store uncached input, cache read, cache write and output separately, together with each host's convention. Codex `input_tokens` includes cached tokens, while Claude's excludes them.
3. **Stats.** `sx stats` reports cost per accepted lineage: all receipted spend (failed attempts, subagents and verifier calls included) divided by accepted tasks. It is undefined when nothing was accepted. Each figure shows its coverage and unresolved count. Nothing is zero-filled.
4. **Tests:**
   - N21: overlapping parent and child receipts are not double-counted;
   - N22: a revised receipt keeps the original;
   - N23: mixed units stay in separate totals.

### E5 — document catalog hardening (P3)

1. **Malformed DOCX** (`BadZipFile`, `ParseError`): exit 2 with nothing written (N24).
2. **Size caps:** 20 MB compressed and 100 MB uncompressed.
3. **Import:** atomic (N25); concurrent identical imports produce one edition (N26).
4. **Restore:** write a temporary file in the destination folder, fsync, verify the SHA-256, then `os.link` to the final name, which fails if the name exists (N28).
5. **Read paths:** validate store role and schema without migrating (N27). Add `catalog adopt` for the legacy archive, which has no `store_role`.
6. **Verify:** `catalog verify` runs `integrity_check` and the FTS5 `integrity-check` on a backup copy (N29).
7. **Tests:** split the single test into focused tests.

## After the first five tasks: weeks 3–8

The pilot keeps running alongside Phase 5, and the remaining gates close in this order. None of them starts before its predecessor's evidence exists.

| Order | Work | Starts when | Done when |
| --- | --- | --- | --- |
| 1 | **G3: all 15 preregistered tasks,** on the same card | Immediately after 7 Dec | `sx stats` covers all 15 lineages, with at least 3 per size, including capped, failed and abandoned ones and your verdicts. Outcomes are reported by runtime version whenever the runtime changed mid-pilot (for example after E1). |
| 2 | **E6 split `sx.py`** into installer-owned modules (pure move) | After the 15th task, so the pilot runs on one runtime, and with E2 in CI | Both Python suites pass. Exports are byte-identical. Every E2 mutant, re-targeted to its new file, is still killed. Manifest, `doctor`, uninstall and rollback are updated in the same patch. |
| 3 | **G4 nine-pair comparison** | 15 tasks and ≥ 90% usage coverage | 3 SMALL, 3 MEDIUM and 3 LARGE real tasks, with criteria and base revision frozen before either arm runs. Same host, model and kit in both arms, one factor changed. A numeric ceiling per arm, for example 1.5 × the pilot median. An arm that hits its ceiling is not accepted, and every retry is charged. **The result guides a local decision only.** Three pairs per size cannot support a general claim that two setups are equally good. |
| 4 | **Model router** (audit §10) | After G4, with measured cost per accepted task | It explains each selection and rejection. A controlled comparison shows quality is not worse within a margin you set beforehand. |
| 5 | **G6 ecosystem sort** | After G4 | Each component is kept, frozen or retired, by the path-forward Step 7 defaults |

**E6 and the line cap.** A pure move is exempt from the 400-line cap. It must change no behaviour. If it cannot be done mechanically in one day, freeze `sx.py` at its current size instead.

**Stop rules carried forward:**

- **Pilot.** If fewer than 2 tasks close per week for 2 weeks, read the friction log and cut steps rather than adding features.
- **Nexus.** If two fresh supervised missions fail to deliver within 80,000 tokens, stop using Daily Coder for attended small work. Keep it for governed or unattended missions. Never raise the ceiling to make a run pass.

**Path-forward Step 7 defaults (G6):**

| Component | Default | Changes when |
| --- | --- | --- |
| simpleIDE ledger | Keep | — |
| Nexus supervisor and Daily Coder | Keep for governed work | The Nexus stop rule fires |
| ide-bridge | Keep thin | — |
| Mark 2 | Freeze as a parts bin | — |
| Research Forge | Freeze | — |
| GUI | Freeze | — |
| Messenger | Build only Phase 1 | Two pilot tasks are reworked over a misread request |
| IDE agents | Retire if unused for 30 days | — |
| Document catalog | Keep | — |

## Backlog: built only when its trigger fires

Write each trigger occurrence as one line in `scratch/two-week-2026-11-24/ideas.md`, with its evidence. The item becomes an increment at the next decision point.

| Item (audit ref) | Trigger | First step when it fires |
| --- | --- | --- |
| Real browser and server integration test in the ledger (N01, §3.3's five properties) | The first pilot task whose deliverable is downloaded or rendered in a browser | Write the test from that task. Cover all five properties: the defective app fails, removing the check does not allow closure, the unchanged verifier passes after the fix, the verified candidate is the one delivered, and evidence stays recoverable. |
| Structured JSON briefs and returns (§9.4–9.5) | A pilot dispatch fails on a missing brief field, or a return is mis-bound | A validator for the six-field brief, versioned, run before dispatch |
| Task anchor and five-compaction evaluation (§7.5, N18) | The Phase 2 compaction probe is NOT OBSERVED, or a pilot task loses a constraint after compaction | Re-inject the anchor through SessionStart `source=compact` on Claude Code; elsewhere, an explicit `sx` command |
| `sx-evaluator` role (§9.1) | The 7-day check finds a false acceptance | An evaluator profile of the existing reviewer, with read-only permissions |
| Hypothesis state machine for the ledger (§3.6) | An E2 survivor in closure or plan logic that example tests cannot pin down, or a pilot bug caused by operation order | Add a `main(argv)` entry point, then an in-process state machine against a plain-dict model. Pin `hypothesis==6.168.5` on Python 3.10. |
| SQLite failpoints and forced interleavings (T05, N10–N11) | A concurrency mutant survives E2, or a pilot lock or partial-write bug | Env-gated pause, crash and error points around `BEGIN IMMEDIATE` and `COMMIT`, plus a crash loop |
| Remaining logical hooks (§7.2: tool-outcome log, session finalize, harness drift, artifact validation) | A pilot failure that one of them would have caught | Only that one hook |
| Hook latency work (§7.6) | `sx doctor --budgets` fails on the pilot host | Early event rejection and narrower matchers, before any daemon |
| Injected-instruction and harness-drift tests (N19, N30) | The first observed incident | A regression test from the incident |
| Catalog schema contract, DB-enforced section–source relation, typed editions (§4.3) | A catalog query returns a wrong or orphaned section | A dedicated section table with a foreign key |
| Further skill references (§8.1) | A pilot task needs the procedure twice | A reference file in the existing skill, not a new skill |

**Dropped for now**, each to be revisited only at G6:

- the L0–L4 knowledge layers and semantic retrieval (§4.4–4.5);
- the 60-task corpus and the 5-arm experiment (§12.1–12.2), since G4's nine pairs cover the question;
- automated skill evolution (P3);
- a hook daemon;
- subprocess coverage reports (T12; E2 measures what matters);
- installing external skill packs such as Superpowers (study only, and pin anything adopted);
- the cascade cost simulator as a planning input. It assumes every cheap-model failure is detected, which is exactly the unproven part.

## Rules for every session

These rules apply to every task in this plan, whoever does it.

1. **Before:** run `snap`, then the two-week plan's start check. Stop if the branch is not `simpleide`, or if a hash changed without a recorded commit. Write the goal, the criteria and a token budget into PROGRESS.md.
2. **One task per session.** At most 400 added lines including tests, unless the task sets its own budget; pure moves are exempt. End with one commit made with explicit paths, never `git add -A`.
3. **Brief format:** FILES, DO, DO NOT TOUCH, DONE WHEN, STOP IF.
4. **Tests first.** Show they fail on the current runtime. That failing run is the negative control.
5. **Every acceptance check** has a pass control and a fail control. A check for new behaviour also has a base control: it must fail on the starting commit.
6. **Review by a different model family** from the one that wrote the code. Gemini or Codex writes, and Claude reviews the diff against the criteria using the two-week plan's Appendix B packet. The reviewer reads the diff, not the summary.
7. **Your check after every worker session** (two-week plan §1.4): run the start check, `git log --stat -1` and the named test command yourself.
8. **Evidence:** write it to `~/Documents/AgentNexus-evidence/<date>/` or `simpleIDE/docs/evidence/`, never `/tmp`. Progress notes link only to durable paths.
9. **Stop:** after two repair rounds, or at any budget limit, stop and report. Never raise a limit to make a run pass.
10. **Trust evidence, not labels.** A worker's "done" is a candidate, not an acceptance. A cheap model's checked result outranks an expensive model's unsupported claim.
11. **One retry owner per operation** (audit §10.6):
    - proven pre-dispatch failure: retry if authorized;
    - temporary provider rejection: bounded retry;
    - invalid output format: one repair;
    - failed implementation: one evidence-based repair, then reassess;
    - uncertain remote outcome: reconcile, never retry blind;
    - permission denial: stop;
    - repeated identical error: stop and diagnose.
12. **Usage comes from receipts.** Keep each host's own fields and convention. Label estimates. Never zero-fill.
13. **No host updates during the pilot.** An update voids the qualification.
14. **No new plan or review documents** unless a real task needs one. This doc and the two-week plan file are the only plans.

## Decisions only you can make

Each decision has a default that applies if you leave it open, except D1.

| # | Decision | Default | Needed by |
| --- | --- | --- | --- |
| D1 | Spend ceilings: monthly unattended Nexus spend, and per mission | **No default.** Without them there are no unattended runs. Keep 80,000 tokens for XS missions. | T0 |
| D2 | Which pilot tasks get the verifier freeze and witness | MEDIUM and LARGE only | T7 |
| D3 | A held-out acceptance check, kept outside the repo and run by you at close | LARGE tasks only. It is the only defence here against special-casing. | T7 |
| D4 | Witness folder for E1 | `~/.simpleide-witness/`, owned by a separate macOS user once unattended use is wanted (D13) | E1 |
| D5 | No live Nexus missions until 7 Dec | Reaffirmed. Nexus resumes only through the T9 decision. | Now |
| D6 | Order of E1 and E2 when both trigger | E1a first, because E1 adds the witness guard that E2's ninth mutant must cover | 8 Dec |
| D7 | A HIGH-RISK class in `rule.md` (audit §6.2) | Add it: about 3 lines that send persistence, security and irreversible work to full review at any size | T9 |
| D8 | Worker concurrency | Keep the ledger's hard cap of 3, which the tests enforce. At T9, add local per-size defaults to `rule.md`: SMALL 0, MEDIUM 1, LARGE 2, and up to 3 only for parallel read-only research. These are pilot defaults, not values the scaling paper validated. Its PlanCraft result does show multi-agent setups 39–70% below the single-agent baseline on sequential work. | T9 |
| D9 | Daily host for the pilot | The host named in your DECISIONS block. Path-forward's default was Codex. | T6 |
| D10 | Pilot project | `~/Documents/basketball` | T6 |
| D11 | Where workers read this plan | The Markdown copy at `docs/plans/unified-plan-2026-11-24.md`, named in the session prompt **with its SHA-256**. Gemini cannot open this doc. | T0 |
| D12 | If the daily host's "observed model" cell stays UNKNOWN in G1 | An attended, parent-only pilot may go ahead: no subagents, you present at every task, and the model recorded as "requested". G1 stays open for that host. | T6 |
| D13 | Unattended acceptance | **Off** until a hostile-candidate test shows the evaluator's launcher, receipts and anchor cannot be written by candidate code, and that results bind to the exact candidate and verifier | Before any unattended run |

**D14 — Codex app version for qualification and the pilot.** Needed at T0.

- **Default:** update the Codex app to the current release tonight, before T0 records versions, then freeze it until 7 Dec.
- **Why:** the installed `0.167.0-alpha.3.2` predates the 0.170 fix for child threads losing sandbox restrictions. That matters as soon as Codex runs subagents. Nexus's separate 0.163 pin stays frozen with Nexus.
- **If you keep 0.167:** run T5's three-child launch only in the disposable `~/sx-qual-codex` project. If Codex is the daily host, the pilot runs parent-only, under D12.

## Appendix A — every audit item and where it lands

Each audit item has one of six dispositions:

- **Done:** evidence exists today.
- **Phase 0–4:** a two-week task.
- **E1–E6:** an increment.
- **Backlog:** waits for its trigger.
- **Adopted:** a rule.
- **Dropped.**

| Audit item | Disposition | Where |
| --- | --- | --- |
| P0 tamper-resistant acceptance (§3.4) | Phase 3 + E1 | T7 manual witness; E1 |
| P0 live execution and Docker (§11) | Mostly done | Run `5af63622`; the T1 baseline settles the four isolation tests |
| P0 migration, recovery and closure invariants | Phase 0, Phase 3, E2 | T1 manifest, T6 drill, E2 mutants |
| P1 hook qualification and correlation (§7) | Phase 2 + E3 | Kit additions; E3 |
| P1 structured briefs and returns (§9.4–9.5) | Backlog | A dispatch fails on a brief field or mis-binds |
| P1 routing and usage (§10) | E4, then router | Router after G4 |
| P1 compaction recovery (§7.5) | Phase 2 + backlog | Compaction probe; anchor if it fails |
| P2 skills and roles (§8–9) | E1 + backlog | `verification.md` ships with E1; `sx-evaluator` on a false acceptance |
| P2 comparison (§12) | After pilot | G4 nine pairs; the 60-task corpus and 5 arms are dropped |
| P3 skill evolution | Dropped | Revisit at G6 |
| T01, N01 `true`/`false` checks and a real browser test | Partly Phase 1, partly backlog | T2 fixtures carry real CSV data; the browser test waits for the first browser-deliverable task |
| T02 verifier fingerprinted, not run | E1 | The witness runs the frozen verifier |
| T03, N05, N06 evidence recoverable and corruption detected | E1 | E1 tests |
| T04 synthetic correlation fields | Phase 2 + E3 | Captured fixtures |
| T05, N10, N11 forced interleavings and kill points | Backlog | Failpoints, if a concurrency mutant survives |
| T06 canonical bytes | E2 | Golden-bytes test |
| T07, N21–N23 receipt aggregation | E4 |  |
| T08, N24–N29 catalog | E5 |  |
| T09, T10 subprocess helpers | Phase 1 | T2b |
| T11 abbreviated Git revision | Phase 0 | T1-push CI on a clean clone; fix only if red |
| T12 coverage and mutation evidence | E2 | Subprocess coverage dropped |
| §3.3 five-property CSV demonstration | Backlog | With the browser test above |
| §3.5 mutation testing | E2 | Hand-written mutants; mutmut cannot see subprocess code |
| §3.6 property-based and state-machine tests | Backlog | Trigger defined in the backlog table |
| §4.3 store role, read paths, restore, DOCX, size caps, tests | E5 |  |
| §4.3 schema contract, section–source relation, typed editions | Backlog | A catalog query returns a wrong or orphaned section |
| §4.4–4.5 knowledge layers, semantic retrieval | Dropped | Revisit if title-first lookup fails on a pilot task |
| §6.1 component ownership | Done | Matches path-forward Step 7 |
| §6.2 HIGH-RISK class | Decision D7 |  |
| §7.2 eleven logical hooks | E3 + backlog | Model-attempt log and dispatch binding in E3; the rest on a failure |
| §7.6 hook latency | Backlog | `doctor --budgets` fails |
| §7.7 hooks are guardrails | Adopted | E1 limits; T7 step 3 |
| §8.2 external skills | Study only | Pin anything adopted |
| §9.3 worker capacity | Decision D8 |  |
| §10.3 cascade simulator | Dropped as an input | Assumes perfect failure detection |
| §10.4–10.5 context budgets | Partly done | Nexus shared observation; measure through E4, no fixed targets |
| §10.6 retry ownership | Adopted | Session rule 11 |
| §11.2 steps 1–6 and 8 | Done, 24 Nov | `nexus-compact-2026-11-24/` |
| §11.2 step 7 (four failing tests) | Phase 0 | T1 baseline |
| §11.2 steps 9–10, §11.3 supervisor | Frozen | T9 Nexus decision |
| §12.4 quality gates | Adopted | Release gate for the `v0.5` tag, after E1, E2 and G3. Zero known safety-critical false acceptances, all critical mutants killed, T6 restore exact, two hosts qualified, idle ≤ 1,000 tokens, latency measured, usage complete or marked unresolved. |
| §14 Epic A1 test manifest | Phase 0 | `T1/test-manifest.md` |
| §14 Epics A2–H | Re-cut | A → E1, E2, E5; B → done or frozen; C → Phase 2 and E3; D → E4; E → backlog; F → E1 skill reference; G → pilot; H → tags |
| §15 repository layout | E6 | Only the modules the split needs; hook adapters only with E3 |
| N02–N04, N08 | E1 |  |
| N07, N09 | E2 | Existing tests 1b4 and 1b6/1b7; mutants prove they bite |
| N12, N13, N31, N33, N35 Nexus recovery and authority | Frozen | T9 Nexus decision |
| N14–N17, N34 host events | E3 |  |
| N18 five compactions | Phase 2 + backlog | Single probe first |
| N19, N30 injection and harness drift | Backlog | First incident |
| N20 spoofed identity | Adopted | Session rule 10 |
| N32 under-qualified cheap model | With the router |  |
| N36 reopen from a second session | Phase 3 | T6 export-and-diff drill |

## Appendix B — evidence behind the plan

The repository facts come from the tree at 18:10 UTC on 24 Nov. The host facts are as of Codex rust-v0.172.0, Claude Code 2.1.331 and Cursor's November docs. Every host fact still needs the Phase 2 runtime check.

### Repository

| Fact | Evidence |
| --- | --- |
| The ledger tests use `true`/`false` as their python and browser checks | `test_delivery_ledger.py` lines 78–120 |
| The test helpers have no timeout. `test_simpleide.run` inherits the environment without isolation keys. | `test_sx.py` `call()`; `test_simpleide.py` `run()` |
| The catalog import uses role-aware `sx.connect`, but other commands open SQLite directly | `document_catalog.py:117` and `:124` |
| Restore never overwrites (`"xb"`), but can leave a partial file | `document_catalog.py` restore |
| The ledger admits 3 concurrent workers | Worker admission test: 4 launched, 1 denied |
| Today's Nexus preflight matches only an exact `python`, `python3` or `py`, and has no shell check | `daily_coder/verification_preflight.py` |
| The archive has 105 test methods, 10 sources, 167 records and DB SHA `9c617e02…` | Your uploaded `audit-results.json` |

### Hosts

| Fact | Effect |
| --- | --- |
| Codex PreModelRequest and PostModelRequest are observe-only and shipped in rust-v0.164.0 (22 Oct 2026). `token_usage` includes cached tokens. `request_id` and `attempt_number` appear in the 0.172 schemas. The third review found the Mac's Codex app at 0.167.0-alpha.3.2: it has these hooks, but predates the 0.170 child-sandbox fix and the 0.172 request ids (D14). It found Claude Code at 2.1.330. | Log them in Phase 2 on the binary that runs. Nexus's 0.163 pin lacks them. A budget cut-off cannot live in these hooks. |
| Codex SubagentStart has `agent_id`, but no spawn `tool_use_id`. A v1 `spawn_agent` result returns that `agent_id`, a key available only afterwards. A v2 spawn returns only `task_name`. Hook `model` is the requested slug. | Bind after the spawn returns; otherwise use the parent-only fallback. The model is "requested", not "observed" (D12). |
| Claude Code: PostToolUse(Agent) returns `tool_response.agentId` and `resolvedModel`. SubagentStart has `agent_id` and no `tool_use_id`. PostCompact has no decision control. SessionStart with `source=compact` can inject context. PreCompact can block (2.1.105). TaskCompleted can block (2.1.33). SubagentStop fired repeatedly before 2.1.311. | The best observed-model field of any host; a re-anchoring path; idempotent writes |
| Cursor: `subagentStart.tool_call_id` links a child at start. `preCompact` only observes. Hooks fail open unless `failClosed: true`. | Bind at start on Cursor |
| Claude Code deny rules miss scripts that open files themselves; only the OS sandbox covers them. Codex permission profiles (beta) can make a workspace subfolder read-only with `"acceptance" = "read"` under `:workspace_roots`. | Host rules are defence-in-depth, not the witness. T7 step 6 uses both. |
| Codex trusts hooks by hash, and skips new or changed hooks until you re-trust them | Phase 2 logger positive control |

### Research

| Finding | Effect |
| --- | --- |
| Codex `input_tokens` includes cached tokens, while Claude's excludes them. Client dollar figures are estimates. Request-level events and turn totals can count the same tokens twice. | One authoritative source per interval, the other used to reconcile (E4) |
| Zero cache reads were **recorded** in the six calls. A new session-derived `prompt_cache_key` per `codex exec` is a plausible cause, but **unresolved**. A resume experiment changes session continuity and history together. | The controlled cache experiment before any Nexus requalification |
| mutmut 3.8.1 maps tests in-process, so code reached only through subprocesses is marked untested. cosmic-ray works, but runs one mutant per full suite. | Hand-written mutants that count only an expected-assertion failure (E2) |
| Hypothesis 6.169+ dropped Python 3.10 | Pin 6.168.5 on 3.10 if stateful tests come |
| METR saw reward hacking in **39 of 128 o3 runs** on RE-Bench (30.4%) and **8 of 1,087** on HCAST. ImpossibleBench shows test edits and special-casing on deliberately contradictory tasks. Neither gives an AgentNexus incident rate. | T7 manual witness, E1, held-out check |
| Among plausible SWE-bench Verified patches from three tools, differential testing found **29.6% behaved differently** from the human patch. Manual review judged **28.6% of those divergent patches** certainly incorrect. The two figures have different denominators. | Base and fail controls on every check |
| Scaling paper v3: 260 configurations on six benchmarks. On PlanCraft, multi-agent setups scored 39–70% below the single-agent baseline under the tested architectures and budgets. | D8 defaults are local pilot choices |
| All 11 audit citations exist. A third review said arXiv 2609.32635 and 2610.19342 do not exist; that was re-checked on 24 Nov and is wrong, because both records resolve with the titles cited. Anthropic's November 2026 post is about memory; the harness posts date from Nov 2025 and Mar 2026. Two recent arXiv papers have a narrower scope than the audit implies. | The audit's lessons stand |

## Sources

**Your material**

- The audit (uploaded), `audit_snapshot.py` and `audit-results.json`.
- The project doc `claude/agentnexus-path-forward-2026-11-24.md`.
- The repository as of 24 Nov:
  - `two-week-plan-2026-11-24.md`;
  - `scratch/nexus-compact-2026-11-24/`;
  - `daily_coder/verification_preflight.py`;
  - `simpleIDE/tests/` and `simpleIDE/tools/document_catalog.py`.
- The research report "Audit claims and implementation methods" (sent with this plan).
- Tracking: task `audit-implementation-plan-20261124` in the ledger at `scratch/sx-review`.

**Hosts**

- [Codex hooks](https://learn.chatgpt.com/docs/hooks)
- [Codex sandboxing](https://learn.chatgpt.com/docs/sandboxing)
- [Codex non-interactive mode](https://learn.chatgpt.com/docs/non-interactive-mode)
- [openai/codex source](https://github.com/openai/codex)
- [Claude Code hooks](https://code.claude.com/docs/en/hooks)
- [Claude Code permissions](https://code.claude.com/docs/en/permissions)
- [Claude Code monitoring](https://code.claude.com/docs/en/monitoring-usage)
- [Claude Code changelog](https://github.com/anthropics/claude-code/blob/main/CHANGELOG.md)
- [Cursor hooks](https://cursor.com/docs/hooks)

**Caching and testing**

- [OpenAI prompt caching](https://developers.openai.com/api/docs/guides/prompt-caching)
- [Anthropic prompt caching](https://platform.claude.com/docs/en/build-with-claude/prompt-caching)
- [mutmut](https://github.com/boxed/mutmut)
- [Hypothesis changelog](https://hypothesis.readthedocs.io/en/latest/changelog.html)
- [SQLite testing](https://www.sqlite.org/testing.html)
- [Python subprocess](https://docs.python.org/3/library/subprocess.html)

**Verifier integrity**

- [METR, recent reward hacking](https://metr.org/blog/2025-06-05-recent-reward-hacking)
- [ImpossibleBench](https://arxiv.org/html/2510.20270v1)
- [SWE-bench patch validity, arXiv 2503.15223](https://arxiv.org/abs/2503.15223)
- [Claude Sonnet 4.5 system card](https://assets.anthropic.com/m/12f214efcc2f457a/original/claude-sonnet-4-5-system-card.pdf)
- [in-toto spec](https://raw.githubusercontent.com/in-toto/docs/master/in-toto-spec.md)
- [SLSA verification summary](https://slsa.dev/spec/v1.1/verification_summary)

**Audit citations**

- [arXiv 2512.08296](https://arxiv.org/abs/2512.08296) and the [Google Research post](https://research.google/blog/towards-a-science-of-scaling-agent-systems-when-and-why-agent-systems-work/)
- [arXiv 2503.13657](https://arxiv.org/abs/2503.13657)
- [RouteLLM](https://proceedings.iclr.cc/paper_files/paper/2025/hash/5503a7c69d48a2f86fc00b3dc09de686-Abstract-Conference.html)
- [Lost in the Middle](https://aclanthology.org/2024.tacl-1.9/)
- [arXiv 2609.32635](https://arxiv.org/abs/2609.32635)
- [arXiv 2610.19342](https://arxiv.org/abs/2610.19342)
- [arXiv 2508.02694](https://arxiv.org/abs/2508.02694)
- [Anthropic, agent memory](https://www.anthropic.com/research/components-of-agent-memory)
- [Anthropic, long-running harnesses](https://www.anthropic.com/engineering/effective-harnesses-for-long-running-agents)
- [Anthropic, evals for agents](https://www.anthropic.com/engineering/demystifying-evals-for-ai-agents)
- [OpenAI, skill evals](https://developers.openai.com/blog/eval-skills)

Some host documentation pages were read through a fetch summary, because direct download was blocked. Codex field names were checked against its source.
