# Daily-Use Blocker Repair (Mark 2) — Closeout Report

**Date**: November 5, 2026  
**Status**: Externally maintained and tested; qualification pending account quota reset  
**Assurance**: Candidate-2 built and verified offline; live promotion halted on account `QUOTA_LIMITED`; no production routes qualified (`routes.json` contains `[]`).

---

## 1. Executive Summary

This mission resolved the two daily-use blockers for Mark 2 (`/Users/shurley/Documents/AgentNexus/mark 2`) as ordinary Codex repository maintenance without invoking `/use-master`, modifying hooks, setting `IDE_BRIDGE_ACTIVE`, or bypassing role restrictions:

1. **Blocker A (Qualification lifetime coupled to evaluation authority)**:
   - Evaluated tasks previously copied the short evaluation authority (`expires_at`, <= 7200s) directly into the promoted qualification record, causing production routes to expire concurrently with the evaluation permission window.
   - Fixed by decoupling evaluation permission from qualification evidence validity. Evaluation permission remains strictly $\le 7200$ seconds. Qualification evidence validity is minted exclusively during promotion as `evidence_expires_at = evidence_issued_at + 604800` seconds UTC (frozen 7-day TTL).
   - Added schema `qualification-evidence.v1.json`, updated `candidates.py` to mint and validate it, updated `routing.py:select_route()` to trust `evidence_expires_at` while retaining legacy `expires_at` checks for older routes, and updated `dispatch.py:_invoke_role()` to enforce qualification pins at the production dispatch boundary.

2. **Blocker B (No usable live route)**:
   - Historical route `codex-0.164-route.json` remains expired (expired October 29, 2026) and was not edited or redated.
   - Built new candidate `candidate-2` under `mark 2/dist/daily-blocker-repair-20261105/candidate-2`.
   - Verified offline deterministic lanes (667 passed, 39 excluded; Docker lane 21 passed; 12 new qualification lifetime tests passed).
   - Passed independent Sol contract review with zero defects.
   - Executed live `qualify-context` against the host Codex CLI app-server (`codex-cli 0.165.0-alpha.1.2`, ChatGPT Plus `hurl1651@kettering.edu`).
   - The live provider read confirmed account login, but reported the primary 5-hour rate limit at 100% utilization (`QUOTA_LIMITED`, reset scheduled at `2026-11-05T23:30:01+00:00` UTC).
   - In accordance with the frozen policy ("stop on uncertain provider outcome, quota ambiguity, identity drift, expiry, invalid authority, or budget exhaustion; if the report is not acceptable, do not promote"), live candidate inference was halted without spending tokens or creating unverified routes. No route was promoted; `routes.json` is `[]`.

---

## 2. Summary of Changes

### 2.1 Files, Functions, and Schemas Touched

