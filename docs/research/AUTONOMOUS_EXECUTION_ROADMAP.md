# AgentNexus: Complete GitHub Audit & Phased Autonomous Execution Roadmap
> **Tracking Issues:** [ShaneHurley/AgentNexus/issues](https://github.com/ShaneHurley/AgentNexus/issues) | [Master Roadmap #25](https://github.com/ShaneHurley/AgentNexus/issues/25)  
> **Target Environments:** Codex CLI (ChatGPT Subscription) | Google Antigravity (Gemini 2.0 Pro) | Cursor IDE  
> **Generated:** 2026-10-13

---

## 1. Executive Summary & Verified Machine Access

A complete audit of all **86 GitHub items** (9 Pull Requests, 77 Issues) was conducted against the local filesystem, Git branches/worktrees, sandboxed process boundaries, and the GitHub REST API.

### Current Verified Environment Access

| Environment | Binary / Host Location | Version & Model | Authentication Status & Capabilities | Execution Boundary Constraints |
|---|---|---|---|---|
| **Codex CLI via ChatGPT.app** | `/Applications/ChatGPT.app/Contents/Resources/codex-cli/CodexCLI.app/Contents/MacOS/codex` (246 MB) | `codex-cli 0.162.0-alpha.17.2`<br>Model: `gpt-6.1-sol` (medium reasoning) | **Logged in using ChatGPT**<br>Unlimited subscription tokens (0 API cash spend). Concurrency lock = 1. Native tools disabled. | **Host OS Execution Required.** macOS app sandbox blocks access to `~/.codex/config.toml`. Run commands on host terminal. |
| **Google Antigravity** | Active application environment (`~/.gemini/antigravity`) | Gemini 2.0 Flash / Pro (1M+ token context) | **Active & Hosting Orchestration**<br>Native subagent delegation, real-time UI/artifact rendering, full repository planning. | Restricted to the six user-facing agents via [`AGENTS.md`](file:///Users/shurley/Documents/AgentNexus/AGENTS.md). Dispatches via `ide-bridge`. |
| **Cursor IDE** | `/Applications/Cursor.app` | IDE Pack Canonical Projections | **Projected & Hook-Enforced**<br>Autonomous writes blocked by [`.cursor/hooks/enforce-agent-authority.py`](file:///Users/shurley/Documents/AgentNexus/.cursor/hooks/enforce-agent-authority.py). | All mutating actions must route through `ide-bridge daily-coder` (PolicyGateway). |

---

## 2. GitHub Issues & Pull Requests Audit

### A. Completed & Merged Milestones (10 Issues, 8 PRs Closed)

- **ANX-0: Hardened Baseline & Publication Gate (100% Complete)**
  - Closed Issues: [#2](https://github.com/ShaneHurley/AgentNexus/issues/2), [#3](https://github.com/ShaneHurley/AgentNexus/issues/3), [#4](https://github.com/ShaneHurley/AgentNexus/issues/4)
  - Merged PRs: [#1](https://github.com/ShaneHurley/AgentNexus/pull/1), [#18](https://github.com/ShaneHurley/AgentNexus/pull/18)
  - *Delivered:* Authoritative PolicyGateway, six user-facing orchestrators ([`AGENTS.md`](file:///Users/shurley/Documents/AgentNexus/AGENTS.md)), read-only subagent authority enforcement hooks ([`.cursor/hooks/enforce-agent-authority.py`](file:///Users/shurley/Documents/AgentNexus/.cursor/hooks/enforce-agent-authority.py)), workspace jail, CI check matrix (`.github/workflows/agentnexus.yml`).
- **ANX-4: Shared Providers, Secrets & Reviewed Routing (100% Complete)**
  - Closed Issues: [#5](https://github.com/ShaneHurley/AgentNexus/issues/5), [#6](https://github.com/ShaneHurley/AgentNexus/issues/6), [#7](https://github.com/ShaneHurley/AgentNexus/issues/7), [#8](https://github.com/ShaneHurley/AgentNexus/issues/8)
  - Merged PR: [#19](https://github.com/ShaneHurley/AgentNexus/pull/19)
  - *Delivered:* `Provider` interface, `SecretBroker` with macOS Keychain integration ([`secret_broker.py`](file:///Users/shurley/Documents/AgentNexus/agents/shared/agent-core/agent_core/secret_broker.py)), `ModelResolver` ([`model_resolver.py`](file:///Users/shurley/Documents/AgentNexus/agents/shared/agent-core/agent_core/model_resolver.py)), offline mock providers.
- **ANX-5: Isolated Knowledge Memory & Personal Data (100% Complete)**
  - Closed Issues: [#9](https://github.com/ShaneHurley/AgentNexus/issues/9), [#10](https://github.com/ShaneHurley/AgentNexus/issues/10), [#11](https://github.com/ShaneHurley/AgentNexus/issues/11)
  - Merged PRs: [#20](https://github.com/ShaneHurley/AgentNexus/pull/20), [#21](https://github.com/ShaneHurley/AgentNexus/pull/21), [#22](https://github.com/ShaneHurley/AgentNexus/pull/22), [#23](https://github.com/ShaneHurley/AgentNexus/pull/23), [#24](https://github.com/ShaneHurley/AgentNexus/pull/24)
  - *Delivered:* Read-only memory stores, `personal-store` purge/export commands, guarded Codex CLI transport, tool-result bounds (12k chars).

---

### B. In-Flight Milestone: PR #86 (`codex/reliable-coder`)

PR [#86](https://github.com/ShaneHurley/AgentNexus/pull/86) (*"Make scoped Codex coding tasks complete with isolated tests and durable resume"*) is currently open as a **Draft PR** against `main`:
- **Commit:** `da5e19fe4892407a3ca6fa68fc94f0a77b544022`
- **CI Status:** GitHub Actions run [38403052043](https://github.com/ShaneHurley/AgentNexus/actions/runs/38403052043) **PASSED** (1,240 tests, 48 subtests).
- **Directly Implements and Validates 7 Open Issues:**
  - [#26](https://github.com/ShaneHurley/AgentNexus/issues/26) — Runtime prerequisites & baseline (pinned executable hash, OS lock, doctor diagnostic).
  - [#27](https://github.com/ShaneHurley/AgentNexus/issues/27) — Sanitized failure diagnostics (`CodexDiagnostics`, safe redaction).
  - [#28](https://github.com/ShaneHurley/AgentNexus/issues/28) — Reconcile uncertain usage (`RECONCILIATION_REQUIRED` recovery, token accounting).
  - [#29](https://github.com/ShaneHurley/AgentNexus/issues/29) — Digest-pinned Docker isolation (`coder-runner:local@sha256:...`).
  - [#30](https://github.com/ShaneHurley/AgentNexus/issues/30) — Public supervised Code fixture (`examples/coder-v1/clamp.py` 10/10 trials pass).
  - [#84](https://github.com/ShaneHurley/AgentNexus/issues/84) — Scoped `TaskContract` authority (1–3 explicit paths, immutable oracle, ceilings).
  - [#85](https://github.com/ShaneHurley/AgentNexus/issues/85) — Tolerant role handoff parsing and structural repair.

---

### C. Remaining Open Backlog (67 Open Issues)

```text
┌──────────────────────────────────────────────┬──────────────────┬────────────────────────────────────────────────────────┐
│ Epic / Area                                  │ Open Issues      │ Core Scope Remaining                                   │
├──────────────────────────────────────────────┼──────────────────┼────────────────────────────────────────────────────────┤
│ ANX-6.0 Remaining Delivery                   │ #31, #32, #33,   │ • #31: Task contracts & receipts in Research Forge     │
│                                              │ #34              │ • #32: Paired prompt measurements (unconstrained vs v1)│
│                                              │                  │ • #33: Real project baseline (Ceci game task)          │
│                                              │                  │ • #34: PR issue-linking template & CI checks           │
├──────────────────────────────────────────────┼──────────────────┼────────────────────────────────────────────────────────┤
│ ANX-6.A: Handoffs & Interactive Steering     │ #12, #13, #35,   │ • #35: Code–Research handoff receipts                  │
│                                              │ #36, #37         │ • #36: Subagent cancellation & reservation settlement  │
│                                              │                  │ • #37: Interactive KEEP / STEER / STOP controls        │
├──────────────────────────────────────────────┼──────────────────┼────────────────────────────────────────────────────────┤
│ ANX-6.B: Context Compaction, Caching & UI    │ #14, #38, #39,   │ • #38: Session memory binding                          │
│                                              │ #40, #41         │ • #39: Pinned instructions across 5+ compactions       │
│                                              │                  │ • #40: Read-only query cache                           │
│                                              │                  │ • #41: Pooled dashboard HTTP server & web input        │
├──────────────────────────────────────────────┼──────────────────┼────────────────────────────────────────────────────────┤
│ ANX-6.C: Profiles & Operational Release Gate │ #42, #43, #44,   │ • #43-#45: Daily, Research, and Code profile isolation │
│                                              │ #45, #46, #47    │ • #46-#47: Credential audit & full operational release │
├──────────────────────────────────────────────┼──────────────────┼────────────────────────────────────────────────────────┤
│ ANX-7: Efficiency, Routing & Self-Evolution  │ #15, #16, #17,   │ • #48: Dynamic Router-R1 & CoBB model routing          │
│                                              │ #48 - #55        │ • #49: Runtime prompt & tool schema compaction         │
│                                              │                  │ • #54: Auto-Harness self-improving scaffolding         │
│                                              │                  │ • #55: Specialized model qualification                 │
├──────────────────────────────────────────────┼──────────────────┼────────────────────────────────────────────────────────┤
│ ANX-SERVER: Linux Headless Deployment        │ #56 - #59        │ Linux daemon packaging, systemd, remote secrets.       │
├──────────────────────────────────────────────┼──────────────────┼────────────────────────────────────────────────────────┤
│ ANX-DAILY: Everyday Personal Tools           │ #60 - #63        │ Learning, email, and planning skills; privacy audits.  │
├──────────────────────────────────────────────┼──────────────────┼────────────────────────────────────────────────────────┤
│ ANX-RF: Research Forge Waves 2–6             │ #64 - #83        │ Multi-lane evidence scouts, falsification, ideation.   │
├──────────────────────────────────────────────┼──────────────────┼────────────────────────────────────────────────────────┤
│ Meta: Master Tracking Roadmap                │ #25              │ Overall ecosystem milestone tracker.                   │
└──────────────────────────────────────────────┴──────────────────┴────────────────────────────────────────────────────────┘
```

---

## 3. Phased Roadmap: From Current Access to Full Autonomous Control

```text
Phase 1: Merge PR #86 & Settle Git Worktree Collisions (Immediate)
   │
   ▼
Phase 2: Host OS Live Execution & Verification of Supervised Fixture
   │
   ▼
Phase 3: Tri-Environment Convergence (Antigravity Bridge + Cursor Hooks)
   │
   ▼
Phase 4: Complete ANX-6.0 Milestone (#31–#34 & Ceci Baseline #33)
   │
   ▼
Phase 5: Governed Interactive Steering (ANX-6.A & ANX-6.B)
   │
   ▼
Phase 6: Cost-Adaptive Routing & Self-Evolving Scaffolding (ANX-7 & 2026 Research)
   │
   ▼
Phase 7: Governed Full-Mission DAG Autonomy (Autonomous use-master)
```

---

### Phase 1: Merge PR #86 & Settle Worktrees (Immediate)
- **Goal:** Merge `codex/reliable-coder` into `main` so `task_contract.py`, `codex_doctor.py`, and `coder_v1.py` are natively present.
- **Git Worktree Resolution:**
  The branch `codex/reliable-coder` is checked out in `/Users/shurley/.codex/worktrees/codex-reliable-coder/AgentNexus`.
  To merge cleanly into `main` from `/Users/shurley/Documents/AgentNexus`:
  ```bash
  git merge origin/codex/reliable-coder --ff-only
  ```
- **Closes Issues:** [#26](https://github.com/ShaneHurley/AgentNexus/issues/26), [#27](https://github.com/ShaneHurley/AgentNexus/issues/27), [#28](https://github.com/ShaneHurley/AgentNexus/issues/28), [#29](https://github.com/ShaneHurley/AgentNexus/issues/29), [#30](https://github.com/ShaneHurley/AgentNexus/issues/30), [#84](https://github.com/ShaneHurley/AgentNexus/issues/84), [#85](https://github.com/ShaneHurley/AgentNexus/issues/85).

---

### Phase 2: Host OS Live Execution & Verification
- **Goal:** Confirm live ChatGPT CLI token settlement and container verification on the host machine.
- **Run Host Doctor Diagnostic:**
  ```bash
  .venv/bin/agent-nexus codex doctor --json
  ```
- **Execute Public Supervised Code Fixture (`clamp.py`)**:
  Follow [`docs/coder-v1.md`](file:///Users/shurley/Documents/AgentNexus/docs/coder-v1.md):
  ```bash
  # 1. Spawn isolated worktree
  git worktree add --detach ../coder-example HEAD

  # 2. Bind exact task contract
  .venv/bin/python tools/coder-fixtures/prepare_contract.py \
    --workspace ../coder-example/examples/coder-v1 \
    --request-file examples/coder-v1/request.txt \
    --allowed-path clamp.py --operation modify \
    --criterion "Values below lower return lower; other behavior is preserved" \
    --criterion "All five unchanged regression tests pass" \
    --verification-argv '["python","-m","unittest","discover","-s",".","-p","oracle_clamp.py"]' \
    --output .agentnexus/example-contract.json

  # 3. Create session & run live coder
  SESSION_ID=$(.venv/bin/agent-nexus new --identity operator --project ../coder-example/examples/coder-v1 | jq -r .session_id)
  .venv/bin/agent-nexus run --session "$SESSION_ID" --engine daily-coder \
    --request-file examples/coder-v1/request.txt --workspace ../coder-example/examples/coder-v1 \
    --live --provider codex_cli --execution-policy coder-v1 --approval-mode task \
    --task-contract .agentnexus/example-contract.json --token-limit 80000 --deadline-seconds 900
  ```
  *Acceptance Criteria:* Status completes with `COMPLETE`, isolated Docker test passes (5 tests), accounting records ChatGPT subscription usage with 0 cash spend.

---

### Phase 3: Tri-Environment Convergence
- **Goal:** Unify Antigravity and Cursor to dispatch `coder-v1` runs with matching arguments.
- **Antigravity Bridge Update:**
  Update [`implementing/antigravity/antigravity_bridge.py`](file:///Users/shurley/Documents/AgentNexus/implementing/antigravity/antigravity_bridge.py) to accept and forward:
  - `--provider codex_cli`
  - `--execution-policy coder-v1`
  - `--approval-mode task`
  - `--task-contract <path>`
- **Link Antigravity Skills:**
  ```bash
  mkdir -p ~/.gemini/antigravity/skills
  ln -sfn "$(pwd)/agents/shared/skills/shared/writing-improver" ~/.gemini/antigravity/skills/writing-improver
  ln -sfn "$(pwd)/agents/shared/skills/shared/claim-auditor" ~/.gemini/antigravity/skills/claim-auditor
  ```
- **Sync Cursor Projections:**
  Run `.venv/bin/python agents/ide/scripts/sync_ide_agents.py --check`.

---

### Phase 4: Complete Milestone ANX-6.0 (Issues #31 - #34)
- **Issue [#31](https://github.com/ShaneHurley/AgentNexus/issues/31) — Codex Research Investigation:**
  Port `TaskContract` and cryptographic receipts to `research-forge` with read-only provenance checking.
- **Issue [#32](https://github.com/ShaneHurley/AgentNexus/issues/32) — Paired Baseline Measurements:**
  Execute paired runs comparing unconstrained prompts against `coder-v1` bounded prompts; record token savings in `docs/evidence/`.
- **Issue [#33](https://github.com/ShaneHurley/AgentNexus/issues/33) — Approved Real Project Baseline (Ceci Game):**
  Execute the owner-approved Ceci game task in `/Users/shurley/.codex/worktrees/ceci-runner/AgentNexus` using `coder-v1` under the refreshed 500k token ceiling.
- **Issue [#34](https://github.com/ShaneHurley/AgentNexus/issues/34) — PR Templates & CI Checks:**
  Enforce `.github/PULL_REQUEST_TEMPLATE.md` with task contract hash verification in CI.

---

### Phase 5: Governed Interactive Steering (ANX-6.A & ANX-6.B: Issues #35 - #41)
- **Issue [#37](https://github.com/ShaneHurley/AgentNexus/issues/37) — Human Interactive Steering:**
  Implement interactive phase transition hooks:
  - `KEEP`: Proceed with autonomous plan.
  - `STEER`: Inject constraints or edit plan without restarting.
  - `STOP`: Immediate cancellation with token reservation settlement.
- **Issue [#36](https://github.com/ShaneHurley/AgentNexus/issues/36) — Cancellation Propagation:**
  Ensure cancelling an orchestrator terminates all active subprocesses and settles descendant reservations in SQLite.
- **Issue [#39](https://github.com/ShaneHurley/AgentNexus/issues/39) — Protected Instructions Across Compaction:**
  Ensure task contracts and safety constraints survive 5+ context compactions ([arXiv:2608.22752](https://arxiv.org/abs/2608.22752)).
- **Issue [#41](https://github.com/ShaneHurley/AgentNexus/issues/41) — Pooled Dashboard HTTP Server:**
  Implement `PooledHTTPServer` in [`gui/agent_dashboard/server.py`](file:///Users/shurley/Documents/AgentNexus/gui/agent_dashboard/server.py#L182) ([Task 3.2 in Implementation Guide](file:///Users/shurley/Documents/AgentNexus/docs/research/IMPLEMENTATION_TASKS_WITH_RESEARCH_LINKS.md#L213-L250)) to eliminate thread exhaustion.

---

### Phase 6: Cost-Adaptive Routing & Self-Evolving Scaffolding (ANX-7 & 2026 Research)
Implement the high-leverage research breakthroughs from [`docs/research/IMPLEMENTATION_TASKS_WITH_RESEARCH_LINKS.md`](file:///Users/shurley/Documents/AgentNexus/docs/research/IMPLEMENTATION_TASKS_WITH_RESEARCH_LINKS.md):
- **Dynamic Model-Tier Routing ([Task 1.1 / Issue #48](file:///Users/shurley/Documents/AgentNexus/docs/research/IMPLEMENTATION_TASKS_WITH_RESEARCH_LINKS.md#L27-L65)):**
  Implement task difficulty scoring (`0.0 - 1.0`) in [`model_resolver.py`](file:///Users/shurley/Documents/AgentNexus/agents/shared/agent-core/agent_core/model_resolver.py#L86-L150) and [`sizer.py`](file:///Users/shurley/Documents/AgentNexus/agents/coding/daily-coder-ecosystem/daily_coder/sizer.py). Simple tasks route to cheap models (Gemini Flash or local 7B); frontier models are reserved for complex tasks. ([Router-R1, arXiv:2506.09033](https://arxiv.org/abs/2506.09033); [CoBB, arXiv:2406.18695](https://arxiv.org/abs/2406.18695)).
- **Matryoshka Dual-Tier Escalation ([Task 1.2](file:///Users/shurley/Documents/AgentNexus/docs/research/IMPLEMENTATION_TASKS_WITH_RESEARCH_LINKS.md#L67-L102)):**
  Small model executes initial implementation and test run. If it fails, escalate *only* a compressed <1,500 token failure brief to Codex Sol ([arXiv:2410.20749](https://arxiv.org/abs/2410.20749)).
- **Runtime Tool Schema Compaction ([Task 2.1 / Issue #49](file:///Users/shurley/Documents/AgentNexus/docs/research/IMPLEMENTATION_TASKS_WITH_RESEARCH_LINKS.md#L125-L155)):**
  Strip parameter descriptions for runs with >16k tokens, reducing tool schema overhead by 40–65% ([arXiv:2605.22166](https://arxiv.org/abs/2605.22166)).
- **Auto-Harness Self-Improving Scaffolding ([Task 2.2 / Issue #54](file:///Users/shurley/Documents/AgentNexus/docs/research/IMPLEMENTATION_TASKS_WITH_RESEARCH_LINKS.md#L157-L195)):**
  Extract recurring failure patterns into SQLite `harness_evaluations` proposals (prompt adjustments only; executable code mutation is forbidden) ([arXiv:2606.01770](https://arxiv.org/abs/2606.01770)).
- **ReasoningBank Trajectory Caching ([Task 4.3](file:///Users/shurley/Documents/AgentNexus/docs/research/IMPLEMENTATION_TASKS_WITH_RESEARCH_LINKS.md#L282-L315)):**
  Cache verified problem-solution fingerprints in SQLite `reasoning_bank`. Repeat tasks query the cache and execute 1-shot demonstrations with zero reasoning search ([arXiv:2509.25140](https://arxiv.org/abs/2509.25140)).
- **Strict Scout Handoff Schemas ([Task 4.1](file:///Users/shurley/Documents/AgentNexus/docs/research/IMPLEMENTATION_TASKS_WITH_RESEARCH_LINKS.md#L245-L280)):**
  Author `lane-result-1.0.schema.json` to eliminate duck-typing coordination failures in research synthesis ([arXiv:2609.34017](https://arxiv.org/abs/2609.34017)).

---

### Phase 7: Governed Full-Mission DAG Autonomy (`use-master`)
- **Organizational Control Layer ([Task 3.1](file:///Users/shurley/Documents/AgentNexus/docs/research/IMPLEMENTATION_TASKS_WITH_RESEARCH_LINKS.md#L190-L211)):**
  In [`contracts.py#L40-L100`](file:///Users/shurley/Documents/AgentNexus/agents/shared/agent-core/agent_core/contracts.py#L40-L100), enforce workflow-phase authorization: file writes are strictly prohibited during `OBSERVE` and `PLAN` phases; mutations require a cryptographically hashed `ChangePlan` artifact.
- **Autonomous Execution Loop:**
  1. [`use-master`](file:///Users/shurley/Documents/AgentNexus/agents/ide/canonical/use-master.md) queries open GitHub issues (`https://github.com/ShaneHurley/AgentNexus/issues`).
  2. Sizer computes difficulty and prepares the `TaskContract`.
  3. Dispatcher spawns a dedicated worktree and executes `coder-v1`.
  4. Isolated Docker container verifies tests against immutable oracle.
  5. Independent model review confirms criteria.
  6. PR is automatically submitted with cryptographic receipts, trial accounting, and CI links.

---

## 4. Verification Commands

```bash
# 1. List worktrees to avoid collisions
git worktree list

# 2. Merge PR #86 into main (ff-only)
git merge origin/codex/reliable-coder --ff-only

# 3. Verify Codex CLI doctor diagnostic (run on host terminal)
.venv/bin/agent-nexus codex doctor --json

# 4. Verify canonical IDE agent projections match templates
.venv/bin/python agents/ide/scripts/sync_ide_agents.py --check

# 5. Run static syntax and import checks
.venv/bin/ruff check --select F821,F822,F823,E9 agents/shared/agent-core/agent_core gui/agent_dashboard

# 6. Execute offline Daily Coder unit tests (130 tests)
.venv/bin/python -m unittest discover -s agents/coding/daily-coder-ecosystem/tests -p "test_*.py"

# 7. Execute the public coder-v1 acceptance fixture (run on host terminal)
git worktree add --detach ../coder-example HEAD
.venv/bin/python tools/coder-fixtures/prepare_contract.py \
  --workspace ../coder-example/examples/coder-v1 \
  --request-file examples/coder-v1/request.txt \
  --allowed-path clamp.py --operation modify \
  --criterion "Values below lower return lower; other behavior is preserved" \
  --criterion "All five unchanged regression tests pass" \
  --verification-argv '["python","-m","unittest","discover","-s",".","-p","oracle_clamp.py"]' \
  --output .agentnexus/example-contract.json
```
