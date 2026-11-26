# Mark 2 S live qualification — Closeout Report (Candidate-4 Run)

**Observed:** 2026-11-05T19:52:00-05:00 (America/Detroit); audit UTC: 2026-11-06T00:52:00+00:00.  
**Status:** BLOCKED at Task E (Reviewer Provenance Gate).  
**Qualification objective remains incomplete.** The single allowed live inference attempt was consumed; implementation succeeded, but review was rejected at the gateway. No new promotion, route export, or pilot was produced. Repository is NOT Mark 2 ACCEPTED.

---

## 1. Executive Summary & Blocking Gate

1. **Prerequisite Resolution (Task A)**:
   - The user explicitly authorized adopting the 7 pre-existing runtime changes (`context.py`, `dispatch.py`, `errors.py`, `orchestration.py`, `project.py`, `provider_lifecycle.py`, `state.py`) as the authorized Candidate-4 baseline.
   - Pinned Docker and image `python@sha256:a6e34c598f2467ed0e9a8d349809fcd8b5c603269512df273a0bb1784edc11b1` verified present.
   - Full baseline capture recorded 7243 protected entries and 29 SQLite databases.

2. **Fresh Quota & Account Witness (Task B)**:
   - Executed `qualify-context` against live Codex CLI (`codex-cli 0.165.0-alpha.1.2`, ChatGPT Plus).
   - Rate limit reset confirmed complete: `ordinary_usage_allowed == true`, eligibility `available`, `codex:primary` at 39% utilization (reset at 05:21 UTC), all quota windows available, zero blockers.

3. **Packaging Candidate-4 (Task C & D)**:
   - Minted `daily-s-codex-0.165-account-source.json` and updated `provider-account-context.json`.
   - Projections and 106 resource manifests generated and validated.
   - Focused offline tests (72 passed) and full offline lane (668 passed, 39 deselected) passed.
   - Candidate-4 wheel built, isolated venv created, and `installation.json` generated.
   - All 13 qualification lifetime tests passed from the installed Candidate-4 venv.
   - Docker installed readiness/v4 transport probe passed cleanly (`readiness/v4` top-level pass, v2/v3 negative controls preserved).

4. **Live Execution & Blocking Gate (Task E)**:
   - Initialized live fixture at `/tmp/mark2-daily-s-live-002` with synthetic `clamp_index` defect.
   - Negative control verified: baseline check `baseline-index` on defective code failed in Docker as required.
   - Launched live orchestrator (`operation-key: daily-s-live-001`, model `gpt-6.1-sol` / `low`).
   - Implementer worker executed 3 turns: correctly modified `index_bounds.py` to `return max(0, min(index, length - 1))`.
   - Post-mutation check `C-index` in Docker PASSED (`Ran 1 test`, `INDEX_OK`).
   - Independent `code_reviewer` was invoked with the review packet and issued verdict `APPROVE`.
   - **BLOCKING GATE**: The gateway rejected the review judgment with error:
     ```json
     {
       "code": "REVIEW_PROVENANCE",
       "message": "Judgment must cite the actual admitted diff and only its source/check evidence",
       "evidence_refs": [
         "sha256:b2ecf5a87a96162bb62b6fd6b0e8a1547834166c68e8d6f401777fcf23a5bc72",
         "sha256:59e35074b1227bafafc69250fc97f568b0836993d0149f7d8856ed34b415083b"
       ]
     }
     ```
   - **Root Cause**: The model cited all references provided in the review packet, including `decision_ref` (`sha256:1a76...`). In `mark2.review:validate_judgment`, `allowed` is strictly `{diff_ref, *source_refs, *check_receipt_refs}` and does not include `decision_ref`. Because `decision_ref` was included by the reviewer, `set(judgment['evidence_refs']) <= allowed` failed.
   - Per the frozen handoff policy ("one implementation attempt; no automatic repair, fallback provider, quota workaround, or second live fixture; stop on any gate failure and retain exact evidence"), execution was halted immediately and checkpointed.

---

## 2. Preserved Baseline & Zero Side Effects

- **7243 protected inventory entries** match before and after; differences: **0**.
- All **29** pre-existing repository `state.sqlite3` databases and their `-wal`/`-shm` companions are verified 100% byte-for-byte identical.
- All candidate trees (`candidate-2`, `candidate-3`), historical route `codex-0.164-route.json`, implementation-provenance bundle, M0 maintenance bundle, and original fixture S3 are preserved untouched.
- `routes.json` remains `[]`; `routes/codex-daily-s.json` remains absent.
- No hooks, git state, AgentNexus task stores, or installation bindings were altered.

---

## 3. Exact Identities & Hashes

### Candidate-4 Packaging
| Artifact | Value |
|---|---|
| Wheel path | `mark 2/dist/daily-blocker-repair-20261105/candidate-4/artifacts/mark2_coder-0.1.0-py3-none-any.whl` |
| Wheel SHA-256 | `acc866ed68f3cca45bea3452dc3512ee4f79600f0d1aa78eeea1005162ef51f2` |
| Internal Source Zip SHA-256 | `25cbf971b1952c18c0491c42e72adf18ea61d7a1e69bf2284db8872e5f070313` |
| Installation Record SHA-256 | `e449b497db74150acfc97e20a12933c98613ec5078a5487166f9d2f3a72efea6` |
| Runtime hash | `sha256:4246066d8d4b4645801ca7e80942f6b0de22da189788af633ca38522c152f221` |
| Resource hash | `sha256:a6546ff40ab0aedd7172eecde4cb4fd9e8882b47b81313f823a414a8fe0f4324` (106 assets) |

