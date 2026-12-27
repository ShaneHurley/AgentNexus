# Portable installation and medium readiness qualification attempt

Outcome: **portable installation prepared; live qualification blocked by an unknown provider outcome. No new production route coverage was promoted. The basketball feature was not retried.**

## Exact installation and configuration

Bundle: `/Users/shurley/Documents/AgentNexus/mark 2/dist/m2-readiness-20261028`

Launcher:

```sh
"/Users/shurley/Documents/AgentNexus/mark 2/dist/m2-readiness-20261028/venv/bin/mark2" --help
```

`installation.json` in that bundle records the inspected package, launcher argv, wheel, Python/platform and configuration references. The installed environment has its own dependency installation; it does not import Nexus source or the original development environment. The dependency wheelhouse includes SHA-256 sums and macOS arm64/Python 3.10 wheels. Python and the existing Codex executable remain prerequisites. This is source-independent installation evidence on this host, not a second-host qualification.

- Installed wheel: `artifacts-reviewed/mark2_coder-0.1.0-py3-none-any.whl`, SHA-256 `43fe70853bfd289d864a132f54d42362dfbb656dde1c291d8bc43f69e71a45b8`.
- Resource hash: `sha256:727ed83be15ae8d531d87a63c0fa15c087c43798cd10ce54fcad761e8cfcfd81`.
- Runtime hash: `sha256:bba4d19deb3dee22790b8f1683668eecdc475e4180829cfb8941469212a6fdeb`.
- Frozen provider files: `configuration/provider-low.json`, `configuration/provider-medium.json`, `configuration/provider-configs.json`, `configuration/candidates.json`, `configuration/catalog.json`.
- `configuration/FROZEN.json` records their exact hashes, established before context qualification or inference. Final verification confirmed every hash unchanged.
- Low configuration hash: `sha256:bb57b6edc8dde0b15c3ff1d2ca1b8da1c5a0a9517d72496dfb253f510e90690d`.
- Medium configuration hash: `sha256:12f774e83888d1d13b6ac0cdc37e117dfd5a5d8fab547c762b07825d904140e7`.
- Model requested: `gpt-5.6-sol`; executable version `codex-cli 0.164.0-alpha.11.1`; no independently confirmed inference model/effort identity was obtained.

The catalog is bundled rather than referenced from `handoff/qualification`. Absolute executable/catalog selectors remain deliberately exact. Relocating the bundle changes the transport configuration and requires resolving/freezing new references and matching qualification. Recreate an environment from the wheelhouse on a compatible platform; do not transplant a venv and assume its absolute paths remain valid.

## Missing capability repaired before live evaluation

The production selector required an already-qualified route, so it could not legitimately admit an unqualified candidate. Added dedicated `candidate-init`, `candidate-authorize`, `candidate-report`, `candidate-promote` and metadata-only `qualify-context` commands. See [candidate qualification](candidate-qualification.md) for their contracts and limits.

The lane binds a dedicated disposable project, exact submitted plan, current intent/policy/runtime, immutable provider configurations and a bounded expiry. It derives role/size/risk/effort coverage from the plan, retains the normal gateway/lease/approval/billing/quota/uncertainty checks and requires Docker plus a distinct independent review. Candidates have no production `qualification` field. Candidate acceptance cannot set `provider_live_certified: true`; promotion is a separate explicit evidence-checked export.

Promotion requires successful terminal role outputs and actual accepted fixture evidence. It retains and rejects disqualifying failed/blocked/contradictory outputs, unresolved reviews, unexpected failed checks and unknown operations, including when a later attempt succeeds. Only frozen negative-control keys on the original baseline are exempt from failed-check promotion gates.

Changed source: `src/mark2/candidates.py`, `cli.py`, `routing.py`, `dispatch.py`, `orchestration.py`, `provider_lifecycle.py`, `acceptance.py`; new `schemas/candidate-evaluation.v1.json`; `tests/test_candidates.py`; qualification documentation and quickstart; `scripts/verify_distribution.py`, `run_candidate_readiness.py`, `candidate_readiness_fixture.py`; two new account-source evidence resources; appended context declaration; regenerated runtime integrity and resource manifest. Existing role qualification files and active installations were not overwritten.

## Context evidence and intended coverage

Both frozen configurations passed pinned executable/catalog checks, supported ChatGPT login-status and bounded sanitized account/quota reads. Ordinary subscription usage was permitted and primary, secondary and spend-control windows were available. These were metadata observations, not model entitlement or accepted-task evidence. Full evidence is retained under `evidence/context-low-001.json` and `context-medium-001.json`, plus the context project's immutable observation artifacts.

