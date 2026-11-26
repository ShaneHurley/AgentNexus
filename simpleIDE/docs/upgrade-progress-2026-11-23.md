# AgentNexus and simpleIDE upgrade progress

23 November 2026 · America/Detroit · Repository maintenance candidate based on `d52f4336b4b88ec389e0e9eea9ff0b1d990209ed`. The candidate includes pre-existing working-tree changes. Run the hash command below before installing or qualifying it. The project store exercises used disposable stores and the historical account inspection used SQLite read-only mode.

## Baseline reproduction

From the repository root, reproduce the original result against the reviewed revision.

```sh
probe=$(mktemp -d)
unzip -q simpleIDE/docs/evidence/simpleide-review-probes-2026-11-22.zip -d "$probe"
git worktree add --detach "$probe/pinned" d52f4336b4b88ec389e0e9eea9ff0b1d990209ed
python3.12 "$probe/reproduce.py" "$probe/pinned"
git worktree remove "$probe/pinned"
```

The probe first ran against the working tree on Python 3.9.13 and then against the detached baseline on Python 3.12.0. Each produced these semantic results. The working-tree `sx.py` SHA-256 at baseline was `ebc72263cb652debad077787b5f15e9ba69ebe680401b4c911002a56768b178c`. The installer hash was `a62a7f387f97576fb28df691abf669b0cd53e85ec0686be1f7fc68a2e33e785b`.

```text
guide export [original, added] after close / add / forget: [True, False] [True, True] [False, True]
onecheck original close: sx: acceptance requires current checks or --exception Pdecision: browser: failed (FAIL)
onecheck accepted after removing only check
twocheck original close: sx: acceptance requires current checks or --exception Pdecision: python: PASS current | browser: failed (FAIL)
twocheck close after removal: sx: acceptance requires current checks or --exception Pdecision: python: stale/unverified
twocheck accepted after rerunning remaining check
new v1 CLI: sx: store schema is newer than this runtime
old v1 check: gate: PASS (0.14s; exit 0) stored schema: 2 stored exit_code: 0
```

The original close returned exit 2 in each reported rejection and exit 0 in each false acceptance. The archived probe checks those codes and messages. Its schema change is deliberately a prototype, so use the candidate migration tests for real schema assertions.

## Increments and next executable steps

| Increment | Entry point and behavior exercised | Remaining evidence or next command |
|---|---|---|
| 1. Baseline and installation | Pinned installed v1 probes and candidate tests through the installed `sx.py` in paths containing spaces. The mixed ecosystem proposal still gives Python, npm, Cargo and Go distinct keys. Legacy string commands can declare extra project-relative files using the optional `inputs` map. The installer still supplies `mem.py`. | Run the exact candidate on the remote Python matrix. The simpleIDE job now fetches the pinned revision for the v1 fixture. |
| 2. Project migration and restore | The new project store is v2. A populated v1 project asks for explicit `task migrate`. Shared lessons and the documentation catalog have independent roles and use v1. Two migration processes converged, killing the migrating process before and after commit preserved a complete schema, and an in-flight v1 check could neither settle its pending row nor qualify as v2 evidence. A separate v1 restore reopened its original record. | Quiesce every writer before a real upgrade. Confirm v1 runtime and manifest retention, linked worktree identity and representative exports after a separate restore. The v1 fences cover check writes. They supplement operator control of other already-open v1 writers. |
| 3. Plans, checks and waivers | `task start`, `amend`, `waive` and `check` pin the plan, stable IDs, commands, named input bytes and installed harness digest. Plan comparison is under the write lock. A waiver is tied to the candidate and exact observation or missing state. Named inputs are fingerprinted before and after checks. An explicit revised plan and fresh check are needed after a command change. | Evaluators must enumerate the complete verifier inputs. An evaluator-controlled immutable verifier remains necessary when a worker can modify and restore an unlisted or transient dependency while the check runs. |
| 4. Closure and verdict | `task close` checks final evidence in a writer transaction and stores one historical snapshot. Different caller intent conflicts. Same intent replays after files move and config breaks. A new CLI process reads the original plan, observed failure, authorized scope change, result, candidate and subsequent human disposition. Evidence-only close stores reviewed bytes and validates each criterion reference. | Have a second maintainer run the named installed demo and reconstruct the decision without viewing the fixture source. The automated second-process exercise is recorded. The maintainer's interpretation is a separate gate. |
| 5. Nexus recovery and handoffs | `observe-run` uses the read-only supervisor status API. `task import-nexus` checks workspace, session, engine, run ID and mode and deduplicates observations. `task prepare-nexus` persists intent before `prepare-run` and recovers the same destination run ID before and after completion. The destination pins request identity in its creation event. The normal governed resume owns execution and approval. Mark 2 offline rendering and compact-controller fixtures ran against the development source. | Docker daemon and Codex executable pin must be ready before a fresh bounded governed mission. Run the live procedure below and qualify Mark 2 on the selected installation with actual provider traces. Later Research Forge waves and dashboard linking still need qualification and integration. |
| 6. Hosts and capacity | Existing admission serializes concurrent reservations. Installed fixture races four admissions, reads Codex's denial JSON, returns by stable IDs, replays returns and admits another. Observation errors produce a diagnostic and keep host workflow usable. Doctor runs successful local handler fixtures and reports first and warm timings separately. | Run native Codex and a second supported host using the procedure below. Confirm actual loaded rules, model, callback correlation, restart and fallback. Antigravity still requires capability observations. Versioned worker brief/return validation remains open. |
| 7. Usage and knowledge | `task usage` deduplicates source-keyed exact decimal receipts, detects conflicting replay, appends corrections, handles deltas and counter epochs and reports unknown overlap. The restored catalog matched all 10 source BLOBs plus all 167 title, body, tag and reference rows. | Ingest real provider and host receipts and verify provenance, interval coverage and explicit attribution of any shared invoice. Record elapsed and operator-active time separately. The archive remains unchanged. |
| 8. Pilot and release | Candidate local tests, reproducible restore and qualification procedure are available. Historical comparison and pilot records remain intact. | Register 15 real tasks before observing results, run nine paired comparisons with isolated stores, get attributable user judgments, record component ownership and reversible decisions, and obtain exact-SHA green remote CI before release. |

