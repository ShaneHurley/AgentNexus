# Repository coverage and evidence limits

Prepared October 26, 2026 for the Mark 2 coding-system plan.

The investigation used a recursive source inventory, targeted code reads, manifests/imports, selected tests, preserved verification records, and three bounded read-only investigations. No runtime tests, provider executions, installs, approvals, login changes, or schedulers were run for this planning request. Document syntax/link checks are separate from runtime validation.

The [inventory](repository-inventory.tsv) records 1,682 paths with byte lengths and SHA-256 hashes. It covers nonignored files returned for `agents/`, `docs/`, `implementing/`, `.github/`, `.cursor/`, `.claude/`, and `.codex/`, excluding lock files and JSONL records. It is an index, not proof of reading every file. Root package/docs/CI, relevant GUI material, and root tests were also inspected/indexed separately. Ignored virtual environments, caches, complete historical state/artifacts, and credentials were not exhaustively traversed or read. No secret values were needed.

`implimeting` resolves to the existing `implementing` directory. The inventory follows the actual directory once, avoiding duplicate aliases. The source inventory is frozen planning evidence; it is not a live cache and must be refreshed for changed inputs before implementation.

Depth labels: **detailed** = principal relevant content and execution paths read; **sampled** = representative files/sections read; **indexed** = filenames/structure searched; **duplicate** = generated/aliased content traced to source; **outside coder scope** = bounded relevance review only. “Detailed” does not mean every branch was executed or every file reviewed.

