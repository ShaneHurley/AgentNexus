# Quickstart

Python 3.10+ is required. Run commands from the kit directory. A copied folder and an installed Python environment are separate things.

```sh
python bootstrap.py inspect --project /path/to/repository --json
python bootstrap.py init --project /path/to/repository --host generic --preview
```

Apply the exact `transaction_id` and `expected_hash` returned by preview:

```sh
python bootstrap.py init --project /path/to/repository --apply-transaction SETUP_ID --expected-hash sha256:HASH
```

Inspect and preview use the standard library. Execution requires the declared JSON Schema dependency. Install locally in a new environment when authorized:

```sh
python -m venv .venv
.venv/bin/python -m pip install .
.venv/bin/mark2 doctor --project /path/to/repository --metadata-only
```

In an IDE, ask its coding coordinator:

> Use Mark 2 Daily Coder for this task. Read the initialized project profile and relevant history. Choose a proportional workflow, submit all mission changes/checks through its gateway, verify the final snapshot, and record the outcome. Objective: [your coding objective].

The host constructs the plan; the core validates and executes it. `mark2 start` records an objective and criteria, then returns a task ID, route, and snapshot. `mark2 plan --file PLAN.json` freezes an exact `change-plan/v2`. `mark2 authorize --task ID --plan-hash HASH --source AUTHORITY_REFERENCE` binds existing human task authorization to that plan. Authorization is an operator boundary; do not give a model a tool that can grant its own authority.

## Authoritative selected inputs

Without selection options, `start` captures the ordinary full supported inventory and uses `change-plan/v2`. `--path` is routing/blast-radius metadata; it never selects input coverage. Full inventory still fails with `SNAPSHOT_BOUND` above 50,000 files or 256,000,000 bytes. The CLI does not exclude large files, raise limits, narrow the project root or fall back between modes.

To admit an exact owner-reviewed selection, prepare an `input-selection/v1` JSON file, preferably outside the target repository:

```json
{
  "schema": "input-selection/v1",
  "paths": ["src/parser.py", "tests/test_parser.py", "AGENTS.md"],
  "dependency_status": "owner_reviewed",
  "dependency_basis": "The owner reviewed these exact task inputs and convention sources.",
  "unresolved_inputs": [],
  "limitations": ["Only the declared paths are observed; semantic dependency closure is not proven."],
  "outside_paths": "unobserved_and_not_gateway_accessible"
}
```

List normalized repository-relative exact file paths, including required project convention sources and intended new files (whose initial absence is recorded). Directories and globs do not select trees. Selection retains protected-path, project-denial and capture limits; it cannot override exclusions. `provisional` coverage and nonempty `unresolved_inputs` block admission. Owner review and schema validation are declarations and structural checks; they do not establish semantic dependency closure.

```sh
mark2 start --project PATH --objective "Repair parser behavior" --criterion "The parser handles the specified case" --path src/parser.py --input-selection-file SELECTION.json --input-selection-source AUTHORITY_REFERENCE
```

Both selection options are required together. `AUTHORITY_REFERENCE` identifies existing explicit human authority for those exact selected paths; a model's proposal is insufficient. This input authority does not grant execution permission. Any supplied `--path` must be within the selection; if omitted, the runtime uses the selected paths for routing assessment. Unselected paths remain unobserved and inaccessible through the task gateway. A large unselected file does not enter the selected snapshot. Selected coverage remains bounded to 50,000 paths and 256,000,000 observed bytes.

The result includes `input_manifest_ref` and `input_selection_approval_ref`. Selected tasks require `change-plan/v3` bound to that exact manifest, followed by separate exact plan authorization. All scope, required writes, method/check inputs and non-denied convention sources must be selected. Selected verification requires a pinned Docker worker; local unisolated verification cannot certify it.

When new dependencies are identified, review a replacement selection containing **all prior paths plus at least one added exact path**, then supply new human authority for that expanded coverage:

```sh
mark2 expand-inputs --project PATH --task ID --file EXPANDED_SELECTION.json --source AUTHORITY_REFERENCE
```

