# New Papers — AgentNexus Improvement Sweep
*Generated: 2026-10-13. Sources: masamasa59/ai-agent-papers (Aug–Sep 2026 badges), pat-jj/Awesome-Adaptation-of-Agentic-AI.*
*Filter: papers NOT already in REFERENCES.md; directly relevant to top-end quality AND cheap everyday routing; 1–7 best per topic.*

---

## Relevance legend
| Tag | Means |
|-----|-------|
| 🏆 TOP-END | Raises quality ceiling — better planning, stronger review, smarter orchestration |
| 💰 COST | Enables cheap routing — smaller models, adaptive harnesses, token savings |
| 🔄 ADAPTIVE | Auto-adaptability — self-improving harness, governed self-evolution |
| 🛡️ SAFE | Audit, governance, least-privilege enforcement |

---

## 1. Automatically Adaptive Harnesses (cost-aware self-improvement)
> *The core gap: the current harness is hand-coded. These papers show how to make it auto-evolve while staying cheap and safe.*

| # | Paper | arXiv | Tags | Why it matters for AgentNexus |
|---|-------|-------|------|-------------------------------|
| H1 | **Better Harnesses, Smaller Models: Building 90% Cheaper Agents via Automated Harness Adaptation** | [2607.08938](https://arxiv.org/abs/2607.08938) | 💰🔄 | **Direct hit.** Automated harness adaptation lets a weak model do strong-model work by improving the scaffold instead of the model. The 90% cost claim maps directly onto the cheap-everyday-use goal. |
| H2 | **Adapting the Interface, Not the Model: Runtime Harness Adaptation for Deterministic LLM Agents** | [2605.22166](https://arxiv.org/abs/2605.22166) | 💰🔄 | Runtime adaptation without retraining — adapts prompts, tool interfaces, and context filters based on task signal. Complementary to the existing token-experiments config. |
| H3 | **Adaptive Auto-Harness: Sustained Self-Improvement for Agentic System Deployment on Open-Ended Task Streams** | [2606.01770](https://arxiv.org/abs/2606.01770) | 🔄🏆 | Describes a harness that keeps improving across task streams without human intervention — the "automatically adaptable" goal stated in the request. |
| H4 | **AutoDesign: Meta-Harness Optimization for Long-Horizon Agentic Design** (already R01 in library) | — | — | *(already present — skip)* |
| H5 | **Externalization in LLM Agents: A Unified Review of Memory, Skills, Protocols and Harness Engineering** | [2604.08224](https://arxiv.org/abs/2604.08224) | 🏆💰 | Survey that unifies memory, skills, and harness as *externalized components* — exactly the architecture AgentNexus already uses. Read to verify your design against the field's state of the art. |
| H6 | **Harness Handbook: Making Evolving Agent Harnesses Readable, Navigable, and Editable** | [2607.13285](https://arxiv.org/abs/2607.13285) | 🔄🛡️ | Governance of a self-evolving harness: human-readable audit trail for changes. Pairs with `learn-from-sage`. |
| H7 | **Harness Updating Is Not Harness Benefit: Disentangling Evolution Capabilities in Self-Evolving LLM Agents** | [2605.30621](https://arxiv.org/abs/2605.30621) | 🔄💰 | Measures when harness updates actually help vs. add noise. Critical before adding self-improvement loops to AgentNexus. |

---

## 2. Cost-Adaptive Model Routing
> *The second stated goal: automatically use cheaper models for easier tasks, expensive models only when needed.*

| # | Paper | arXiv | Tags | Why it matters for AgentNexus |
|---|-------|-------|------|-------------------------------|
| R1 | **Agent-as-a-Router: Agentic Model Routing for Coding Tasks** (already K02 in library) | — | — | *(already present — skip)* |
| R2 | **Router-R1: Learning to Route by Reasoning** | [2506.09033](https://arxiv.org/abs/2506.09033) | 💰🔄 | RL-trained router that reasons *before* routing — learns which model tier fits each task type. Would replace heuristic model-tier selection in `agent.json` / `model.json`. |
| R3 | **Difficulty-Aware Agentic Orchestration for Query-Specific Multi-Agent Workflows** (already A08 in library) | — | — | *(already present — skip)* |
| R4 | **Matryoshka Pilot: Small Model Guides Large** | [2410.20749](https://arxiv.org/abs/2410.20749) | 💰🔄 | Small model does planning/routing; large model executes only when small model signals it needs help. Directly implements "cheap everyday use + top-end on hard tasks." |
| R5 | **CoBB: Cost-Benefit Balancing for LLM Routing** | [2406.18695](https://arxiv.org/abs/2406.18695) | 💰 | Explicit cost-benefit signal per call — an agent decides "is this worth the expensive model?" Maps onto `sizer.py` / S profile logic. |
| R6 | **Advisor Models: Small Models Advise Large Models** | [2510.02453](https://arxiv.org/abs/2510.02453) | 💰🔄 | A frozen small model inspects the proposed action of a large model and corrects it cheaply before execution. Could gate `implementer` outputs without a full review pass. |
| R7 | **Multi-Agent Collaboration via Evolving Orchestration** | [2505.19591](https://arxiv.org/abs/2505.19591) | 🔄💰 | Orchestration topology (who calls whom, with what model tier) evolves automatically based on task outcomes. Generalization of difficulty-aware routing to whole-DAG shape. |

---

## 3. Self-Evolving / Self-Improving Agents (skills + harness)
> *Making the agent get better from experience without manual intervention — the "automatically adaptable" ask.*

| # | Paper | arXiv | Tags | Why it matters for AgentNexus |
|---|-------|-------|------|-------------------------------|
| SE1 | **Symbolic Learning Enables Self-Evolving Agents** | [2406.18532](https://arxiv.org/abs/2406.18532) | 🔄🏆 | Agents edit their own prompts (symbolic weights) using backpropagation-style feedback. The closest implementation of self-evolving skills for a non-weight-update path. |
| SE2 | **A Self-Improving Coding Agent** | [2504.15228](https://arxiv.org/abs/2504.15228) | 🔄🏆 | Describes a production coding agent that improves its own scaffolding over time. Concrete implementation learnings for `daily-coder`. |
| SE3 | **AlphaEvolve: A Coding Agent for Scientific and Algorithmic Discovery** | [DeepMind blog](https://deepmind.google/discover/blog/alphaevolve-a-gemini-powered-coding-agent-for-designing-advanced-algorithms/) | 🏆🔄 | Frontier benchmark: what top-end self-improving coding agents can do. Sets the quality ceiling to aim for. |
| SE4 | **ReasoningBank: Scaling Agent Self-Evolving with Reasoning Memory** | [2509.25140](https://arxiv.org/abs/2509.25140) | 🔄💰 | Stores successful reasoning trajectories as a "bank" that future runs retrieve. Concrete implementation for the `experience` store in AgentNexus. |
| SE5 | **Your Agent May Misevolve: Emergent Risks in Self-Evolving LLM Agents** | [2509.26354](https://arxiv.org/abs/2509.26354) | 🛡️🔄 | The safety flip-side: when self-evolution goes wrong (skill poisoning, goal drift). Read before adding any auto-update loops — pairs with S02/S03 in the library. |
| SE6 | **MAS²: Self-Generative, Self-Configuring, Self-Rectifying Multi-Agent Systems** | [2509.24323](https://arxiv.org/abs/2509.24323) | 🔄🏆 | Agents that generate their own sub-agent definitions, configure their own workflows, and fix their own errors. The architecture AgentNexus is converging toward. |

---

## 4. Governed Self-Improvement (PolicyGateway + approval)
> *How to let the system improve itself while keeping a human audit trail — directly relevant to `PolicyGateway` and `ide-bridge`.*

| # | Paper | arXiv | Tags | Why it matters for AgentNexus |
|---|-------|-------|------|-------------------------------|
| G1 | **Organizational Control Layer: Governance Infrastructure at the Execution Boundary of LLM Agent Systems** | [2606.04306](https://arxiv.org/abs/2606.04306) | 🛡️🔄 | **Direct architecture match.** Describes a control layer that sits between agent intent and execution — what `PolicyGateway` already is. Use to validate and extend the current design. |
| G2 | **PolicyGuide: From Guarding One Action to Guiding the Whole Workflow** | [2608.19861](https://arxiv.org/abs/2608.19861) | 🛡️🏆 | Extends action-level policy enforcement to *workflow-level guidance* — the policy shapes the whole plan, not just individual tool calls. Upgrade path for `PolicyGateway`. |
| G3 | **Governing Evolving Memory in LLM Agents: Risks, Mechanisms, and SSGM Framework** | [2603.11768](https://arxiv.org/abs/2603.11768) | 🛡️🔄 | Stability-and-Safety-Governed Memory (SSGM): memory updates go through an approval gate. Applies to `personal-store` and skill evolution. |
| G4 | **SkillsVote: Lifecycle Governance of Agent Skills** (already S06 in library) | — | — | *(already present — skip)* |
| G5 | **Towards Enforcing Company Policy Adherence in Agentic Workflows** | [2507.16459](https://arxiv.org/abs/2507.16459) | 🛡️ | Production experience report on enforcing business policies in live agent workflows. Practical lessons for hardening `PolicyGateway`. |
| G6 | **Dynamic Capability Scoping for Enterprise AI Agents** | [2607.22445](https://arxiv.org/abs/2607.22445) | 🛡️💰 | Three-source permission architecture: least-privilege, dynamic capability grants, and role-scoped tool access. Maps directly onto `ToolBroker` role allowlists. |

---

## 5. Failure Attribution & Trajectory Debugging
> *When the agent fails, how do you know why? These complete the `failure-diagnostician` agent's capabilities.*

| # | Paper | arXiv | Tags | Why it matters for AgentNexus |
|---|-------|-------|------|-------------------------------|
| F1 | **AGENTRX: Diagnosing AI Agent Failures from Execution Trajectories** | [2602.02475](https://arxiv.org/abs/2602.02475) | 🏆🛡️ | Benchmark + method for diagnosing failures from logged execution traces — exactly what `failure-diagnostician` needs. |
| F2 | **TRAJDEBUG: Tracing Error Lifecycle to Identify Critical Failures in Long-Horizon Agent Trajectories** (already E02 in library) | — | — | *(already present — skip)* |
| F3 | **Towards Risk-free AI Agent Deployment** | [2608.16411](https://arxiv.org/abs/2608.16411) | 🛡️🔄 | Framework for pre-deployment failure prediction — use to stress-test AgentNexus workflows before promoting to `--live`. |
| F4 | **How Do Agents Fail on AutoResearch: End-to-End Diagnostic Evaluation** | [2608.14905](https://arxiv.org/abs/2608.14905) | 🏆🛡️ | 100 real-world frontier research tasks + failure taxonomy. Directly applicable to `deep-research` lane quality. |
| F5 | **Automata from Agent Traces: Failure and Next-Step Prediction** | [2608.23670](https://arxiv.org/abs/2608.23670) | 🔄🛡️ | Learns automata from agent traces to predict the next failure — real-time early warning. Would upgrade `StateStore` diagnostics. |

---

## 6. Memory, Context Engineering & Compaction
> *The compaction cliff and handoff tax are live problems in AgentNexus's long-horizon research and coding runs.*

| # | Paper | arXiv | Tags | Why it matters for AgentNexus |
|---|-------|-------|------|-------------------------------|
| M1 | **MemGen: Weaving Generative Latent Memory for Self-Evolving Agents** | [2509.24704](https://arxiv.org/abs/2509.24704) | 🔄🏆 | Latent memory that writes itself — the model decides what's worth keeping across runs, not a fixed schema. Alternative to the current personal-store approach. |
| M2 | **ReasoningBank: Scaling Agent Self-Evolving with Reasoning Memory** | [2509.25140](https://arxiv.org/abs/2509.25140) | 🔄💰 | (Also listed under SE4) — retrieval of past successful reasoning chains. Directly useful for `evidence-integrator` caching. |
| M3 | **Mem-α: Memory that Learns to Retrieve** | [2509.25911](https://arxiv.org/abs/2509.25911) | 💰🔄 | Small RL-trained retrieval model (4B) that adapts to the agent's usage pattern. Cheaper than re-running context for every resumed session. |
| M4 | **Context as an Environment: Programmatic Context Management for Long-Horizon Agents** (already C06 in library) | — | — | *(already present — skip)* |
| M5 | **Knowledge Graphs & Ontology for Agent Memory** | [ai-agent-papers category +5](https://raw.githubusercontent.com/masamasa59/ai-agent-papers/main/capabilities/knowledge-context/knowledge-graph.md) | 🏆 | The KG category had +5 recent papers. **SciToolAgent** ([2507.20280](https://arxiv.org/abs/2507.20280)) in particular: KG-driven tool selection at scale — relevant if `ToolBroker` grows to 50+ tools. |

---

## 7. Agent Tuning / RL for Cheap Small Models
> *pat-jj repo: making a small model at least as good as a large model for specific agent tasks via RL tuning.*

| # | Paper | arXiv | Tags | Why it matters for AgentNexus |
|---|-------|-------|------|-------------------------------|
| AT1 | **Tool-N1: Unified RL-based Tool Calling** | [2505.00024](https://arxiv.org/abs/2505.00024) | 💰🔄 | GRPO-tuned small model that calls tools as accurately as GPT-4o. If your cheap everyday tasks are well-defined, tuning a 7B model with this approach makes the cheap tier dramatically better. |
| AT2 | **DeepResearcher: RL-Trained Agent for Deep Research via Web** | [2504.03160](https://arxiv.org/abs/2504.03160) | 💰🏆 | 7B model RL-tuned to conduct multi-hop web research — competes with large model deep-research pipelines. Directly relevant to whether `deep-research` could run cheaply with a tuned small model. |
| AT3 | **s3: Small Model, Scalable Search** | [2505.14146](https://arxiv.org/abs/2505.14146) | 💰🔄 | PPO-trained 7B retriever that matches 70B search performance. Applies to the `source-scout` + `citation-verifier` lane costs. |
| AT4 | **Agent Lightning: Harnessed Agentic RL** | [2508.03680](https://arxiv.org/abs/2508.03680) | 💰🔄 | Microsoft's framework for RL-training agents in a harness context (not just base model training). Bridges the gap between "tune the model" and "evolve the harness." |

---

## 8. Research Agent Quality (for `deep-research` lane)
> *Raising the ceiling on research quality — the ASSEMBLE/ECOSYSTEM packet quality.*

| # | Paper | arXiv | Tags | Why it matters for AgentNexus |
|---|-------|-------|------|-------------------------------|
| RQ1 | **Code Researcher: Deep Research Agent for Large Systems Code and Commit History** | [2506.11060](https://arxiv.org/abs/2506.11060) | 🏆 | Deep research specialized for codebases — exactly what `researcher` + `deep-research` need for technical investigations. |
| RQ2 | **Beyond Specialist LLMs: Specialist Agentic Systems for Structured Code Workflow Execution** | [2607.14456](https://arxiv.org/abs/2607.14456) | 🏆💰 | Structured workflow execution by specialists beats monolithic large models — validates the existing multi-specialist architecture. |
| RQ3 | **Agent Skills: A Data-Driven Analysis of Claude Skills** | [2602.08004](https://arxiv.org/abs/2602.08004) | 🏆🔄 | Empirical analysis of 138k+ SKILL.md files in production — what skill patterns actually work. Ground truth for the `agent-nexus` skill design. |
| RQ4 | **Natural-Language Agent Harnesses** | [2603.25723](https://arxiv.org/abs/2603.25723) | 💰🏆 | Natural language as the harness definition — steering files as first-class harness components. Validates and extends the current `.kiro/steering/` architecture. |
| RQ5 | **A Comprehensive Survey of Self-Evolving AI Agents** | [2508.07407](https://arxiv.org/abs/2508.07407) | 🔄📖 | August 2026 survey — the most current overview of the field. Read before designing any self-improvement feature. |

---

## 9. Coding Agent Quality (for `daily-coder` / `implementer`)
> *Making the coding pipeline better and cheaper.*

| # | Paper | arXiv | Tags | Why it matters for AgentNexus |
|---|-------|-------|------|-------------------------------|
| CQ1 | **Devstral: Fine-Tuning LMs for Coding Agent Applications** | [2509.25193](https://arxiv.org/abs/2509.25193) | 💰🏆 | Mistral's coding-agent-specific fine-tuning recipe — a deployable open-weights model optimized for agentic coding. Candidate to replace expensive closed models for `implementer`. |
| CQ2 | **SHIELDA: Structured Handling of Exceptions in LLM-Driven Agentic Workflows** | [2508.07935](https://arxiv.org/abs/2508.07935) | 🛡️🏆 | Structured exception handling in agentic coding — prevents one bad tool call from derailing a whole run. Directly improves `ToolBroker` error recovery. |
| CQ3 | **Rethinking Autonomy: Preventing Failures in AI-Driven Software Engineering** | [2508.11824](https://arxiv.org/abs/2508.11824) | 🛡️🏆 | Production failure analysis for autonomous coding — identifies the class of failures that `alignment-checker` misses. |
| CQ4 | **Tmax: A Simple Recipe for Terminal Agents** | [2606.23321](https://arxiv.org/abs/2606.23321) | 💰 | Minimalist terminal agent scaffold that outperforms complex scaffolds on most coding tasks. Counter-check: before adding complexity to `daily-coder`, verify it beats Tmax. |
| CQ5 | **Agent-RLVR: Training SW Engineering Agents via Guidance and Environment Rewards** | [2506.11425](https://arxiv.org/abs/2506.11425) | 💰🔄 | RL training with environment rewards (test pass/fail) for coding agents — the cheapest path to a strong cheap coding tier. |

---

## 10. Key Survey / Foundation Papers You Should Own
> *Not in the library — wide coverage, worth reading first before implementing any improvement.*

| # | Paper | arXiv | Tags | Use |
|---|-------|-------|------|-----|
| SV1 | **Adaptation of Agentic AI** (pat-jj survey) | [2512.16301](https://arxiv.org/abs/2512.16301) | 📖🔄💰 | The only survey that taxonomizes *how agents adapt*: tool-execution-signaled vs. output-signaled, agent-supervised tool adaptation. Maps directly onto the cost-adaptive routing goal. |
| SV2 | **Agent Harness Engineering: A Survey** | [openreview 3hXEPbG0dh](https://openreview.net/forum?id=3hXEPbG0dh) | 📖🏆 | May 2026 survey of the harness engineering field — the definitive reference for designing AgentNexus's runtime layer. |
| SV3 | **A Comprehensive Survey of Self-Evolving AI Agents** | [2508.07407](https://arxiv.org/abs/2508.07407) | 📖🔄 | Aug 2026 — covers all self-evolution mechanisms. Read before adding any auto-improvement feature. |
| SV4 | **Agentic Software Engineering: Foundational Pillars and a Research Roadmap** | [2509.06216](https://arxiv.org/abs/2509.06216) | 📖🏆 | Sep 2025 roadmap for the agentic coding field — positions AgentNexus against the research frontier. |

---

## Priority implementation map

| What to build | Key papers | Effort | Payoff |
|---------------|-----------|--------|--------|
| **Model-tier auto-routing** (easy→cheap, hard→expensive) | R2 (Router-R1), R4 (Matryoshka), R5 (CoBB) | Medium | Very high cost savings |
| **Harness self-improvement** (harness adapts from outcomes) | H1, H2, H3, SE2 | High | Top-end quality + auto-cost optimization |
| **PolicyGateway upgrade** (workflow-level guidance) | G1, G2, G5 | Low | Safety + governance ceiling |
| **Failure prediction** (catch failures before they cascade) | F1, F5, CQ2 | Medium | Reliability |
| **Small-model RL tuning for cheap tier** | AT1, AT2, AT3, AT4 | High | 70-90% cost savings on routine tasks |
| **Memory/reasoning bank** | M1, M3, SE4 | Medium | Research quality + session resume |
| **Self-evolution safety gates** | SE5, G3, SV3 | Low (read-first) | Safety before adding any self-improvement |

---

## Notes
- **priyanshujiiii/awesome_Agentic_AI**: Filtered out — all paper links are placeholder (`arxiv.org/abs/xxxx.xxxxx`). No usable citations.
- **pat-jj/Awesome-Adaptation-of-Agentic-AI**: High value. The taxonomy (tool-execution-signaled vs. output-signaled agent adaptation) maps directly onto cost-adaptive routing design.
- **masamasa59/ai-agent-papers**: Already the project's primary discovery index. The +30 harness papers, +27 self-evolution papers, +17 safety papers, and +10 coding-agent papers since August 2026 are the most actionable new surface area.

*Next sweep recommended: February 2027 or after any major architecture change.*