| Path or subsystem | Canonical source / authority | Relevance | Reading depth and current status | Remaining unknowns |
|---|---|---|---|---|
| Root `AGENTS.md` | User-supplied/repository instructions | Maintenance authority, KEEP-6, generation | Detailed | None for planning authority |
| Root `README.md`, `QUICKSTART.md`, `TECHNICAL_REFERENCE.md` | Repository entry docs | Install/runtime overview and claims | Sampled headings/relevant sections | Historical/live claims not independently rerun |
| `pyproject.toml`, `uv.lock` | Workspace/package metadata | Package boundaries and locked checks | Metadata detailed; lock not loaded | Fresh installation behavior |
| `.github/workflows/agentnexus.yml` | CI definition | Actual test/lint/projection commands | Detailed | Current dirty-tree CI result |
| Root `tests/` | Tests and fixtures | Style, toolkit, privacy, launcher coverage | Indexed/sampled | Current test status |
| `gui/` | `gui/docs/`, package/adapters | Shared multi-product integration | README/structure sampled | Full GUI execution not reviewed; excluded from initial kit |
| `agents/coding/daily-coder-ecosystem/AGENTS.md` | Local role/runtime instructions | Coder authority | Investigator detailed | No live mission invoked |
| Coder README/docs | Package docs | Architecture and workflow intent | Detailed principal docs; remaining indexed | Drift versus code flagged in plan |
| Coder role definitions | `agents/*/agent.json`, prompt/schema | All sixteen responsibilities | All role manifests/model files read; prompts sampled or targeted | Qualification for each role/model |
| Coder configs/schemas | `config/`, `schemas/` | Routing, budgets, tools, acceptance | Principal configs detailed; schemas sampled | Full schema evolution tests |
| Coder runtime | `daily_coder/` | Orchestration, context, approval, acceptance | Workflow/router/context/acceptance/provider registry detailed; policy/store/orchestrator targeted | Fresh behavior on dirty tree |
| Coder provider adapters | Shared provider plus local compatibility | Actual route and transport | Relevant paths detailed | Confirmed live model outcomes |
| Coder tests/examples/skills | Package-local trees | Existing evidence/reuse | Indexed/sampled, targeted regression tests read | No suite run in this planning session |
| `agents/ide/README.md`, bridge README | Operator instructions | Entry topology and mission execution | Detailed | Running host's loaded settings |
| `agents/ide/canonical/` and manifest | Canonical agents/import sources | Role generation and KEEP-6 | Manifest/parent/selected roles detailed; rest indexed | Full generated parity |
| `agents/ide/contracts/`, policies/templates | Contract authority | Scope and adapter behavior | Indexed/targeted | All consumers not traced |
| `agents/ide/bridge/ide_bridge/` | Bridge runtime | Preflight, resume, recovery | Principal entry points detailed | Two static risks require reproduction |
| `agents/ide/scripts/` | Import/sync generators | Generated ownership | Relevant import/sync targets detailed | Codex TOML generator unresolved |
| `agents/ide/tests/`, reports | Test/source evidence | Hook/store/supervision checks | Relevant tests detailed, reports sampled | Current test status; nested Cursor root mismatch |
| DeepSeek harness | `agents/ide/deepseek-harness/` | Alternative surface | Porting guide/sample detailed; remainder indexed | Current live compatibility unverified |
| Shared contracts/registry | `agent-core/agent_core/contracts.py`, registry/resources | Permission intersections, role limits | Detailed principal paths | Portable packaged subset |
| Shared model catalog/resolver/routing | `model_resolver.py`, `model_catalog.py`, routing modules | Eligibility/qualification | Detailed principal paths | Qualified cheaper subscription routes |
| Shared providers/Codex settings | `providers/`, `codex_settings.py` | Actual model/auth/effort route | Detailed relevant paths | Per-role controls and quota metadata |
| Shared secrets/readiness | `secret_broker.py`, `readiness.py` | Auth and worker blockers | Detailed | Cross-OS credential backend; owner identity |
| Shared sessions/supervisor | `sessions.py`, `supervisor.py` | Durable authority and uncertainty | Detailed | Autonomous wake-up not established |
| Shared isolation | `isolation.py` | Snapshot and Docker worker | Detailed | Fresh Docker lane/live proof |
| Shared context/receipts | `context_runtime.py`, `reference_context.py`, runtime/broker | Handoffs and bounded evidence | Detailed relevant paths | Full production integration of experimental paths |
| Shared memory | `memory_runtime.py`, authority/profile schemas | Project history isolation | Principal ingress/authority sampled | Internal memory-store behavior not fully reviewed |
| Shared efficiency/evaluation | `efficiency_tools.py`, evaluation modules | Deterministic reuse and qualification | Helpers detailed; evaluation sampled | Current end-to-end savings unknown |
| Shared style profiles/lint | Profiles, `writing_lint.py`, toolkit docs | Small style profile | Profile docs detailed; implementation sampled | User-approved examples beyond supplied preferences |
| `agents/shared/skills/`, schemas | Personal/shared skills | Exclusions and reusable procedures | Indexed/sampled | Most personal content outside coder scope |
| `agents/shared/browser/`, scripts | Browser contracts/helpers | Manual fallback conventions | Indexed/sampled | No browser execution qualification |
| `agents/shared/ai_agents_repo/` | Layout/ref resolver | Monorepo reference coupling | Package/import interfaces sampled | Standalone replacement tested later |
| `agents/research/` | Research Forge and browser canonical sources | Dependency/evidence boundary | README/contracts/index sampled | Full research execution outside coder scope |
| `agents/daily-task/` | Router/browser families | Product boundary | README/router structure sampled | Lifestyle content outside scope |
| Coding browser families | Coding prompts/reference variants | Manual packet precedents | Indexed/sampled | No current live browser qualification |
| `docs/architecture/` | Master spec/shared-role docs | Design constraints and alternatives | Principal sections detailed; rest indexed | Research assertions not revalidated wholesale |
| `docs/decisions/` | KEEP-6 and related ADRs | Controlling topology decisions | KEEP-6 detailed; related records sampled | Future extraction ADR needed |
| `docs/orchestration/` | System map/master extract | Existing structure | Indexed/sampled | Historical intent not active runtime proof |
| `docs/ide-agents/`, guides | Hooks/context/install guidance | Host/config overhead | Principal docs detailed; reports sampled | Host version support must be refreshed |
| `docs/nexus-stability.md` | Current stabilization report | Primary failure context | Detailed | Fresh post-repair live run absent |
| `docs/plans/`, superpowers plans | Historical/current plans | Supervised execution/migration | Relevant plans sampled/indexed | Unchecked gates remain unknown |
| `docs/improvements/`, roadmap | Prior audit/backlog | Reusable ideas and conflicts | Headings/relevant sections sampled | Backlog items not implementation evidence |
| `docs/maintenance/`, reviews | Maintenance/review records | Preserve current work | Sampled/indexed | No full historical audit |
| `docs/research/` | Research library/source cards/roadmaps | Cost/adaptation hypotheses | Indexed, selected plans/claims sampled | Papers and savings not generally reverified |
| `docs/research-forge/` | Research product docs | Import boundary | Indexed/outside coder scope | No research pipeline audit |
| `docs/shared-toolkit/`, personal-skills | Style/preferences and scope | Reuse without personal expansion | Style/resident guidance detailed; personal indexed | No automatic personal history use |
| `docs/archive/` | Historical records | Contradictions/history | Indexed/sampled | Not current authority |
| `docs/security/` | Existing credential guidance | Safe evidence handling | Relevant checklist read without secret values | Owner remediation outside this task |
| `implementing/` | Eighteen platform directories and hub guides | Portability inventory | All guide families inventoried; integration helpers sampled | None established universal live support |
| `implementing/browser_agents/` | Generated/manual paste packs | Manual fallback | Indexed/duplicates sampled | Execution and persistence not assumed |
| `.cursor/`, `.claude/`, `.github/agents/` | Canonical generator outputs | Host projections | Indexed/duplicates; selected hooks/frontmatter detailed | Current native host qualification |
| `.codex/` | On-disk host configuration | Maintenance hooks and TOML agents | Hooks detailed; agents sampled | Loaded session hooks and generator ownership |
| Dirty/untracked files | Working tree plus baseline manifest | Existing stabilization work | Relevant source diffs and paths included in investigators' reads | No current complete test result |
| Preserved maintenance checkpoint | `.agentnexus/maintenance-checkpoints/.../VERIFICATION.md` | Historical offline logs | Relevant report/logs inspected by bridge investigator | Raw provider events/full SQLite history not audited |

## Current-state evidence that must not be overstated

- Historical checkpoint records report broad and targeted passing tests. They do not certify the current dirty tree.
- The latest documented live mission failed before writes because required planner evidence was inaccessible to the implementer. The subsequent fixes lack a fresh accepted live mission.
- The older provider outcome remains uncertain; its reservation is not available for automatic release.
- Installation guides and generated files establish artifact presence, not successful deployment.
- API and subscription economics differ. No measured Mark 2 savings, universal model pricing, or guaranteed five-hour completion is claimed.
- Web research verified a narrow set of official OpenAI reference-path facts and primary-source principles from Anthropic and Aider for simplicity, evaluation, and relevant context. Other host fields remain unknown until their adapter task verifies current primary sources and smoke tests.

## Refresh procedure for implementation

Before a task uses a source observation, compare the source hash or inspect the current relevant code. Refresh only changed dependencies, not the whole repository for every task. Record new findings in task evidence and update affected decisions/acceptance criteria. Never change historical run records to match a new interpretation.