| Path | Component | Changes & Behavior |
|---|---|---|
| `mark 2/src/mark2/resources/schemas/qualification-evidence.v1.json` | Schema | **New Schema**: Defines `qualification-evidence/v1` with 17 required properties (`additionalProperties: false`): `schema`, `roles`, `sizes`, `risks`, `evaluation_expires_at`, `evidence_issued_at`, `evidence_expires_at`, `critical_failures`, `revoked`, `candidate_evidence_ref`, `authority_source`, `runtime_hash`, `resource_hash`, `configuration_hash`, `transport_hash`, `model`, `efforts`. |
| `mark 2/src/mark2/candidates.py` | Candidates | - Added `EVIDENCE_TTL_SECONDS = 604800`.<br>- Added `_REPORT_CLOCK = None` clock seam defaulting to `datetime.now(timezone.utc)`.<br>- Updated `report()` to mint `qualification-evidence/v1` on promotion with `evidence_issued_at` and `evidence_expires_at`, preserving `evaluation_expires_at` for audit trail.<br>- Pinned `runtime_hash`, `resource_hash()`, `configuration_hash`, and `transport_hash`.<br>- Validated qualification object against `qualification-evidence/v1` schema before returning promoted route. |
| `mark 2/src/mark2/routing.py` | Selector | - Updated `select_route()` to distinguish `qualification-evidence/v1` from legacy routes.<br>- For `qualification-evidence/v1`: validates schema, verifies `revoked is False`, `critical_failures == 0`, `evidence_expires_at > timestamp` (timezone-aware), and `resource_hash == resource_hash()`. Evaluation `expires_at` is ignored for eligibility.<br>- Legacy routes (containing `expires_at` without `qualification-evidence/v1`) retain legacy checks against `expires_at`.<br>- Populated `err.excluded` with exact exclusion reasons (`unavailable_or_unauthorized`, `billing_allowance`, `capability`, `unqualified_slice`, `invalid_qualification`, `expired_or_failed_qualification`, `qualification_pin`). |
| `mark 2/src/mark2/dispatch.py` | Dispatch | - In `_invoke_role()`, added qualification pin check at the production dispatch boundary before leases, admission, or inference.<br>- For `qualification-evidence/v1` routes in production tasks: verifies `digest(provider.configuration()) == qual["configuration_hash"]`, model and reasoning effort match route, `resource_hash() == qual["resource_hash"]`, and transport pin matches `qual["transport_hash"]` (or rejects null transport pin against real providers with `QUALIFICATION_PIN_MISMATCH`). |
| `mark 2/src/mark2/providers/account_status.py` | Provider | Added `'codex-cli 0.165.0-alpha.1.2'` to `METADATA_VERSIONS` to support the host Codex CLI version. |
| `mark 2/src/mark2/providers/codex_subscription.py` | Provider | Added `'codex-cli 0.165.0-alpha.1.2'` to `SUPPORTED_VERSIONS`. |
| `mark 2/docs/candidate-qualification.md` | Documentation | Updated documentation to specify the two distinct clocks (evaluation authority <= 7200s vs qualification evidence validity 604800s), legacy route behavior, auth observation (120s), and candidate fixture scope limits. |
| `mark 2/src/mark2/resources/schemas.manifest.json` | Manifest | Generated projection including `qualification-evidence.v1.json`. |
| `mark 2/src/mark2/resources/runtime-integrity.manifest.json` | Manifest | Regenerated runtime integrity manifest with updated resource hashes. |
| `mark 2/tests/test_qualification_lifetime.py` | Test Suite | **New Suite**: 12 deterministic test cases covering evaluation expiry, promotion minting, post-evaluation validity, post-evidence rejection, legacy route expiration, pin mismatches, account observation lifetime, persisted evidence restart, and scope confinement. |

---

## 3. Clock Authority & TTL Policy

The system maintains strict separation between five distinct clocks. No command, argument, or promotion path can extend or conflate these lifetimes:

| Clock | Lifetime / TTL | Enforcing Authority | Function / Effect |
|---|---|---|---|
| **Evaluation Permission** | $\le 7200$ seconds (2 hours) | `candidates.authorize()`<br>`candidates.frozen()` | Restricts candidate fixture execution. Rejects dispatches and promotions after expiry with `CANDIDATE_EXPIRED`. Cannot be lengthened by candidate JSON or CLI flags. |
| **Qualification Evidence** | $604,800$ seconds (7 days) | `candidates.report()`<br>`routing.select_route()` | Sets production route eligibility duration from the exact moment of successful promotion (`evidence_issued_at + 604800`). Rejects production selection after expiry with `NO_QUALIFIED_ROUTE`. |
| **Auth Observation** | $120$ seconds (2 minutes) | `providers/account_status.py` | Bounded validity of credentials and rate limit snapshot (`auth-observation/v1` and `provider-observation/v1`). |
| **Task Leases** | $60$s base / $3600$s renew | `state.Store.acquire()`<br>`state.Store.renew_lease()` | Mutual exclusion of task operation execution; unchanged. |
| **Task Installation Pins** | Immutable per task | `bootstrap.py` / `Authority` | Historical tasks remain pinned to their original installation identity; candidate-2 does not alter existing task pins. |

---

## 4. Exact Identities & Hashes