Expansion retains prior first-observation baselines, recorded changes, evidence, approval lineage and remaining allowances. Newly added paths receive their first observations at expansion. It records the new authority, advances the manifest generation, clears the current plan/authorization and supersedes incomplete work items. Submit a new `change-plan/v3` using the returned manifest and snapshot, then authorize its exact hash; old plans and grants cannot be reused. Expansion cannot contract coverage or convert a full-inventory task. Stale policy/intent/baselines, out-of-band changes, cancellation, terminal/paused/checkpointed/uncertain states and unresolved operations remain blocking conditions; reconcile or resume through the existing supported recovery path first.

The same CLI is available through `ide-bridge daily-coder mark2 -- start ...` and `ide-bridge daily-coder mark2 -- expand-inputs ...`. The bridge validates and forwards arguments to the verified `mark2test` installation selected via `MARK2_INSTALLATION_DIR` or the active build in `mark2test/dist/` (never falling back to unverified ambient PATH executables). Use `--cwd /outside/directory` before `--` to choose its working directory, and explicit absolute project/selection paths when needed. Validate the installation with `ide-bridge daily-coder mark2 -- validate` or check overall bridge readiness with `ide-bridge doctor`.

This repairs selected-input admission only. Medium-role qualification, independent reviewer qualification, portable provider configuration and the basketball feature remain separate unfinished work. No live inference qualification follows from these commands.

## Evidence-backed verification and intent alignment

Compact daily runs require explicit criterion verification bundles via `--verification-file` (see [Evidence-Backed Acceptance](evidence-backed-acceptance.md)). Running without verification preserves the task and returns `NEEDS_VERIFICATION`. Synthesizing passing checks or claiming satisfaction from compile-only (`py_compile`) or stdout marker (`print('OK')`) commands is blocked.

When work items complete, tasks halt at stage `AWAITING_ALIGNMENT`. Inspect candidate diff and qualifying receipts using `mark2 alignment-packet --project . --task ID --json`. Closeout requires an explicit `alignment/v2` document citing qualifying observation indexes. Tasks executed by simulated providers or mock workers terminate as `SIMULATED` with `accepted=false`; only genuine runs can reach `ACCEPTED`.

## Execution and continuation

`mark2 role daily-coder` loads the compact coordinator instructions. `mark2 role implementer` loads only that delegate. All contracts are packaged under `src/mark2/resources/schemas/`.

Use `mark2 operation` for structured reads/patches, `mark2 check` for approved checks, `mark2 complete-item` for dependency progress, and `mark2 accept` for evidence-based closeout. Each command's `--help` lists exact arguments. Files containing proposals can live outside the target, so preparing them does not invalidate its baseline.

Local checks run in copied workspaces with a filtered environment. They need `allow_local_checks: true` in `.mark2/policies.json` before plan authorization and retain `OFFLINE_VERIFIED_LOCAL_UNISOLATED`. For isolated verification, use an existing digest-pinned Docker image and an approved Docker check. No image is pulled automatically.

The subscription transport is an extracted candidate with strict version, executable and tool-free catalog pins. `dispatch` returns an inference proposal, then gateway operations perform the authorized work. It does not grant native tools or install a qualified model route. An unsupported CLI version or missing qualification blocks dispatch. There is no API fallback.

For a new subscription route, use the explicit [candidate qualification lane](candidate-qualification.md). Freeze the final provider configuration first, evaluate only in a dedicated disposable fixture, and retain all failed/unknown attempts. Candidate evidence and production eligibility are separate; only a reviewed evidence export can establish the exact tested coverage.

Future interrupted provider calls retain bounded private invocation journals. Use `provider-evidence --project PATH --task ID --operation-key provider:KEY` to inspect metadata. `reconcile-provider` additionally requires `--source AUTHORITY_REFERENCE` and sufficient exact terminal evidence; it runs offline and quarantines recovered tool requests. It cannot recreate missing historical evidence or infer remote rejection from local termination. See [provider recovery](provider-recovery.md) for limits and the separate authorization required for a future evaluation while an old unknown remains recorded.

