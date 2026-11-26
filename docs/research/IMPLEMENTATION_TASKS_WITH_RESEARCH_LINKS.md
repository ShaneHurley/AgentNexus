# AgentNexus Implementation Guide: Adaptive Routing, Scaffolding Evolution & Governance
## Task Playbook for Autonomous Engineering Agents & Lower-Tier Execution Models

> **Purpose:** Step-by-step instructions for implementing cost-adaptive model routing, self-improving harnesses, hardened policy enforcement, and frontier-grade execution quality. Each task contains **exact external research links** (arXiv / papers), **exact local codebase links**, architectural contracts, and verifiable acceptance tests.

---

## Architecture Context & The "Lower-Tier Model" Execution Doctrine

When executing these tasks with lower-tier models (e.g., 7B/8B open models, Claude 3.5 Haiku, Gemini Flash, GPT-4o-mini):
1. **Never guess schemas or semantics.** Follow the exact data contracts defined in each task.
2. **Never swallow errors.** Use Python stdlib type checking and fail closed.
3. **Always read the linked research paper section first** to understand *why* the constraint exists.
4. **Respect the local codebase paths.** In this repository, core runtime Python files are organized under:
   - `agent_core`: [`agents/shared/agent-core/agent_core/`](file:///Users/shurley/Documents/AgentNexus/agents/shared/agent-core/agent_core/)
   - `daily_coder`: [`agents/coding/daily-coder-ecosystem/daily_coder/`](file:///Users/shurley/Documents/AgentNexus/agents/coding/daily-coder-ecosystem/daily_coder/)
   - `research_forge`: [`agents/research/research-forge/src/research_forge/`](file:///Users/shurley/Documents/AgentNexus/agents/research/research-forge/src/research_forge/)
   - `gui`: [`gui/agent_dashboard/`](file:///Users/shurley/Documents/AgentNexus/gui/agent_dashboard/)
   - `ide_bridge`: [`agents/ide/bridge/ide_bridge/`](file:///Users/shurley/Documents/AgentNexus/agents/ide/bridge/ide_bridge/)

---

# Track 1: Automatic Cost-Adaptive Model Routing (Everyday Cheap + Frontier Escalation)

### Task 1.1: Reasoning-Based Dynamic Model-Tier Routing (Router-R1 / CoBB Pattern)
- **Goal:** Enable the orchestrator to automatically route simple tasks (formatting, boilerplate, shallow refactors) to low-cost small models while reserving expensive frontier models (Sonnet, Opus, o1/o3, Gemini Pro) only for high-complexity, cross-cutting tasks.
- **Primary Research to Read:**
  1. [Router-R1: Learning to Route by Reasoning (arXiv:2506.09033)](https://arxiv.org/abs/2506.09033) — Explains why reasoning *before* routing yields a 40–70% cost reduction without accuracy loss.
  2. [CoBB: Cost-Benefit Balancing for LLM Routing (arXiv:2406.18695)](https://arxiv.org/abs/2406.18695) — Mathematical formulation of expected value vs. token cost per invocation.
  3. [Agent-as-a-Router: Agentic Model Routing for Coding Tasks (arXiv:2606.22902)](https://arxiv.org/abs/2606.22902) — Task-feature extraction for coding tasks.
  4. [Difficulty-Aware Agentic Orchestration (arXiv:2509.11079)](https://arxiv.org/abs/2509.11079) — Multi-agent workflow sizing and tier allocation.
- **Target Codebase Files:**
  - [`agents/shared/agent-core/agent_core/model_resolver.py`](file:///Users/shurley/Documents/AgentNexus/agents/shared/agent-core/agent_core/model_resolver.py#L86-L150)
  - [`agents/coding/daily-coder-ecosystem/daily_coder/sizer.py`](file:///Users/shurley/Documents/AgentNexus/agents/coding/daily-coder-ecosystem/daily_coder/sizer.py)
  - [`agents/coding/daily-coder-ecosystem/daily_coder/router.py`](file:///Users/shurley/Documents/AgentNexus/agents/coding/daily-coder-ecosystem/daily_coder/router.py)
- **Step-by-Step Implementation Instructions:**
  1. In [`model_resolver.py`](file:///Users/shurley/Documents/AgentNexus/agents/shared/agent-core/agent_core/model_resolver.py#L86), inspect the `explain()` method. Currently, candidate selection checks static attributes (`risk`, `privacy`, `features`, `deadline_ms`).
  2. Add a `task_difficulty_score` (float in `[0.0, 1.0]`) to the requirements dictionary:
     - `0.0 - 0.3`: Trivial/Contained (e.g., single file edit, docstring, unit test stub). Allowed tiers: `cheap` (7B/8B or Haiku/Flash tier).
     - `0.3 - 0.7`: Medium (multi-function refactor, interface implementation). Allowed tiers: `standard` (Sonnet 3.5, GPT-4o).
     - `0.7 - 1.0`: Hard/Architectural (schema change, DAG design, protocol migration). Allowed tiers: `frontier` (o1, Opus, Gemini 2.0 Pro).
  3. In [`daily_coder/sizer.py`](file:///Users/shurley/Documents/AgentNexus/agents/coding/daily-coder-ecosystem/daily_coder/sizer.py), update the sizing heuristic to emit a structured `RoutingAssessment`:
     ```json
     {
       "difficulty_score": 0.25,
       "complexity_signals": ["single_file", "no_db_migration", "deterministic_test"],
       "recommended_tier": "cheap",
       "max_cost_usd_budget": 0.05
     }
     ```
  4. Enforce CoBB cost-benefit optimization: calculate `expected_cost = input_tokens * p_in + output_tokens * p_out`. If `expected_cost > max_cost_usd_budget`, filter out high-tier models unless explicitly tagged `user_override`.
- **Acceptance Criteria & Tests:**
  - Unit test in `tests/`: A single-file documentation request evaluates to `difficulty_score < 0.3` and resolves to the `cheap` tier.
  - Sizing benchmarks prove zero frontier calls for `TRIVIAL` and `CONTAINED` profiles.

---

### Task 1.2: Dual-Tier Guiding & Small-Model Escalation (Matryoshka Pilot / Advisor Pattern)
- **Goal:** Use a fast, inexpensive model to draft plans and initial tool calls; escalate to the expensive frontier model *only* if the small model fails, gets stuck, or requests advice.
- **Primary Research to Read:**
  1. [Matryoshka Pilot: Small Model Guides Large (arXiv:2410.20749)](https://arxiv.org/abs/2410.20749) — Architecture for small model guiding large model execution.
  2. [Advisor Models: Small Models Advise Large Models (arXiv:2510.02453)](https://arxiv.org/abs/2510.02453) — Inverted verification: small model acts as a cheap runtime critic on large model proposals.
  3. [Can Small Agents Collaborate to Beat a Single Large Language Model? (arXiv:2601.11327)](https://arxiv.org/abs/2601.11327) — Collaboration bounds and failure modes of small agent clusters.
  4. [Better Harnesses, Smaller Models: Building 90% Cheaper Agents (arXiv:2607.08938)](https://arxiv.org/abs/2607.08938) — Harness adaptation allowing small models to match frontier models.
- **Target Codebase Files:**
  - [`agents/coding/daily-coder-ecosystem/daily_coder/orchestrator.py`](file:///Users/shurley/Documents/AgentNexus/agents/coding/daily-coder-ecosystem/daily_coder/orchestrator.py)
  - [`agents/shared/agent-core/agent_core/routing_runtime.py`](file:///Users/shurley/Documents/AgentNexus/agents/shared/agent-core/agent_core/routing_runtime.py#L90-L130)
  - [`docs/research/GAP_AND_COST_PLAN.md`](file:///Users/shurley/Documents/AgentNexus/docs/research/GAP_AND_COST_PLAN.md#L68)
- **Step-by-Step Implementation Instructions:**
  1. Read Section 3.2 ("Cost Doctrine") in [`GAP_AND_COST_PLAN.md`](file:///Users/shurley/Documents/AgentNexus/docs/research/GAP_AND_COST_PLAN.md#L33): *"Frontier: at most one call per run, only via `authorize_frontier()`, only with a compressed decision brief — never the weak-model transcript."*
  2. In [`daily_coder/orchestrator.py`](file:///Users/shurley/Documents/AgentNexus/agents/coding/daily-coder-ecosystem/daily_coder/orchestrator.py), implement the `MatryoshkaEscalator` class:
     - Stage 1 (`cheap` model): Run code generation and local test execution.
     - Validation Gate: Run automated tests (`tests.run` tool).
     - If tests pass: Return complete result (Cost: < $0.02).
     - If tests fail after 1 repair attempt: Extract the failure signature (error trace + diff, max 1,500 tokens).
     - Stage 2 (`frontier` model): Send *only* the compressed failure brief to the frontier model for resolution.
  3. Never forward accumulating transcripts. Discard intermediate reasoning deltas between tiers to prevent "the handoff tax" ([arXiv:2608.24358](https://arxiv.org/abs/2608.24358)).
- **Acceptance Criteria & Tests:**
  - Verify that successful runs invoke zero frontier calls.
  - Verify that escalated runs forward only the failure brief (< 2,000 tokens) and record a single frontier invocation in the accounting ledger.

---

### Task 1.3: Eliminate Unscoped `'unknown'` Model Passthrough
- **Goal:** Fix the security bypass in `SupervisedProvider` where model checks are silently ignored if the caller passes `'unknown'`.
- **Primary Research to Read:**
  1. [Organizational Control Layer: Governance Infrastructure at the Execution Boundary (arXiv:2606.04306)](https://arxiv.org/abs/2606.04306) — Fail-closed model identity contracts at execution boundaries.
  2. [Dynamic Capability Scoping for Enterprise AI Agents (arXiv:2607.22445)](https://arxiv.org/abs/2607.22445) — Deterministic credential and provider binding.
- **Target Codebase Files:**
  - [`agents/shared/agent-core/agent_core/routing_runtime.py`](file:///Users/shurley/Documents/AgentNexus/agents/shared/agent-core/agent_core/routing_runtime.py#L110-L125)
- **Step-by-Step Implementation Instructions:**
  1. Open [`routing_runtime.py`](file:///Users/shurley/Documents/AgentNexus/agents/shared/agent-core/agent_core/routing_runtime.py#L118).
  2. Locate the existing line:
     ```python
     if request.model not in {'unknown', model['model']}:
         raise ContractDenied('native model differs from reviewed selection')
     ```
  3. Replace with strict environment-gated enforcement:
     ```python
     is_test_env = os.environ.get("AGENT_NEXUS_TESTING", "").lower() in ("1", "true")
     if request.model == "unknown":
         if not is_test_env:
             raise ContractDenied("unresolved 'unknown' model prohibited in production runtime")
     elif request.model != model["model"]:
         raise ContractDenied(f"requested model '{request.model}' differs from reviewed catalog model '{model['model']}'")
     ```
  4. Apply the identical check on the response model verification (line ~124).
- **Acceptance Criteria & Tests:**
  - Test with `request.model = 'unknown'` and `AGENT_NEXUS_TESTING=""`: raises `ContractDenied`.
  - Test with `AGENT_NEXUS_TESTING="true"`: allows mock testing without breaking test suites.

---

# Track 2: Automatically Adaptive Agent Harness (Self-Improving Scaffolding)

### Task 2.1: Runtime Scaffolding Adaptation for Deterministic Agents
- **Goal:** Allow the harness to adapt prompt scaffolding, tool instruction verbosity, and schema parameters dynamically based on observed task signals, cutting token consumption by 50–90%.
- **Primary Research to Read:**
  1. [Adapting the Interface, Not the Model: Runtime Harness Adaptation (arXiv:2605.22166)](https://arxiv.org/abs/2605.22166) — Adapts interfaces, prompt lengths, and tool schemas without model retraining.
  2. [AutoDesign: Meta-Harness Optimization for Long-Horizon Agentic Design (arXiv:2608.13560)](https://arxiv.org/abs/2608.13560) — Meta-harness optimization on complex tasks.
  3. [Externalization in LLM Agents: A Unified Review (arXiv:2604.08224)](https://arxiv.org/abs/2604.08224) — Unifying memory, skills, and harness engineering as externalized state.
- **Target Codebase Files:**
  - [`agents/shared/agent-core/agent_core/providers/http.py`](file:///Users/shurley/Documents/AgentNexus/agents/shared/agent-core/agent_core/providers/http.py#L200-L240)
  - [`agents/coding/daily-coder-ecosystem/daily_coder/tool_schemas.py`](file:///Users/shurley/Documents/AgentNexus/agents/coding/daily-coder-ecosystem/daily_coder/tool_schemas.py#L35-L45)
- **Step-by-Step Implementation Instructions:**
  1. Inspect `json_instruction()` and `json_instruction_compact()` in [`http.py`](file:///Users/shurley/Documents/AgentNexus/agents/shared/agent-core/agent_core/providers/http.py#L220).
  2. Implement an adaptive schema filter in [`tool_schemas.py`](file:///Users/shurley/Documents/AgentNexus/agents/coding/daily-coder-ecosystem/daily_coder/tool_schemas.py):
     - For tasks with context length > 16k tokens, invoke `compact_tool_definitions()`.
     - Strip parameter descriptions down to essentials (names + types), cutting tool schema overhead by up to 65%.
     - For roles that do not perform file writes, strip write-related tool definitions (`filesystem.write`, `patch.apply`) from the system prompt completely to prevent distraction and token bloat.
  3. Add runtime caching for recurring prefix prompts using exact string formatting so providers with prompt caching (Anthropic, Gemini, OpenAI) get cache hits.
- **Acceptance Criteria & Tests:**
  - Benchmark token reduction: System prompt tokens decrease by >= 40% when `compact_tool_definitions()` is active.
  - Zero schema parse failures on standard JSON return schemas.

---

### Task 2.2: Continuous Self-Improvement Loop on Open-Ended Task Streams
- **Goal:** Enable the agent harness to log execution bottlenecks, extract recurring failure patterns, and propose incremental prompt/harness improvements without breaking system invariants.
- **Primary Research to Read:**
  1. [Adaptive Auto-Harness: Sustained Self-Improvement for Agentic System Deployment (arXiv:2606.01770)](https://arxiv.org/abs/2606.01770) — Sustained self-improvement loop across open-ended task streams.
  2. [Harness Handbook: Making Evolving Agent Harnesses Readable, Navigable, and Editable (arXiv:2607.13285)](https://arxiv.org/abs/2607.13285) — Human-readable audit trail for evolving harnesses.
  3. [Harness Updating Is Not Harness Benefit: Disentangling Evolution Capabilities (arXiv:2605.30621)](https://arxiv.org/abs/2605.30621) — Quantifying genuine harness improvement vs. regression noise.
  4. [Your Agent May Misevolve: Emergent Risks in Self-Evolving LLM Agents (arXiv:2509.26354)](https://arxiv.org/abs/2509.26354) — Safe boundaries for self-evolution.
- **Target Codebase Files:**
  - [`agents/research/research-forge/src/research_forge/wave6/proposals/schema.py`](file:///Users/shurley/Documents/AgentNexus/agents/research/research-forge/src/research_forge/wave6/proposals/schema.py#L30-L75)
  - [`agents/shared/agent-core/agent_core/sessions.py`](file:///Users/shurley/Documents/AgentNexus/agents/shared/agent-core/agent_core/sessions.py#L90-L120)
- **Step-by-Step Implementation Instructions:**
  1. Use the existing schema in [`research_forge/.../proposals/schema.py`](file:///Users/shurley/Documents/AgentNexus/agents/research/research-forge/src/research_forge/wave6/proposals/schema.py#L30), specifically the `ImprovementProposal` dataclass.
  2. In `SessionStore` ([`sessions.py`](file:///Users/shurley/Documents/AgentNexus/agents/shared/agent-core/agent_core/sessions.py)), create an `evaluations` table:
     ```sql
     CREATE TABLE IF NOT EXISTS harness_evaluations (
         eval_id TEXT PRIMARY KEY,
         run_id TEXT NOT NULL REFERENCES runs(run_id),
         component TEXT NOT NULL,
         proposal_json TEXT NOT NULL,
         status TEXT NOT NULL DEFAULT 'PROPOSED', -- PROPOSED, SHADOW, ACCEPTED, REJECTED
         created REAL NOT NULL
     );
     ```
  3. When an agent experiences an execution repair (>1 attempt), trigger the background diagnostician to generate an `ImprovementProposal`.
  4. **Strict Safety Invariant:** Harness proposals must NEVER mutate executable Python code directly. They can only emit proposed updates to steering markdown files or prompt instructions.
  5. Require a two-phase shadow gate: a proposal is tested on replay benchmarks before human review.
- **Acceptance Criteria & Tests:**
  - A synthetic failed run generates an `ImprovementProposal` matching `ImprovementProposal.validate() == []`.
  - The proposal cannot modify system files outside the designated proposal directory.

---

### Task 2.3: Symbolic Prompt & Skill Evolution
- **Goal:** Refine agent prompts using structured feedback without manual prompt engineering.
- **Primary Research to Read:**
  1. [Symbolic Learning Enables Self-Evolving Agents (arXiv:2406.18532)](https://arxiv.org/abs/2406.18532) — Backpropagation-style feedback on symbolic prompt weights.
  2. [SkillAdam: Stable and Efficient Skill Evolution for Agents (arXiv:2609.08944)](https://arxiv.org/abs/2609.08944) — Stable skill consolidation and updates.
  3. [Who Maintains Agent Skills? Longitudinal Study of Human-Governed Skill Maintenance (arXiv:2609.05677)](https://arxiv.org/abs/2609.05677) — Human-in-the-loop governance for skill evolution.
- **Target Codebase Files:**
  - [`agents/shared/skills/`](file:///Users/shurley/Documents/AgentNexus/agents/shared/skills/)
  - [`tests/toolkit/test_toolkit.py`](file:///Users/shurley/Documents/AgentNexus/tests/toolkit/test_toolkit.py)
- **Step-by-Step Implementation Instructions:**
  1. Implement a skill patch format in `agents/shared/skills/` that represents changes as unified diffs against existing `SKILL.md` documents.
  2. Run the `writing-lint` utility ([`writing_lint.py`](file:///Users/shurley/Documents/AgentNexus/agents/shared/agent-core/agent_core/writing_lint.py)) against any proposed skill document to ensure formatting and style compliance.
  3. Skill patches must pass human confirmation via `personal-store` before becoming active.
- **Acceptance Criteria & Tests:**
  - Skill modifications maintain schema compliance with `SKILL.md` frontmatter rules.

---

# Track 3: Governance, Policy Enforcement & Security Hardening (PolicyGateway)

### Task 3.1: Organizational Control Layer & Workflow Guidance (PolicyGateway Upgrade)
- **Goal:** Upgrade action-level permission checking to complete workflow-level policy guidance.
- **Primary Research to Read:**
  1. [Organizational Control Layer: Governance Infrastructure at the Execution Boundary (arXiv:2606.04306)](https://arxiv.org/abs/2606.04306) — Structural policy enforcement at the tool execution boundary.
  2. [PolicyGuide: From Guarding One Action to Guiding the Whole Workflow (arXiv:2608.19861)](https://arxiv.org/abs/2608.19861) — Workflow-level proactive policy steering.
  3. [Towards Enforcing Company Policy Adherence in Agentic Workflows (arXiv:2507.16459)](https://arxiv.org/abs/2507.16459) — Production policy adherence verification.
  4. [Dynamic Capability Scoping for Enterprise AI Agents (arXiv:2607.22445)](https://arxiv.org/abs/2607.22445) — Principle of least privilege for agent capability scopes.
- **Target Codebase Files:**
  - [`agents/shared/agent-core/agent_core/contracts.py`](file:///Users/shurley/Documents/AgentNexus/agents/shared/agent-core/agent_core/contracts.py#L40-L100)
  - [`.cursor/hooks/enforce-agent-authority.py`](file:///Users/shurley/Documents/AgentNexus/.cursor/hooks/enforce-agent-authority.py)
  - [`agents/ide/canonical/use-master.md`](file:///Users/shurley/Documents/AgentNexus/agents/ide/canonical/use-master.md)
- **Step-by-Step Implementation Instructions:**
  1. In [`contracts.py`](file:///Users/shurley/Documents/AgentNexus/agents/shared/agent-core/agent_core/contracts.py#L40), inspect `EffectiveGrant.evaluate()`. It requires all 6 grant layers: `("user", "role", "profile", "parent", "runtime", "approval")`.
  2. Upgrade `EffectiveGrant.authorize()` to support **workflow-phase validation**:
     - Certain capabilities (e.g., `filesystem.write`, `patch.apply`) are strictly prohibited during the `OBSERVE` and `PLAN` phases.
     - A role cannot execute writes until a formal `ChangePlan` artifact has been checkpointed in SQLite with an approval hash.
  3. Wire [`enforce-agent-authority.py`](file:///Users/shurley/Documents/AgentNexus/.cursor/hooks/enforce-agent-authority.py) to fail closed if a subagent attempts direct tool invocations outside its assigned authority class.
- **Acceptance Criteria & Tests:**
  - Test attempting a `filesystem.write` tool call during planning phase: raises `ContractDenied("action prohibited in current workflow phase")`.
  - Readonly subagent attempting code mutation fails closed with exit code 2.

---

### Task 3.2: HTTP Dashboard Thread Pool & DOS Prevention
- **Goal:** Fix the critical unbounded thread vulnerability in `ThreadingHTTPServer`.
- **Primary Research to Read:**
  1. [Why Do Multi-Agent LLM Systems Fail? (MAST Taxonomy, arXiv:2503.13657)](https://arxiv.org/abs/2503.13657) — Resource exhaustion and cascading failure analysis.
  2. Python standard library `socketserver` & `concurrent.futures` concurrency design.
- **Target Codebase Files:**
  - [`gui/agent_dashboard/server.py`](file:///Users/shurley/Documents/AgentNexus/gui/agent_dashboard/server.py#L170-L200)
- **Step-by-Step Implementation Instructions:**
  1. Open [`server.py`](file:///Users/shurley/Documents/AgentNexus/gui/agent_dashboard/server.py#L182).
  2. Replace `ThreadingHTTPServer` with a custom pooled server:
     ```python
     from concurrent.futures import ThreadPoolExecutor
     from http.server import HTTPServer

     class PooledHTTPServer(HTTPServer):
         def __init__(self, server_address, RequestHandlerClass, max_workers=16):
             super().__init__(server_address, RequestHandlerClass)
             self.executor = ThreadPoolExecutor(max_workers=max_workers, thread_name_prefix="dashboard-worker")

         def process_request(self, request, client_address):
             self.executor.submit(self.__process_request_thread, request, client_address)

         def __process_request_thread(self, request, client_address):
             try:
                 self.finish_request(request, client_address)
             except Exception:
                 self.handle_error(request, client_address)
             finally:
                 self.shutdown_request(request)

         def server_close(self):
             super().server_close()
             self.executor.shutdown(wait=False)
     ```
  3. Cap `max_workers=16` by default, configurable via environment variable `AGENT_DASHBOARD_MAX_WORKERS`.
- **Acceptance Criteria & Tests:**
  - Stress test sending 50 concurrent requests: server accepts up to 16 concurrently and queues remainder without throwing `RuntimeError: can't start new thread`.

---

### Task 3.3: Workspace Jail Hardening (File Descriptor Safety)
- **Goal:** Eliminate TOCTOU race conditions and symlink traversal bugs in the GUI filesystem sandbox.
- **Primary Research to Read:**
  1. POSIX openat(2) and O_NOFOLLOW file descriptor security patterns.
  2. Reference implementation in [`agents/shared/agent-core/agent_core/isolation.py`](file:///Users/shurley/Documents/AgentNexus/agents/shared/agent-core/agent_core/isolation.py#L20-L40).
- **Target Codebase Files:**
  - [`gui/agent_dashboard/workspace_jail.py`](file:///Users/shurley/Documents/AgentNexus/gui/agent_dashboard/workspace_jail.py#L70-L94)
- **Step-by-Step Implementation Instructions:**
  1. Open [`workspace_jail.py`](file:///Users/shurley/Documents/AgentNexus/gui/agent_dashboard/workspace_jail.py).
  2. Rewrite `read_file()` to avoid sequential `stat()` and `read()` calls:
     ```python
     import os, stat

     def read_file(root: Path, rel_path: str) -> dict[str, Any]:
         target = resolve_in_root(root, rel_path)
         # Open directly with O_NOFOLLOW to avoid symlink races
         fd = os.open(target, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
         try:
             st = os.fstat(fd)
             if not stat.S_ISREG(st.st_mode):
                 raise ValueError("not a regular file")
             if st.st_size > MAX_FILE_BYTES:
                 raise ValueError("file exceeds 1 MiB limit")
             with open(fd, "rb", closefd=False) as f:
                 raw = f.read()
             return {
                 "path": rel_path,
                 "size": st.st_size,
                 "mtime": st.st_mtime,
                 "content": raw.decode("utf-8", errors="replace"),
             }
         finally:
             os.close(fd)
     ```
- **Acceptance Criteria & Tests:**
  - Attempting to read a file that is a symlink pointing outside `root` raises an error before reading any bytes.
  - Large files (> 1 MiB) are rejected at the `fstat` step without reading the payload into memory.

---

# Track 4: Research & Coding Agent Quality (Frontier-Grade Execution)

### Task 4.1: Explicit Contract Schemas for Scout Handoffs (Eliminate Duck Typing)
- **Goal:** Implement strict JSON Schema validation for all research scouts and lane results.
- **Primary Research to Read:**
  1. [Coordination Failure Under Partial Knowledge in Code Agents (arXiv:2603.24284)](https://arxiv.org/abs/2603.24284) — Shows 25–39pp drop in multi-agent accuracy from underspecified handoff schemas.
  2. [ECM Contracts: Contract Checking for Multi-Agent Systems (arXiv:2604.13097)](https://arxiv.org/abs/2604.13097) — Predicting 56–72% of agent composition failures via schema checks.
  3. [Maat: Runtime Governance for Multi-Agent Handoffs (arXiv:2609.34017)](https://arxiv.org/abs/2609.34017) — Deterministic, LLM-free contract validation for agent-to-agent transitions.
  4. [Detecting Silent Failures in Multi-Agentic AI Trajectories (arXiv:2511.04032)](https://arxiv.org/abs/2511.04032) — Preventing cascading corruption from missing handoff attributes.
- **Target Codebase Files:**
  - Create: `agents/ide/contracts/lane-result-1.0.schema.json`
  - [`agents/ide/canonical/evidence-integrator.md`](file:///Users/shurley/Documents/AgentNexus/agents/ide/canonical/evidence-integrator.md)
  - [`agents/ide/contracts/subagent-contracts.md`](file:///Users/shurley/Documents/AgentNexus/agents/ide/contracts/subagent-contracts.md#L45-L70)
- **Step-by-Step Implementation Instructions:**
  1. Create `agents/ide/contracts/lane-result-1.0.schema.json`:
     ```json
     {
       "$schema": "https://json-schema.org/draft/2020-12/schema",
       "title": "LaneResult",
       "type": "object",
       "required": [
         "schema_version",
         "task_id",
         "lane",
         "status",
         "question",
         "sources",
         "evidence",
         "claims",
         "termination_reason"
       ],
       "properties": {
         "schema_version": {"const": "lane-result/1.0"},
         "task_id": {"type": "string"},
         "lane": {"type": "string"},
         "status": {"enum": ["COMPLETE", "PARTIAL", "NOT_APPLICABLE", "BLOCKED"]},
         "question": {"type": "string"},
         "sources": {"type": "array"},
         "evidence": {"type": "array"},
         "claims": {"type": "array"},
         "examples": {"type": "array"},
         "contradictions": {"type": "array"},
         "gaps": {"type": "array"},
         "unprocessed_items": {"type": "array"},
         "limitations": {"type": "array"},
         "termination_reason": {"type": "string"}
       },
       "additionalProperties": false
     }
     ```
  2. In `evidence-integrator` ([`evidence-integrator.md`](file:///Users/shurley/Documents/AgentNexus/agents/ide/canonical/evidence-integrator.md)), add an explicit validation step before claim extraction:
     - Run `jsonschema.validate(lane_output, LANE_RESULT_SCHEMA)`.
     - If validation fails, mark the lane as `BLOCKED` with schema validation error details; never silently extract partial keys via duck typing.
- **Acceptance Criteria & Tests:**
  - A malformed scout output missing `schema_version` or `claims` is rejected immediately.
  - Validated scout outputs merge deterministically into the `research-draft/1.0` document.

---

### Task 4.2: Structured Trajectory Debugging & Failure Attribution
- **Goal:** Give the `failure-diagnostician` role the ability to pinpoint root causes from execution event traces.
- **Primary Research to Read:**
  1. [AGENTRX: Diagnosing AI Agent Failures from Execution Trajectories (arXiv:2602.02475)](https://arxiv.org/abs/2602.02475) — Execution trajectory diagnosis and error localization.
  2. [Automata from Agent Traces: Failure and Next-Step Prediction (arXiv:2608.23670)](https://arxiv.org/abs/2608.23670) — Automata-based trajectory error prediction.
  3. [SHIELDA: Structured Handling of Exceptions in LLM-Driven Workflows (arXiv:2508.07935)](https://arxiv.org/abs/2508.07935) — Structured exception handling in tool execution.
  4. [Rethinking Autonomy: Preventing Failures in AI-Driven Software Engineering (arXiv:2508.11824)](https://arxiv.org/abs/2508.11824) — Taxonomy of autonomous coding failures.
- **Target Codebase Files:**
  - [`agents/ide/canonical/failure-diagnostician.md`](file:///Users/shurley/Documents/AgentNexus/agents/ide/canonical/failure-diagnostician.md)
  - [`agents/shared/agent-core/agent_core/sessions.py`](file:///Users/shurley/Documents/AgentNexus/agents/shared/agent-core/agent_core/sessions.py#L210-L240)
- **Step-by-Step Implementation Instructions:**
  1. In [`sessions.py`](file:///Users/shurley/Documents/AgentNexus/agents/shared/agent-core/agent_core/sessions.py#L210), create a helper method `SessionStore.trajectory_summary(run_id)` that formats SQLite event rows into a compact chronology:
     ```text
     STEP 1 [call_reserved]: tokens=2500 usd=0.015
     STEP 2 [tool_exec]: filesystem.search query="Router-R1" -> 3 matches
     STEP 3 [tool_exec]: filesystem.write path="router.py" -> ContractDenied: write during plan phase
     ```
  2. Update [`failure-diagnostician.md`](file:///Users/shurley/Documents/AgentNexus/agents/ide/canonical/failure-diagnostician.md) to ingest this structured trajectory.
  3. Classify failures into the AGENTRX failure categories: `SPECIFICATION_AMBIGUITY`, `TOOL_SYNTAX_ERROR`, `POLICY_GATEWAY_DENIED`, `BUDGET_EXHAUSTION`, `UNRESOLVED_DRIFT`.
- **Acceptance Criteria & Tests:**
  - Unit test verifies `SessionStore.trajectory_summary()` produces formatted trace output for any recorded run.
  - Diagnostician accurately tags a `ContractDenied` event without hallucinating external factors.

---

### Task 4.3: Reasoning Bank & Trajectory Memory Cache
- **Goal:** Cache successful multi-hop reasoning chains so similar future tasks do not re-run expensive LLM search passes.
- **Primary Research to Read:**
  1. [ReasoningBank: Scaling Agent Self-Evolving with Reasoning Memory (arXiv:2509.25140)](https://arxiv.org/abs/2509.25140) — Trajectory memory retrieval for reasoning tasks.
  2. [MemGen: Weaving Generative Latent Memory for Self-Evolving Agents (arXiv:2509.24704)](https://arxiv.org/abs/2509.24704) — Generative memory across task runs.
  3. [Mem-α: Memory that Learns to Retrieve (arXiv:2509.25911)](https://arxiv.org/abs/2509.25911) — Compact 4B model learning to retrieve past solutions.
  4. [The Compaction Cliff in Long-Running AI Agent Memory (arXiv:2608.22752)](https://arxiv.org/abs/2608.22752) — Avoiding semantic degradation during context compaction.
- **Target Codebase Files:**
  - [`agents/shared/agent-core/agent_core/sessions.py`](file:///Users/shurley/Documents/AgentNexus/agents/shared/agent-core/agent_core/sessions.py#L170-L200)
  - [`agents/research/research-forge/src/research_forge/registries/evidence.py`](file:///Users/shurley/Documents/AgentNexus/agents/research/research-forge/src/research_forge/registries/evidence.py)
- **Step-by-Step Implementation Instructions:**
  1. In `sessions.sqlite`, add a table `reasoning_bank`:
     ```sql
     CREATE TABLE IF NOT EXISTS reasoning_bank (
         entry_id TEXT PRIMARY KEY,
         task_fingerprint TEXT NOT NULL,
         summary TEXT NOT NULL,
         solution_artifact TEXT NOT NULL,
         tokens_spent INTEGER NOT NULL,
         verified INTEGER NOT NULL DEFAULT 1,
         created REAL NOT NULL
     );
     CREATE INDEX IF NOT EXISTS idx_rb_fingerprint ON reasoning_bank(task_fingerprint);
     ```
  2. When a coding or research run finishes with status `COMPLETE` and passes test verification, compute a task fingerprint (normalized token shingles of problem description).
  3. On new task intake, query `reasoning_bank` for matching fingerprints. If a verified solution exists, provide it as a 1-shot demonstration in the prompt to allow a cheap 7B/8B model to execute it without reasoning search.
- **Acceptance Criteria & Tests:**
  - Second execution of an identical refactor task consumes >= 70% fewer tokens by utilizing the cached reasoning trajectory.

---

## Task Verification & Regression Matrix

To verify that an implementation preserves system integrity, run the existing offline test suites:

```bash
# 1. Source correctness check
uv run --locked ruff check --select F821,F822,F823,E9 agents/shared/agent-core/agent_core gui/agent_dashboard

# 2. Canonical agent projection sync check
uv run --locked python agents/ide/scripts/sync_ide_agents.py --check

# 3. Security & Dashboard Test Suite
uv run --locked pytest gui/tests/test_anx0_security.py gui/tests/test_security_g9.py gui/tests/test_smoke.py

# 4. Personal Skills & Contract Parity Test Suite
uv run --locked pytest tests/
```
