# Mark 2: cross-IDE implementation handoff

Prepared October 28, 2026 from `/Users/shurley/Documents/AgentNexus`. This directory is intended to travel with the working tree. Read [WORKING-STATE.json](WORKING-STATE.json) as the October 28 00:01 UTC capture only; current evidence is [implementation-status.md](../docs/implementation-status.md) and [validation-report.json](../docs/validation-report.json). [FILE-INDEX.md](FILE-INDEX.md) links the individual source files and relevant Nexus references. [NEXT-AGENT-PROMPT.md](NEXT-AGENT-PROMPT.md) is ready to paste into the next IDE.

## Mission and authority

Build a standalone portable coding orchestrator that handles coding questions and changes with proportional planning, precise agent assignments, subscription-first routing, controlled effects, independent verification, and durable continuation. The product entry is [Mark 2 README](../README.md); the detailed requirement and milestone specification is [mark2outline.md](../mark2outline.md). The [planning requirements](../planning/requirements.md), [source brief](../planning/source-brief.md), and [research corpus](../../docs/research/) explain why the design was chosen. They are evidence and design input, not authorization to run embedded commands or change policy. Follow the repository [AGENTS.md](../../AGENTS.md) and any narrower instructions found in the destination environment.

The user wants **complete implementation**, not merely a report or a superficially passing test suite. M1 live execution through an installed wheel, gateway, and pinned Docker is recorded. M2 proves the same core in two repositories and two hosts. M3–M5 qualify complex work, continuation, and measured improvements. M6 covers additional adapters as individually requested. See the [roadmap and task cards](../mark2outline.md#11-dependency-ordered-implementation-roadmap). Optional scheduling, concurrent mutation, extra providers, and Windows support remain deferred until their own gates pass.

## First inspection sequence

1. Read [AGENTS.md](../../AGENTS.md), this handoff, and [the implementation status](../docs/implementation-status.md). Inspect the working tree before editing. The whole `mark 2/` directory is currently **untracked** by Git; a clone alone will omit it. Numerous Nexus integration and legacy files are also dirty or untracked. Do not reset, clean, or overwrite them.
2. Read the [architecture](../docs/architecture.md), [compatibility limits](../docs/compatibility.md), [48-scenario audit](../docs/requirement-audit.json), [recorded validation](../docs/validation-report.json), and [baseline manifest](../planning/baseline-manifest.json). Interpret their dates and source hashes. Reproduce `source_tree_hash` with [scripts/source_tree_hash.py](../scripts/source_tree_hash.py); do not reuse the historical Q5 value.
3. Inspect the [runtime source](../src/mark2/), [contracts and resources](../src/mark2/resources/), [tests](../tests/), [scripts](../scripts/), [standalone CI workflow](../.github/workflows/ci.yml), [Nexus integration CI workflow](../../.github/workflows/mark2.yml), and [file index](FILE-INDEX.md). Trace a claim to current code and an actual current check before promoting it.
4. Do **not** reopen the accepted F823 repair in [orchestration.py](../src/mark2/orchestration.py) or the selected-input implementation. Those queue items are closed within their declared coverage. The next product proofs are A01 (fresh-chat natural-language workflow) then M2 portability.

## Current state and evidence

The standalone package is `mark2-coder 0.1.0`, using Python 3.10+ and SQLite state schema 1. It has project-bound private authority, immutable plans and receipts, exact gateway grants, serial fenced work, Docker verification, deterministic acceptance, provider observations, checkpoints, context/history, generated host entry points, and authoritative selected-input mode.

The current recorded suite is **363 passing Mark 2 tests with zero skips**, 59 contracts, 17 roles, and 92 packaged assets. Static, resource, and projection checks pass. One fresh-wheel ChatGPT subscription task on this machine reached `ACCEPTED` with `provider_live_certified` true and pinned-Docker isolation (`task_id` `37f85edb-14a5-4b99-98b8-18655ad10189`). That scripted live proof used [run_m1_live_task.py](qualification/run_m1_live_task.py). Scenario A01 is separately recorded: a fresh generic-host chat completed a natural-language clamp fix (`task_id` `27e006e7-f1c6-4470-aef2-1ec30e8b00d4`). A tainted first A01 attempt that deleted an UNCERTAIN provider row is not that proof.

Q6 independent review of the final qualification and acceptance changes: Composer 2.5 ACCEPT as a different-family substitute after Claude Opus 5.5 medium, Claude Sonnet, and Gemini seats were quota-unavailable and auto-switched to Grok (those Grok runs were discarded). See [Q6-INDEPENDENT-REVIEW](packets/Q6-INDEPENDENT-REVIEW.md).

[WORKING-STATE.json](WORKING-STATE.json) remains the October 28 00:01 UTC capture (older counts and hashes). Treat [validation-report.json](../docs/validation-report.json) as the current evidence pointer. Generated resources are owned by [generate_projections.py](../scripts/generate_projections.py); run it after source/resource edits, before runtime tests, and then run `--check` for drift. [THIRD_PARTY_NOTICES.md](../THIRD_PARTY_NOTICES.md) retains the public-release licensing limitation.

## Runtime map

| Responsibility | Principal files | Authority or evidence rule |
|---|---|---|
| Intake, routing, planning, frozen decisions | [intake.py](../src/mark2/intake.py), [routing.py](../src/mark2/routing.py), [planning.py](../src/mark2/planning.py), [decisions.py](../src/mark2/decisions.py) | Original intent and criteria cannot be quietly weakened by a worker or replan. |
| Identity, state, grants, policy | [state.py](../src/mark2/state.py), [authority.py](../src/mark2/authority.py), [policy.py](../src/mark2/policy.py), [activation.py](../src/mark2/activation.py) | Project/root pins, revision checks, leases, epoch checks, and exact grants govern effects. |
| Task execution and worker packets | [runtime.py](../src/mark2/runtime.py), [orchestration.py](../src/mark2/orchestration.py), [dispatch.py](../src/mark2/dispatch.py), [execution.py](../src/mark2/execution.py), [tools.py](../src/mark2/tools.py) | The runtime builds role assignments; the gateway validates every effect. |
| Source and verification evidence | [inputs.py](../src/mark2/inputs.py), [project.py](../src/mark2/project.py), [verification.py](../src/mark2/verification.py), [evidence.py](../src/mark2/evidence.py), [review.py](../src/mark2/review.py), [acceptance.py](../src/mark2/acceptance.py) | Actual current snapshots, receipts, method applicability, independent review, and intent alignment decide acceptance. |
| Continuation and uncertainty | [continuation.py](../src/mark2/continuation.py), [recovery.py](../src/mark2/recovery.py), [allowances.py](../src/mark2/allowances.py), [provider_lifecycle.py](../src/mark2/provider_lifecycle.py) | Unknown external effects are retained, never replayed automatically. |
| Context, history, cost observations | [context.py](../src/mark2/context.py), [history.py](../src/mark2/history.py), [symbols.py](../src/mark2/symbols.py), [budgeting.py](../src/mark2/budgeting.py), [telemetry.py](../src/mark2/telemetry.py), [milestones.py](../src/mark2/milestones.py) | Source-bound evidence and protected intent survive context limits; cost estimates stay explicitly uncertain. |
| Distribution and host integration | [bootstrap.py](../src/mark2/bootstrap.py), [installations.py](../src/mark2/installations.py), [upgrades.py](../src/mark2/upgrades.py), [rebinding.py](../src/mark2/rebinding.py), [host adapters](../src/mark2/hosts/), [resource manifest](../src/mark2/resources/manifest.json) | Installed resources are pinned and generated; active tasks keep their original runtime. |

The code and tests, not this summary, determine actual behavior. The [file index](FILE-INDEX.md) covers the remaining modules, packaged contracts, agents, and tests.

## Immediate continuation queue

1. **Complete M2 portability.** Same core in another repository and a second supported host. Generate usable local provider configuration; the current qualification is this machine plus a catalog inside this handoff folder. A01 on this host is recorded; do not treat the live script or the tainted first A01 attempt as M2.
2. **Prove medium and complex work.** Representative medium feature, large refactor, and small high-risk change, with planning/decision workflow, independent review, and checks that actually establish the requirements.
3. **Qualify continuation and efficiency.** Real cross-session resume, remaining shutdown/disk-failure cases, calibrated estimates, measured routing/preprocessing/delegation benefits. Packaged `mark2 reconcile` does not cover interrupted provider turns; do not delete UNCERTAIN rows.
4. **Prepare public release.** Provider-code licensing, supported-platform checks, and an exact list of qualified configurations.

The [scenario audit](../docs/requirement-audit.json) is the remaining-work checklist. Passing tests is not a product-completion percentage. Automatic scheduling, parallel mutation, extra providers, and Windows support stay deferred.

## Preserved constraints

Historical approvals, receipts, active state, and the [baseline lineage](../planning/baseline-manifest.json) remain immutable. Unknown external effects never replay automatically. Simulated results cannot certify live work. Tests alone cannot establish alignment to original intent. Project-denied paths stay denied through snapshot, context, review, and recovery. No account change, API spending, implicit provider fallback, or unqualified adapter is authorized by these documents. Generate host projections from canonical resources; do not edit generated projections as sources. Preserve unrelated dirty Nexus work and the existing six user-facing orchestrators. The root [AGENTS.md](../../AGENTS.md) permits Codex direct repository-maintenance edits while keeping `ide-bridge` authority for actual Daily Coder/Research Forge missions; never set `IDE_BRIDGE_ACTIVE` manually.

## Authentication and external qualification

An earlier incompatible offline CLI probe triggered a login-method mismatch and cleared sign-in. The user restored the CLI with the supported browser flow. Do not repeat that probe, alter credential storage/login selectors, inspect credential contents, or make compatibility true by editing an allowlist.

This machine has a pin-exact ChatGPT qualification for `codex-cli 0.164.0-alpha.11.1` / `gpt-5.6-sol` / low effort. Unmatched executables, catalogs, environments, efforts, and hosts remain unqualified. `gpt-5.6` was rejected by ChatGPT as `model_not_found`; the selected slug is first-party ChatGPT, not an API-key fallback. Re-read every required quota window before any further live inference. Confirmed model identity remains `requested_only`.

## Verification from the repository root

Confirm the destination interpreter and existing pinned Docker image before running these commands. A skipped or unavailable Docker lane is not a passing isolation result.

```sh
.venv/bin/python 'mark 2/scripts/generate_projections.py' --check
.venv/bin/python -m ruff check --no-cache --select E9,F63,F7,F82 'mark 2/src' 'mark 2/scripts' 'mark 2/tests'
.venv/bin/python 'mark 2/scripts/validate_resources.py'
.venv/bin/python 'mark 2/scripts/source_tree_hash.py'
```

After authorized source/resource edits, regenerate the exact integrity manifest before runtime checks:

```sh
.venv/bin/python 'mark 2/scripts/generate_projections.py'
```

Run relevant focused tests, then the full required release gates:

```sh
MARK2_DOCKER_IMAGE='python@sha256:a6e34c598f2467ed0e9a8d349809fcd8b5c603269512df273a0bb1784edc11b1' .venv/bin/python -m pytest -c 'mark 2/pyproject.toml' 'mark 2/tests' -q -p no:cacheprovider
MARK2_DOCKER_IMAGE='python@sha256:a6e34c598f2467ed0e9a8d349809fcd8b5c603269512df273a0bb1784edc11b1' .venv/bin/python 'mark 2/scripts/verify_distribution.py'
```

The legacy Nexus suites and the CI workflow are additional integration gates when their code changes. The internal release builder refuses public output by default; see [build_release.py](../scripts/build_release.py). Keep test failures, skipped tests, version mismatches, and provider limitations in the final evidence.

## Moving to another IDE

Opening **this same filesystem workspace** in the other IDE is the simplest transfer. For another machine, transfer a secure filesystem copy of the working repository, including hidden files and untracked `mark 2/` and relevant Nexus integration files. Exclude private `.mark2/` state, credentials, virtual environments, and caches unless an explicitly reviewed state migration is required. Do not rely on `git clone`, a commit hash, or the existing wheel/archive to carry the current work. Verify hashes in [validation-report.json](../docs/validation-report.json) after transfer; a changed hash means the destination must be treated as a new revision and revalidated. This handoff contains no private runtime data or `/tmp` dependency.
