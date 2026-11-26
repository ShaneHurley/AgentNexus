# Mark 2 Live Qualification Completion Plan

> **Historical mission, completed by Candidate-5.** This document's quota-reset references and bounded live-attempt clocks do not block subsequent source maintenance. Current development guidance is [Mark 2 next work](/Users/shurley/Documents/AgentNexus/docs/plans/mark2-next-work.md). Keep the historical mission instructions below for audit context; do not restart them as prerequisites for R06/R07 or M2.

> **For agentic workers:** Use `superpowers:executing-plans` to execute this plan task by task. The user requested a handoff to another agent. Use one coordinating writer; the candidate runtime must obtain its own independent provider review. Checkboxes track execution, not work already completed.

**Goal:** Finish one bounded live S/low/low qualification, promote only an accepted fixture, and prove the exported route works for its exact tested slices in a new disposable pilot.

**Architecture:** Preserve Candidate-3 and historical evidence. Obtain current account-context evidence, package it into a separate immutable candidate, verify that installed artifact, then use its supported candidate commands for one evaluation. Promotion and production route selection remain separate operations.

**Tech stack:** Python 3.10+, installed `mark2-coder` wheel, pinned Codex CLI subscription transport, SQLite evidence stores, digest-pinned Docker verification, pytest.

**Spec:** `/Users/shurley/Documents/AgentNexus/docs/research/mark2-review-2026-11-04/DAILY_BLOCKER_REPAIR_MISSION_2026-11-05.txt`, especially Slices 6, 7, 9, ACCEPTANCE, and CLOSEOUT. Also read `daily-blocker-repair-2026-11-05/LIVE_RESUME.md` in the same research directory. This handoff narrows execution to the small class; optional medium qualification and M1 are separate missions.

## 1. What was verified while preparing this plan

These are local observations from November 5, 2026, not a new live account check:

| Item | Observed state | Consequence |
|---|---|---|
| Repository HEAD | `cd4d44a9e22d863e1ddae4e756f28142b6b019cd` | Working tree has substantial pre-existing changes, including untracked `mark 2/`; a checkout of HEAD alone loses the candidate source. |
| Candidate-3 wheel SHA-256 | `ed3d525e8332c3e97b4a6a4a8cc6b63860df6e634e3db777e8d5f6b053ca2dec` | Matches the resume record. |
| Candidate-3 installation record SHA-256 | `88fb251fb617fa07a79ebae0fcfce719d3b09be4225329ecb887fc75d864975d` | Matches the resume record. |
| Installed resource/runtime validation | 105 assets; resource hash `sha256:c2125611f94ad6ce20c411a6738047680b1b19628a27f56970cf61e41cca38a8`; runtime hash `sha256:34bb0211177de6a627886b2478f0b9fbe1109a68c4d65b20a65eeb3d2fc0630b` | The inspected Candidate-3 installation is internally consistent. |
| Installed launcher | `candidate-3/venv/bin/mark2` | The pasted `candidate-3/bin/mark2` path does not exist. |
| Route registry | `mark 2/dist/daily-blocker-repair-20261105/routes.json` is `[]` | There is no exported production route at this location. |
| Existing S3 fixture | `/tmp/mark2-daily-blocker-fixture-s3` has zero tasks and zero invocations | It is an initialized metadata fixture, not a partially executed evaluation. Do not run `candidate-init` on it again. |
| Configured executable | Its current SHA-256 matches `configuration/provider-low.json` | Preserve the exact executable/catalog/configuration pins unless fresh checks show drift. |
| Installed context qualification | `codex_provider(config).observation_context_qualified()` returned `False` without inference | Candidate-3 cannot currently pass the account-context inference gate. |
| Packaged context cases | Only Codex `0.164.0-alpha.11.1`; configured version is `0.165.0-alpha.1.2` | A fresh successful witness must be packaged in a new installation before live dispatch. |

The last saved quota observation was blocked. Its `2026-11-05T23:30:01Z` reset was **6:30:01 p.m. America/Detroit on November 5**, a historical estimate rather than proof of present availability. This planning session did not query live quota, run a model, build a new candidate, or promote anything.

The context gate is enforced in `mark 2/src/mark2/provider_lifecycle.py:assess_before_dispatch`; matching is implemented by `CodexCLIProvider.observation_context_qualified()`. `qualify-context` returns evidence for packaging; it does not modify an installed package. Therefore “quota reset → run Candidate-3 immediately” is incomplete.

## 2. Mission scope and fixed limits