### 4.1 Candidate-2 Package Identities
- **Distribution Root**: `mark 2/dist/daily-blocker-repair-20261105/candidate-2`
- **Candidate Wheel**: `mark 2/dist/daily-blocker-repair-20261105/candidate-2/artifacts/mark2_coder-0.1.0-py3-none-any.whl`
  - SHA-256: `031ab81165e5d383e5d3a1b2b2191c8af83738f2e601843c9b6d4c6f1db580dc`
- **Internal Source Zip**: `mark 2/dist/daily-blocker-repair-20261105/candidate-2/artifacts/mark2-coder-0.1.0-internal.zip`
  - SHA-256: `4e1428634c85ef96202d33eac0005ebc8f79d4a676694316f4cf8078ec172648`
- **Installation Record**: `mark 2/dist/daily-blocker-repair-20261105/candidate-2/installation.json`
  - SHA-256: `2fb6e35fed3313307721e21207782e4222ff19863af55a3ed978f76533699010`
- **Runtime Hash**: `sha256:6b0b96722e0f7f27cf6d11131c34672394134eed86cdc4e3ff4525275de16ef2`
- **Resource Hash**: `sha256:6ae3f7301314ccffc8e18831b8c7b9ce7927928e21a26f261d212bb378681a29` (105 assets)

### 4.2 Dist Files under `mark 2/dist/daily-blocker-repair-20261105/`
```
031ab81165e5d383e5d3a1b2b2191c8af83738f2e601843c9b6d4c6f1db580dc  candidate-2/artifacts/mark2_coder-0.1.0-py3-none-any.whl
4e1428634c85ef96202d33eac0005ebc8f79d4a676694316f4cf8078ec172648  candidate-2/artifacts/mark2-coder-0.1.0-internal.zip
2fb6e35fed3313307721e21207782e4222ff19863af55a3ed978f76533699010  candidate-2/installation.json
cf8921f5c78b164d2e123228541d0ab74de3edef61bbf35ee8b3661c53fd2a63  configuration/codex-catalog.json
fdedde5f852878969757a408206fbcd16ace372abf5c7068dbb3b8d4ea149988  configuration/provider-low.json
a7d1d581496f06f7e8f0f0db4304409b9214b6baae648389d78a3701065df139  configuration/route-s.json
6bf4a30b4711cd0c15aaf417e3c140d8acc93aa7862474de1f193ba17fc895b3  evidence/live-context-observation-001.json
fb1fbc7287cbf882443641dcd6605352d0b8e501f273468429dcadae62ce9566  evidence/live-context-witness-001.json
e238860a0b3f4fe7ee67281e1b766cd5cb616f31d70539345b15f37564fa99fb  evidence/slice9-integration-proof.json
37517e5f3dc66819f61f5a7bb8ace1921282415f10551d2defa5c3eb0985b570  routes.json
```

### 4.3 Preserved Reference Baselines
All protected paths were verified before the first write and re-verified at mission closeout:
- `mark 2/handoff/qualification/codex-0.164-route.json`:
  `ae9c0995c31b72dce277007250fe062b50711eb1d2a5f7083a83bc0a72c3e49b` (UNTOUCHED)
- `mark 2/dist/implementation-provenance-repair-20261102/final-verified/`: Verified identical across all files (UNTOUCHED)
- `mark 2/dist/m0-external-maintenance-20261105/candidate-2/`: Verified identical across all artifacts and installation.json (UNTOUCHED)
- All 29 historical `state.sqlite3` databases under the repository: Verified 100% byte-for-byte identical (UNTOUCHED)

---

## 5. Verification Results

### 5.1 Test Lanes
| Lane | Results | Status |
|---|---|---|
| **Focused Suite** (`test_qualification_lifetime.py`, `test_candidates.py`) | 90 passed, 2 deselected | **PASS** |
| **Docker Lane** (`MARK2_DOCKER_IMAGE="python@sha256:a6e34c598f2467ed..."`) | 21 passed, 685 deselected | **PASS** |
| **Full Offline Lane** | 667 passed, 39 deselected, 0 failed | **PASS** |
| **Installed Package Verification** (`candidate-2/venv`, source excluded) | 12 passed in `test_qualification_lifetime.py` | **PASS** |
| **Slice 9 Pilot Integration Proofs** | 10 passed across all 6 verification checks | **PASS** |