Checkpoint/resume works without a scheduler. `mark2 checkpoint --project PATH --task ID --next-action TEXT` returns the exact manual command. The runtime rechecks project/store identity, intent, resource and authority pins, snapshot, cancellation epoch, budgets and unresolved operations. A cancelled task cannot be resumed from an old checkpoint.

Task/chat activation requires an explicit `--scope-id`. Repository activation is opt-in. Activation is a routing pointer, not installation, a host trust grant, or permission to ignore project rules.

For an admitted provider route, `mark2 worker --project PATH --task ID --packet-file WORKER.json --routes-file ROUTES.json --provider-config CODEX.json --route-id ROUTE --operation-key STABLE_KEY` runs bounded inference/tool rounds. Only advertised structured requests cross the gateway; completed responses and effects are durable across restart. The worker stops before overall completion: required checks, work-item gates, independent review where required, alignment and deterministic acceptance still apply.

For read-only questions, `mark2 answer --task ID --file ANSWER.json` records an `answer/v1` tied to current source hashes and criterion citations. It makes no execution or code-change claim.

Use `start --chat-id CHAT` to bind objectives to a host chat, or `--activation-id ID` to use a previously activated task scope. Deactivation saves a pause checkpoint and fences old dispatch. Reactivate the intended scope, then use the returned manual resume command for the same task. A snapshot/lease error preserves the stop and reports a checkpoint recovery command.

Expired operation/time allowances need explicit continuation authority: `mark2 renew --project PATH --task ID --plan-hash HASH --source AUTHORITY_REFERENCE --additional-operations COUNT --max-seconds SECONDS`. Renewal appends a grant and returns a fresh checkpoint; it preserves old evidence and never revives cancelled or uncertain work.

If an initialized `.mark2` was copied or moved, use `mark2 rebind --project PATH --preview`, review its new UUID and private archive, then apply the returned ID/hash with `--apply-transaction ID --expected-hash HASH`. The old authority/history stays under ignored `.mark2/exports/rebind-ID/old`; the new identity starts with empty task/history tables. Interrupted transactions recover from the same durable archived plan.

For a separately prepared installation, `mark2 upgrade --project PATH --installation /path/to/versioned/kit --preview` returns an exact selection transaction. Apply its ID/hash. The schema-1 identity migration validates a SQLite backup and persisted contracts before switching the new-task default; it keeps the live authority in place. `mark2 installation --project PATH` returns its launcher argument array. Add `--task ID` to resolve an existing task's original installation. Keep those old installations unchanged while their tasks remain active. Selecting an older compatible installation uses the same upgrade protocol and preserves newer evidence. Future database schemas require a separately reviewed migration; an old database backup is never a rollback mechanism.

For this CLI repair, prepare a separate versioned kit or install the rebuilt wheel into a new environment, then use that installation's upgrade preview/apply protocol for the project's new-task default. A copied source tree does not update an already installed wheel or the bridge's PATH command. Runtime/resource integrity hashes change even if the package version remains `0.1.0`; never overwrite a pinned active installation or rewrite existing task pins. Existing tasks continue through their original `installation --task ID` launcher and gain no new CLI capability automatically.

Provider tasks preserve account/route/window observations in checkpoint/v2. `resume --refresh-auth` uses the supported managed refresh; no login method or credential store is replaced. `status` returns recovery binding keys for explicit `reassess-provider`. See [provider observations](provider-observations.md) for exact commands and the still-unqualified inference context. New change plans must reference a stored, valid `decision/v1` artifact; workers receive that frozen design automatically.

## Runtime-owned serial coordination

After recording the resolved decision, exact plan and human authorization, inspect dependency readiness without inference:

```sh
mark2 ready --project PATH --task ID
mark2 packet --project PATH --task ID --item W-1 --routes-file ROUTES.json
mark2 orchestrate --project PATH --task ID --routes-file ROUTES.json --provider-configs CONFIGS.json --operation-key STABLE_KEY --max-items 4 --max-turns 6 --max-attempts 2
```