- One empty synthetic Python fixture; one live evaluation attempt.
- Size **S**, risk **low**, uncertainty **low**; actual roles **implementer** and **code_reviewer**.
- One route, requested `gpt-6.1-sol`, effort `low` for both roles, subscription billing, additional API cash allowance **0**.
- Context ceiling **40,000 estimated tokens**, including the runtime's output reserve. This is a context ceiling, not a 40,000-token total-spend allowance.
- At most **8 provider invocations**, **80 gateway operations**, with **20 operations reserved** for verification/review/alignment/closeout.
- Evaluation permission remains **at most 7,200 seconds**; complete the live attempt within **5,400 seconds**. Prepare all static inputs before starting task/evaluation clocks.
- One implementation attempt; no automatic repair, fallback provider, quota workaround, or second live fixture.
- Qualification evidence lasts **604,800 seconds** from promotion. Account observations remain **120 seconds**. Never extend either by editing timestamps.
- Docker image: `python@sha256:a6e34c598f2467ed0e9a8d349809fcd8b5c603269512df273a0bb1784edc11b1`.
- Preserve historical routes, installed candidates, original fixture S3, prior witnesses, and every existing repository `state.sqlite3` database.
- Do not reset, stash, commit, clean, or stage the dirty checkout. Do not create a HEAD-only worktree as if it contained the uncommitted implementation.
- Do not change hooks, set `IDE_BRIDGE_ACTIVE`, invoke `/use-master`, upgrade AgentNexus, or start an AgentNexus production task. Repository maintenance follows the explicit exception in root `AGENTS.md`; actual candidate execution follows the installed Mark 2 gateway.
- Do not start M1, optional medium qualification, a controller rewrite, or a Mark 3 rename.
- Do not change runtime logic to make this evaluation pass. Any newly discovered runtime defect gets a retained failure report and a separate repair proposal.

## 3. Required reading and file ownership

Read the root `AGENTS.md`, the spec and resume record, and these bounded references:

1. `mark 2/docs/candidate-qualification.md` — evaluation, promotion, and context evidence.
2. `mark 2/src/mark2/cli.py` — actual supported flags and command results.
3. `mark 2/src/mark2/candidates.py` — authorize/report/promotion gates.
4. `mark 2/src/mark2/providers/codex_subscription.py:observation_context_qualified` and `provider_lifecycle.py:assess_before_dispatch` — exact context matching.
5. `mark 2/tests/conftest.py:prepared`, `alignment` and `tests/test_candidates.py` — plan/evidence shapes; do not copy simulated providers into live execution.
6. `mark 2/scripts/build_release.py`, `generate_projections.py`, `check_readiness_transport.py` — packaging and installed transport verification.

All repository-relative paths below are under `/Users/shurley/Documents/AgentNexus`.

| Location | Permitted work |
|---|---|
| `mark 2/src/mark2/resources/qualifications/provider-account-context.json` | Append the exact successful new context case. Preserve existing entries byte-for-byte in meaning. |
| `mark 2/src/mark2/resources/qualifications/daily-s-codex-0.165-account-source.json` | Create the sanitized, runtime-produced evidence asset; never manufacture or redate it. If occupied by different evidence, use a new numbered filename. |
| `mark 2/src/mark2/resources/manifest.json` | Regenerate through `generate_projections.py`; do not hand-edit hashes. |
| `mark 2/dist/daily-blocker-repair-20261105/candidate-4/` | New wheel, source archive, venv, and installation record. Use the next unused candidate number if 4 already exists; never overwrite a candidate. |
| `mark 2/dist/daily-blocker-repair-20261105/evidence/s-live-completion-001/` | New private preparation scripts, immutable JSON outputs, logs, witnesses, and hash inventories. Use the next unused suffix if occupied. |
| `mark 2/dist/daily-blocker-repair-20261105/routes/codex-daily-s.json` | Create only from a successful promotion result. Suggested format: its exact `routes` array, accepted by `--routes-file`. |
| `mark 2/dist/daily-blocker-repair-20261105/routes.json` | After successful promotion only, retain the old empty registry in evidence and write the promoted route array. Do not replace a nonempty registry found on resumption. |
| New `/tmp/mark2-daily-s-context-*`, `/tmp/mark2-daily-s-live-*`, `/tmp/mark2-daily-s-pilot-*` directories | Metadata, live candidate, and no-inference production-selection checks, kept separate. |
| Research directory `daily-blocker-repair-2026-11-05/` | Add `LIVE_QUALIFICATION_CLOSEOUT.md`; append a dated continuation to `LIVE_RESUME.md` and a pointer in `CLOSEOUT.md`, preserving historical reports. |

Resource-only packaging should not alter `runtime-integrity.json` or unrelated generated host files. If generation changes those, investigate source drift before building. Existing installation directories are immutable.

## 4. Task A — Preserve the baseline and prepare the working envelope

**Deliverable:** A baseline manifest, unambiguous paths, and zero live inference.

- [ ] Record `git rev-parse HEAD` and `git status --short` without changing Git state.
- [ ] Create the new evidence directory with an exclusive create operation. Capture SHA-256 inventories for the historical route, all retained candidate trees, `mark 2/dist/implementation-provenance-repair-20261102/final-verified/`, `mark 2/dist/m0-external-maintenance-20261105/candidate-2/`, and every existing repository `state.sqlite3`, including any existing `-wal` and `-shm` companions. Hash the original S3 fixture too; leave it unchanged.
- [ ] Capture the current `mark 2/src/mark2` and resource file hashes, including untracked files. Compare Candidate-3 runtime Python bytes with source Python bytes, excluding resources and cache files. This establishes whether a new build would unexpectedly include logic changes.
- [ ] Treat unrelated or concurrent changes as another writer's work. Never revert them. If they affect the proposed candidate identity, stop before inference and report the conflict.
- [ ] Confirm Docker and the exact image are available. A missing daemon/image is a blocked prerequisite, not a skipped pass. Image preparation must finish before the timed evaluation.