## Operator commands

Run these commands from an installed disposable project. A linked checkout needs a validated parent-store pointer. `task status` accepts an explicit task and optional host/session. Omit the task only if the binding or open-task set identifies one.

```sh
sx() { python3 .simpleide/sx.py "$@"; }
# Have the operator first confirm .simpleide/config.json.
plan=$(sx task start csv --size MEDIUM --goal 'Fix CSV export' \
  --criteria 'Server and browser CSV export preserve Unicode' --mode checks_required)
sx check --task csv
sx task status csv --json
# After a genuine scope decision, use the P ID returned by this command.
sx mem add decision 'Move browser coverage to the next release' --task csv --refs 'review meeting'
# With the reviewed new defaults and the original digest in $plan:
sx task amend csv --parent "$plan" --decision "$decision_id" \
  --reason 'Customer moved browser coverage' --by 'customer'
sx check --task csv
sx mem add result 'CSV candidate delivered' --task csv --refs 'saved check artifacts'
# Use the P ID printed by the preceding command.
closure=$(sx task close csv --outcome accepted --result "$result_id" \
  --by assistant --refs 'saved check artifacts and scope decision')
sx mem export --task csv --out csv-history.md
sx task status csv --json
# Run only after obtaining an actual customer judgment and evidence.
sx task verdict csv --closure "$closure" --by "$customer" \
  --judgment rejected --evidence "$review_reference"
```

For evidence-only delivery pass `--mode evidence_only --artifact relative/path` at start or amendment. Record one decision per frozen criterion. Its exact refs are `criterion=P<number> sha256=<artifact sha256> judgment=accepted`. Repeat `--review P<number>` for each review at close. An undecided plan can collect evidence and must be amended before unconditional acceptance. To adopt a pre-v2 open task, use `task amend --parent none` with a decision and explicit reason after migration. Historical v1 terminal tasks retain their original outcomes and have no v2 closure digest.

For a v1 cutover freeze launches in the parent and every linked checkout, wait for existing writers, and retain the matching v1 installer assets and evidence directories. Run `sx task migrate` in the project. Retain the generated `.simpleide/project.db.pre-v2-*.bak`. Restore that file under a separate project's `.simpleide/project.db` and reopen with the matching v1 executable and separate shared lesson configuration. Compare store identity, record IDs and row counts, SQLite integrity, search and sample exports. Leave the post-cutover project database and later artifacts available for reconciliation.

For a known Nexus run use the explicit destination and session. The local human verdict is in `sx task status` independently of the engine observation.