`CONFIGS.json` maps each selected route ID to the explicit pinned Codex configuration accepted by `dispatch`. It contains configuration selectors, never copied credentials. The runtime derives worker-task/v4 implementer assignments (v2/v3 for other writing roles) from approved responsibilities, validates their complete compiled context, and runs dependency-ready items serially under a renewable coordinator lease. Test authors and documenters retain their own output contracts. Provider requests consume the task allowance while preserving capacity for required writes, final checks and independent review.

Implementers submit `worker-result/v2` with `READY_FOR_VERIFICATION`, pending-verification criteria and no check claims. Each implementation work item must explicitly assign approved checks. The coordinator persists the submission, runs those checks, and completes the item only with passing current-snapshot receipts. Workers retain read/patch-only tools. Genuine PARTIAL/BLOCKED results remain stopped. See [handoff contracts and compatibility](implementation-verification-handoff.md).

A stable coordinator key preserves assignment and inference identities across restart. Completed gateway effects return receipts rather than repeating. Unexecuted tool batches require their admitted plan and ordered source snapshots. Partial workers and item bounds return a checkpoint; resume that same task explicitly before continuing with the same key. Changed plans require a new coordinator key. Retained failed checks require diagnosis and correction, rather than repeated attempts on unchanged code.

`AWAITING_REVIEW` and `AWAITING_ALIGNMENT` preserve the actual completed work and check receipts. A simulated reviewer cannot satisfy independent review. Supply the separate intent-alignment judgment with `--alignment-file ALIGNMENT.json` on a later invocation; every criterion must cite its actual current check receipt. The coordinator never derives an alignment PASS from a worker's completion claim. Current production provider qualification limits still apply to these commands.

For decision-relevant experiments, use [bounded probes](bounded-probes.md). The full probe/v2 specification must be pinned in the approved decision/v2 before `probe --execute`; artifact import alone creates no execution authority. Diagnostic receipts remain separate from implementation acceptance.

Use `mark2 budget --project PATH --task ID` before costly phases; it is available before authorization and on direct-question tasks. It separates real observations and enforced ceilings from unknown delivery estimates. For checked checkpoint boundaries and optional unsubmitted task-grouping proposals, see [capacity and timing evidence](budgeting.md).

For task-relevant source navigation, use `context --query TEXT --path RELATIVE_PATH`; `--no-parser-cache` disables parser reuse for that context/history request. See [selective navigation](context-navigation.md) for source/hash guards, omission semantics and current large-repository limits.

See [reviewer judgment and runtime provenance](reviewer-provenance.md) for review-judgment/v1, bound-review/v1, exact acceptance proof and completed-response rejection accounting. Raw judgment and runtime bindings are separate; historical invalid reviews remain invalid.

For future readiness qualification, select and freeze [readiness/v2](readiness-fixture-v2.md) explicitly. Its known conflict/rejection regression and additional public cases strengthen the unchanged specification; they are not held-out or live qualification evidence. Fixture maintenance alone authorizes no `--execute` run.

Readiness packaging now has an explicit [v3 worker-transport revision](readiness-fixture-v3.md). Its full offline gate remains blocked by aggregate reviewer-packet size. A passing exact transport report is required before the live entrypoint creates a project; no live readiness evaluation is authorized or made eligible by packaging tests alone.

Readiness fixture transport now has an explicit [readiness/v4 representation](readiness-fixture-v4.md). Select `--fixture-revision readiness/v4`; the required offline installed-runtime gate includes v2 worker/v3 reviewer negative controls and the complete v4 reviewer packet. Both encoded case data and decoder are protected oracle inputs. A passing offline gate is a prerequisite for a separately authorized live run and establishes no route qualification.

Current implementer assignments use [runtime-owned submission provenance](implementation-provenance.md): worker-task/v5, implementation-judgment/v1 and bound-submission/v1. Legacy v4/v2 schemas and validation remain unchanged. A complete admitted invocation and current Gateway source/receipt proof are required before coordinator verification. Recovered responses stay quarantined; no rejected/unknown result is replayed or refunded. New runtime/schema/instruction bytes require a separate installation and fresh readiness/v4 transport evidence before separately authorized live use.