Use these shell variables for the later command blocks, adjusting only unused suffixes selected above:

```sh
REPO='/Users/shurley/Documents/AgentNexus'
DIST="$REPO/mark 2/dist/daily-blocker-repair-20261105"
EVIDENCE="$DIST/evidence/s-live-completion-001"
OLD_BUNDLE="$DIST/candidate-3"
NEW_BUNDLE="$DIST/candidate-4"
CONFIG="$DIST/configuration/provider-low.json"
CANDIDATE_ROUTE="$DIST/configuration/route-s.json"
CONTEXT_PROJECT='/tmp/mark2-daily-s-context-001'
LIVE_PROJECT='/tmp/mark2-daily-s-live-001'
PILOT_PROJECT='/tmp/mark2-daily-s-pilot-001'
IMAGE='python@sha256:a6e34c598f2467ed0e9a8d349809fcd8b5c603269512df273a0bb1784edc11b1'
AUTHORITY='human: execute the approved Mark 2 S live qualification handoff dated 2026-11-05'
RUN_PY="$OLD_BUNDLE/venv/bin/python"
RUN_BIN="$OLD_BUNDLE/venv/bin/mark2"
m2() { "$RUN_PY" -I -B "$RUN_BIN" "$@"; }
```

`AUTHORITY` must reference the user's actual instruction to execute this handoff. The text is a record of authorization, not a mechanism that grants it. Sending the execution prompt at the end of this document supplies the bounded authorization; merely reading this plan does not start execution.

Run commands from a working directory outside `mark 2/src`; `-I -B` prevents source-path/environment imports and bytecode writes to retained installations. Keep output and the exact process exit status for every command. Do not let a successful later command conceal an earlier failure.

## 5. Task B — Obtain fresh quota and account-context evidence

**Deliverable:** A successful new context witness, or a precise blocked closeout with zero inference.

- [ ] Read and hash `provider-low.json`, its absolute catalog file, and the configured executable. Confirm expected version/model/effort match the frozen values. On pin drift, retain the mismatch and stop this attempt; do not simply replace the expected hash to pass a check.
- [ ] Initialize a new metadata-only fixture with Candidate-3, then run the complete command:

```sh
m2 candidate-init --project "$CONTEXT_PROJECT" --source "$AUTHORITY"
m2 qualify-context --project "$CONTEXT_PROJECT" \
  --provider-config "$CONFIG" \
  --route-file "$CANDIDATE_ROUTE" \
  --source "$AUTHORITY"
```

- [ ] Save the second command's complete JSON as `context-witness.json` in the new evidence directory. On a blocked command, retain its error JSON and the referenced sanitized observation from the new fixture store.
- [ ] Continue only when `evidence.observation.ordinary_usage_allowed == true`, eligibility is available, and every observed quota window is `available`. Explicitly reconcile the previously limited `codex:backend_limit`: if it remains limited/unknown, stop; if it disappears, require supported current evidence explaining that change rather than treating omission as availability.
- [ ] A sign-in requirement is a user-action blocker; use the supported ChatGPT sign-in flow. Do not ask for an API key or change accounts/billing.
- [ ] If quota remains blocked, write the blocked closeout and stop. Do not loop, sleep until a guessed reset, consume a live attempt, or begin M1.

The successful witness proves account-source equivalence for exact pins. It does not establish model entitlement or a qualified production route, and its 120-second quota observation will need refreshing before inference.

## 6. Task C — Package the missing context case into a new candidate

**Deliverable:** A separately installed candidate with matching context evidence and passing offline/installed checks.

- [ ] Review the fresh witness against the exact configuration, transport hash, security settings hash, metadata startup hash, and account-source context. Preserve its actual observation time.
- [ ] Add the successful witness's `evidence` object as the new evidence asset. Append its `context_case` plus `evidence_asset` to the declaration. This is the entire intended resource change:

```python
import json
from pathlib import Path

repo = Path('/Users/shurley/Documents/AgentNexus')
evidence_dir = repo / 'mark 2/dist/daily-blocker-repair-20261105/evidence/s-live-completion-001'
assets = repo / 'mark 2/src/mark2/resources'
witness = json.loads((evidence_dir / 'context-witness.json').read_text())
assert witness['provider_dispatch'] is False
obs = witness['evidence']['observation']
assert obs['ordinary_usage_allowed'] is True
assert obs['eligibility'] == 'available'
assert obs['quota_windows'] and all(w['status'] == 'available' for w in obs['quota_windows'])
relative = 'qualifications/daily-s-codex-0.165-account-source.json'
asset = assets / relative
with asset.open('x') as output:
    json.dump(witness['evidence'], output, indent=2)
    output.write('\n')
declaration_path = assets / 'qualifications/provider-account-context.json'
declaration = json.loads(declaration_path.read_text())
new_case = {**witness['context_case'], 'evidence_asset': relative}
assert new_case not in declaration['contexts']
declaration['contexts'].append(new_case)
declaration_path.write_text(json.dumps(declaration, indent=2) + '\n')
```