```sh
sx task import-nexus csv "$run_id" --plan "$plan" --supervisor-dir "$supervisor" \
  --session-id "$session" --engine daily-coder --mode live --bridge "$bridge"
sx task prepare-nexus csv diagnosis --plan "$plan" --supervisor-dir "$supervisor" \
  --session-id "$session" --engine daily-coder --mode live --bridge "$bridge" \
  --limit-tokens "$approved_token_limit" --request "$bounded_request"
```

Retry using the same task, destination, session, plan, operation and request if the reply is lost. The local status keeps a pending intent until the original run is recovered. Queuing commits an identifier without starting execution or granting approval. Live MCP, unattended execution, provider changes and standalone repository work retain the triggers in the current upgrade guide.

## Live gate procedure

- **Governed run.** Run `./.venv/bin/ide-bridge doctor --profile XS --repo "$fixture" --supervisor-dir "$supervisor"`. Resolve the Codex executable configuration by reviewing and approving its actual pin through the existing CLI. Start Docker and rerun the repository's worker integration test. When both are ready, use `ide-bridge daily-coder run --repo "$fixture" --request "$bounded_request" --live --supervisor-dir "$supervisor" --limit-tokens "$approved_token_limit"`. Record the id, requested model, provider-observed model or unknown state, plan hash and pending approval. Approve the exact reviewed plan with `ide-bridge daily-coder approve "$run_id" --kind plan --plan-hash "$reviewed_plan_hash" --actor "$approver"`. Continue with `ide-bridge daily-coder resume "$run_id" --supervisor-dir "$supervisor"`. Inspect saved plan read grants, actual changed files, post-write check receipts and independent review. Run human review separately.
- **Host G1 and G5.** In two disposable Git projects run `python3 simpleIDE/install.py --target "$fixture" --tools "$host" --hooks`, with Codex first and a second supported host after it. Restart the IDE, record build, install scope and loaded rules. Open and bind a task. Capture a genuine prompt, request a child through the native interface, record the model seen by the host, correlate launch and return IDs, try a fourth concurrent admission, and reopen after restart. Prove the parent-only path on a declined or unavailable child. Run `python3 "$fixture/.simpleide/sx.py" doctor --budgets` from the project and retain valid-output host observations separately. An installed-file check qualifies the CLI fixture.
- **Pilot G3 and comparison G4.** Preregister at least 15 genuine task lineages, with at least three per size. Use the nine existing comparison slots and freeze the rubric, assignments and cutoff. For delegation compare the same kit and parent model with the child policy enabled versus parent-only, in separate stores. Capture every retry and cost, real judgments, elapsed time and operator-active time. Report unknown values and coverage across all assigned cases. Keep the threshold triggers for MCP and unattended work tied to actual observed friction and requests.
- **Release G6 and G7.** Record owner, consumers, authority, demonstrated use, cost and reversible disposition for each component. Review both Git diffs, retain fixture evidence, obtain green remote CI for the exact reviewed commit, and prove backup recovery with the corresponding runtime. The current candidate is a working-tree handoff.

### Reservations inspected read-only

| Supervisor run | Native confirmation observed | Reserved tokens |
|---|---|---:|
| `6c446494-9e60-4273-b704-ea4fffa05d7d` | 44,670 native reported, unknown account-limit outcome | 355,330 |
| `84ee13b2-9a83-4bbb-a1ac-d68851e02ab4` | 77,610 native reported, 36,360 on unknown call row | 999,999,922,390 |
| `7fec4e66-ae72-4869-8875-351a1782547e` | 169,093 native reported, 126,459 on unknown call row | 999,999,830,907 |
| `df8a26cc-9451-46f7-836e-f47147489033` | No reported tokens on unknown call row | 80,000 |

These are accounting reservations and reported portions from local receipts. Settlement requires an exact-call verified outcome and usage or verified rejection, plus evidence that no provider process remains active. No reservation was released.

## Reproduce local verification