### Frozen Configuration & Pins
- Provider config: `mark 2/dist/daily-blocker-repair-20261105/configuration/provider-low.json` (`fdedde5f8528...`)
- Configured executable: `/Applications/Codex.app/Contents/Resources/codex-cli/bin/codex` (`50ab38ba21d0...`)
- Configured catalog: `cf8921f5c78b164d...`
- Candidate route: `a7d1d581496f06f7...`
- Docker image: `python@sha256:a6e34c598f2467ed0e9a8d349809fcd8b5c603269512df273a0bb1784edc11b1`

### Live Fixture Execution
- Fixture path: `/tmp/mark2-daily-s-live-002`
- Task ID: `24b438c5-5e93-4349-9e28-834c5ca5ece9`
- Project ID: `149d9ea8-aaa3-4422-9b21-00888f2cc831`
- Plan Hash: `sha256:9d0fc3df77aa3cf0b2cf2b15af35856d4c2e47312e283421376c7da710975b59`
- Negative Control: Baseline check `C-index` failed on defective code (receipt: `sha256:4262f334...`).
- Passing Oracle Receipt: `sha256:50d493bdeb2c83e5823015395be0b332974e28a594c5410f636a48c4905bb6e3` (after implementer fix).
- Checkpoint: `sha256:23892948301b87426066b388479e6cf7a7c1a1fda175e67f810f83027236fc38`.

---

## 4. Usage & Token Metrics

- **Provider Invocations**: 4 (3 implementer turns, 1 reviewer turn).
- **Gateway Operations**: 10 (well within the cap of 80).
- **The one allowed live inference attempt is consumed.**
- **Token Consumption**:
  - Implementer turn 0: 5,546 input, 102 output
  - Implementer turn 1: 6,252 input, 127 output
  - Implementer turn 2: 6,514 input, 127 output
  - Reviewer turn 0: 4,839 input, 302 output
  - **Total Input Tokens**: 23,151
  - **Total Output Tokens**: 658
  - **Total Tokens**: 23,809
  - Reasoning tokens: 0 reported
  - Cached tokens: 0
- **Additional API Cash Spent**: **$0.00** (consumed under ChatGPT Plus subscription).

---

## 5. Acceptance Checklist

| ID | Status | Evidence or Missing Gate |
|---|---|---|
| AC-01 | PASS | All 7243 protected entries & 29 databases identical; no git/nexus changes. |
| AC-02 | PASS | Fresh quota witness captured; candidate-4 installed context check passed. |
| AC-03 | PASS | 72 focused + 668 full offline tests passed; 13 installed lifetime tests passed; Docker transport check passed. |
| AC-04 | PASS | Baseline oracle failed on defective clamp_index; passed on containerized fix. |
| AC-05 | BLOCKED | Implementer succeeded; independent reviewer approved, but judgment rejected by `REVIEW_PROVENANCE` due to citing `decision_ref`. |
| AC-06 | NOT RUN | Alignment & acceptance skipped due to review rejection. |
| AC-07 | NOT RUN | No clean candidate report or promotion. |
| AC-08 | NOT RUN | Route export skipped; routes.json remains `[]`. |
| AC-09 | NOT RUN | Pilot verification skipped. |
| AC-10 | RECORDED | Actual usage, exact hashes, root cause, and next action recorded. |

---

## 6. Required Next Action & Repair Proposal

1. **Bug Identification**:
   In `mark2.review:validate_judgment`:
   ```python
   allowed = {packet['diff_ref'], *packet['source_refs']}
   if contract == 'review-judgment/v1':
       allowed.update(row['receipt_ref'] for row in packet['checks'] if row['receipt_ref'])
   require(packet['diff_ref'] in judgment['evidence_refs'] and set(judgment['evidence_refs']) <= allowed,
           'REVIEW_PROVENANCE', 'Judgment must cite the actual admitted diff and only its source/check evidence')
   ```
   The review packet provided to the model includes `decision_ref`. The reviewer model naturally cites `decision_ref` as an evidence input in its judgment. However, `allowed` in `review.py` does not include `packet.get('decision_ref')`.
   Alternatively, `review_instruction` could explicitly warn the model not to cite `decision_ref`, but allowing `packet.get('decision_ref')` in `allowed` is the cleaner contract fix.

2. **Resolution Path**:
   Because the one live inference attempt was consumed and runtime modifications are frozen during live qualification missions, this defect must be repaired as a separate, ordinary Codex maintenance task before a subsequent candidate (Candidate-5) qualification attempt.


## Candidate-5 continuation — 2026-11-05T20:33:25.665914-05:00

The fresh Candidate-5 S/low/low fixture was accepted and explicitly promoted after all gates passed. Exact coverage is implementer and code_reviewer only. Four subscription provider invocations used 23,769 input and 600 output tokens; 10/80 operations consumed, with 70 remaining. All 20 selector probes and the zero-inference pilot passed. Evidence expires 2026-11-12T20:26:58.881342-05:00 America/Detroit. Candidate-4's failed task and historical evidence remain preserved.

See [CANDIDATE5_LIVE_QUALIFICATION_CLOSEOUT.md](CANDIDATE5_LIVE_QUALIFICATION_CLOSEOUT.md) for exact pins, acceptance/promotion refs, routes, usage, preserved preparation-error logs and unsupported slices. Export is not a global route/installation change, and AgentNexus itself is not Mark 2 ACCEPTED.