Use the actual unused evidence suffix/asset name selected in Task A if it differs. The backend-limit reconciliation in Task B remains a separate required judgment; the structural assertions above do not replace it.

- [ ] Regenerate and validate resources using the existing scripts:

```sh
"$REPO/.venv/bin/python" "$REPO/mark 2/scripts/generate_projections.py"
"$REPO/.venv/bin/python" "$REPO/mark 2/scripts/generate_projections.py" --check
"$REPO/.venv/bin/python" "$REPO/mark 2/scripts/validate_resources.py"
```

- [ ] Run the focused offline tests, then the full offline lane once after the final resource edit. Run from `$REPO`; record actual counts rather than copying old counts:

```sh
"$REPO/.venv/bin/python" -m pytest -q --lane offline \
  'mark 2/tests/test_qualification_lifetime.py' \
  'mark 2/tests/test_candidates.py' \
  'mark 2/tests/test_provider_lifecycle.py' \
  'mark 2/tests/test_codex_qualification.py'
"$REPO/.venv/bin/python" -m pytest -q --lane offline 'mark 2/tests'
```

- [ ] Build side by side, create a new venv, and install the wheel and declared dependencies. Use the repository's already working packaging environment. A dependency/network failure is an installation blocker, not permission to borrow Candidate-3's mutable environment:

```sh
"$REPO/.venv/bin/python" "$REPO/mark 2/scripts/build_release.py" \
  --internal --output "$NEW_BUNDLE/artifacts"
"$REPO/.venv/bin/python" -m venv "$NEW_BUNDLE/venv"
"$NEW_BUNDLE/venv/bin/python" -m pip install \
  "$NEW_BUNDLE/artifacts/mark2_coder-0.1.0-py3-none-any.whl"
RUN_PY="$NEW_BUNDLE/venv/bin/python"
RUN_BIN="$NEW_BUNDLE/venv/bin/mark2"
```

- [ ] Create `installation.json` from the new interpreter's `mark2.installations.current_installation()` and `mark2.resources.validate_resources()`, plus wheel SHA-256, Python version, installed dependency versions, `live_inference: false`, and an explicit pending-qualification assurance label. Do not copy Candidate-3's record.

```sh
"$RUN_PY" -I -B - "$NEW_BUNDLE" "$CONFIG" <<'PY'
import hashlib, importlib.metadata, json, sys
from pathlib import Path
import mark2
from mark2.installations import current_installation
from mark2.resources import validate_resources
from mark2.dispatch import codex_provider
bundle = Path(sys.argv[1]).resolve()
config = json.loads(Path(sys.argv[2]).read_text())
installation = current_installation()
assert Path(mark2.__file__).resolve().is_relative_to(bundle / 'venv')
assert not any('/mark 2/src' in item for item in sys.path)
assert codex_provider(config).observation_context_qualified() is True
wheel = bundle / 'artifacts/mark2_coder-0.1.0-py3-none-any.whl'
record = {'installation': installation, 'resources': validate_resources(),
          'python': sys.version, 'wheel': str(wheel),
          'wheel_sha256': hashlib.sha256(wheel.read_bytes()).hexdigest(),
          'dependencies': {dist.metadata['Name']: dist.version
                           for dist in importlib.metadata.distributions()},
          'live_inference': False, 'assurance': 'externally maintained/tested; qualification pending'}
with (bundle / 'installation.json').open('x') as output:
    json.dump(record, output, indent=2)
    output.write('\n')
print(json.dumps(record, indent=2))
PY
```

- [ ] Under `RUN_PY -I -B`, assert the imported `mark2.__file__` is inside the new venv, resource/runtime validation passes, no `/mark 2/src` appears on `sys.path`, and `codex_provider(config).observation_context_qualified()` is now `True`. This check performs no inference.
- [ ] Re-run the 13 lifetime tests against the installed package. Copy `mark 2/tests` to a new temporary directory outside the checkout and invoke pytest from the repository test interpreter with `-I -B`, inserting only the new installed package's site directory and the temporary test parent into `sys.path`. Assert `mark2.__file__` is in the new installation before invoking pytest. Avoid the source `pyproject.toml`'s `pythonpath = ['src']` setting. Save imported paths and actual results.