```sh
python3.12 -m unittest discover -s simpleIDE/tests -v
python3.10 -m unittest discover -s simpleIDE/tests -v
.venv/bin/python -m pytest -q agents/shared/agent-core/tests agents/ide/tests agents/coding/daily-coder-ecosystem/tests
.venv/bin/python -m pytest -q agents/ide/tests/test_delivery_bridge.py agents/ide/tests/test_supervised_bridge.py agents/shared/agent-core/tests/test_supervisor.py
.venv/bin/python -m unittest discover -s agents/coding/daily-coder-ecosystem/tests -v
.venv/bin/daily-coder validate
.venv/bin/python agents/ide/scripts/sync_ide_agents.py --check
PYTHONPATH="$PWD/mark2test/src" .venv/bin/python -m pytest -q mark2test/tests/test_prompt_rendering.py mark2test/tests/test_compact_controller.py mark2test/tests/test_controller_continue.py mark2test/tests/test_compact_verification.py
.venv/bin/ide-bridge daily-coder mark2 -- run --help
git diff --check
shasum -a 256 simpleIDE/core/sx.py simpleIDE/install.py simpleIDE/docs/evidence/nexus-documents-2026-11-23.sqlite \
  agents/ide/bridge/ide_bridge/{cli,supervised}.py agents/shared/agent-core/agent_core/{sessions,supervisor}.py
```

Catalog restore ran from a separate backup and a separate restored database. Each original was read through the catalog CLI and compared byte for byte with the source archive BLOB. All ten source BLOBs also matched their current checked-out source files exactly. Tests also exercised title-first exact tags, text lookup and versioned import on disposable stores. To repeat the complete restore drill, run:

```sh
python3.12 - <<'PY'
from pathlib import Path
import hashlib, sqlite3, subprocess, sys, tempfile
source = Path('simpleIDE/docs/evidence/nexus-documents-2026-11-23.sqlite').resolve()
tool = 'simpleIDE/tools/document_catalog.py'
with tempfile.TemporaryDirectory() as name:
    directory = Path(name)
    backup, restored = (directory / filename for filename in ('backup.sqlite', 'restored.sqlite'))
    for original, copy in ((source, backup), (backup, restored)):
        with sqlite3.connect(original.as_uri() + '?mode=ro', uri=True) as old, sqlite3.connect(copy) as new:
            old.backup(new)
            assert new.execute('PRAGMA integrity_check').fetchone() == ('ok',)
    query = 'SELECT id,task,title,body,tags,refs FROM rec ORDER BY id'
    with sqlite3.connect(source.as_uri() + '?mode=ro', uri=True) as original, sqlite3.connect(restored) as recovered:
        records = original.execute(query).fetchall()
        assert records == recovered.execute(query).fetchall()
        sources = original.execute('SELECT task,name,sha256,original FROM document_source ORDER BY task').fetchall()
    cmd = [sys.executable, tool, '--db', str(restored)]
    for key, filename, digest, expected in sources:
        out = directory / (key + '-' + filename)
        subprocess.run([*cmd, 'restore', key, str(out)], check=True, capture_output=True)
        actual = out.read_bytes()
        assert actual == expected and hashlib.sha256(actual).hexdigest() == digest
    assert b'P27' in subprocess.check_output([*cmd, 'catalog', '--tag', 'primary', '--tag', 'migration'])
    assert subprocess.check_output([*cmd, 'search', 'browser waiver', '--limit', '5']).strip()
    print(f'{len(sources)} originals and {len(records)} records preserved')
PY
```

## Acceptance case index

The case identifiers below refer to the implementation plan. Installed tests exercise ordinary command parsing. Barrier fixtures invoke the same installed runtime in a separate process to stop it at the relevant code boundary.