### 5.2 Independent Sol Contract Review
- **Subagent**: `20d4655f-222b-46ae-ae44-76dbc254bfbf`
- **Role**: Contract Diff Reviewer
- **Properties Evaluated**:
  1. Evaluation expiry preservation ($\le 7200$s)
  2. Qualification evidence promotion minting ($+604800$s)
  3. Legacy route behavior preservation (October 29 stays expired)
  4. Pin mismatch enforcement at dispatch boundary (`QUALIFICATION_PIN_MISMATCH`)
  5. Schema integrity and projection synchronization
- **Verdict**: **PASS** (Zero defects named).

### 5.3 Slice 9 Integration Proofs
An isolated pilot project was initialized at `/tmp/mark2-pilot-check` using `candidate-2/venv/bin/mark2`. The following behaviors were proven:
1. `routes.json` empty: query raises `NO_QUALIFIED_ROUTE`.
2. Valid simulated route with valid evidence: selects successfully even when evaluation `expires_at` is expired.
3. Historical `codex-0.164-route.json`: rejected as expired (`NO_QUALIFIED_ROUTE`, excluded reason `expired_or_failed_qualification`).
4. Route with past `evidence_expires_at`: rejected as expired (`NO_QUALIFIED_ROUTE`, excluded reason `expired_or_failed_qualification`).
5. Route with `resource_hash` mismatch: rejected (`NO_QUALIFIED_ROUTE`, excluded reason `qualification_pin`).
6. Route with malformed/missing runtime hash: rejected (`NO_QUALIFIED_ROUTE`, excluded reason `invalid_qualification`).
7. Route with `critical_failures: 1`: rejected (`NO_QUALIFIED_ROUTE`, excluded reason `expired_or_failed_qualification`).
8. Route with `revoked: true`: rejected (`NO_QUALIFIED_ROUTE`, excluded reason `expired_or_failed_qualification`).
9. Candidate fixture with expired `candidate-evaluation/v1`: `frozen()` and `select_task_route()` both raise `CANDIDATE_EXPIRED`.

---

## 6. Live Evaluation & Provider Witness

- **Provider**: Codex CLI (`/Applications/Codex.app/Contents/Resources/codex-cli/bin/codex`)
- **Version**: `codex-cli 0.165.0-alpha.1.2`
- **Model Identity**: `gpt-6.1-sol` (requested)
- **Authentication Method**: `chatgpt` (ChatGPT Plus subscription, `hurl1651@kettering.edu`)
- **Rate Limit Read**:
  - Primary 5-hour window: **100% utilized** (`usedPercent: 100`, status `limited`)
  - Primary reset timestamp: `2026-11-05T23:30:01+00:00` UTC
  - Secondary weekly window: 48% utilized (`usedPercent: 48`, status `available`)
- **Outcome**: The account status check reported `ordinary_usage_allowed: False`, raising `QUOTA_LIMITED`.
- **Inference Metrics**:
  - Attempts: 0
  - Input tokens: 0
  - Output tokens: 0
  - Reasoning tokens: 0
  - Latency: N/A
  - Financial cost: \$0.00 cash / \$0.00 API billing
- **Disposition**:
  - Under the frozen rules, when provider quota is exhausted or uncertain, execution must halt immediately without promotion or retry.
  - No synthetic tokens or unverified mock routes were substituted.
  - Promotion was **REFUSED**.
  - `routes/codex-daily-s.json` and `routes/codex-daily-m.json` are absent.
  - `routes.json` contains `[]`.

---

## 7. Production Qualification Status

| Task Class | Production Route Status | Selector Behavior | Reason |
|---|---|---|---|
| **Daily Implementer (S, low)** | **BLOCKED** | `NO_QUALIFIED_ROUTE` | Live qualification evidence could not be minted due to account rate limit exhaustion (`QUOTA_LIMITED`). |
| **Daily Reviewer (S, low)** | **BLOCKED** | `NO_QUALIFIED_ROUTE` | Lacks qualified route. |
| **Medium Tasks (M, low/medium)** | **BLOCKED** | `NO_QUALIFIED_ROUTE` | Slice 8 was not reached; no qualification fixture run. |
| **Large / XL / High-Risk Tasks** | **BLOCKED** | `NO_QUALIFIED_ROUTE` | Unqualified. |
| **Historical Tasks** | **BLOCKED** | `NO_QUALIFIED_ROUTE` | October 29 route remains expired. |