The old packaged context case remains intact. Two exact cases were appended for the final catalog location and low/medium efforts, with their own evidence assets. No credential contents, account changes, API spending, login/logout or provider catalog modifications were used.

Required qualification slices, frozen before inference:

| Responsibility | Size | Risk | Effort | Live outcome | New qualified coverage |
|---|---|---|---|---|---|
| test_author | M | medium | low | First provider call timed out after admission; unknown outcome | None |
| implementer | M | medium | low | Not reached | None |
| independent code_reviewer | M | medium | medium | Not reached | None |

No documenter, additional effort, size or risk was added to obtain admission. The fixture froze two writing responsibilities, three output files, an independent thirteen-case oracle, an additional test-author file, future-append invariance and deterministic rendering. Independent review and separate owner alignment were required before acceptance.

## Preserved attempts

1. `evidence/live-attempt-001`: task `16977361-45d0-4b25-9d6e-60f066029d6d`. Plan submission failed with `ROUTE_DOWNGRADE` before inference. The risk classifier matched “authored” as an authentication term. The original task, error and pin remain intact. A separate attempt used precise cutoff/reporting objective wording with the same substantive work; no classifier, qualification or effort was weakened.
2. `evidence/live-attempt-002`: task `5b28a67a-f86c-41ee-876b-67d572712a6d`. The defective baseline failed all-required verification as expected, with thirteen tests observed. Negative-control receipt: `sha256:039949c4c8c32b3abb77d8be2c0e00dbc007cf2a004702276a86dcc784adf547`.

Candidate authority: `sha256:3e6b38810990ef814ab927fe73d35e9f746c3db151659c4e77d3dc21ae1b8ac6`.

The first real test-author invocation was durably admitted, then the transport reported `Codex process deadline exceeded` with remote acceptance unknown. The runtime retained task status `UNCERTAIN` and one uncertain reservation. Key:

```text
provider:serial-worker:35b7918a9d372e57de33e0403bbc6799236f2aac7b92608b71febc7db273cb6d:turn0
```

No blind replay, row deletion, reservation release or acceptance claim followed. `candidate-report.json`, `bridge-candidate-report.json`, `preserved-state-summary.json`, `process-result.json`, copied exact runner and diagnosis files retain the result. `accepted_fixture` and `production_eligible` are false; `tested_coverage` is empty. Actual acceptance and its `provider_live_certified` field were not reached.

Independent maintenance review found promotion-classification and fixture-oracle issues; each was corrected before live inference. This code review is separate from the required live independent reviewer, which was not reached.

## Verification and remaining blockers

- Full offline/runtime suite: **396 passed**, zero skips, with the existing digest-pinned Python Docker image; 161.04 seconds.
- Outside-checkout distribution checks: installed wheel and candidate CLI, source archive, two actual Docker acceptance fixtures, and intentionally failing diagnostic probe passed their expected gates.
- Ruff `E9,F63,F7,F82`, compilation, 95 packaged assets and deterministic projection/integrity checks passed. Final source-tree hash: `sha256:7dfe5dfcc4260ec05fbf283b4262ef844e16df0d2e674cc3e3dd0d406e311ebf` (src/scripts/tests; documentation excluded).
- Initial maintenance test failures and subsequent corrections are retained in `evidence/maintenance-validation.json`; they were not counted as live qualification.
- The installed CLI and supported bridge produced the same candidate report from `/tmp`, with the new environment selected on PATH.

Reliable external provider outcome evidence is required before reconciling the unknown invocation. No completion/thread outcome was established, so normal resume/retry cannot resolve it. The existing patch reconciliation command cannot prove a provider completion. Candidate production promotion remains blocked; a fresh model request is not a reconciliation of this attempt.

The basketball project still has no Mark 2 task. Its prior blocker artifacts, UUID/store, source files and default resource binding `sha256:5c654c6eb5b13a99a4363d6cf5aca148b12219283a0ea4c6d47d7b6478a434ad` remain intact. Its original matching wheel was recovered into a separate `legacy-5c` installation for potential supported upgrade; no upgrade was applied. After complete required route coverage is established, use the supported old-installation upgrade preview/apply protocol to select this new runtime for new tasks, preserving old launchers, then retry the original selected-input basketball mission through the bridge. Do not implement it outside the gateway while qualification is blocked.

Medium role qualification, independent reviewer qualification, the real basketball feature, another host/platform, universal relocation, semantic dependency closure, performance improvements and all-M2 completion remain unestablished.