| Case | Candidate evidence |
|---|---|
| 1a.1 | Original archive output above and the installed one- and two-check candidate regressions. |
| 1a.2 | Existing unversioned migration, lookup and outcome tests plus the restored v1 fixture. The latter checks the original P1 and schema. A full production row-by-row scan remains a cutover gate. |
| 1a.3 | Two process deaths on opposite sides of migration commit, followed by integrity and FK checks. |
| 1a.4 | Two independent installed migration commands yielded one project identity and one v1 backup. |
| 1a.5 | A new v1 opener refused v2. A paused old check failed with `legacy check writer must restart` and left no passing result. |
| 1a.6 | The old executable reopened a separate restore with the same identity, records, sequence and historical export lines. The store locator and current check availability reflected the new checkout. The catalog drill covered every source and title-first lookup. |
| 1a.7 | Same record and parent identity before and after migration through a linked worktree, with no second ledger. |
| 1b.1 | Removing a failed or missing browser requirement still blocks accepted close. Failed close and approved amendment remain available. |
| 1b.2 | Renamed display label uses the same stable ID. A changed command reports `amend required`. |
| 1b.3 | Review required for an evidence-only file. Undecided mode blocks acceptance. |
| 1b.4 | Waiver with the wrong observation or another task's decision fails. The approved scoped waiver becomes inapplicable after candidate change. |
| 1b.5 | Both in-place completion of a pending row and an appended pending rerun become visible to the close decision. |
| 1b.6 | Concurrent identical closes return one digest. Replay after the reviewed file disappears returns that digest. |
| 1b.7 | Conflicting actor on replay and during concurrent close reports conflict, retaining the winning actor and result. |
| 1b.8 | Separate-process historical export matches after source and config changes, Unicode and a later verdict. |
| 1b.9 | Attempts to forget a frozen criterion fail. Additional criteria and check diagnostics leave the historical export byte-identical. |
| 1b.10 | Later attributable rejection persists once across replay while the historical engine-independent outcome remains available. This fixture supplies the effective judgment. Pilot cutoff aggregation across actual lineages remains open. |
| 1b.11 | Competing amendments from one parent yield one winner. Ambiguous task selection lists candidates. |
| 1b.12 | Corrupt configuration permits failed close and the saved diagnostic. |
| 1b.13 | Mismatched, unmatched and contended observational callbacks return usable Codex fixture output. Native host behavior remains a live gate. |
| 1b.14 | Admission cap, denial return-body format, stable-ID returns, duplicate return and subsequent fourth worker. |
| 1b.15 | Existing installed mixed/discovery and manually configured checks regression. |
| 1b.16 | Counter 100→150, deltas 100+50, included 200/40, duplicate replay, conflict, unknown overlap and missing reset baseline fixtures. Cross-task invoice attribution remains open. |
| 1b.17 | A captured prompt containing its own fence and a fake outcome remains literal in historical Markdown. |
| 1b.18 | Reordered maps yield equal UTF-8 bytes, reordered arrays differ, and an installed rule change changes the harness digest. |

Additional controls cover migration with an active v1 process, a rerun during close, candidate-scoped waiver reuse, replay after artifact loss and the installed compatibility suite. Real user acceptance, policy-scoped independent review and native adapter behavior remain separate release evidence.

## Changed paths

- `simpleIDE/core/sx.py` contains the store cutover, plan, observations, closure, receipt and installed command changes.
- `simpleIDE/tools/document_catalog.py` opens its documented archive through the v1 catalog role.
- `simpleIDE/tests/test_delivery_ledger.py` adds installed matrix fixtures. `simpleIDE/tests/test_repairs.py` exercises existing paths using the revised acceptance contract and recorded artifact review.
- `agents/shared/agent-core/agent_core/sessions.py` and `supervisor.py` implement read-only observation support and atomic recoverable creation. The existing duplicate-key behavior remains for callers that do not opt into recovery.
- `agents/ide/bridge/ide_bridge/cli.py` and `supervised.py` expose observation and preparation. `agents/ide/tests/test_delivery_bridge.py` verifies the real adapter lifecycle and loss of the bridge response.
- `.github/workflows/agentnexus.yml` fetches the pinned historical revision needed by simpleIDE tests. This handoff records release state.

## Saved second-session demonstration

A disposable installed project remains at `/private/tmp/simpleide-delivery-handoff-u9570zbh/csv-export`. The parent directory contains `observed.txt`, `historical.csv.md`, `reopen-status.json` and the second-shell copies. The two Markdown files matched byte for byte, as did the two JSON status files. The browser check exited 1. Close exited 2 both before and after the browser definition was removed and Python rerun. An explicit scope amendment and fresh Python observation allowed closure. Replay returned the same digest after moving the CSV and corrupting the current configuration.

| Identity | Value |
|---|---|
| Original plan | `e122f4167b8d419fdc4a25eaa79e7e2d4ee964948a676ce4606a07317968e92b` |
| Amended plan | `cd4e7ad5084b361aef08f0c8b5537879fd07d6b0eba876b065386b3cee27a357` |
| Candidate fingerprint | `v2:e43ddb5fea53ce67c92f5f8cd12834ee3b2b8620a0f43e7e098eb7f193ad59ad` |
| Closure | `137ec5efbcf19f78032b270720b37edee2b346196e929822059e49f3055c7fc8` |
| Installed runtime SHA-256 | `07d6d407be5fa69ade1f572babef401c2850991a79d90506d3740a3158c3e232` |

```sh
cd /private/tmp/simpleide-delivery-handoff-u9570zbh/csv-export
env -u SIMPLEIDE_PROJECT -u SIMPLEIDE_STORE -u SIMPLEIDE_TASK python3.12 .simpleide/sx.py mem export --task csv
env -u SIMPLEIDE_PROJECT -u SIMPLEIDE_STORE -u SIMPLEIDE_TASK python3.12 .simpleide/sx.py task status csv --json
```