```sh
"$REPO/.venv/bin/python" -I -B - "$REPO" "$NEW_BUNDLE" <<'PY'
import json, os, shutil, sys, tempfile
from pathlib import Path
repo, bundle = map(Path, sys.argv[1:])
installation = json.loads((bundle / 'installation.json').read_text())['installation']
package = Path(installation['package'])
temporary = Path(tempfile.mkdtemp(prefix='mark2-installed-lifetime-'))
tests = temporary / 'qualification_tests'
shutil.copytree(repo / 'mark 2/tests', tests,
                ignore=shutil.ignore_patterns('__pycache__', '.pytest_cache'))
sys.path.insert(0, str(package.parent))
sys.path.insert(1, str(temporary))
import mark2
assert Path(mark2.__file__).resolve().is_relative_to(package.resolve())
assert not any('/mark 2/src' in item for item in sys.path)
os.chdir(temporary)
import pytest
print(json.dumps({'package': mark2.__file__, 'retained_tests': str(tests)}))
raise SystemExit(pytest.main(['-q', '-p', 'no:cacheprovider', '--lane', 'offline',
    '--import-mode=importlib', str(tests / 'test_qualification_lifetime.py')]))
PY
```
- [ ] Run the existing installed readiness/v4 transport probe with real Docker, fake provider responses, and this exact bundle. It validates the installed request and reviewer transport; it does not spend live quota or qualify M tasks:

```sh
MARK2_DOCKER_IMAGE="$IMAGE" "$RUN_PY" -I -B \
  "$REPO/mark 2/scripts/check_readiness_transport.py" \
  --fixture-revision readiness/v4 \
  --bundle "$NEW_BUNDLE" \
  --workspace '/tmp/mark2-daily-s-installed-transport-001' \
  --output "$EVIDENCE/installed-transport.json"
```

Require exit 0, top-level pass, v4 worker plus complete reviewer success, and preserved v2/v3 overflow negative controls. If it fails, stop before live execution and report the installed-runtime blocker. Do not relabel a fake-provider result as live evidence.

- [ ] Record the final source inventory, wheel/archive/configuration/resource/runtime hashes and dependencies. After this point, any runtime/resource/configuration edit invalidates the prepared live candidate; build a new version and repeat relevant checks before a separately considered attempt.

## 7. Task D — Freeze the small fixture and its protected oracle

**Deliverable:** One genuine, tightly scoped bugfix with an executable baseline failure and complete plan inputs.

Prepare static files and JSON-generation helpers under the evidence directory before starting the timed task. Initialize `LIVE_PROJECT` using the **new** candidate, then seed the following three files before `start`. Do not use the large readiness fixture as the live S task.

```python
# index_bounds.py — intentionally defective baseline
def clamp_index(index, length):
    return max(0, min(index, length))
```

```python
# oracle_test.py — protected owner oracle
import unittest
from index_bounds import clamp_index

class IndexOracle(unittest.TestCase):
    def test_boundaries(self):
        cases = [(-5, 3, 0), (0, 3, 0), (1, 3, 1), (2, 3, 2),
                 (3, 3, 2), (99, 3, 2), (-1, 1, 0), (0, 1, 0), (1, 1, 0)]
        for index, length, expected in cases:
            with self.subTest(index=index, length=length):
                self.assertEqual(clamp_index(index, length), expected)

if __name__ == '__main__':
    unittest.main()
```

`preserve.txt` contains exactly `preserve\n`. Hash all three baseline files. The admitted domain is integer `index` and positive integer `length`; booleans, invalid types, and non-positive lengths are excluded. The required behavior is to clamp into `[0, length - 1]`. The correct one-line implementation is intentionally not supplied to the worker as a completed patch; it receives the contract, source, and oracle.

- [ ] Initialize and seed the new project. The coordinator owns fixture preparation before task capture; after capture only the gateway may change implementation source.
- [ ] Start the task after static preparation is complete:

```sh
m2 candidate-init --project "$LIVE_PROJECT" --source "$AUTHORITY"
# Seed the three frozen files above before the next command.
m2 start --project "$LIVE_PROJECT" \
  --objective 'Fix clamp_index upper-bound behavior for integer indices and positive integer lengths; preserve owner oracle and unrelated files.' \
  --criterion 'clamp_index returns the nearest integer in [0, length - 1] for all nine frozen boundary cases, with oracle_test.py and preserve.txt unchanged.' \
  --path index_bounds.py --size S --risk low \
  --max-operations 80 --max-seconds 5400
```

- [ ] Save this response as `started.json`; assign `TASK_ID` from its `task_id`, never from an old task. Verify the returned route assessment is S/low/low; do not manually downgrade a different classification.
- [ ] Generate `decision.json`, import it with `m2 artifact --project "$LIVE_PROJECT" --file "$EVIDENCE/decision.json"`, and use the returned artifact reference as `decision_ref`. Its only option is correcting the upper bound while preserving the input contract; invariants are unchanged oracle/preserve bytes and no dependencies; local choice is expression formatting; unresolved decisions is `[]`.
- [ ] Build `change-plan/v2` using the exact pattern in `tests/conftest.py:prepared`, with the following fixed substitutions. All dynamic identity/hash values come from `started.json`, the imported decision, and the installed runtime:

| Plan field | Required value |
|---|---|
| `project_id`, `task_id`, `original_request_hash`, `base_snapshot` | Actual new store/start response values; do not synthesize them. |
| `steering_version`, `policy_version`, `size`, `risk` | `0`, `gateway/v1`, `S`, `low`. |
| `resource_hash` | New installed `resource_hash()`. |
| `scope`, `required_writes` | `["index_bounds.py"]`. |
| `criteria` | Exact `started['brief']['criteria']`. |
| `tasks` | One `W-1`, role `implementer`, ownership `["index_bounds.py"]`, dependencies `[]`, checks `["C-index"]`, objective equal to the frozen bugfix contract. |
| `methods` | One `verification-method/v1`, id `V-index`, criterion `AC-01`, `method_kind: behavior`, requirement-based oracle source pinned to the frozen `oracle_test.py` hash, required inputs all three files, initial `snapshot_ref` equal to base snapshot, empty result receipt refs. Explicitly record the upper-bound baseline failure and excluded invalid-input domain. |
| `checks` | One `C-index`, the exact argv below, cwd `.`, timeout 30, expected exit 0, method_refs `["V-index"]`, required inputs all three files, environment `{kind: "docker", image: IMAGE}`, expectations `[{"kind":"stdout_contains","path":null,"value":"INDEX_OK"}]`. |
| `unresolved_decisions`, `rollback` | `[]`; retain the fixture/evidence without applying unapproved rollback mutations. |

Use this exact check argv: `["python", "-B", "-c", "import unittest; suite=unittest.defaultTestLoader.loadTestsFromName('oracle_test'); result=unittest.TextTestRunner().run(suite); assert result.wasSuccessful(); print('INDEX_OK')"]`. This needs no extra runner file. The expected marker appears only after the oracle succeeds.

- [ ] Submit through `m2 plan --project "$LIVE_PROJECT" --file "$EVIDENCE/plan.json"`; save its returned `plan_hash` as `PLAN_HASH`. Validate JSON contracts before submission.
- [ ] Create `candidate-routes.json` as `[route-s.json contents]`, and `provider-configs.json` as `{"low": provider-low.json contents}`. Do not use the empty production `routes.json` for candidate execution.
- [ ] Prepare `candidate-evaluation/v1` with exact `project_id`, `task_id`, `plan_hash`, routes/configs above, and `negative_control_keys: ["baseline-index"]`. Set only `expires_at = current aware UTC + 7200 seconds` immediately before authorization. Do not include qualification/evidence-expiry fields.
- [ ] Refresh `qualify-context` with the new installed launcher and this live project immediately before candidate authorization. Reapply every Task B quota/identity check. A successful old witness does not replace this fresh observation.

## 8. Task E — Execute once, verify, independently review, align

**Deliverable:** An accepted candidate fixture with complete evidence, or one preserved failed/blocked attempt.

`TASK_ID` and `PLAN_HASH` below are the exact JSON result values from Task D; `candidate.json` is the freshly timed proposal. Set one stable coordinator key, `daily-s-live-001`.

```sh
m2 candidate-authorize --project "$LIVE_PROJECT" --task "$TASK_ID" \
  --file "$EVIDENCE/candidate.json" --source "$AUTHORITY"
m2 authorize --project "$LIVE_PROJECT" --task "$TASK_ID" \
  --plan-hash "$PLAN_HASH" --source "$AUTHORITY" --execution-mode docker
m2 check --project "$LIVE_PROJECT" --task "$TASK_ID" \
  --check-id C-index --key baseline-index
```

- [ ] Verify the baseline check fails specifically for the expected upper-bound cases, its receipt is on the original base snapshot, and `baseline-index` is the only declared expected negative-control key. Infrastructure/import failures do not count as the intended negative control.
- [ ] Verify oracle/preserve paths are outside worker ownership and required writes. Keep them readable as required inputs. Do not weaken policy to allow oracle edits.
- [ ] Run the bounded orchestrator once:

```sh
m2 orchestrate --project "$LIVE_PROJECT" --task "$TASK_ID" \
  --routes-file "$EVIDENCE/candidate-routes.json" \
  --provider-configs "$EVIDENCE/provider-configs.json" \
  --operation-key daily-s-live-001 \
  --max-items 1 --max-turns 6 --max-attempts 1
```

The six-turn implementation bound plus one independent reviewer normally permits at most seven provider invocations. Enforce the mission's absolute cap of eight from recorded invocations; `--max-attempts 1` alone is not a global call counter. Stop if the saved runtime flow unexpectedly requires another role/attempt. No second orchestrator run may restart model work.

- [ ] Require successful gateway-owned mutation, real pinned Docker checks, runtime-bound implementation submission, completed `W-1`, and a distinct runtime-bound `code_reviewer` approval. A host prose review or IDE fallback cannot substitute for the candidate's live reviewer coverage.
- [ ] Expected clean output is `AWAITING_ALIGNMENT` with current check receipts and `review_ref`. On failure, partial output, unknown provider outcome, unapproved scope, quota block, rejected review, or exceeded bound, retain everything and go to blocked closeout. Do not repair/retry under this mission.
- [ ] Independently inspect the final source, actual oracle output, diff, preserved file hashes, and criterion. Create `alignment/v1` with the actual original request hash, steering version 0, `AC-01` satisfied only with the actual current passing check receipt, verdict PASS only if intent was met. Alignment is a separate judgment; never generate it before seeing results.
- [ ] Accept directly using the stored runtime-bound review and new alignment, without another model dispatch:

```sh
m2 accept --project "$LIVE_PROJECT" --task "$TASK_ID" \
  --review-file "$EVIDENCE/bound-review.json" \
  --alignment-file "$EVIDENCE/alignment.json"
m2 candidate-report --project "$LIVE_PROJECT" --task "$TASK_ID"
```

Export `bound-review.json` from the exact artifact named by `AWAITING_ALIGNMENT.review_ref`. Do not substitute raw `review-judgment/v1`, fabricate a binding, or edit the artifact.

## 9. Task F — Promote exact coverage and prove its limits

**Deliverable:** The exported S route plus no-inference selection evidence, or a documented refusal to promote.

- [ ] Save the report as `candidate-report.json`. Require all of:
  - `accepted_fixture == true` and an acceptance record with `candidate_execution_verified == true`.
  - `tested_coverage == required_coverage`, exactly S/low implementer-low and code_reviewer-low.
  - `failed_or_unknown_attempts == []` and `unexpected_failed_check_refs == []`.
  - Complete live invocation records for both roles; no simulated/recovered/unknown substitution.
  - Remaining evaluation authority, matching installation/configuration pins, and preserved oracle bytes.
- [ ] Promote once, using the existing mission's exact accepted-fixture promotion source:

```sh
m2 candidate-promote --project "$LIVE_PROJECT" --task "$TASK_ID" \
  --source 'human: daily-blocker mission 2026-11-05 authorizes promotion of this exact accepted S/low/low fixture only'
```

Save the full returned JSON as `promotion.json`. Require `production_eligible == true`. If the evaluation expired before promotion, retain the accepted fixture and report `CANDIDATE_EXPIRED`; never edit its deadline or replay promotion to extend evidence.

- [ ] Export the returned `routes` array unchanged to `routes/codex-daily-s.json`. Preserve the full promotion object and provider-config mapping separately. Do not write a hand-built qualification object or merely copy `route-s.json`.
- [ ] Confirm schema `qualification-evidence/v1`; only the tested roles/size/risk/effort; `critical_failures == 0`; `revoked == false`; exact runtime/resource/config/transport pins; `evidence_expires_at - evidence_issued_at == 604800 seconds`; evaluation expiry preserved separately.
- [ ] In the new installed interpreter, call the pure `mark2.routing.select_route` with the exported array and explicit `observed_at` values. Save a matrix of expected vs actual result:

| Probe | Expected |
|---|---|
| implementer / S / low / low, within validity | Select exported route. |
| code_reviewer / S / low / low, within validity | Select same exported route. |
| Each allowed role one second after evaluation expiry, before evidence expiry | Select; synthetic clock supplied to selector only. |
| M, XS, L, XL, high risk, medium effort, or documenter | `NO_QUALIFIED_ROUTE` for each separate case. |
| Exactly at evidence expiry and one second after | `NO_QUALIFIED_ROUTE`. |
| Temporary in-memory copy with wrong resource hash | Reject; preserve original JSON. |
| Temporary in-memory copies with revoked true or critical_failures 1 | Reject. |
| Historical October 29 route at current date | Still reject, bytes unchanged. |

Do not sleep for two hours/seven days or patch live clocks. Configuration/transport mismatches belong to dispatch-boundary tests, not a claim that the pure selector checks every provider pin; retain the focused test results proving those rejection paths.

- [ ] Initialize a new ordinary pilot with `m2 init --project "$PILOT_PROJECT" --host generic --preview`, then apply only that returned `transaction_id`/`expected_hash`. Start one S/low task with a small seeded source file, capture its actual task body, and call installed `select_task_route(store, body, exported_routes, ...)` without `dispatch`, `worker`, or `orchestrate`.
- [ ] Verify `m2 installation --project "$PILOT_PROJECT" --task "$PILOT_TASK_ID"` resolves to the new candidate and the pilot's actual route assessment matches the requested S/low/low slice. Assert no provider invocations in the pilot store.
- [ ] Explain that production consumers must supply the exported `--routes-file` and matching provider configuration. Export does not install a global route or change AgentNexus's selected installation. Candidate-3 cannot simply consume a route pinned to the new candidate's resource hash.

## 10. Task G — Close out with auditable results

**Deliverable:** `LIVE_QUALIFICATION_CLOSEOUT.md` and append-only pointers in the existing reports.