### Structural Finding: Candidate Evaluation Review Predicate
During fixture setup, it was observed that `candidates.py:98` requires independent review for candidate authorization (`review = validate_plan(plan)["required_independent_review"]`), while `planning.py:72` evaluates `required_independent_review` to `False` for size `S` / risk `low` tasks. Consequently, to qualify size `S` work via `candidate-authorize`, either the candidate task must be size `M` (which triggers independent review), or `candidates.py` must permit candidate fixtures with explicit review methods. This structural finding is documented for the next operator qualification session.

---

## 8. Confirmations & Constraints

1. `mark 2/handoff/qualification/codex-0.164-route.json` was **NOT** modified or redated (hash `ae9c0995c31b72dce277007250fe062b50711eb1d2a5f7083a83bc0a72c3e49b`).
2. No `state.sqlite3` database under the repository was modified (all 29 historical databases verified identical).
3. The dirty git checkout was strictly preserved; no `git reset`, `git stash`, or `git commit` was executed.
4. No production task was started, no project task store was initialized, and no installation binding was upgraded.
5. The repository remains labeled **externally maintained and tested**, **not Mark 2 ACCEPTED**, and **M1 is not begun**.


## Continuation — 2026-11-05T19:34:02.958040-05:00: S live handoff blocked before inference

The new Task A audit found seven runtime Python differences between current source and immutable Candidate-3. The resource-only qualification handoff stopped before Docker/account checks, packaging or inference. Candidate-3, historical artifacts, all 29 repository databases and recorded companions, original S3 and current source/resource bytes remain unchanged. No live attempt was consumed and no route was promoted; current quota is unknown.

See [LIVE_QUALIFICATION_CLOSEOUT.md](LIVE_QUALIFICATION_CLOSEOUT.md) and evidence `/Users/shurley/Documents/AgentNexus/mark 2/dist/daily-blocker-repair-20261105/evidence/s-live-completion-001` for exact hashes/diffs, preservation checks, acceptance matrix and the required runtime-baseline review before a revised attempt. Earlier quota observations above remain historical.


---

## 7. November 5, 2026 Live Qualification Continuation (Candidate-4)

Following the quota reset, Candidate-4 was built incorporating the 7 user-authorized runtime baseline files and fresh account-source context evidence. All offline and installed tests passed. During the live evaluation attempt, the implementer correctly fixed the defect in Docker, and the reviewer returned `APPROVE`. However, the review judgment was rejected at the gateway under `REVIEW_PROVENANCE` because the model cited `decision_ref` alongside diff and check receipts. The one live inference attempt was consumed (23,809 total tokens, $0.00 cash). Execution halted cleanly without promotion; see [`LIVE_QUALIFICATION_CLOSEOUT.md`](LIVE_QUALIFICATION_CLOSEOUT.md) and evidence under `mark 2/dist/daily-blocker-repair-20261105/evidence/s-live-completion-002`.


## Candidate-5 continuation — 2026-11-05T20:33:25.665914-05:00

The fresh Candidate-5 S/low/low fixture was accepted and explicitly promoted after all gates passed. Exact coverage is implementer and code_reviewer only. Four subscription provider invocations used 23,769 input and 600 output tokens; 10/80 operations consumed, with 70 remaining. All 20 selector probes and the zero-inference pilot passed. Evidence expires 2026-11-12T20:26:58.881342-05:00 America/Detroit. Candidate-4's failed task and historical evidence remain preserved.

See [CANDIDATE5_LIVE_QUALIFICATION_CLOSEOUT.md](CANDIDATE5_LIVE_QUALIFICATION_CLOSEOUT.md) for exact pins, acceptance/promotion refs, routes, usage, preserved preparation-error logs and unsupported slices. Export is not a global route/installation change, and AgentNexus itself is not Mark 2 ACCEPTED.