The fixture assistant closed accepted and the fixture customer later recorded rejected. Both judgments are simulated. The repository test reconstructs the fixture if the system cleans its temporary directory.

## Observed verification on the handoff runtime

| Command or gate | Result |
|---|---|
| Python 3.12 simpleIDE full unittest discovery | 105 passed, 0 skipped, 0 failures. |
| Python 3.10 simpleIDE full unittest discovery | 104 passed, 1 skipped, 0 failures. The skip is the existing `tomllib` assertion, which needs Python 3.11 or later. |
| Installed delivery matrix alone | 18 passed on Python 3.12. The v1 recovery and export comparison received an additional targeted repeat on both interpreters. |
| Shared Core, IDE and Daily Coder pytest directories | 758 passed, 41 subtests passed, 4 failed, 0 skipped. |
| Selected delivery bridge, existing supervised bridge and supervisor tests | 25 passed, 0 skipped, 0 failures. |
| Daily Coder unittest discovery and validate | 132 passed, 0 skipped, 0 failures. Validator reported `ok: true`. |
| Mark 2 prompt rendering and compact-controller suites | 65 passed using the development source and 65 passed using the already selected installation, both with 0 skipped and 0 failures. Selected `run --help` exited 0 through ide-bridge. |
| Projection sync and scoped lint/diff | Sync and Ruff passed. Scoped working and staged diff checks passed. Whole-working-tree diff check still reports five existing trailing-whitespace lines across `AGENTS.md` and two browser documentation files. |
| Catalog restore | 10 exact byte matches against the restored BLOBs and checked-out originals, 167 metadata and section rows equal, integrity and title-first exact-tag/text lookups passed. |
| Live readiness | Doctor exit 2 on a scratch supervisor directory. It reported `Codex executable pin mismatch` and `worker_not_ready` with `IsolationUnavailable`. No live workflow was initiated. |

The four pytest failures were `test_pinned_worker_runs_hello_world_in_isolation` and `test_scripted_hello_world_reaches_real_acceptance` for `none`, `after_provider` and `after_write`. The daemon probe could not connect to the local Docker socket. The scripted fixture wrote the file and stopped with a pending `tests.run` operation and `RECONCILIATION_REQUIRED` before acceptance. Repeat those four tests with the pinned worker image and a working daemon. The failure preserves uncertainty.

The local installed Codex timing used Python 3.12.0 on Darwin arm64, MacBookPro18,3. With the full suites running, four handlers exceeded 100 ms and doctor exited 1. On a repeat without the suites, doctor exited 0. The rule used 1,932 bytes, the main skill used 2,915 bytes, and idle context estimated 838 tokens. Each handler below had one successful first sample and three successful warm samples. The return handler requires a seeded admission for the fixture.

| Handler | First ms | Warm median ms |
|---|---:|---:|
| capture-request | 93.4 | 90.7 |
| dispatch-guard | 94.6 | 88.8 |
| shell-guard | 93.0 | 90.5 |
| return-log | 91.4 | 90.0 |
| stop-check | 93.3 | 88.8 |
| resume | 97.1 | 89.3 |

Source hashes in the tested working tree:

| Path | SHA-256 |
|---|---|
| `simpleIDE/core/sx.py` | `07d6d407be5fa69ade1f572babef401c2850991a79d90506d3740a3158c3e232` |
| `simpleIDE/install.py` | `a62a7f387f97576fb28df691abf669b0cd53e85ec0686be1f7fc68a2e33e785b` |
| `simpleIDE/docs/evidence/nexus-documents-2026-11-23.sqlite` | `9c617e02db261d16d6fa3dc9e40e0ec457f307e58c837331610ff37e465200e0` |
| `agents/ide/bridge/ide_bridge/cli.py` | `edd57bf301dd6248f75a2df5a94221b4c4558389a3a457b2dd0581b92013e196` |
| `agents/ide/bridge/ide_bridge/supervised.py` | `0a2eab6b737d24df1fe962b6c3d742807e44e08189d236720284d21afe87e28c` |
| `agents/shared/agent-core/agent_core/sessions.py` | `dc7b54215e1e91023826b2b7ecf7f2c3db70b0ae7c479aabb0043a9a5bca679d` |
| `agents/shared/agent-core/agent_core/supervisor.py` | `097250d3b9d570b96e95c279842d15db85e12121d7972946b791d0a1a0ddde0e` |