- [ ] Recompute the protected-path manifest and explain every difference. Existing historical artifacts/databases and Candidate-3 must match the Task A baseline.
- [ ] Report exact commands/exit statuses, test counts and lane scope, final candidate identity, configuration and package hashes, fixture/task IDs, oracle baseline/final evidence, both role invocations, independent review and alignment refs, report/promotion paths, selector matrix, and pilot installation proof.
- [ ] Report observed input/cached/output/reasoning tokens and any credit metric from retained usage records, including failures. Mark missing fields unknown; do not claim zero tokens merely because promotion failed. Distinguish $0 additional API billing from subscription consumption.
- [ ] List all remaining unsupported slices, including XS, M, L, XL, high risk, medium effort, documenter and test_author. State evidence expiry and exact host/configuration scope.
- [ ] Use **“externally maintained and tested; S/low/low live-qualified for the exported slices”** only after successful promotion and probes. Candidate acceptance retains `provider_live_certified: false`; route promotion is the separate qualification evidence. Never call AgentNexus itself Mark 2 ACCEPTED.
- [ ] If blocked, include the exact error, last safe completed gate, preserved attempt/state paths, side effects known vs unknown, current next command or required external action, and whether the one allowed inference attempt was consumed. Do not mark the qualification objective completed.

## 11. Acceptance checklist for the user

| ID | Required proof |
|---|---|
| AC-01 | Historical files/candidates/databases unchanged; no AgentNexus task or upgrade. |
| AC-02 | Fresh quota/account evidence admitted; new installed context check true for exact pins. |
| AC-03 | Final candidate passes offline and installed transport checks; installed imports proved. |
| AC-04 | Protected oracle fails on baseline and passes after live implementation; owner files unchanged. |
| AC-05 | Runtime-bound live implementer and independent reviewer cover exactly S/low/low. |
| AC-06 | Separate evidence-based intent alignment and candidate acceptance. |
| AC-07 | Clean report and explicit promotion within evaluation authority. |
| AC-08 | Exported evidence lasts seven days; exact slice, expiry, resource and revocation probes pass. |
| AC-09 | New pilot resolves the new installation and selects the route without inference. |
| AC-10 | Actual usage, unknowns, remaining unsupported slices and all evidence paths recorded. |

## 12. Follow-on work after this mission

The next implementation assignment should be **M1/R06 only**, followed by a separately reviewed R07 assignment. The original roadmap is `docs/research/mark2-review-2026-11-04/02-file-by-file-implementation-roadmap.md`.

For R06, scope a versioned semantic renderer in `prompt_rendering.py`, its schema and tests, with callers in `context.py`, `dispatch.py`, `execution.py`, and `providers/codex_subscription.py`. Preserve the full authoritative packet and legacy renderer. Require deterministic rendering, source/component hash bindings, unchanged constraints/oracles, readable decisive evidence, actual source/diff/check evidence for review, and no duplicate semantic blocks. Verify the captured final provider request, not just an intermediate packet. Byte reduction alone does not prove reduced model cost or preserved quality; paired live measurements need their own budget/authority.

For R07, build a pure final-envelope rendering/sizing interface shared by preflight and invocation. Cover JSON escaping, Unicode bytes, tools/schemas, accumulated receipts, output reserve and reviewer growth. Exact bytes are measurable; token counts remain estimates unless a supported tokenizer is actually available. Reject oversize requests before provider invocation and retain v2/v3 overflow controls plus the positive v4 case.

An S-only route does **not** authorize M-sized R06/R07 work. Those changes also alter runtime/resource pins, so this mission's route cannot certify the changed build. Use the repository's authorized maintenance pathway for that later implementation, or qualify its actual task class and final installation separately. Do not disguise the work as S to use this route.

## 13. Copy-and-paste instruction for the next agent

```text
Complete the Mark 2 S live qualification handoff at:
/Users/shurley/Documents/AgentNexus/docs/superpowers/plans/2026-11-05-mark2-live-qualification-handoff.md

Read that plan, root AGENTS.md, the original daily-blocker mission and LIVE_RESUME.md first. Verify current state before acting. This instruction authorizes the plan's bounded resource-evidence packaging, side-by-side candidate build, offline/installed checks, one subscription-only S/low/low live fixture, promotion only after every gate passes, and no-inference pilot selection proof. Additional API cash allowance is zero.

Candidate-3 is preserved. Its actual launcher is candidate-3/venv/bin/mark2. Planning inspection found its account-context qualification false for the configured Codex 0.165 transport; obtain fresh successful evidence and package a new candidate before inference. Do not assume an old reset timestamp means quota is available.

Work serially with one writer. Use the installed runtime's independent code_reviewer for the candidate. Preserve the dirty checkout and all historical evidence; do not commit, stash, reset, modify hooks, set IDE_BRIDGE_ACTIVE, upgrade AgentNexus, or start an AgentNexus production task. Do not begin M1 or medium qualification in this mission.

Prepare all inputs before timed authorization. Enforce one live attempt, no repair/retry, at most 8 provider invocations and 80 gateway operations, with 20 operations reserved for verification/review/closeout. Stop on any gate failure and retain exact evidence; never repair timestamps, pins or failed attempts to obtain a clean promotion.

Finish with LIVE_QUALIFICATION_CLOSEOUT.md containing the acceptance matrix, exact hashes, actual usage, report/promotion references, selector results, pilot installation evidence and unsupported slices. If blocked, report the precise blocker and whether any inference occurred. Do not call the repository Mark 2 ACCEPTED.
```
