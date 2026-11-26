# Mark 2 · Portable Daily Coder implementation outline

> **Purpose:** Build one reusable coding kit that adapts its effort to the problem, works through supported IDE adapters, and creates a separate identity and history for each repository.
>
> **Status:** Design reference retained from planning. A standalone implementation candidate now exists; [the implementation report](docs/implementation-status.md) records actual validation and remaining release gates. Proposed examples in this outline are specifications, not execution or approval evidence. No live provider, authentication change, or scheduler was started by the planning session.
>
> **Prepared:** October 26, 2026. Baseline Nexus commit: `cd4d44a9e22d863e1ddae4e756f28142b6b019cd`, plus the existing uncommitted work recorded in [the baseline](planning/working-tree-baseline.txt).

## Contents

1. [Objective and implementation instructions](#1-objective-and-implementation-instructions)
2. [Repository coverage and current state](#2-repository-coverage-and-current-state)
3. [Failures and contradictions](#3-failures-and-contradictions)
4. [Architecture and folder structure](#4-architecture-and-folder-structure)
5. [Portability, setup, activation, and identity](#5-portability-setup-activation-and-identity)
6. [Adaptive workflows and model routing](#6-adaptive-workflows-and-model-routing)
7. [Roles, contracts, context, and concurrency](#7-roles-contracts-context-and-concurrency)
8. [Writing style and repository conventions](#8-writing-style-and-repository-conventions)
9. [Authority, verification, history, and continuation](#9-authority-verification-history-and-continuation)
10. [Hooks, local tools, budgets, and evaluation](#10-hooks-local-tools-budgets-and-evaluation)
11. [Dependency-ordered implementation roadmap](#11-dependency-ordered-implementation-roadmap)
12. [Decisions, alternatives, and sources](#12-decisions-alternatives-and-sources)
13. [Ready-to-use future instructions and worker examples](#13-ready-to-use-future-instructions-and-worker-examples)

## 1. Objective and implementation instructions

### 1.1 The intended product

Mark 2 is **only the coder**. It answers code questions, fixes bugs, builds features, refactors, tests, reviews, and writes relevant engineering documentation. It can request a research packet when a coding decision needs outside evidence. It does not bring lifestyle, career, personal-store, Research Forge execution, or a general-purpose assistant into the portable distribution.

The normal experience is:

1. Put the finished `mark 2` folder in a repository, or point that repository at an existing installation.
2. Ask the IDE to initialize Mark 2 for that repository.
3. Inspect the detected repository, selected host, account/billing mode, available execution path, and proposed local configuration.
4. Give a coding objective naturally. Mark 2 produces a proportional outline and works within established authority.
5. Start another chat later. Mark 2 retrieves relevant project facts and task state without importing an unrelated transcript.

“Portable to any IDE” means the kit is self-contained and the host either has a tested adapter, a usable explicit CLI path, or a truthful manual handoff. It does not mean every IDE supports native subagents, background resumption, model switching, or enforced tool grants.

### 1.2 Recommended approach

Build a **small Python coding runtime with packaged resources, one deterministic execution boundary, and thin host adapters**. Extract and simplify proven responsibilities from Daily Coder and shared core. Reuse useful tests and evidence semantics. Avoid making the complete Nexus monorepo a deployment dependency.

Use one coding entry point. Inside Nexus, Mark 2 becomes a selectable implementation of the existing `daily-coder` entry point; KEEP-6 remains intact. A standalone kit installs only the coding entry point and its delegates. `mark2` is a proposed executable name, not a seventh Nexus orchestrator.

Start with Codex on the current macOS environment as the **reference candidate**, because the repository already contains a subscription adapter and relevant stabilization work. It becomes a supported reference only after the release checks pass. Prove a second host and a second unrelated repository before claiming portability. Keep plain CLI/manual operation useful while native adapters are incomplete.

### 1.3 What “min-max” means here

Optimize the total effort required for a verified result. The system should spend little on clear work and spend deliberately on uncertainty that could cause expensive rework.

Use this decision order:

1. Reject options that violate the objective, permissions, compatibility, or quality floor.
2. Compare the remaining options on plausible failure modes, maintenance, time, subscription usage, and additional cash.
3. If the best choice depends on an important unknown, run the smallest discriminating experiment.
4. Choose the simplest option with acceptable downside. Record why the other options lost.
5. Stop exploring when another investigation is unlikely to change the decision.

This is a practical decision policy, not a promise of a mathematical optimum. A quick prototype can disprove an approach; one successful prototype cannot prove broad production reliability.

### 1.4 Defaults selected in this plan

| Decision | Default | Why |
|---|---|---|
| Scope | Coding only | Matches the request and reduces startup baggage |
| Distribution | Copyable self-contained folder; optional user-level installation | Supports drop-in use without duplicating framework code in every active profile |
| Runtime | Python 3.10-compatible core initially; standard library first | Reuses the current implementation; a later minimum-version change needs its own compatibility check |
| State | One local SQLite authority per project plus immutable artifacts | Durable recovery without a server or multiple competing ledgers |
| Model policy | Authorized subscription first; Sol low/medium/high where supported | Matches the requested implementation range; capability and effort remain separate |
| API spending | Disabled unless a numeric or otherwise explicit allowance exists | No accidental paid fallback |
| Activation | Current task/chat | Repository-wide activation is opt-in |
| Concurrency | Serial writes initially; at most two useful investigation delegates | Establish correctness before adding concurrent mutation |
| History | Repository-specific and private by default | Copying the kit must not copy another project's history |
| Hooks | None required for the first usable release | Explicit runtime calls provide a reliable fallback |
| Research | Targeted to unresolved coding decisions | No mandatory six-lane research ceremony |
| GUI | Existing IDE and terminal | A new dashboard is deferred |

No user decision blocks writing or reviewing this plan. Later implementation must resolve actual host access, unreported identity metadata, any new spending allowance, and repository-specific destructive operations at the point where they matter. Do not turn these into a long onboarding questionnaire.

### 1.5 How to implement this plan with Sol low through high

**For the supervising agent:** Read Sections 1–6 and the task index in Section 11. Select one ready task. Give the worker the task card, required contracts, named source excerpts, and acceptance checks. Keep global architecture decisions with the planner.

**For the worker:**

1. Read the assigned task ID, dependencies, owned files, invariants, and success criteria.
2. Confirm those files and dependencies exist at the expected revision. Preserve unrelated edits.
3. If the contract leaves a consequential design choice unresolved, return a concise blocker before editing.
4. Apply only the assigned coherent change. Routine local choices are allowed within its contract.
5. Run the named meaningful checks. Record actual commands, outcomes, and unavailable checks.
6. Return changed paths, diff reference, receipts, deviations, and next action. Do not declare the overall system complete.

**Effort assignment:** `Sol low` for mechanical edits and explicit contract implementation; `Sol medium` for bounded behavior and integration; `Sol high` for authority, migrations, recovery, architecture, and difficult diagnosis. These are policy labels, not guaranteed API enum values. Resolve them against the current host's supported model and effort list. Do not silently raise effort, switch account, or purchase a route.

**Reading discipline:** A role loads its own task and the shared contract envelope, not this whole outline. The main outline is a reference manual. An implementation packet should stand alone, with accessible references for expansion.

### 1.6 Terms used throughout

| Term | Plain meaning |
|---|---|
| Core | Reusable coding workflow and enforcement code |
| Adapter | Translation between the core and an IDE, model provider, or worker environment |
| Role | A responsibility; it does not necessarily require another model call |
| Packet | A bounded assignment or result with required fields |
| Receipt | Recorded evidence of what a real tool did |
| Plan hash | Fingerprint of the exact plan authorized for execution |
| Pin | A version or identity that must remain unchanged during an approved run |
| Probe | A small, bounded experiment that answers one decision question |
| Gate | A condition enforced before the workflow proceeds |
| Project history | Local durable facts and outcomes for one repository |
| Qualification | Evidence that a route can perform a role at the required quality |

## 2. Repository coverage and current state

### 2.1 Scope and evidence quality

The inventory contains **1,682 nonignored source/document paths** across `agents/`, `docs/`, `implementing/`, and relevant generated host trees. `implimeting` is a symlink to `implementing`; it is not a missing subsystem. Ignored caches, environments, and complete run-history databases were not exhaustively inspected. Root entry points, package metadata, CI, GUI documentation, and root test families were also inspected or indexed separately.

The inventory is not a full code review. [Coverage](planning/coverage.md) identifies detailed reads, samples, duplicates, and remaining gaps. [The inventory](planning/repository-inventory.tsv) includes content hashes so implementation can detect stale evidence. Three bounded read-only investigations covered the coder, bridge, and shared runtime. No test suite or live provider was run for this planning session.

Use these labels in implementation reports:

| Label | Meaning |
|---|---|
| Observed in source | The file or implemented branch was inspected |
| Test present | A relevant test exists; no current pass claim follows |
| Historical offline pass | A preserved log reports a previous passing check |
| Live failure documented | A retained record describes an actual failed run |
| Live verified | A fresh, identified live run passed the required acceptance gates |
| Proposed | Design in this plan, not implemented behavior |
| Unknown | Evidence does not establish the claim |

### 2.2 Current-state map

Paths in this table are relative to the original Nexus root. They identify reuse candidates; the portable product must not depend on these original absolute locations.

| Area | Observed current implementation | Consequence for Mark 2 |
|---|---|---|
| Workflow | `agents/coding/daily-coder-ecosystem/daily_coder/workflow.py` defines S, S_TRIVIAL, M, L, XL; every mutation path has multiple decision/planning/review phases | Introduce explicit XS support and combine responsibilities on small tasks |
| Sizing | `daily_coder/router.py` uses request text, ambiguity, and file-count signals | Add repository evidence, risk overrides, and reclassification |
| XS mismatch | Budgets contain XS, but sizing/workflow do not; unknown workflow names fall back to M | Reject unknown classes and align schema, workflow, budget, and CLI |
| Roles | Sixteen role manifests, prompts, schemas, and tool profiles exist | Keep responsibilities; make separate calls conditional |
| Active models | Shared resolver takes precedence; role `model.json` is not the active source used by the orchestrator | Have one effective route manifest and expose requested versus confirmed identity |
| Subscription route | Shared `codex_settings.py` maps every role to one reviewed Codex model/effort | Per-role Sol effort and worker selection are new work |
| Codex execution | `providers/codex_cli.py` is inference-only, serial, with native tools disabled; declarative tool requests go through Nexus | Preserve one authority boundary; do not equate app-native capabilities with this adapter |
| Authority | RuntimeAuthority, PolicyGateway, ToolBroker, approval pins | Reuse semantics and tests; package the coder subset |
| Acceptance | Dirty work strengthens command, snapshot, write, plan, review, and receipt checks | Preserve this useful work; certify it before extraction |
| Context | Full approved plan up to 24,000 serialized characters; larger plans rejected; protected fields and receipt expansion grants | Use bounded task plans, accessible evidence, and no silent truncation |
| Verification worker | Pinned Docker image, read-only snapshot, resource bounds; no automatic pull | First release must explain this prerequisite; native-worker alternative requires an explicit new contract |
| Durable execution | StateStore plus shared SessionStore/Supervisor and reservations | Migrate deliberately toward one new project authority; do not casually merge old databases |
| Provider uncertainty | Unknown remote outcomes are preserved and not automatically replayed | Retain this behavior across retries and continuation |
| Memory | Scoped memory grants and bounded checkpoint ingestion exist | Start with simple project facts/history; defer semantic memory services |
| Efficiency | AST outlines, context packing, result reduction, source extraction, usage aggregation exist | Reuse after evidence-preservation tests |
| Style | Versioned shared profiles and deterministic writing lint exist | Small optional profile, no routine style agent |
| Packaging | Package resources are partly outside installable packages; runtime discovers Nexus source markers | Make package-resource and project-root separation a first-class milestone |
| Credentials | Production SecretBroker currently uses macOS Keychain; Codex login check is only a boolean | Other OS stores and owner/workspace confirmation require adapter work |
| Host projections | Cursor, Claude Code, and Copilot generator targets exist; `.codex/agents` exists but its current generator authority is unresolved | Establish one explicit generator for each shipped host target |
| GUI | Shared dashboard manages several products and has separate state/control surfaces | Exclude from first portable release; future status adapter only |
| Distributed storage | Repository/queue backends include fail-closed stubs | Do not ship distributed execution as an existing capability |

### 2.3 Neighboring systems and boundaries

- **Research Forge:** Reuse evidence vocabulary and a read-only research-result import contract. Its lanes remain owned by `deep-research`; Daily Coder does not invoke those specialists directly.
- **Daily Task and browser families:** Useful examples of short entry points and manual packets. Their lifestyle and career content stays out of the kit.
- **Shared toolkit:** Reuse style/profile concepts, deterministic helpers, schema validation, and reviewed capability contracts. Avoid importing unrelated personal schemas.
- **Architecture/research corpus:** Useful hypotheses about context, cost, routing, and governance. Published savings and archived plans are not evidence that this deployment works.
- **Installation hub:** Templates and example integrations show desired surfaces. Universal/free claims are unverified. Antigravity, CrewAI, and direct provider examples do not establish an audited mission path.
- **Historical security guidance:** Follow the existing secret-handling boundaries. Do not ingest historical request blobs, credential values, or personal data into the portable kit.

## 3. Failures and contradictions

### 3.1 Failure chain to repair first

The latest documented live run, `f70a82fd-ecb2-40f3-91fc-103b3ddec418`, failed **before any write**. Its implementer could not read planner receipts referenced by the approved plan. Repeated retrieval of compacted evidence reached the repetition guard. The record reports 133,849 settled tokens and no newly created Hello World file. Subsequent context/grant fixes have deterministic test evidence but no subsequent accepted live mission. Source: `docs/nexus-stability.md`, “Latest live validation.”

The earliest evidenced fault in that run is **handoff access**, not demonstrated model inability. A stronger model cannot repair a missing runtime grant by reasoning longer.

| Stage | Evidence or risk | Smallest useful repair/proof |
|---|---|---|
| Discovery | Active route and prerequisites need to be visible | Readiness report states selected route, state store, worker, budget, and unresolved calls |
| Sizing | XS currently mismatched across layers | Contract test proves XS maps to XS; invalid names fail explicitly |
| Approval | Plan hash binds writes, but a reference alone does not grant reads | Pre-dispatch validator proves essential receipt accessibility under the worker's actual grants |
| Context | Compacted summaries repeatedly pointed to inaccessible evidence | Inline small critical receipts; preserve expansion references with explicit read grants |
| Dispatch | Shared Codex route serializes model calls and rejects overrides | Represent actual concurrency/override capability before assigning workers |
| Tool execution | Exact DockerRunner is required by current worker path | Run a bounded worker readiness probe before expensive planning when execution needs it |
| Tests | Green unrelated or stale results could otherwise be misleading | Keep gate-v2 bindings to run, plan, latest write, command, snapshot, image |
| Review/acceptance | Prose success cannot certify completion | Deterministic acceptance derives status from evidence |

There is also an older provider call, `df8a26cc-9451-46f7-836e-f47147489033`, with unknown remote acceptance and an 80,000-token reservation. It must remain unresolved until verified remote outcome and usage evidence justify settlement. A new Mark 2 run must not erase it, replay it, or call it a successful migration.

### 3.2 Static risks needing a reproduction

1. `agents/ide/bridge/ide_bridge/supervised.py` gates preflight on the caller's `args.live`, then later loads persisted run state. A saved live run can be resumed without `--live` in an existing test. Reproduce whether fresh readiness can be skipped; use persisted execution mode as the source of truth.
2. The same path selects a caller-supplied supervisor directory, but `cmd_doctor` constructs the default repository store. Reproduce with two stores containing distinct run IDs; preflight and execution must inspect the same store.
3. Cursor hook tests use a root calculation pointing at `agents/.cursor`, while installed root hooks also exist. Test the actual installed paths and generator outputs explicitly.
4. Codex TOML projections have generated banners but are not targets of the inspected sync script. Locate their generator or establish one before shipping. Do not edit projections by hand.

These are source-based findings, not claims of reproduced failures. Repair tasks include negative tests before behavioral changes.

### 3.3 Contradiction register

| ID | Conflict | Controlling source today | Mark 2 resolution | Later change needed |
|---|---|---|---|---|
| C01 | Bridge-only missions versus direct repository maintenance | Root `AGENTS.md` separates these scopes | Planning/source maintenance stays ordinary authorized work; missions retain runtime gates | Documentation clarification, no bypass |
| C02 | XS budget exists without XS workflow | Runtime/schema behavior | Add explicit XS and reject unknown classes | Schema/router/workflow migration |
| C03 | “Cheapest worker” versus only one reviewed subscription route | Active resolver/qualification | Select among qualified available routes; same-model serial fallback is valid | Capability/qualification data |
| C04 | Frontier only after cheap failure versus hard decisions needing strength first | Current escalation policy | Permit up-front strong planning for high risk/uncertainty | Reviewed routing-policy change |
| C05 | Planner stops on unresolved decisions but unresolved-question gate is disabled | Current acceptance/configuration | Block material unresolved decisions; permit listed routine local choices | Schema/config/enforcement change |
| C06 | Per-role model files versus active shared route | Effective runtime resolver | One route manifest; retire ignored duplicated configuration after parity proof | Config migration |
| C07 | Full context versus 24,000-character plan and bounded receipts | Runtime context limits | Coherent bounded plan slices; accessible references; stop if critical content cannot fit | Packet compiler and tests |
| C08 | Universal/free integrations versus templates and account limits | Actual adapter, host, account evidence | Dated support matrix; unknown means unqualified, not free | Adapter certification |
| C09 | Live execution described as paid credits versus subscription route | Actual billing/auth mode | Separate execution mode, billing mode, and spending permission | Canonical prompt/CLI wording |
| C10 | Two-child/depth hard cap versus configurable parallelism | Shared authority code | Preserve existing cap until tested configurable limits replace it | Runtime contract version |
| C11 | Copyable kit versus monorepo path discovery | Current loader/supervisor | Package assets; pass resource root and project root separately | Packaging/extraction |
| C12 | Strong historical test counts versus unverified current live success | Retained evidence and fresh acceptance | State exactly what passed, when, and against what revision | Fresh release proof |
| C13 | API qualification demands known dollar savings versus subscription quota economics | Existing resolver policy | New subscription qualification profile with separate uncertainty accounting | Policy/profile version; no silent relaxation |
| C14 | Hook configuration versus actual loaded hook state | Host session configuration | Host-specific probe or explicit unknown; runtime gates remain authoritative | Adapter diagnostics |
| C15 | Integration helpers setting bridge flags or bypassing gateway | Root authority instructions | Do not reuse those execution shortcuts; translate through supported adapter | Rewrite or retire affected examples |
| C16 | Repository history portability versus leaking previous projects | Current user request and project scope | Distribution export excludes state, transcripts, credentials, and personal examples | Export manifest and tests |

## 4. Architecture and folder structure

### 4.1 Core architecture

```mermaid
flowchart TD
    U[User objective and steering] --> H[Host adapter and activation]
    H --> I[Intake and project profile]
    I --> R[Risk and uncertainty router]
    R -->|Simple| S[Compact plan and bounded worker]
    R -->|Uncertain| P[Targeted evidence or small probe]
    P --> D[Decision owner]
    R -->|Complex| D
    D --> B[Plan and dependency graph]
    B --> W[Focused workers]
    S --> G[Runtime authority and tool broker]
    W --> G
    G --> T[Repository tools and isolated checks]
    T --> V[Verification and required independent review]
    V --> A[Deterministic acceptance]
    A --> C[Result and project history]
    A -->|Repairable failure| D
    E[(Project state and evidence)] --- I
    E --- G
    E --- A
    Q[Provider and quota adapter] --- R
    Q --- W
```

The diagram shows responsibilities, not a requirement to run one agent for every box. On XS, the host can produce the brief, decision, and small plan in its existing turn; the runtime validates and executes it, then verifies the result.

### 4.2 Component contracts

All proposed Python modules below live under `mark 2/src/mark2/`. “Reuse” names refer to original Nexus sources.

| Component | Inputs → outputs | Authority and persistence | Failure behavior and key test |
|---|---|---|---|
| `bootstrap.py` | Host observations, root path → installation/project/capability report | Reads metadata; writes only reviewed setup transaction | No model inference or project commands during discovery; malformed manifest does not execute code |
| `project.py` | Root, conventions, manifests → project identity/profile/map | Owns project binding and map invalidation | Detect copied identity/root mismatch; isolation test with two identical directory names |
| `intake.py` | Original request, steering → versioned task brief | Preserves original intent; cannot expand authority | Ambiguity affecting outcome blocks dependent work only |
| `routing.py` | Brief, evidence, capabilities, quota → route assessment | Selects qualified route; stores rationale/version | Unknown effort/model rejected; high-risk one-line change routes conservatively |
| `planning.py` | Evidence/probe result → decision and coherent tasks | Master owns design; plan versions immutable | Cycles, overlapping ownership, unhandled requirements rejected |
| `context.py` | Role, task, pins, evidence refs → packet | Grants reads through authority; no implicit access | Missing essential klkajsddreference blocks dispatch before inference |
| `runtime.py` | Approved tasks, lifecycle events → state transitions | Sole task controller; durable lease and budget admission | Crash replay cannot repeat a completed mutation |
| `authority.py` | Task grant, policy, role, paths → allow/deny | Deterministic intersection; append-only decision receipts | Path escape, stale plan, or extra tool request fails closed |
| `tools.py` | Allowed structured operation → receipt/artifact | Executes authorized argv/patch/read; does not infer permissions | Timeout/cancel/partial output represented distinctly |
| `verification.py` | Criteria, diff, execution receipts → check results | Real checks; selects exact relevant snapshot | Previous green result cannot certify a later write |
| `acceptance.py` | Criteria and current evidence → accepted/partial/blocked | Only component allowed to certify runtime completion | Mock/native-unobserved claims cannot become live verified |
| `state.py` | Transactional events → SQLite materialized state | One authority per project; immutable artifacts outside DB | Migration backup, schema compatibility, concurrent-owner tests |
| `history.py` | Accepted outcome/corrections → scoped facts/index | Facts have provenance, scope, freshness; no executable authority | Old fact loses eligibility when its source changes |
| `continuation.py` | Checkpoint, reset evidence, cancellation → eligible wake/resume | Optional scheduler adapter; core owns resume eligibility | Duplicate wake, unknown provider result, canceled task never dispatches |
| `providers/base.py` | Invocation plus route pin → structured result/usage | Model generation only; provider cannot authorize tools | Missing identity/usage remains unknown; no blind retry |
| `hosts/base.py` | Host events/settings → capability observations/projections | Thin translation, no alternate policy engine | Unsupported event maps to explicit CLI/manual action |
| `workers/base.py` | Snapshot and allowed command → execution result | Isolated check environment with resource limits | Unavailable required isolation blocks verification |

Reuse `contracts.py`, `runtime_authority.py`, `policy.py`, `tool_broker.py`, `budget.py`, `sessions.py`, `supervisor.py`, `execution_evidence.py`, and `acceptance.py` by responsibility. Do not transplant all imports and dependencies blindly. Each extraction task names the exact behavior and regression fixtures to preserve.

### 4.3 Future shipped folder

**This tree is the target after implementation, not a claim that these files exist today.** Keep the folder's display name `mark 2`; use `mark2` for Python imports and CLI commands. Quote paths containing the space.

```text
mark 2/
├── README.md                       # First screen: purpose, install, activate, status
├── mark2outline.md                  # This full implementation specification
├── LICENSE                         # Derived from source licensing; resolve before release
├── CHANGELOG.md                     # Human-readable changes and migration notes
├── pyproject.toml                   # Standalone package, no Nexus workspace dependency
├── uv.lock                         # Reproducible development environment
├── bootstrap.py                    # Minimal stdlib entry point: discover/init/doctor
├── .gitignore                      # State, artifacts, environments, local bindings
├── .github/
│   ├── workflows/ci.yml             # Offline contracts, packaging, adapter fixtures
│   ├── ISSUE_TEMPLATE/bug.yml       # Expected/actual behavior and redacted evidence
│   └── pull_request_template.md    # Intent, behavior, verification, compatibility
├── src/mark2/
│   ├── __init__.py
│   ├── __main__.py
│   ├── cli.py
│   ├── bootstrap.py
│   ├── project.py
│   ├── intake.py
│   ├── routing.py
│   ├── planning.py
│   ├── context.py
│   ├── runtime.py
│   ├── authority.py
│   ├── tools.py
│   ├── verification.py
│   ├── acceptance.py
│   ├── state.py
│   ├── history.py
│   ├── continuation.py
│   ├── errors.py
│   ├── resources.py                # importlib.resources; no source-checkout search
│   ├── providers/
│   │   ├── base.py
│   │   ├── codex_subscription.py
│   │   └── mock.py                 # Always labels outputs simulated
│   ├── hosts/
│   │   ├── base.py
│   │   ├── generic.py
│   │   └── codex.py
│   ├── workers/
│   │   ├── base.py
│   │   └── docker.py
│   └── resources/                  # Canonical packaged assets
│       ├── manifest.json
│       ├── schemas/                # Versioned contracts from Section 7
│       ├── profiles/               # Routes, budgets, policies, compact style
│       ├── roles/                  # Sixteen logical roles; load on demand
│       │   ├── daily-coder.md       # Short coding entry point
│       │   ├── sizer.md
│       │   ├── researcher.md
│       │   ├── brainstormer.md
│       │   ├── master.md
│       │   ├── test-designer.md
│       │   ├── planner.md
│       │   ├── plan-reviewer.md
│       │   ├── implementer.md
│       │   ├── test-author.md
│       │   ├── test-executor.md
│       │   ├── code-reviewer.md
│       │   ├── failure-diagnostician.md
│       │   ├── documenter.md
│       │   ├── alignment-checker.md
│       │   └── skill-curator.md
│       │   # frontier-advisor.md added as optional role asset in M3
│       ├── skills/                 # Procedures, not another agent roster
│       │   ├── repository-onboarding.md
│       │   ├── bounded-probe.md
│       │   ├── incident-diagnosis.md
│       │   └── release-verification.md
│       ├── templates/
│       │   ├── project.json
│       │   ├── local.example.json
│       │   ├── worker-task.json
│       │   ├── checkpoint.json
│       │   └── hosts/              # Generated host snippets from one source
│       └── migrations/             # Forward schema migrations plus reader policy
├── tests/
│   ├── unit/
│   ├── contracts/
│   ├── integration/
│   ├── packaging/
│   ├── recovery/
│   ├── adapters/
│   ├── acceptance/
│   └── fixtures/                   # Redacted, synthetic, revision-pinned inputs
├── benchmarks/
│   ├── manifest.json
│   ├── tasks/                      # Train/validation/held-out split metadata
│   └── report-template.md
├── scripts/
│   ├── build_release.py
│   ├── validate_resources.py
│   ├── generate_projections.py
│   └── verify_distribution.py
├── docs/
│   ├── quickstart.md
│   ├── architecture.md
│   ├── troubleshooting.md
│   ├── compatibility.md
│   ├── migration.md
│   ├── decisions/
│   └── adapters/
└── planning/                       # Reference only; excluded from resident prompts
    ├── source-brief.md
    ├── coverage.md
    ├── requirements.md
    ├── repository-inventory.tsv
    └── working-tree-baseline.txt
```

Do not create empty modules simply to match this tree. Add each file with its owning task. Optional API providers, a second host, and native workers appear only when their milestone is implemented. The package's `resources/manifest.json` is the one canonical asset inventory; build tools copy package data without creating another editable prompt source.

### 4.4 Target repository structure

```text
target-repository/
├── existing-source-and-tests/      # Whatever this repository already uses
├── mark 2/                        # Optional copy of the portable kit
├── .mark2/
│   ├── .gitignore                 # Explicit local-state exclusions listed below
│   ├── project.json               # Shareable project conventions, schema version
│   ├── commands.json              # Reviewed commands; never auto-run on detection
│   ├── policies.json              # Project restrictions, may narrow authority
│   ├── decisions/                 # Curated project decisions; no raw transcripts
│   ├── local.json                 # Ignored: local UUID, roots, host binding, install ID
│   ├── state.sqlite3              # Ignored: task authority, history, budgets, leases
│   ├── artifacts/                 # Ignored: immutable task evidence
│   ├── cache/                     # Ignored: refreshable repository map
│   └── exports/                   # Ignored: explicit redacted handoff packages
└── host-entrypoint                # Minimal managed snippet in supported host location
```

Initialization creates `.mark2/.gitignore` with `/local.json`, `/state.sqlite3*`, `/artifacts/`, `/cache/`, and `/exports/`. Verify these paths with `git check-ignore` when Git exists, and refuse to write private state if an existing tracking rule would expose it until a supported private location is selected. Never remove already tracked data silently. For non-Git projects, use restrictive local permissions and the same export exclusion manifest.

Shareable files contain no absolute machine path, account ID, credential, raw transcript, or hidden state. `local.json` binds a generated project UUID to the normalized real root, installation ID, and optional remote fingerprint. A new clone receives new local state; it can explicitly adopt selected reviewed decisions. Two worktrees of the same project share project facts only through an explicit binding, and each task pins its workspace and revision.

### 4.5 Distribution and canonical ownership

Use a **portable archive** as the primary copyable artifact and a **wheel** as the optional user installation. Both come from the same package and assets. Neither contains a virtual environment, caches, `.mark2` state, `.agentnexus` records, credentials, personal examples, or absolute source-checkout references.

During migration, legacy code remains canonical for legacy runs. Mark 2 gets versioned derived contracts with source lineage and its own tests. Do not dual-write live run state or maintain two mutable copies of the same contract. Within Nexus, a compatibility adapter selects `legacy` or `mark2` for a new run; an existing run remains pinned to its original engine. Shared contracts still used by other products stay in shared core unless a reviewed extraction intentionally creates a standalone versioned dependency boundary.

GitHub discovers workflows only in the Git repository root. When Mark 2 remains inside Nexus, a reviewed root `.github/workflows/mark2.yml` runs checks with `working-directory: "mark 2"`; it is added only by the CI implementation task. The nested workflow is the standalone-release template, active when the kit itself is a repository root. Copying the kit into a target project does not silently modify that project's CI.

For a folder copied into another repository, the kit source travels; the target's `.mark2` state starts fresh. For a user installation, the repository holds only a small versioned reference. This supports the requested drop-in behavior without requiring framework duplication for every future setup.

## 5. Portability, setup, activation, and identity

### 5.1 Separate three compatibility questions

1. **Can the host read the kit and help with a coding task?** Often possible with files or a manual packet.
2. **Can Mark 2 execute and verify a mission through the core?** Requires a usable CLI/tool bridge and qualified worker environment.
3. **Can the host provide native delegation, effort controls, hooks, and automatic resume?** Requires independent, version-specific adapter evidence.

Passing one question does not establish the others. Every Mark 2 adapter in this plan has release status **NOT BUILT / NOT CERTIFIED**; the matrix describes host or legacy-route evidence only. Installation instructions and a generated agent file are not an end-to-end compatibility test.

### 5.2 Host capability matrix

Evidence date: **October 26, 2026**. This table combines inspected repository artifacts with the limited official-source checks listed in Section 12. It deliberately marks unverified capabilities. It is a release backlog, not a claim that Mark 2 has shipped any adapter.

Legend: **S** = supported by inspected implementation or cited host documentation, subject to stated scope; **P** = partial; **M** = manual; **N** = unavailable in the inspected route; **U** = unknown/unqualified. Repository templates are marked P even if the vendor may support more.

| Host or surface | Repository/tools | Structured result | Model/effort controls | Native delegates / role override / concurrency | Hooks / approval / isolation | Persistence / cancel / resume / wake | Auth / billing / usage-reset visibility | Planned mode |
|---|---|---|---|---|---|---|---|---|
| Codex through existing Nexus CLI provider | S via core; provider-native tools N | S protocol, validation required | P one pinned model/effort | N / N / N in this adapter; serial | P host hooks; S gateway; S Docker checks | S core state/cancel; P resume; U autonomous wake | P ChatGPT login boolean; subscription route; U account quota metadata | First bridge-assisted candidate |
| Codex desktop native tools | S in this session | P tool/schema dependent | S host picker; child overrides conditional | S available here / conditional / host bounded | S documented events; host approvals; workspace tools | S tool surfaces present; wake requires saved automation and eligibility | S usage/status surface exists; account identity completeness U | Thin native adapter after contract tests |
| Cursor | P templates/projections and hook scripts | U | U | U / U / U | P local hooks; core gateway if invoked; worker via CLI | U native; core checkpoint with M resume | U effective account, billing, reset | Bridge-assisted CLI initially |
| VS Code/Copilot | P generated agent and handoff definitions | U | U | U / U / U | P handoff gates, no local native hook pack established; core isolation | U native; M core resume | U | Bridge-assisted CLI initially |
| Claude Code | P agent projections and deny-list frontmatter | U | U | U / U / U | P agent frontmatter; no shipped hook scripts in inspected repo | U native; M core resume | U | Second native-host candidate; qualify before selecting |
| Cline/Roo | P setup/templates | U | U | U / U / U | U; core gateway through CLI | U native; M core resume | U | Generic bridge or manual |
| Windsurf | P templates/configuration | U | U | U / U / U | U | U native; M core resume | U | Generic bridge or manual |
| Antigravity | P subprocess wrapper | U | U | U / U / U | Existing wrapper is not acceptable authority evidence | U | U | Replace wrapper before execution support |
| JetBrains/Junie | P setup/templates | U | U | U / U / U | U | U native; M core resume | U | Generic bridge or manual |
| Zed | P setup/templates | U | U | U / U / U | U | U native; M core resume | U | Generic bridge or manual |
| Aider | P setup; repository-map design is reusable precedent | U | U | U / U / U | U | U native; M core resume | U | Command adapter candidate |
| Trae | P setup/templates | U | U | U / U / U | U | U native; M core resume | U | Generic bridge or manual |
| OpenHands | P setup/templates | U | U | U / U / U | U | U native; M core resume | U | Adapter candidate, not initial dependency |
| Kiro | P steering guide | U | U | U / U / U | U | U | U | Generic bridge or manual |
| CrewAI demonstration | P separate sample framework | U | U | U / U / U | No demonstrated PolicyGateway path | U | U | Excluded until explicit adapter contract |
| Bolt | M prototype/export guidance | M | U | U / U / U | N core execution established | M handoff | U | Manual draft/export |
| Lovable/v0 | M prototype/export guidance | M | U | U / U / U | N core execution established | M handoff | U | Manual draft/export |
| Browser-only chat | M supplied files/patches; no assumed filesystem | M validated on import | U | U / U / U | No core execution established | M checkpoint packet | U; subscription does not imply APIs | Answer/plan/patch handoff |
| Generic terminal with Python | Proposed | Proposed JSON CLI | Via selected provider | Core serial initially | Core gateway and selected worker | Core durable state; M resume; optional supervisor later | Provider-specific | Portable baseline |

For every future host release, store a `HostCapabilities` observation with `host_id`, version/build, OS, observed date, official source, probe receipt, and status for **each** column. Unknown fields stay unknown. A native feature can be supported by the vendor yet unusable in a selected account or plugin session.

### 5.3 Provider matrix and mode choices

| Provider route | Current evidence | Subscription-first consequence | Work required |
|---|---|---|---|
| Codex ChatGPT sign-in | Existing inference-only adapter; official login and model controls documented | Prefer if qualified and available | Identity metadata, per-role effort, quota observations, packaging, live smoke |
| OpenAI API | Shared adapter exists | Optional paid route; existing subscription is not a spending grant | Current endpoint/model/schema qualification and explicit allowance |
| OpenRouter | Shared adapter exists | Optional paid aggregator; no automatic cheap fallback | Provider-specific routing/privacy/price pins and measured quality |
| Anthropic API | Shared adapter exists | Separate billing from any IDE subscription | Current auth/effort/capability validation |
| Compatible local endpoint | Shared route exists | Local inference costs resources even without token billing | Hardware readiness, model qualification, tool/schema tests |
| Command/HTTP custom adapter | Existing native Daily Coder route; supervised bridge rejects it | Cannot inherit supervised capability claims | Protocol, cancellation, outcome uncertainty, and authority tests |
| Kimi, DeepSeek, GLM | Guides or standalone examples, not a qualified default | Candidates only | Official current model/price/access checks, account permission, held-out evaluation |

**Modes:** native uses supported host orchestration while all mission mutations are submitted as structured requests to the Mark 2 gateway; bridge-assisted uses the CLI/runtime from the IDE; API-driven uses an expressly allowed billed route; single-model performs logical roles serially without pretending to change models; manual-handoff returns a packet or patch and labels execution unverified.

OpenAI documents separate model and reasoning controls; the available choices must be read from the actual client. This plan's initial Sol route is a preference, not an entitlement to any model. [Official model controls](https://learn.chatgpt.com/docs/models).

The optional Sign in with ChatGPT API/app-server preview has its own protocol limitations, including fields unsupported on that route. It must not be treated as an ordinary API-key route with a different credential. Defer it until its exact contract is implemented and tested. [Preview limitations](https://developers.openai.com/siwc/token-sharing-open-source/preview-limitations).

### 5.4 Proposed bootstrap protocol

All commands in this section are **future Mark 2 commands; they do not exist yet**. Bootstrap is deliberately separate from mission execution.

From a target repository containing the finished kit:

```sh
python "mark 2/bootstrap.py" inspect --project . --json
python "mark 2/bootstrap.py" init --project . --host auto --preview
python "mark 2/bootstrap.py" init --project . --apply-transaction SETUP_ID --expected-hash SHA256
python "mark 2/bootstrap.py" doctor --project . --metadata-only
```

Expected outcomes:

- `inspect`: report paths, kit/runtime version, project markers, available executables, host evidence, and missing prerequisites. Zero network, inference, installation, hooks, or repository test execution.
- `init --preview`: produce a deterministic transaction listing created files, exact managed blocks, backups, and conflicts. Recognize existing instructions; never overwrite an entire `AGENTS.md` or host config.
- `init --apply-transaction`: load the immutable preview by ID and expected digest; apply exactly that transaction when its input hashes match. A different host or option requires a new preview. Existing task authorization may cover reversible setup; host trust/auth dialogs still apply. No repeated generic approval prompt.
- `doctor --metadata-only`: report readiness from safe metadata. Optional `--probe-worker` explicitly invokes a bounded worker probe. Keep this distinction visible because the existing bridge doctor can start a Docker probe and initialize state.

For an installed runtime, proposed equivalents are `mark2 init --project PATH`, `mark2 doctor --project PATH`, and `mark2 activate --scope task`. The runtime installation is user-level; the repository activation is project-level. Initialization records a kit version; activation does not install dependencies.

### 5.5 Onboarding algorithm

1. Resolve the explicit project path to its real root. Detect Git if available; support non-Git projects with content snapshots.
2. Read applicable repository instructions, manifest files, test config, formatting rules, and CI definitions. Treat command strings as evidence, not as permission to execute setup scripts.
3. Identify languages, package managers, likely entry points, source/test roots, generated paths, and protected files. Save evidence locators and confidence.
4. Detect the host through an explicit adapter handshake first. Files such as `.cursor` alone do not prove the active host. If multiple candidates remain, use generic mode or ask one focused host question.
5. Resolve the runtime and packaged resources independently of the target root. Check package/resource versions before creating project state.
6. Detect a preexisting `.mark2` binding. Same root/version: idempotent update. Different root or copied local identity: propose a new local project ID and leave old history untouched.
7. Create the small shareable profile and ignored local binding. A generated profile contains observed conventions, not invented “personality.”
8. Discover authorized provider routes through metadata. A valid sign-in is reused. Missing identity data is recorded as unknown, not guessed.
9. Generate only the selected host's managed entry point. Store its manifest and backup. Optional hooks are separate and off by default.
10. Run an offline bootstrap smoke: resource load, schema validation, root/state isolation, checkpoint round-trip, and projection parse. Execution smoke is a separate authorized run.
11. Show one short status line: project, host, activation scope, execution mode, model/effort policy, billing mode, and blockers.

### 5.6 Idempotence, upgrades, rollback, and uninstall

Each setup transaction contains `transaction_id`, before/after hashes, created paths, managed block IDs, version, and backup references. Reapplying unchanged setup is a no-op. If a user edits a managed block, stop that file update and show a three-way comparison; continue independent setup where possible.

Upgrade uses a new versioned installation, validates its resource manifest, migrates a copy of local state, and switches the local binding only after checks. Existing active runs retain their original runtime/resources until completed or explicitly replaced. Uninstall removes only files/blocks whose hashes match the installer manifest. Preserve edited blocks and project history unless the user separately requests deletion. Deactivation removes the active scope and pending continuation eligibility without uninstalling the kit.

### 5.7 Account and authentication lifecycle

`AuthObservation` fields: provider, adapter version, authentication method, opaque account/workspace identifiers when exposed, billing route, observed time, credential-store reference, refresh support, and confidence. Do not place tokens, passwords, account cookies, or raw credential files in packets or artifacts.

Flow: **unknown → metadata check → valid**, or **expired → supported refresh → valid**, or **interactive action required → checkpoint → one precise login/MFA/account-selection request → metadata recheck**. A changed account/workspace invalidates the old route pin and requires a new authorization assessment. Do not log out a valid user to simplify setup.

Codex CLI exposes an authentication-method status command; the active profile UI can identify account/workspace. API-key authentication uses API billing. Preserve this distinction and use official stores/refresh paths. [Authentication documentation](https://learn.chatgpt.com/docs/auth).

If an adapter cannot expose effective identity, report “authentication method confirmed; owner/workspace unverified” and request confirmation only when identity is essential to the operation. Never infer the owner from a directory name. The initial macOS reference can reuse its approved key store; Windows/Linux release claims require their own secure-store tests.

### 5.8 Minimal configuration and installation boundary

Proposed `resources/profiles/default.json` contains policy intent, not invented account access:

```json
{
  "schema": "runtime-profile/v1",
  "activation_scope": "task",
  "execution_mode": "gateway",
  "billing_policy": "subscription_first",
  "additional_cash_allowance_usd": 0,
  "route_aliases": {
    "mechanical": {"model_family_preference": "sol", "effort_intent": "low"},
    "standard": {"model_family_preference": "sol", "effort_intent": "medium"},
    "consequential": {"model_family_preference": "sol", "effort_intent": "high"}
  },
  "unavailable_route": "qualified_same_billing_or_checkpoint",
  "maximum_investigation_children": 2,
  "maximum_mutation_workers": 1,
  "repair_attempts_before_replan": 2,
  "continuation": {"enabled": false, "mechanism": null},
  "optional_hooks": [],
  "personal_profile_ref": null,
  "project_history": "local_scoped",
  "resource_limits_ref": "project_or_user_policy"
}
```

T06 defines `runtime-profile/v1`; T28 resolves aliases to actual allowed model IDs/effort values and emits an effective manifest. `resource_limits_ref` must resolve to valid inherited/configured ceilings before admission; the example is not unlimited execution authority. A missing qualified subscription route means a checkpoint or explicit choice, not a billed fallback.

Keep root `bootstrap.py inspect` and preview usable with Python's standard library. The runtime may use one declared JSON Schema validator dependency, selected and pinned against the contract suite during T05; provider SDKs/secure-store backends remain optional adapter dependencies. Do not build a custom general schema engine or pull in a multi-agent framework merely for validation. A fresh archive lists requirements and install instructions before executing anything.

Proposed local installation, from the finished kit directory (not run for this plan):

```sh
python -m venv .venv
.venv/bin/python -m pip install .
.venv/bin/mark2 doctor --project /path/to/target --metadata-only
```

Windows equivalent after creating the environment:

```powershell
.venv\Scripts\python.exe -m pip install .
.venv\Scripts\mark2.exe doctor --project C:\path\to\target --metadata-only
```

An installer can offer a user-level installation location with the same package. Do not move or copy a virtual environment between machines. The release archive excludes `.venv`; copying the kit source is distinct from creating a local environment. The preview shows any network/dependency installation separately from project initialization and respects existing session authorization and host permission requirements.

## 6. Adaptive workflows and model routing

### 6.1 Route assessment contract

Create one `RouteAssessment` at material intake and update it only when new evidence or steering affects the route. Required fields:

```yaml
request_type: question | diagnosis | change | review
size: XS | S | M | L | XL
risk: low | medium | high
uncertainty: low | medium | high
repository_evidence: [references]
blast_radius: [affected interfaces or systems]
reversibility: easy | limited | difficult
acceptance_ids: [AC-01]
critical_unknowns: []
selected_workflow: direct | compact | decomposed | investigation
route_policy: subscription_first
model_alias: sol_standard
effort_intent: low | medium | high
estimated_elapsed_minutes: {low: 10, likely: 25, high: 60}
estimate_status: uncalibrated
reassessment_triggers: [scope_change, failed_assumption, new_security_boundary]
```

Numbers above illustrate shape, not a universal estimate. Risk is not a weighted average that can be canceled by a small file count. Auth changes, data deletion, financial correctness, secrets, migrations, trust boundaries, concurrency, and public API compatibility set a risk floor.

### 6.2 Workflow matrix

| Class | Typical task | Plan depth | Distinct model responsibilities | Required evidence |
|---|---|---|---|---|
| Question | Explain a function or compare code paths | Answer outline if useful | One qualified model; targeted recon only if needed | Source locations and uncertainties; no invented execution |
| XS | Typo, fixed rename, mechanical config formatting | Objective, owned files, one success check | Existing parent plus tool; no mandatory delegate | Scoped diff and meaningful targeted check |
| S | Local bug with understood cause | Compact brief, acceptance, invariant, rollback | One worker; separate review only if risk warrants | Reproduction or behavior regression, relevant boundary check |
| M | Feature across related modules | Decision, dependencies, interface contracts | Planner plus one/two coherent workers, integration reviewer | Task checks and final integrated behavior |
| L | Cross-module refactor or uncertain design | Evidence brief, options, decision, DAG | Targeted recon, strong planner, bounded workers, independent review | Invariants, migration/rollback, integration and failure cases |
| XL | Major architecture or interacting high-risk changes | Milestones with explicit unresolved decisions | Strong decision owner; selective specialists | Verified milestones, stop conditions, full critical-path evidence |

A small high-risk change uses the corresponding high-risk controls even if it remains size S. An easy slice of an XL plan can use Sol low after the architecture is resolved. The task class does not force every child onto the same model/effort.

### 6.3 Ordinary task path

For “fix this typo,” the system reads the relevant text and repository rule, records the requested correction and owned path, applies the bounded patch after runtime authorization, checks the diff, and reports it. It does not ask a brainstormer for alternatives, create a research packet, run the full repository suite, or schedule a style review.

For a simple behavioral bug, replace the diff-only check with an observable failing/passing behavior and relevant boundary case. Required repository checks still apply. The small path has the same scope and evidence rules as the larger path; it combines optional model calls.

### 6.4 Medium task path

1. State the objective and observable acceptance criteria.
2. Inspect affected interfaces and conventions; resolve material unknowns.
3. Choose a design and pin shared contracts before dependent work.
4. Group changes by coherent outcome and file/module ownership.
5. Dispatch only useful independent workers. One worker is preferable when splitting creates more coordination than work.
6. Integrate in dependency order; test the merged state.
7. Review the actual diff and compare the result against the original request.
8. Record verified outcome and any remaining limitations.

### 6.5 Hard task path and multiple angles

The strong planner receives a **problem brief before designing**: objective, constraints, current architecture, relevant failures, invariants, external interfaces, operational conditions, available evidence, conflicting claims, and decision questions.

Investigate only angles relevant to the decision:

| Angle | Question | Owner |
|---|---|---|
| Correctness | What behavior must remain true, including edge cases? | Test designer/researcher |
| Architecture | Which interface and dependency change resolves the problem cleanly? | Master/planner |
| Failure and recovery | What happens after cancellation, crash, partial success, or stale state? | Failure diagnostician |
| Security/authority | Can data, tools, or permissions cross the intended boundary? | Qualified reviewer |
| Performance/cost | Which operation dominates elapsed time or quota? | Researcher plus deterministic measurement |
| Portability | Which host/OS assumption could invalidate the approach? | Researcher |
| Maintenance | What future change would make this design expensive? | Code reviewer/master |
| User fit | Does this solve the actual request without added friction? | Alignment checker |

These are investigation questions, not eight always-running agents. Start with the two or three angles most likely to change the decision. The master reconciles disagreements and owns the final choice. Workers return consequential discoveries to that owner instead of redesigning shared interfaces independently.

### 6.6 Small experiment protocol

A probe is a skill invoked by the planner, executed by tools or a bounded worker. It is not a new standing agent.

```yaml
probe_id: P-01
question: Can the proposed adapter resume a saved task without duplicating a tool effect?
hypothesis: A durable invocation key and lease prevent a duplicate after restart.
comparison: [existing_serial_path, proposed_resume_path]
fixture: isolated synthetic repository and deterministic provider
maximum_duration_minutes: 20
maximum_model_calls: 0
cash_allowance: 0
permitted_effects: temporary fixture files only
measurement: count of actual writes and receipt IDs before/after restart
success_threshold: exactly one committed write and one canonical outcome
failure_threshold: any repeated mutation or missing uncertain-outcome record
inconclusive_rule: missing crash injection coverage requires a narrower follow-up
cleanup: remove disposable workspace after preserving redacted receipts
decision_if_pass: continue recovery implementation; does not qualify live provider
decision_if_fail: reject this resume mechanism and repair ownership protocol
```

Validate every example against the implemented schema before shipping; examples are contract fixtures, not executed probe evidence.

Use a probe when its result could switch the chosen design and the expected avoided rework justifies its cost. Set the decision thresholds before running it. Record negative and inconclusive outcomes. At most one repeat for an identified measurement defect; repeated inconclusive probes return to planning.

Examples of useful probes: a package import outside Nexus, a receipt read with the recipient's actual grants, one representative latency measurement, a parser against malformed input, or a single compatibility fixture. Examples of waste: benchmarking every model for a typo, repeated web searches after the relevant contract is known, or a toy success used to justify a broad rewrite.

### 6.7 Model and effort policy

Resolve route eligibility before ranking cost:

1. Required authorization and privacy/data destination.
2. Actual account access and billing route.
3. Role/task qualification and tool/schema reliability.
4. Context capacity and supported reasoning effort.
5. Availability, remaining account capacity, deadline, and cancellation behavior.
6. Expected total effort to accepted completion.

| Work | Initial policy intent | Escalation trigger | Downshift condition |
|---|---|---|---|
| Extraction, formatting, diff filtering | Deterministic tools | Parser cannot answer semantic question | Keep model out if computation suffices |
| Bounded implementation with frozen design | Sol low or qualified economical equivalent | Hidden design decision or behavior failure | Contract is clear and checks are meaningful |
| Local bug/medium feature planning | Sol medium; high when ambiguity matters | Multiple interacting causes or uncertain interfaces | Decision resolved into exact tasks |
| Architecture, authority, migration, recovery | Sol high | Evidence remains conflicting or decision exceeds route qualification | Delegate mechanics after decision |
| Exceptional consequential decision | Strongest appropriate authorized route, optional frontier advisor | Explicit qualifying difficulty | Return a concise decision packet to ordinary workers |
| Repetitive test execution | Tool runner | Failure needs interpretation | Wait without model calls |

Do not force a cheap failure before strong planning. Do not assume high reasoning repairs broken transport or missing permission. If the host cannot override model/effort per worker, use its selected model and report the limitation. A prompt saying “use high” is not proof of a setting change.

### 6.8 Subscription-first ranking and fallback

Within qualified authorized subscription routes, prefer the lowest expected quota/time burden that maintains quality. Treat quota units as provider-specific; do not sum unrelated percentages into a fake universal token budget. Route switching itself has context and review cost.

Fallback order: same route after a verified transient recovery; another qualified route within existing allowance and data authority; same-model simpler workflow; coherent milestone/checkpoint; explicit user choice when capacity or spending is required. API credits, automatic top-ups, and another provider's subscription are never assumed.

Store separate values for API cash, subscription usage, local resources, elapsed time, and unknowns. `null` means unknown. Known incremental API cash of zero does not mean the subscription or machine is free.

### 6.9 Qualification and adaptation

Preserve the existing strict API qualification profile for legacy consumers. Add a versioned subscription profile rather than silently weakening its requirements. Benchmark the actual role and task class with supported tools, not just text answers.

The qualification record includes model/provider/version, effort, host/adapter, task distribution, context size, success criteria, critical failures, repair and review effort, usage observability, and expiration conditions. A route is eligible only for the slices it passed. A routing policy change invalidates affected qualifications when it changes the conditions under which evidence was collected.

Reassess when a task grows, a public interface appears, a probe contradicts an assumption, checks fail, or the user changes the outcome. Update only affected tasks and pins. Unchanged completed work remains evidence if its inputs are still valid. No full audit is needed for every follow-up message.

### 6.10 The smallest sufficient next action

The runtime uses a short control loop: **observe → choose the cheapest sufficient next action → act within authority → inspect real evidence → stop, repair, or escalate**. The parent performs the judgment in its existing turn; the loop does not add a mandatory routing-model call.

Before optional work, record its decision question, expected benefit, bounded cost, and stop condition. For XS this can be a single sentence. For a consequential uncertain choice, include it in the decision record. Do not invent numerical probabilities when no data supports them.

| Current condition | Next action | Avoid |
|---|---|---|
| Known mechanical transformation | Existing deterministic tool and a scoped check | Asking a model to reproduce a parser/formatter |
| Missing local fact | Bounded source read/search | Broad research or repeated full-file reads |
| Missing host/API fact | Current official contract or capability probe | Guessing an event, endpoint, price, or available model |
| Two viable designs differ on one uncertainty | Small discriminating probe | Building both complete designs |
| Frozen design with a clear task | Qualified economical worker | Reopening architecture in every child |
| Failed test with actionable trace | Diagnose the earliest evidenced cause | Repeated blind repair prompts |
| All required criteria proven | Finish and record outcome | Cosmetic extra agents, repeated checks without new changes |
| Evidence cannot support the next decision | Stop dependent work or escalate the specific question | Lowering the acceptance standard to fit a budget |

Use a qualitative value-of-information check: **could this read, probe, or delegate change the selected action enough to justify its cost?** If no, skip it. Where measured probabilities exist, expected avoided rework can inform the choice; keep estimates labeled and include the cost of interpreting results.

A repeated-action guard compares normalized tool arguments, source/result hashes, and the question being answered. Repeating an unchanged read or failed operation without new evidence triggers diagnosis or a supported wait; it does not automatically call a stronger model. Different symptoms should not hide the same underlying missing prerequisite.

This loop increases useful verified output by removing unnecessary work while preserving the quality floor. It cannot guarantee a global optimum for every future task. Maintain a small set of qualified alternatives and prefer the simplest non-dominated choice: no other eligible option is clearly better on quality, time, and resource use together.

## 7. Roles, contracts, context, and concurrency

### 7.1 Logical responsibility versus separate agent

Keep the sixteen existing coding responsibilities. A role is instantiated separately only when independent judgment, parallel investigation, or a fresh context is worth the handoff. A combined small-task call must label its outputs and cannot claim independent review of itself.

Every role uses the same task/result envelope and runtime-enforced tool grants. Only implementer, test author, and technical documenter may receive write scope. The master owns design decisions. The runtime owns permission, budget, lifecycle, and acceptance decisions.

### 7.2 Role contracts

Output names below become versioned JSON schemas under packaged `resources/schemas/`. Schema identifiers use hyphenated names; internal role IDs use existing underscores for compatibility.

| Role | Outcome and invocation condition | Inputs → output | Tools/authority | Model policy | Evidence and termination |
|---|---|---|---|---|---|
| `sizer` | Explain route; every material task, usually deterministic/combined | Brief + repo signals + capability → `route-assessment/v1` | Read metadata; no writes/permission changes | Tool first, Sol low for ambiguity | Cited signals and risk overrides; stop once route is justified |
| `researcher` | Answer one bounded code/evidence question when needed | Question + source bounds → `research-card/v1` | Authorized read/search/diff; external lookup only for relevant uncertainty | Sol low/medium | Locators, observed/inferred labels, unknowns; stop when question resolved or cap reached |
| `brainstormer` | Produce meaningfully different options when a decision has alternatives | Problem brief + constraints → `options/v1` | No mutation; no final design authority | Sol medium | Option assumptions, downside, probe needed; zero alternatives is valid |
| `master` | Own the consequential decision | Evidence + options + criteria → `decision/v1` | Read relevant sources; freeze or revise design | Sol high for hard work; combined for XS/S | Chosen option, rejected alternatives, invariants, remaining routine choices; stop on decision or named blocker |
| `test_designer` | Define observable behavior checks before complex implementation | Decision + requirements → `test-design/v1` | Read/search; no product writes | Sol medium/high by risk | Positive/negative/boundary cases and requirement mapping; stop when critical behavior covered |
| `planner` | Produce executable tasks with no unresolved consequential design | Decision + test design + map → `change-plan/v2` | Read/search/diff | Sol medium; high for complex decomposition | Ownership, dependencies, commands, rollback; stop on validated acyclic plan |
| `plan_reviewer` | Challenge executability before medium/high-risk build | Frozen plan + source evidence → `plan-review/v1` | Read-only; may reject, not silently rewrite | Sol medium/high | Findings tied to tasks; APPROVE/REVISE/BLOCK; stop after bounded review |
| `implementer` | Apply one approved coherent change | Worker packet + accessible evidence → `worker-result/v1` | Scoped patch/write/read and approved checks | Sol low/medium; escalate hidden design | Actual diff, receipts, deviations; stop when assigned criteria met or design/scope conflict found |
| `test_author` | Add meaningful tests when behavior needs new coverage | Test design + interfaces → `test-authorship/v1` | Write only owned test fixtures/files | Sol medium | Tests fail on old behavior or valid negative control; stop after coverage contract fulfilled |
| `test_executor` | Run the approved checks | Commands + pinned snapshot → `verification-result/v2` | Deterministic runner/read; no arbitrary product edits | Tools; Sol low only for concise interpretation | Exact argv/cwd/environment/status/raw refs; stop on completion, timeout, or blocked worker |
| `code_reviewer` | Independently inspect actual changes when risk warrants | Diff + decision + verification → `code-review/v2` | Read diff/source/receipts; no patch authority | Sol medium/high | Actionable source-bound findings, independent flag, reviewed revision; stop after risk coverage |
| `failure_diagnostician` | Attribute a failed gate before repair | Failure + receipts + attempted remedies → `diagnosis/v1` | Read/search/receipts; may propose a probe | Sol medium/high | Earliest supported fault, competing causes, next discriminator; stop at actionable owner/repair |
| `documenter` | Describe reviewed engineering behavior when docs change | Reviewed diff + evidence → `documentation/v1` | Scoped technical docs writes only | Sol low | Facts match observed change; no career scope; stop after docs checks and final diff review |
| `alignment_checker` | Compare outcome with original request | Original/steered intent + criteria + result → `alignment/v1` | Read-only; cannot waive failed checks | Combined/tool-assisted for XS; Sol medium for complex | Every criterion satisfied/deferred/blocked with evidence; stop at explicit verdict |
| `skill_curator` | Propose repeatable improvement after repeated evidence | Opt-in redacted run outcomes → `skill-candidate/v1` | Read only; no activation/policy edits | Sol medium, offline/on demand | Provenance, expected benefit, evaluation plan; stop at proposal |
| `frontier_advisor` | Resolve one qualifying compressed hard decision | Decision question + decisive evidence + constraints → `frontier-advice/v1` | Advice only; no routine tools/writes/approval | Strongest authorized qualified route | Options/tradeoff/uncertainty; return to master; not a permanent phase |

The `frontier_advisor` logical contract is included from the beginning; its optional asset and provider invocation are implemented only when needed. No additional standing “style,” “minimax,” “history,” or “scheduler” agent is needed.

### 7.3 Contract inventory and ownership

| Contract | Required content | Owner / compatibility rule |
|---|---|---|
| `runtime-profile/v1` | Activation, route intent, billing allowance, concurrency, repair limits, optional features, ceiling reference | Setup/router; aliases cannot grant access |
| `manifest/v1` | Package version, resource hashes, compatible schemas, supported adapters | Release builder; reject missing assets |
| `project-profile/v1` | Purpose, conventions, roots, evidence refs, command refs, restrictions | Onboarding; local identity is separate |
| `host-capabilities/v1` | Every capability status, version, source/probe, observed time | Host adapter; unknown is explicit |
| `auth-observation/v1` | Method, billing, opaque identity, confidence, expiry/refresh status | Provider adapter; never secrets |
| `task-brief/v1` | Original request ref/hash, interpretation, exclusions, constraints, criteria, uncertainty, steering version | Intake; original is immutable |
| `route-assessment/v1` | Size/risk/uncertainty, eligible/excluded routes, chosen effort, estimate | Router; reject unknown enum |
| `decision/v1` | Question, considered options, choice, rationale, invariants, allowed local choices | Master; versioned on material change |
| `probe/v1` | Question, fixture, bounds, thresholds, cleanup, decision mapping | Planner; effects require authorization |
| `change-plan/v2` | Tasks, dependency graph, scope, checks, rollback, criterion coverage, policy version | Planner; canonical hash binds approval |
| `worker-task/v1` | Section 7.4 envelope and execution contract | Runtime; refs must be resolvable |
| `worker-result/v1` | Actual changes, checks, status, deviations, usage, next action | Worker; runtime validates claims |
| `verification-method/v1` | Criterion, independent oracle, method, environment, negative control, coverage limits, snapshot/results | Test designer/runtime; acceptance validates applicability |
| `tool-receipt/v2` | Operation identity, args, run/plan/workspace, snapshots, outputs, outcome | Broker; immutable after finalization |
| `checkpoint/v1` | Intent, pins, tasks, authority refs, budgets, uncertain calls, next action | Runtime; cannot confer new permission |
| `continuation/v1` | Owner, scheduler reference, eligible time basis, status, cancellation epoch | Runtime/scheduler; no time invented |
| `history-fact/v1` | Statement, source, scope, evidence status, validity, supersession | History module; never an executable instruction |

Use JSON Schema with required fields, explicit enums, bounded strings/arrays, and `additionalProperties: false` for authority-bearing payloads. Optional non-authority telemetry may live in a namespaced extensions object with size limits. Validate both ingress and egress. Unknown future contract versions produce a compatibility error, not silent field dropping.

Each approved change plan embeds a `verification-method/v1` record for every substantive criterion; `worker_task.verification[].method_refs` identifies the plan-contained records. The complete relevant methods are included in the worker packet or expanded through its validated plan grant. XS can embed a compact method directly. Acceptance rejects a missing method binding.

Canonical hashing uses one documented JSON serialization: UTF-8, sorted object keys, compact separators, no nonfinite numbers, normalized schema-defined paths, and stable ordering for fields whose semantics are sets. Hash the full authoritative plan envelope, including repository snapshot, checks, scope, policy/resource versions, and decision reference. Hashes identify content; they do not create access rights.

### 7.4 Worker packet

```yaml
schema: worker-task/v1
task_id: W-001
project_id: local-uuid
run_id: run-uuid
plan_ref: artifact:plan-hash
plan_hash: sha256:...
authorization_ref: grant:...
objective: One observable outcome
why: User requirement and decision reference
acceptance_criteria: [{id: AC-01, statement: Observable condition}]
workspace:
  workspace_id: workspace-uuid
  expected_revision: commit-or-snapshot-id
  baseline_hash: sha256:...
context:
  inline_critical: {}
  refs: [{id: artifact:..., hash: sha256:..., access_grant: grant:...}]
dependencies: []
ownership: [relative/file.py]
allowed_changes: [Concrete behavior to implement]
invariants: [Behavior that must remain true]
exclusions: [Related work outside this assignment]
allowed_local_choices: [Private helper names consistent with repository style]
style_refs: [repository-profile:v1]
tools: [filesystem.read, patch.apply, tests.run]
route_pin:
  provider: selected
  requested_model: available-model-id
  confirmed_model: null
  requested_effort: supported-effort-value
  confirmed_effort: null
  confirmation_source: null
  identity_status: requested_only
  capability_manifest_hash: sha256:...
verification:
  - id: V-01
    method_refs: [plan:AC-01]
    argv: [python, -m, pytest, tests/test_feature.py, -q]
    cwd: .
    timeout_seconds: 120
    expected_exit_code: 0
budgets: {max_attempts: 2, max_tool_calls: 20, deadline_ref: budget:...}
stop_conditions: [missing_essential_evidence, ownership_conflict, design_change]
return_schema: worker-result/v1
```

All example IDs/hashes are placeholders, not approval records. Runtime admission fills and validates actual pins. Never pass a packet with unresolved consequential design, inaccessible essential evidence, an absolute source-machine path, or a tool permission inferred from prose.

Result fields: `task_id`, `status` (`COMPLETE`, `PARTIAL`, `BLOCKED`, `FAILED`, `CANCELLED`), `base_snapshot`, `result_snapshot`, `changed_paths`, `diff_ref`, `criterion_results`, `tool_receipts`, `checks` with actual exit codes, `deviations`, `unknowns`, `usage` including unknown fields, `next_action`. Worker `COMPLETE` means its assignment is satisfied; only acceptance can certify the overall run.

### 7.5 Context construction and compaction

Protected data: original objective and steering version, relevant constraints, current decision, criterion IDs, plan/approval hashes, exact scope, budget state, dependencies, pending/uncertain invocations, cancellation epoch, source and receipt identities. These fields are never silently summarized away.

Packet construction:

1. Select the role contract and assigned task.
2. Add protected fields and minimal project/style profile.
3. Include small decisive evidence inline; add hash-bound references for larger material.
4. Prove that the recipient can read every essential reference under its actual grants.
5. Estimate token size and reserve room for tools/output. If protected material cannot fit, split the task or reject dispatch.
6. Record packet hash, source freshness, estimated versus reported tokens, and role acknowledgment.

An acknowledgment confirms task identity, owned scope, accessible references, and identified blockers. It need not be a separate model call. Before a compaction/session boundary, save the authoritative state and a compact resume packet. On rehydration, re-read pins and relevant current files; a memory summary cannot override changed source or authorization.

Use deterministic repository maps for symbols and structure. Use semantic summaries only where interpretation saves work. A summary retains conflicts, omissions, and source locators. A stale summary is not repaired by appending more prose; invalidate it and rebuild affected entries.

### 7.6 Parallelism and integration

Initial release: parallel read-only investigations where helpful; serial mutation. Later concurrent writes require all of the following:

- An acyclic dependency graph with frozen shared interfaces before workers begin.
- Separate workspaces/snapshots and one owner per path/module.
- A run-wide reservation transaction before each child call, including expected verification/integration work.
- A lease/fencing token for each active task; stale owners cannot submit mutations.
- Diff results pinned to each worker's base snapshot, with an integration owner.
- Deterministic merge order and rejection/revalidation when intervening changes affect assumptions.
- Final checks on the integrated snapshot; individual worker checks cannot certify the merged state.
- Cancellation propagation and handling for failed siblings. Preserve successful independent evidence when still valid.

Default future concurrency is `min(configured_limit, host_limit, provider_limit, budget_admission, independent_ready_tasks)`. Missing limits mean conservative serial execution. Do not assume this chat's four available agent slots changes the legacy runtime's two-child grant cap or serial Codex provider.

### 7.7 Research integration

If a coding decision needs broad research, issue a read-only request to the existing `deep-research` entry point when available. Import a typed packet with claims, primary sources, source dates, uncertainties, and applicability. Its research specialists remain owned by that workflow. If it is absent, Daily Coder uses its bounded researcher or records a missing capability. A research recommendation cannot authorize code writes or replace repository validation.

## 8. Writing style and repository conventions

### 8.1 Small profiles, explicit provenance

Keep three separate inputs: the user's communication preferences, the repository's coding conventions, and the current task's audience/format. Repository requirements govern code structure and validation. Personal writing preferences shape explanations when compatible with the task. A supplied example is evidence of a preference, not permission to remember unrelated personal facts.

A `StyleProfile` contains an ID/version, scope (`user`, `project`, `task`), approved rules, example references, provenance (`explicit`, `approved_example`, `tentative`), and update date. Tentative preferences are task-local until approved for persistence. Store the optional user profile outside the portable kit's release archive; copy only a generic default.

The already-producing model receives a short profile, such as: “Lead with the outcome. Use direct practical language. Keep repeated points out. Preserve uncertainty. Follow the target repository's vocabulary.” Run deterministic lint only on relevant authored artifacts. A separate semantic style review is optional for important public documentation, never a default pass on every message.

### 8.2 Representative examples

| Input or situation | Desired output | Preserved meaning |
|---|---|---|
| “make it lighter but when its hard look at all angles” | “Use a short path for routine work. For difficult decisions, investigate the relevant risks and compare viable approaches before implementation.” | Both efficiency and depth |
| “maybe do a min test to see if worth it” | “Run a small experiment when its result could change the decision.” | A probe is conditional, not mandatory |
| A failed verification | “The parser change is in place. The empty-input check passes; the Windows path check remains unverified because that environment is unavailable.” | Honest status without inflated success |
| Repository uses snake_case and existing helpers | Extend those helpers and naming patterns | No unsolicited personal style rewrite |
| User says “keep explanations shorter” | Update the current style scope and show the changed rule | No silent global personality learning |

The shared profiles in `agents/shared/agent-core/profiles/style/` and `docs/shared-toolkit/style-profiles.md` are reuse candidates. Preserve semantic invariants during style edits. Do not turn the user's typos into a writing style.

## 9. Authority, verification, history, and continuation

### 9.1 One execution boundary

The host can propose actions; the runtime admits them. Native adapters may use host reads and orchestration, but certified mission writes and command execution go through structured Mark 2 gateway calls. Do not grant delegated host agents an unrestricted shell or filesystem writer for a certified mission. If a host cannot constrain that path, use bridge-assisted execution; a host-produced patch may instead be imported as an unverified proposal, validated, and applied by the broker. Post-hoc hooks do not make a bypassed write authorized. Permissions are the intersection of the user's task authorization, repository restrictions, role scope, parent grant, runtime policy, and any required plan approval. Host permissions and organizational policy remain independent upper bounds.

Preserve current bridge/PolicyGateway approval requirements during migration. A future compact XS/S approval path is a **reviewed policy change**, not a shortcut around the legacy gate. In Mark 2, a saved authorization envelope can cover necessary reversible actions and bounded repairs within an exact scope. It does not cover changed objectives, new data destinations, additional spending, destructive actions, or broadened ownership. Record the authority source and reason for any additional question.

Mark 2's standalone CLI owns its authenticated runtime boundary; it does not require the user to set `IDE_BRIDGE_ACTIVE`. The Nexus compatibility adapter calls it through the supported bridge. Environment flags alone never confer authority.

### 9.2 Runtime lifecycle and state

```mermaid
stateDiagram-v2
    [*] --> INTAKE
    INTAKE --> READY: brief and route valid
    READY --> INVESTIGATING: decision needs evidence
    INVESTIGATING --> PLANNED: decision resolved
    READY --> PLANNED: compact plan sufficient
    PLANNED --> WAITING_APPROVAL: required approval missing
    WAITING_APPROVAL --> READY_TO_BUILD: exact plan authorized
    PLANNED --> READY_TO_BUILD: valid existing authority
    READY_TO_BUILD --> EXECUTING: grants, pins, budget, worker ready
    EXECUTING --> VERIFYING: scoped work complete
    VERIFYING --> REVIEWING: required checks complete
    REVIEWING --> ACCEPTED: acceptance passes
    VERIFYING --> REPAIR: attributable failure
    REVIEWING --> REPAIR: actionable findings
    REPAIR --> PLANNED: revised plan required
    REPAIR --> EXECUTING: bounded repair already authorized
    EXECUTING --> CHECKPOINTED: capacity or session boundary
    CHECKPOINTED --> READY: resume conditions valid
    READY --> BLOCKED: prerequisite missing
    EXECUTING --> UNCERTAIN: remote outcome unknown
    UNCERTAIN --> CHECKPOINTED: verified reconciliation
    READY --> CANCELLED: owner cancels
    EXECUTING --> CANCELLED: cancellation acknowledged
    ACCEPTED --> [*]
```

Also persist `PAUSED`, `FAILED`, and `PARTIAL` outcomes where appropriate. `PARTIAL` describes useful preserved results, not success. Every transition stores prior state, event ID, actor, reason, contract version, and relevant evidence. Compare-and-swap the state revision and owner lease in one transaction. A child result with an old fencing token is retained as evidence but cannot mutate current state.

### 9.3 Local store design

Use one new SQLite file per project. Minimum tables:

| Table | Purpose and important uniqueness |
|---|---|
| `projects` | Local identity and binding version |
| `tasks` | Logical objective, current state, steering version, cancellation epoch |
| `runs` | Attempt/engine/resource pins under a task |
| `plans` | Immutable content hash, criteria, scope, decision |
| `authorizations` | Grant identity, exact plan/scope binding, source, expiry/revocation |
| `work_items` | Dependencies, owner, base/result snapshots, status |
| `invocations` | Unique operation key, provider ID, remote outcome, usage settlement |
| `tool_receipts` | Unique execution identity and immutable result reference |
| `events` | Append-only sequence with idempotency key |
| `budget_reservations` | Root allocation, child reservation, settlement/unknown exposure |
| `leases` | Active task/workspace owner with monotonically increasing fencing token |
| `continuations` | Saved scheduler reference, eligibility basis, cancellation epoch |
| `history_facts` | Scoped provenance, source hashes, validity, supersession |
| `setup_transactions` | Installer manifests/backups for reversible setup |

Do not store large raw outputs directly in every event. Store content-addressed artifacts with hash and byte length. Use atomic writes, restrictive permissions, integrity checks, and bounded retention. SQLite is the local authority; filesystem projections are rebuildable views. Cross-machine distributed writes are out of scope.

### 9.4 Execution and verification receipts

A receipt binds: project, logical task, run, work item, plan hash, authorization reference, role, operation key, exact argv or patch identity, working directory, environment/image digest, baseline/result snapshots, start/end times, exit status, truncation status, output references, tool version, and finality (`final`, `uncertain`, `cancelled`, `partial`). Avoid secrets in command arguments; redact outputs without erasing failure meaning.

Snapshots cover relevant tracked and untracked inputs. If `.git` or hidden files are excluded by the worker, commands requiring them cannot silently run against an incomplete snapshot. Declare exclusion rules and missing-input behavior. Verification that depends on omitted configuration must either include an allowed sanitized version or remain blocked. No test can certify code it did not execute.

When documentation or formatting changes after review, invalidate the relevant evidence and apply proportional checks again. A doc-only final edit need not rerun unrelated expensive integration tests, but it must receive its own scope/link/meaning checks and cannot invalidate code provenance.

### 9.5 Acceptance predicate

For a live change task, acceptance requires:

1. Current intent and all required criteria mapped to evidence.
2. Valid plan/authorization and no unresolved consequential design choice.
3. Actual changes inside the approved scope, with all planned required writes accounted for.
4. Required verification on the final relevant snapshot after the latest affected write.
5. Successful exact approved commands, with output/file expectations satisfied where specified.
6. Required independent review bound to the current diff and resolved findings.
7. Alignment with original intent and later steering.
8. No unresolved provider/tool outcome that could still change the result or cost accounting.
9. Final artifacts, limitations, and usage status persisted.

For a read-only code question, acceptance is a supported answer with relevant source evidence and uncertainty; no execution receipt is required unless execution was necessary to answer it. For a manual patch, report `DRAFT_PATCH_UNVERIFIED`, not a runtime-accepted implementation. Simulated provider success always remains `SIMULATED`.

### 9.5.1 Verify the method as well as the result

A passing command is only useful if it tests the right behavior with a trustworthy expectation. Add a `VerificationMethod` record to each substantive criterion. On XS, the same information can be a short embedded object; no separate model call is needed.

Required fields: `criterion_id`, `behavior_under_test`, `method_kind`, `oracle_source`, `required_inputs`, `fixture_or_environment`, `expected_observation`, `counterexample_or_negative_control`, `coverage_limits`, `independence_level`, `snapshot_ref`, and `result_receipt_refs`. An **oracle** is the source of the expected answer: user requirement, reviewed specification, reference calculation, protocol contract, or trusted known behavior. It must not be merely the implementation's own output.

| Work being verified | Appropriate method | What would be insufficient |
|---|---|---|
| Typo/mechanical edit | Diff and exact intended text/scope check | A full unrelated suite as the only proof |
| Behavioral bug | Reproduce old failure, assert intended behavior and relevant boundaries | New assertion that only echoes internal implementation |
| Refactor | Invariant/compatibility checks, representative end-to-end behavior | Compilation alone |
| Parser/transformation | Known fixtures, malformed/boundary cases, properties where useful | One happy-path example |
| Authorization/security boundary | Denial/escape tests and review of the enforcement path | Prompt text saying access is restricted |
| Performance claim | Same workload/environment, warm/cold separation, repeated measurements and variance | One favorable timing or excluding startup/review cost |
| Recovery/idempotency | Fault injection around the external-effect boundary; count actual effects | Mocking away the point where duplication could occur |
| UI behavior | Actual interaction/state checks and visual inspection when appearance matters | DOM existence without testing the requested interaction |
| Model routing/quality | Representative held-out tasks, calibrated rubric, required outcome evidence | Model self-confidence, brand reputation, or public benchmark alone |
| Answer/explanation | Correct source interpretation, conflicting evidence retained | A citation to a page that does not support the claim |

Before accepting a check, verify that the test selector collected/executed relevant cases, the intended code path ran, fixtures represent the claimed scope, and expected values came from an independent requirement or reviewed oracle. For a regression test, demonstrate failure on the old behavior or a targeted negative control when safe and proportionate. Do this in a disposable snapshot; never revert the user's live workspace to manufacture a baseline.

Record preexisting failures separately from new failures. Compare against the pinned baseline under the same environment. A flaky check is inconclusive until characterized; rerunning until green without retaining failures cannot establish acceptance. Skip/xfail/no-tests-collected results do not count as passes for required criteria. A valid existing test may be reused without adding a redundant new one.

An independent review means a distinct judgment context with access to actual evidence, not necessarily a different vendor. Reviewers can share blind spots, so external behavior checks and negative cases remain necessary. Model graders use frozen rubrics, are calibrated against reviewed examples, and cannot waive deterministic failures. The implementation author cannot silently change the expected result or rubric to make the change pass.

Acceptance first validates **method applicability**, then evaluates **the observed result**, then checks **scope and freshness**. If the method does not prove the criterion, the status is `INSUFFICIENT_EVIDENCE` even when exit status is zero.

### 9.6 Failure handling table

| Failure class | Immediate action | Retry/repair rule | Completion consequence |
|---|---|---|---|
| Task ambiguity | Identify the outcome-changing uncertainty | Ask one focused question; continue independent work | Dependent task waits |
| Invalid model schema | Preserve invalid response and validator errors | One bounded format repair if safe; then route/contract diagnosis | No tools executed from invalid fields |
| Missing essential context/grant | Stop before dispatch or next dependent tool | Correct authorized reference/grant once; no repeated blind reads | Actionable context blocker |
| Stale plan/approval | Reject mutation | Replan affected scope and obtain required binding | Old success cannot authorize new plan |
| Policy denial | Preserve exact denied capability/reason | No retry with disguised command or role | Supported resolution required |
| Worker unavailable | Run bounded readiness diagnostic | Start only authorized existing resources; do not silently install/pull | Check remains unverified |
| Expired auth | Supported refresh or checkpoint | One precise user action if needed | Same identity/billing revalidated |
| Known rejected transport request | Preserve rejection evidence | Bounded backoff if idempotent and within allowance | No invented accepted usage |
| Unknown remote acceptance | Mark UNCERTAIN and retain reservation | Reconcile using provider evidence; no automatic replay | Blocks dependent mutation/settlement |
| Rate limit/quota exhaustion | Checkpoint and stop dispatch | Resume only after all relevant windows permit | No fixed five-hour reset assumption |
| Failed behavior test | Diagnose earliest supported cause | At most two local repair attempts before replan; cap configurable | No success until reverified |
| Integration conflict | Preserve both worker results | Integration owner resolves or asks planner for design change | Recheck integrated snapshot |
| Cancellation | Increment cancellation epoch, stop new work, signal active tools | Reconcile already-started operations; no hidden restart | CANCELLED or UNCERTAIN until settled |
| Hook failure | Use explicit fallback for optional optimization | Authority gate failure still denies execution | No security dependence on a soft hook |
| Disk full/corrupt state | Stop new effects, preserve recoverable artifacts | Restore only through validated recovery procedure | Never fabricate a checkpoint |

Attempts are bounded by category, not a single counter that hides repeated infrastructure failures. The default two repair attempts is a tunable initial limit; an extension requires a reason and available authority/capacity, not an automatic restart loop.

### 9.7 Repository history and fresh chats

Remember project purpose, conventions with source refs, reviewed architecture decisions, known test commands, accepted task summaries, unresolved blockers, and validated failure lessons. Each fact has provenance, source revision/hash, evidence status, scope, creation time, last validation, and supersession.

Do not remember credentials, raw personal messages, unrestricted full transcripts, or code copied into a personal profile. Task artifacts stay local and ignored by default. Curated decisions may be committed deliberately when appropriate for the repository. Personal style is separately scoped and opt-in.

A fresh chat loads the small project profile and a bounded relevance search over history. Current task instructions and current repository evidence take precedence over old conclusions. A past plan approval is only valid for its exact scope and pins; it is not a permanent project permission.

Default retention proposal: durable decisions and accepted summaries persist until superseded or deleted; raw logs expire after 30 days only when the run is settled and no audit/legal/project retention requirement says otherwise; unresolved calls, approvals, and evidence needed to explain active work are not garbage-collected. This is configurable and should be visible during setup. Deleting history is an explicit operation with a preview; it never silently removes active authority records.

### 9.8 Checkpoint and continuation contract

A checkpoint includes logical task ID, original objective and steering, chosen approach, exact plan and grants, project/workspace identity, current file hashes/revision, completed/pending work, dependencies, relevant receipts, uncertain invocations, reservations, account/billing observation, cancellation epoch, next action, and required user decisions.

Resume algorithm:

1. Load the checkpoint through the project binding and verify schema/artifact hashes.
2. Acquire the task lease; reject a duplicate active owner.
3. Check cancellation/pause and scheduler generation before dispatch.
4. Validate current authority, plan/resource/provider pins, workspace changes, and essential evidence access.
5. Refresh metadata for auth and all limiting quota windows; preserve unknowns.
6. Reconcile unfinished invocations without duplicating effects.
7. Reuse valid completed results; invalidate only affected tasks/evidence.
8. Admit the next task with sufficient budget for its checks and a new checkpoint.
9. Resume in the same logical task; create a fresh model context only if needed.

### 9.9 Supported continuation mechanisms

| Environment | Proposed mechanism | Prerequisites and limitations |
|---|---|---|
| Codex desktop with native scheduling tool | Persist a task-associated wake-up referencing the checkpoint | App/machine/project availability, account allowance, current permissions; verify first scheduled run |
| CLI with explicit supervisor service | Optional local scheduler invokes `mark2 resume --eligible` | User opts into service; OS startup/restart behavior tested; no always-on service in M1 |
| Host with supported task queue | Adapter stores native job ID and checks eligibility in core | Host version/account-specific proof required |
| Host without a wake mechanism | Exact manual resume instruction and durable checkpoint | Do not promise background work |
| Browser-only host | Downloadable/redacted continuation packet for a later capable host | No claimed local process or quota access |

Official scheduled-task documentation describes chat continuation and local project requirements, including that local scheduled work needs the machine and app available. Scheduling does not itself prove that a saved coding task is eligible to resume. [Scheduled tasks](https://learn.chatgpt.com/docs/automations).

Persist an eligible wake time only from reset/backoff evidence. Multiple limits use the latest blocking reset; unknown limits require bounded status checks or manual continuation. Opening a new chat does not replenish shared quota. No identity rotation, allowance bypass, or provider replay is part of this design.

Cancellation makes pending wake-ups inert immediately by epoch check, then removes/disables the scheduler record where supported. A failed scheduler deletion cannot restart canceled work because eligibility is enforced by core. Notifications are for meaningful changes, milestones, failures, completion, or required action; unchanged waiting stays quiet.

## 10. Hooks, local tools, budgets, and evaluation

### 10.1 Minimal hooks

All events below are **adapter mappings**, not universal lifecycle names. The first release works through explicit runtime calls. Optional hooks must be version-qualified and have a measured reason to exist.

| Need | Codex candidate event from current docs | Input/scope/output | Proposed timeout and behavior | Failure policy / frequency / removal |
|---|---|---|---|---|
| Load active project pointer | `SessionStart` | Active project ID/checkpoint ref only; ≤1 KiB context | 250 ms target, 1 s hard cap; zero model calls | Optional fallback to explicit activate; once/session; remove managed entry |
| Save essential state | `PreCompact` or explicit checkpoint | Existing runtime state, no transcript rewrite; ≤256 B status | 1 s hard cap; durable transaction | If needed to continue safely, stop dispatch on failed checkpoint; once/boundary |
| Invalidate map entries | `PostToolUse` for supported filesystem effects, or broker event | Changed paths/hashes only; no context on success | 100 ms target, bounded queue | Rebuild on demand if optional hook fails; debounce; no full scan |
| Finish/checkpoint status | `Stop` plus explicit runtime finalization | Task ID and last event; no model review | 1 s hard cap; no recursive turns | Do not infer task completion from chat stop; remove managed entry |
| Cancellation signal | `Interrupt` where available, plus explicit cancel | Task ID/cancellation epoch | Fast acknowledgment; core handles propagation | Host signal is supplementary; explicit cancel always works |

The event names and trust behavior are documented for Codex; exact installed build compatibility remains a release check. Multiple matching hooks can run, so deduplication uses event IDs. On-disk configuration alone does not prove a session loaded it. [Codex hooks](https://learn.chatgpt.com/docs/hooks).

Each shipped hook manifest records host/version range, real event, matcher, input schema, output bound, timeout, blocking/background behavior, error policy, model-call count (zero for these hooks), expected frequency, and uninstall transaction. Other IDEs need their own official event mapping; unknown events are not emitted into configuration.

Avoid pre-tool catch-all mutation classifiers as the primary authority boundary. Prefer core broker enforcement. Do not scan the whole repository, run large tests, route through a model, or apply style review on every prompt or edit. Optional output reduction happens inside the broker where the complete evidence can be preserved; do not assume arbitrary host traffic interception.

### 10.2 Deterministic local helpers

| Job | Reuse or implementation | Limits/invalidation | Proof of usefulness |
|---|---|---|---|
| Code search | `rg`, existing search helper | Respect ignore/security scope; bounded matches | Same relevant sources found with less repeated reading |
| Repository map | Existing AST outline for Python; manifest/path map for other languages initially | Source hash and parser version; no imports of target code | Stale symbols rejected after edits |
| Log/diff reduction | Existing result reducer with raw artifact | Preserve exit status, failures, truncation, expansion grant | Large failure logs still expose decisive error |
| Schema and plan checks | JSON Schema and deterministic DAG/path validator | Version-pinned resources | Invalid scope/dependency/enum rejected before inference |
| Mechanical edits | Existing formatter/codemod or narrow patch | Exact owned scope; inspect actual diff | Behavior unchanged except intended transformation |
| Web/API extraction | Connected source or authorized HTTP client; structured parser | URL, timestamp, status, source hash, extraction bounds | Truncated/incomplete retrieval cannot masquerade as full evidence |
| Usage accounting | Existing aggregation concepts plus root reservations | Known/estimated/unknown labels | No double counting children; unknown cost stays unknown |
| Wait/test supervision | Ordinary subprocess/process control | Timeout, output/resource caps, cancellation | No model calls merely to poll a running test |

No daemon, vector database, local model, GPU workload, browser automation framework, or remote worker is needed for the first release. Add one only after a repeated workload shows a net benefit including setup, startup, CPU, RAM, disk, energy, network, and maintenance.

### 10.3 Task budgets and five-hour target

Five hours is the preferred end-to-end target for a substantial work cycle, not the delivery estimate for the whole Mark 2 overhaul. It includes investigation, planning, implementation, integration, checks, and closeout. Smaller tasks should finish promptly.

Initial configurable planning envelopes below are **uncalibrated starting points**, not measured guarantees or spending authority:

| Class | Planning guidance | Execution/repair guidance | Checkpoint guidance |
|---|---|---|---|
| XS | Existing parent turn; no standalone planning call | One bounded edit; one attributable repair if needed | Tiny result record |
| S | Roughly 5–15% of expected effort | One coherent worker; up to two repair attempts | Before a session/capacity boundary |
| M | Roughly 15–25% for unknowns/design | Bounded tasks; serial writes initially | After each accepted coherent unit |
| L/XL | Allocate substantial early effort to decisive unknowns | Milestones, critical path, independent work only | At every integration milestone and before expensive phase |

For a representative five-hour cycle, begin with a tentative allocation of 45 minutes investigation/decision, 30 minutes planning/contracts, 120 minutes implementation, 75 minutes integration/verification, and 30 minutes contingency/closeout. Reallocate based on evidence; these are timeboxes, not permission to skip checks. If the accepted scope will not fit, deliver a coherent verified milestone and keep the remaining scope explicitly pending.

Track wall-clock deadlines, task resource ceilings, subscription reset windows, and model effort separately. High or uncapped subscription token allowances may be supported by a reviewed configuration, while tool calls, retries, cancellation, per-request limits, and provider policies remain bounded. Do not encode “unlimited” as an invisible magic number in new contracts; use an explicit mode and retain legacy sentinel translation only at the compatibility boundary.

Before expensive phases, reserve estimated execution plus verification/checkpoint capacity. If usage metadata is unavailable, label estimates uncertain, limit admissions, and checkpoint early. A root reservation includes parent/children, context preparation, retries, review, and integration. Uncertain provider acceptance retains its reservation until reconciliation.

### 10.4 Orchestration overhead budget

Collect baseline measurements before setting final promotion thresholds. The following are explicit candidate targets to validate, not existing performance claims:

- Resident Mark 2 entry point: at most 500 words; optional active project profile approximately 1,000 tokens or less before evidence expansion.
- XS: zero mandatory delegate calls; at most one compact planning/implementation response in addition to actual tool-driven work.
- No model calls for waiting, schema validation, hashing, status aggregation, or routine hook execution.
- Optional hook steady-state median below 100 ms and p95 below 250 ms on the reference machine; disable an optimization that persistently misses its budget without required benefit.
- Tiny-task median wall-time/usage overhead within 10% of the matched simple baseline, or a justified absolute allowance measured separately for short tasks.
- Admit an extra worker only when expected saved critical-path time or improved required reliability exceeds packet/merge/review cost.

Report startup latency, resident instructions, tool-schema load, repeated reads, packet size, handoff count, hook runtime, integration effort, human interventions, and failure attribution separately. If the optimized system is slower on tiny tasks, simplify it before promotion.

### 10.5 Benchmark and qualification plan

Compare three systems on matched repositories and tasks: current Daily Coder, a strong single-agent baseline with equivalent tools/authority, and Mark 2 adaptive routing. Do not handicap the baseline with worse context or omit its review cost.

Start with ten diagnostic fixtures to catch gross defects. Then use a proposed qualification set of at least 100 distinct representative tasks, repeated where stochastic behavior matters, with a held-out portion never used to tune the route. Preserve the existing resolver's strict requirements for legacy qualifications; a smaller pilot proves feasibility only. Include tiny edits, local bugs, medium features, refactors, high-risk small diffs, incomplete context, unavailable providers, and recovery failures.

Record verified completion rate, critical violations, total cost/usage per accepted result, time distribution, repair/escalation rate, review effort, human interventions, and orchestration-caused failures. Stratify by task class/risk and show uncertainty intervals; one blended average can conceal a broken class. Count failed attempts and setup amortization.

Promotion requires no critical authority or data-isolation violations, no unresolved correctness regression on release fixtures, a predeclared quality noninferiority criterion, and a material measured improvement in the intended dimension. Candidate threshold: 15% lower end-to-end usage or elapsed time with no statistically supported quality degradation; calibrate power and margin before the held-out run. If evidence is inconclusive, keep the simpler qualified route. A self-proposed prompt/routing improvement cannot grade or activate itself.

### 10.5.1 Optimize accepted outcomes, not activity

The primary productivity measure is **verified task outcomes per wall-clock hour**, stratified by task class and risk. Supporting measures are total model usage per accepted outcome, incremental cash per accepted outcome, human interventions, rework, and operational failures. Code lines, number of agents, token consumption, and test count are not success metrics.

Normalize comparisons by matched tasks and report failed attempts in the denominator/cost. Show medians and tail latency, not only averages. Track estimates versus actuals so the router learns whether another delegate, a stronger planner, or a local helper pays for itself. Keep feedback as versioned data/proposals; it cannot rewrite policies or acceptance criteria automatically.

Cache only content whose identity and freshness can be checked. Separate static role instructions from task-specific evidence so provider-supported caching can help, but never assume a discount or cache hit without reported evidence. Count context sent/read even when a local computation used no model. Optional semantic summaries must be cheaper to create and validate than repeated direct reads for the actual workload.

Review regressions on relevant model/adapter/prompt/schema changes, plus a bounded periodic qualification check when explicitly scheduled. Ordinary tasks collect cheap telemetry; they do not rerun the benchmark suite. A drop in reliability disables the affected optimization profile and returns to the qualified baseline for new tasks.

These choices follow the general guidance to start with simple composable workflows and add complexity only when justified; the cited article is historical architecture guidance, not evidence of current host capability. [Anthropic engineering guidance](https://www.anthropic.com/research/building-effective-agents). Task-specific, calibrated evaluation is supported by [OpenAI evaluation guidance](https://developers.openai.com/api/docs/guides/evaluation-best-practices). Mark 2's benchmark runner remains local and provider-neutral; it does not depend on the hosted Evals service. A compact repository map has a maintained precedent in [Aider's repository-map documentation](https://aider.chat/docs/repomap.html); measured benefit on this system remains a qualification requirement.

### 10.6 Scenario acceptance catalog

Each scenario must produce a reproducible fixture, observed result, and receipt/report. `A` identifiers are referenced by roadmap tasks and the requirements map.

| ID | Scenario | Required observable evidence |
|---|---|---|
| A01 | Fresh supported-host chat | Correct root/host discovery and small entry point; no unrelated history |
| A02 | Copy kit to unrelated repository | No Nexus path dependency; independent project UUID/state; conventions preserved |
| A03 | Trivial edit | Compact workflow, scoped diff, proportionate check, no ceremonial delegates |
| A04 | Minor behavior fix | Meaningful reproduction/regression and boundary case on final code |
| A05 | Medium feature | Frozen interfaces, coherent tasks, integration checks pass |
| A06 | Large refactor | Decision record, invariant coverage, milestone evidence, rollback |
| A07 | One-line high-risk change | Risk override, qualified decision/review, negative tests |
| A08 | Economical model unavailable | Truthful qualified fallback; no unapproved API cash |
| A09 | No subagents/overrides | Useful serial same-model path; actual route reported |
| A10 | Very large repository/context | Bounded map, accessible expansion, protected intent survives compaction |
| A11 | Worker receipt reference | Recipient can read essential evidence; denied reference blocks before inference |
| A12 | Concurrent implementation | No lost edits, lease and budget enforcement, merged snapshot checks |
| A13 | Crash/cancel/unknown remote result | Durable uncertainty, no duplicate effects, correct recovery status |
| A14 | Bridge/hook mismatch | Specific diagnostic and supported fallback; no flag/identity bypass |
| A15 | Voice and code conventions | Approved examples/rules followed without changing meaning or architecture |
| A16 | Simulation versus live | Separate statuses; mock never certifies live completion |
| A17 | Upgrade/rollback | Versioned resources, preserved state, tested reader compatibility |
| A18 | Cost optimization | Matched baseline, held-out quality and total-cost evidence |
| A19 | Steering changes intent | Affected tasks/evidence invalidated; unrelated valid work preserved |
| A20 | Hard task to low-effort worker | Complete decision brief first; bounded executable packet with no hidden design |
| A21 | Subscription first | Auth/billing route visible, paid fallback denied without allowance |
| A22 | Five-hour target | Estimate includes checks; honest verified milestone if full scope cannot fit |
| A23 | Quota exhausted early | Checkpoint and eligibility based on all limiting windows |
| A24 | Cross-session task | Same logical task, current authority, preserved decisions, no full restart |
| A25 | No automatic resume | Exact working manual continuation; no claimed scheduler |
| A26 | Auth expiry | Supported refresh or one focused action; account/billing rechecked |
| A27 | Cancel pending wake | Saved wake disabled or inert; stale generation cannot dispatch |
| A28 | Activate/deactivate | Correct task/chat/repo scope; other project rules unaffected |
| A29 | New repo and new chat | Shared kit reused, project history isolated and relevant |
| A30 | Tiny-task overhead | Measured close to simple baseline; optional machinery removed if worse |
| A31 | Deterministic preprocessing | Equivalent required evidence; lower measured model load; local cost reported |
| A32 | Repeated read/source change | Valid cache reused; stale relevant entries invalidated |
| A33 | Slow/failing/unavailable hook | Explicit fallback, no recursion, no authority loss |
| A34 | Excessively fine task split | Granularity check combines tasks when overhead dominates |
| A35 | Space/Unicode/Windows path | Bootstrap, packet paths, argv, and packaging operate correctly |
| A36 | Malicious/stale project configuration | No script execution during discovery; no authority from memory or documents |
| A37 | Dirty target workspace | Baseline includes unrelated edits; task preserves them and rejects stale assumptions |
| A38 | Fresh wheel/zip outside checkout | Every required asset loads; no imports of research/GUI/personal modules |
| A39 | Wrong state store on resume | Preflight and execution share one explicit store identity |
| A40 | Saved live run resumed without flag | Persisted mode controls readiness; no skipped live preflight |
| A41 | Incomplete verification snapshot | Missing required dotfile/Git input causes a useful block, not a false pass |
| A42 | Existing IDE config edited by user | Setup/upgrade preserves changes; uninstall removes only owned content |
| A43 | Green check uses wrong method | Applicability gate rejects irrelevant selector/oracle despite exit zero |
| A44 | Flaky/preexisting/empty test run | Results retained and classified; no rerun-until-green or no-tests false pass |
| A45 | Repeated read or repair without new evidence | Guard identifies repetition and requests a discriminator, supported wait, or stop |
| A46 | Optimization increases total rework | Complete accepted-outcome accounting rejects the apparent token saving |
| A47 | Probe cannot change a decision | Planner skips it; a useful probe has predeclared thresholds and next actions |
| A48 | Acceptance rubric changed by implementer | Runtime preserves approved criteria and rejects unauthorized goalpost changes |

## 11. Dependency-ordered implementation roadmap

### 11.1 Delivery sequence

Do not build the full future tree first. Prove one small accepted task, then portability, then optional sophistication.

| Milestone | Deliverable | Exit gate | Estimated implementation effort, not measured |
|---|---|---|---|
| M0 · Preserve and diagnose | Frozen baseline, reproduced handoff/preflight defects, certified legacy primitives | Offline evidence plus one later authorized fresh live smoke; historical records unchanged | 8–16 engineer-hours |
| M1 · Minimal usable coder | Packaged resources, isolated project state, bootstrap, one subscription route, compact XS/S path | A fresh installation completes one real small task in the reference environment | 20–36 engineer-hours |
| M2 · Portable daily use | Drop-in project adaptation, second repository, second host, fresh-chat history, medium tasks | Two repositories and two hosts reuse the same core with isolated state | 16–28 engineer-hours |
| M3 · Complex decisions | Probes, strong planning, role packets, integration review | Large/high-risk fixtures pass; low-effort workers receive resolved assignments | 12–24 engineer-hours |
| M4 · Durable continuation | Auth/quota observations, checkpoint/resume, optional scheduler, cancellation | Fault-injection and supported-host continuation scenarios pass | 12–24 engineer-hours |
| M5 · Qualified optimization | Measured routing, context/local-tool optimization, optional concurrent mutation | Quality floor retained; measured net benefit against matched baseline | 16–32 engineer-hours plus benchmark runtime |
| M6 · Wider adapters | Additional hosts/providers/OS support, only as requested | Per-adapter contract and live smoke certification | Estimate each adapter after discovery |

These are broad planning estimates with substantial uncertainty; some tasks can overlap, but verification is not free. The complete overhaul is not promised within one five-hour cycle. Target a coherent accepted increment per cycle. Installation goals after the kit is built: preview in under a minute on an ordinary repository and routine setup within roughly 5–10 minutes when prerequisites already exist; measure before advertising. Docker installation/image preparation, login, and large-repository indexing can take longer.

Maintenance burden: M1 owns package/schema/provider compatibility; M2 adds one host projection/probe suite; M3 adds role and fixture maintenance; M4 adds scheduler/auth-version checks; M5 adds ongoing qualification cost. Do not accept a recurring burden without a responsible test and retirement path.

### 11.2 Common task-card rules

Every task below uses the same completion contract:

- **Before editing:** verify dependencies, baseline hashes, applicable repository instructions, owned scope, and existing tests. Inspect the dirty baseline instead of reverting it.
- **Canonical ownership:** proposed `src/mark2/...` paths are relative to `mark 2/`; source reuse paths are relative to Nexus. Generated host files are outputs of their generator.
- **Compatibility:** new contracts are additive/versioned unless explicitly stated. Never mutate old approval or acceptance records to make them match a new engine.
- **Evidence:** return diff, actual test receipts, schema/resource versions, and any unverified requirement. Test presence is not a pass.
- **Rollback:** revert only the task's scoped code/configuration through a reviewed patch; preserve unrelated work, databases, checkpoints, and historical evidence. A schema downgrade is never implicit.
- **Effort:** Sol low/medium/high is the intended qualification/effort level; actual host settings must be confirmed. Estimated time includes code and local checks but not unpredictable provider/host waits.
- **Decisions:** architecture choices in this plan are frozen defaults for implementation. Stop on a concrete contradiction with observed reality; do not reopen every choice as a question.

### 11.3 Task index and dependency graph

| Task | Milestone | Depends on | Primary outcome | Worker |
|---|---|---|---|---|
| T01 | M0 | — | Preserve baseline and evidence map | Sol low |
| T02 | M0 | T01 | Receipt-access preflight and regression | Sol medium |
| T03 | M0 | T01 | Saved-mode and state-store readiness repair | Sol medium/high |
| T04 | M0 | T02,T03 | Reference execution proof | Sol high diagnosis + tools |
| T05 | M1 | T01 | Standalone package/resource foundation | Sol medium |
| T06 | M1 | T05 | Versioned contract schemas and validators | Sol high design, low mechanics |
| T07 | M1 | T06 | Project identity/state foundation | Sol high |
| T08 | M1 | T06,T07 | Transactional bootstrap and uninstall | Sol medium |
| T09 | M1 | T04,T06 | Gateway/tool/receipt extraction | Sol high |
| T10 | M1 | T05,T06,T09 | Qualified reference provider/worker adapters | Sol medium/high |
| T11 | M1 | T06,T09,T10 | XS/S adaptive workflow | Sol medium |
| T12 | M1 | T07,T08,T09,T11 | Deterministic acceptance and first usable release | Sol high + tools |
| T13 | M2 | T08,T12 | Repository adaptation and ignored history | Sol medium |
| T14 | M2 | T06,T12 | Canonical host projections | Sol medium |
| T15 | M2 | T13,T14 | Second host and unrelated repository | Sol medium |
| T16 | M2 | T06,T11,T12 | Medium task planning/integration | Sol medium/high |
| T17 | M2 | T07,T13 | Fresh-chat context and project history | Sol medium |
| T18 | M2 | T12,T14 | CI, archive/wheel packaging and rollback | Sol medium |
| T19 | M3 | T16 | Probe and decision skill | Sol medium/high |
| T20 | M3 | T16,T19 | Hard-task roles and contracts | Sol high |
| T21 | M3 | T17,T20 | Worker packet accessibility/compaction | Sol medium/high |
| T22 | M3 | T20,T21 | Independent review and large-task gate | Sol high |
| T23 | M4 | T10,T17 | Account/quota capability observations | Sol medium |
| T24 | M4 | T07,T12,T21 | Crash-safe checkpoint/resume | Sol high |
| T25 | M4 | T23,T24 | Optional supported automatic continuation | Sol medium/high |
| T26 | M4 | T24,T25 | Cancellation and fault-injection suite | Sol high + tools |
| T27 | M5 | T18,T22 | Matched benchmark harness | Sol medium |
| T28 | M5 | T23,T27 | Qualified per-role model/effort policy | Sol high |
| T29 | M5 | T21,T27 | Local preprocessing and optional hooks | Sol medium |
| T30 | M5 | T24,T27 | Optional concurrent mutation | Sol high |
| T31 | M5 | T28,T29; T30 if enabled | Optimization promotion/rollback gate | Sol high reviewer |
| T32 | M6 | T18,T26,T31 | Wider adapters and release certification | Sol medium/high |

Critical early chain: `T01 → T02/T03 → T04 → T09 → T10 → T11 → T12`. Packaging/schema work can proceed independently after T01. Do not let optional benchmarks, broad host adapters, or a new dashboard block the first usable system.

### 11.4 M0 task cards

#### T01 · Preserve the real starting state

**Own:** future `planning/baseline-manifest.json`, `docs/migration.md`, redacted fixtures under `tests/fixtures/legacy/`. Read existing dirty files, checkpoint manifests, and the plan inventory. Record tracked/untracked scope, content hashes, current engine/schema versions, and known live/offline status. Do not copy secret-bearing histories or raw databases into Git.

**Contract:** a baseline manifest identifies source lineage and gaps; existing work is preserved. **Checks:** hash stability, secret-safe fixture validation, unrelated-edit preservation. **Accept:** A37 and every M0 claim traceable to evidence. **Compatibility/rollback:** documentation/fixtures only; no migration or history edits. **Effort:** Sol low, 1–2 hours. **Unresolved dependency:** access to redacted historical evidence may be limited; record the limit instead of inventing it.

#### T02 · Make handoffs readable before model dispatch

**Own legacy repair scope:** `daily_coder/context.py`, `policy.py`, `orchestrator.py`, receipt-related schemas/tests, and the existing untracked execution-evidence module if relevant. Review the existing dirty fixes first. Implement a deterministic check that every essential approved-plan reference is readable by the receiving role with a runtime-issued hash-bound grant. Inline small critical evidence without widening execution permissions.

**Checks:** allowed cross-role read, wrong hash, expired/missing grant, denied filesystem scope, compacted reference, oversized critical plan, repeated inaccessible reference. **Accept:** A11; inaccessible evidence produces one actionable blocker before inference. **Compatibility:** retain gate-v2 evidence semantics and old run history. **Rollback:** scoped code revert; preserve schema-8 data. **Effort:** Sol medium, 2–4 hours.

#### T03 · Bind readiness to persisted mode and selected state store

**Own:** `agents/ide/bridge/ide_bridge/supervised.py`, `cli.py`, and `agents/ide/tests/test_supervised_bridge.py`. Load the saved run metadata from the explicitly selected supervisor directory before choosing readiness checks. Use the same store identity for doctor/preflight and execution. Avoid executing a live call during diagnosis.

**Checks:** persisted live run without `--live`, mock run, two distinct stores, nonexistent run, stale pins, completed run, and no ready worker. **Accept:** A39/A40; a test fails on the old path and passes on the repair. **Compatibility:** CLI defaults remain documented; errors name the actual store/mode. **Rollback:** revert only this repair. **Effort:** Sol medium/high, 2–4 hours. **Unknown:** downstream checks might already prevent an effect; prove the full path before claiming severity.

#### T04 · Establish a trustworthy reference execution

**Own:** evidence/report fixtures and any narrowly attributed repair identified by T02/T03 checks; no broad redesign. Run relevant offline suites, real isolation checks, and then one separately authorized small live task using a fresh run and exact plan approval. Record requested/confirmed model, account/billing observation, actual writes, checks, and acceptance. Unknown historical provider calls stay untouched.

**Accept:** A04/A11/A13/A16 with fresh evidence. If live access or Docker is unavailable, report M0 live proof blocked and allow independent package work; do not label the reference certified. **Compatibility:** maintain current pins and approval rules. **Rollback:** scoped fixture cleanup after evidence capture. **Effort:** Sol high diagnosis plus tools, 3–6 hours excluding user/provider waits.

### 11.5 M1 task cards

#### T05 · Build a standalone resource-loading package

**Own:** `pyproject.toml`, `src/mark2/__init__.py`, `__main__.py`, `resources.py`, packaged manifest, packaging tests. Create a minimal importable package and CLI skeleton; package every required schema/profile/role asset through `importlib.resources`. Do not import Research Forge, GUI, personal-store, or discover `agents/ide/MANIFEST.yml` at runtime.

**Checks:** wheel and archive loaded in a temporary directory outside Nexus; source tree unavailable; path with spaces/Unicode; missing/hash-mismatched resource. **Accept:** A35/A38. **Compatibility:** separate package/version; no legacy import replacement yet. **Rollback:** remove only new build artifacts. **Effort:** Sol medium, 2–4 hours. Resolve license provenance before a distributable release.

#### T06 · Freeze and validate the common contracts

**Own:** `resources/schemas/`, `errors.py`, schema/contract tests, `resources/manifest.json`. Implement Section 7 contracts including verification-method/v1, canonical hashing, explicit enum handling, bounds, and a stable structured error envelope (`code`, `message`, `retryable`, `required_action`, `evidence_refs`). Generate parsers/types only if that reduces duplication.

**Checks:** malformed/extra authority fields, unknown versions, path normalization, hash reproducibility, cyclic DAG, duplicate task IDs, incomplete criteria, requested/confirmed route distinction. **Accept:** all shipped example payloads validate; invalid authoritative payloads fail before execution. **Compatibility:** new versions coexist with adapters for legacy envelopes. **Rollback:** no state schema written yet. **Effort:** Sol high for contract review then low mechanics, 3–5 hours.

#### T07 · Create isolated project state and identity

**Own:** `project.py`, `state.py`, migration resources, `tests/unit/test_project.py`, `tests/recovery/test_state.py`. Implement local UUID/root binding, one SQLite authority, transaction/idempotency constraints, leases, and content-addressed artifacts. Separate shareable profile from local paths and account observations.

**Checks:** two repositories with same name, copied `.mark2/local.json`, separate worktrees, concurrent owner acquisition, interrupted transaction, corrupt artifact, schema mismatch/backup. **Accept:** A02/A13/A29/A37. **Compatibility:** no in-place legacy DB merge. **Rollback:** versioned reader or read-only export; never restore an old DB over active newer evidence. **Effort:** Sol high, 3–6 hours.

#### T08 · Implement reversible bootstrap

**Own:** root `bootstrap.py`, `src/mark2/bootstrap.py`, CLI init/inspect/doctor/uninstall commands, templates and setup tests. Produce immutable preview transactions; apply by ID and expected hash; verify current input hashes and selected host. Create target `.mark2/.gitignore` before private state and verify its effect. Preserve existing instructions/configuration through owned blocks and backups.

**Checks:** repeat init, changed preview input, conflicting user-edited block, spaces/Unicode, non-Git target, tracked private-state path, uninstall after user edit. **Accept:** A01/A28/A35/A36/A42. **Compatibility:** no automatic package install/login/hook activation; metadata-only doctor distinct from worker probe. **Rollback:** transaction manifest restores only unchanged owned files. **Effort:** Sol medium, 3–5 hours.

#### T09 · Extract the execution boundary and evidence semantics

**Own:** `authority.py`, `tools.py`, `verification.py`, tool/receipt schemas, relevant fixtures. Derive from RuntimeAuthority/PolicyGateway/ToolBroker and gate-v2 receipts. Execute structured argv with no shell-string interpolation by default; patch only scoped normalized paths. A tool result records real outcome, truncation, cancellation, and uncertainty.

**Checks:** path traversal/symlink escape, extra write, stale plan, denied command, unknown role, malformed packet, interrupted write, exact-output truncation, read grant not implying execute. **Accept:** A13/A14/A16/A36/A41. **Compatibility:** legacy adapter preserves stricter current grants. **Rollback:** disable Mark 2 execution selection; legacy state remains untouched. **Effort:** Sol high, 4–7 hours.

#### T10 · Connect the reference subscription route and worker

**Own:** `providers/base.py`, `codex_subscription.py`, `mock.py`, `workers/base.py`, `docker.py`, provider/worker tests. Reuse reviewed Codex inference transport and pinned isolation behavior behind portable interfaces. Capability observations must state serial execution and absent native tools until specifically changed. Preserve requested versus confirmed model/effort separately.

**Checks:** unavailable executable, version/pin drift, invalid structured output, auth method mismatch, timeout with unknown remote acceptance, wrong image, unavailable Docker, missing snapshot inputs. **Accept:** A08/A09/A16/A21/A26/A41. **Compatibility:** no silent API fallback; no implicit image pull. **Rollback:** adapter disabled, pending calls retained. **Effort:** Sol medium/high, 3–6 hours.

#### T11 · Make XS and S genuinely short

**Own:** `intake.py`, `routing.py`, `planning.py` compact path, `runtime.py` minimal transitions, route profiles and tests. Implement explicit XS/S classes, high-risk overrides, short task brief, one coherent worker, and proportional verification. Combine optional decision/planning/alignment responsibilities without claiming independent review.

**Checks:** typo, local bug, one-line authorization change, unfamiliar file/scope, user correction, unsupported class, same-model fallback. Count mandatory model calls and packet sizes. **Accept:** A03/A04/A07/A09/A19/A30. **Compatibility:** compact authority profile is reviewed/versioned; legacy approval behavior not bypassed. **Rollback:** disable compact workflow profile. **Effort:** Sol medium, 3–5 hours.

#### T12 · Certify the first useful portable coder

**Own:** `acceptance.py`, integration fixtures, quickstart/troubleshooting documentation. Implement the live acceptance predicate, verification-method applicability gate, and answer/manual/simulation status distinctions. Complete a fresh small task from the standalone installation in the reference environment, with real changed scope and verification receipts. The future user should need one short activation and one natural objective.

**Checks:** stale success, unrelated command, irrelevant test selector, no tests collected, circular oracle, changed rubric, later edit, missing required write, unresolved review finding, mock success, incomplete scope. **Accept:** A01/A03/A04/A11/A16/A21/A38/A43/A44/A48. **Compatibility:** versioned acceptance gate; legacy gate-v1/gate-v2 history remains labeled. **Rollback:** select the prior runtime for new runs; preserve Mark 2 evidence. **Effort:** Sol high plus tools, 3–6 hours.

### 11.6 M2 task cards

#### T13 · Adapt the kit to an unfamiliar repository

**Own:** repository-onboarding skill, profile/command templates, project detection tests, `.mark2` ignore/export rules. Inspect manifests/CI/conventions without running project-provided scripts. Generate observed facts with source refs and confidence. Exclude the kit/state/generated/vendor trees from ordinary project maps unless directly relevant.

**Checks:** Python fixture, JavaScript/TypeScript fixture, monorepo, non-Git folder, conflicting conventions, same-named roots, already tracked private file. **Accept:** A02/A29/A32/A36/A37. **Compatibility:** no framework assumptions beyond detected evidence; explicit fallback for unknown language. **Rollback:** setup transaction only. **Effort:** Sol medium, 2–4 hours.

#### T14 · Generate thin host entry points from one source

**Own:** `scripts/generate_projections.py`, host templates, `hosts/generic.py`, `hosts/codex.py`, projection tests. Resolve `.codex/agents` generator ownership; specify one canonical asset path. Keep Nexus KEEP-6: the existing `daily-coder` chooses the engine, no seventh roster entry. Standalone kit ships only coding projections.

**Checks:** deterministic generation, drift detection, host parser/schema fixture, no absolute Nexus paths, no instructions granting native write bypass, activation/deactivation scope. **Accept:** A01/A09/A14/A28/A42. **Compatibility:** original projections regenerated through their canonical path when changed. **Rollback:** restore installer-owned blocks and engine default. **Effort:** Sol medium, 2–4 hours.

#### T15 · Prove the second host and project

**Selected target:** Claude Code with a thin entry point invoking the generic Mark 2 CLI; do not require Claude-specific model routing or native subagents for this milestone. If this host is unavailable to the owner, complete contract fixtures but keep the two-host portability claim unreleased until a supported host is explicitly selected and tested.

**Own:** `hosts/claude_code.py` or declarative host manifest if code is unnecessary, host guide, acceptance fixture. Verify current official syntax before implementation. Use the same core/provider policy if accessible; do not assume Claude subscription credits fund Codex or another API.

**Accept:** A01/A02/A09/A29/A42 on an unrelated small repository with fresh local history. **Rollback:** remove only managed host entry. **Effort:** Sol medium, 3–6 hours plus host availability.

#### T16 · Add coherent medium-task planning

**Own:** DAG planning, task ownership validator, integration coordinator, medium-task fixtures. Freeze shared interfaces before dispatch; group work into independently verifiable outcomes. Initially execute mutation tasks serially. Make test design and plan review separate calls only when their independence benefits the task.

**Checks:** dependencies, cycle rejection, shared-file ownership conflict, hidden design choice, excessive microtasks, final integrated behavior. **Accept:** A05/A19/A20/A34. **Compatibility:** same task/receipt contracts as compact path; no second policy engine. **Rollback:** disable decomposed workflow. **Effort:** Sol medium/high, 3–6 hours.

#### T17 · Add scoped history and fresh-chat context

**Own:** `history.py`, `context.py` project retrieval, history schemas and tests. Persist accepted summaries, reviewed decisions, known commands, and unresolved blockers with provenance. Implement source-hash invalidation and bounded retrieval. Personal profile is an optional separate input; raw transcripts stay outside default memory.

**Checks:** repository A never retrieves B history, source edits invalidate facts, old approval cannot authorize work, user correction supersedes preference, new chat resumes correct task. **Accept:** A10/A15/A24/A29/A32/A36. **Compatibility:** import legacy facts only through explicit reviewed export; no automatic transcript ingestion. **Rollback:** disable history retrieval while preserving source evidence. **Effort:** Sol medium, 3–5 hours.

#### T18 · Package, test, and document the release

**Own:** build/verify scripts, root Nexus `.github/workflows/mark2.yml` during development, standalone workflow template, release docs, upgrade/uninstall fixtures. Build archive and wheel from one manifest; test in fresh temporary roots. Exclude private state, caches, secrets, developer paths, and unnecessary research/GUI assets. Validate license/source notices.

**Checks:** offline CI, resource hashes, clean install, upgrade with active old run, rollback reader compatibility, Markdown links, export exclusions, Windows path fixtures. **Accept:** A17/A35/A38/A42. **Compatibility:** target repository CI is not modified by copying the kit. **Rollback:** versioned release selection. **Effort:** Sol medium, 3–5 hours.

### 11.7 M3 task cards

#### T19 · Implement decision-relevant probes

**Own:** bounded-probe skill, `probe/v1`, planner probe selection, fixture harness. Require a question, discriminating measurement, limits, success/failure/inconclusive thresholds, cleanup, and decision mapping. Prefer zero-model deterministic probes. Stop research when remaining questions cannot change the chosen option.

**Checks:** failed/inconclusive experiment preserved, budget exhausted, unsafe effect rejected, toy success not promoted to general qualification, one justified repeat only. **Accept:** A06/A20/A31/A34/A47. **Compatibility:** probes use the same gateway and receipts; no separate experiment service. **Rollback:** planner falls back to explicit evidence requests. **Effort:** Sol medium/high, 2–4 hours.

#### T20 · Implement hard-task planning and optional specialists

**Own:** role resources, `decision/v1`, options/research/test-design schemas, planning role composition. Build the complete problem brief before high-effort planning. Activate only relevant investigative angles. Optional frontier advice returns to the master and cannot authorize implementation.

**Checks:** high-risk upfront strong route, conflicting evidence, missing architecture decision, no gratuitous fan-out, no Research Forge lane invocation by coder. **Accept:** A06/A07/A20. **Compatibility:** all sixteen logical roles mapped; only necessary calls instantiated. **Rollback:** retain medium path and block tasks beyond its qualification. **Effort:** Sol high, 3–6 hours.

#### T21 · Make worker packets robust to compaction

**Own:** context compiler/rehydrator, reference-access check, packet acknowledgment, source-summary cache. Preserve protected fields, inline decisive small evidence, and split oversized plans. Check recipient permissions before inference. Implement a restart from packet without full transcript.

**Checks:** missing receipt, stale source, wrong grant hash, protected context overflow, compaction omission, unseen user steering, same-model serial replay. **Accept:** A10/A11/A20/A24/A32/A45. **Compatibility:** maintain legacy full-plan bound at its adapter; new packet limits are explicit/versioned. **Rollback:** smaller tasks with direct source reads; never silent truncation. **Effort:** Sol medium/high, 3–6 hours.

#### T22 · Certify independent review and large tasks

**Own:** review/alignment contracts, review scheduling, high-risk/refactor acceptance fixtures. Reviewer sees actual diff and decisive source evidence independently of author self-assessment. Findings name location, failure condition, consequence, and required fix. Alignment checks original/steered intent separately from tests.

**Checks:** author claims unsupported success, tests mirror implementation, regression negative control, stale review, final docs edit, omitted requirement. **Accept:** A06/A07/A15/A19/A20. **Compatibility:** small safe tasks can use combined checks; required independent review cannot be faked. **Rollback:** disable large/high-risk route if evidence is insufficient. **Effort:** Sol high, 4–8 hours.

### 11.8 M4 task cards

#### T23 · Observe identity, billing, and quota honestly

**Own:** auth/usage observations in provider and host adapters, readiness reporting. Add supported metadata fields; distinguish requested/confirmed identity, subscription/API route, short/long windows, reset evidence, and unknowns. Use existing valid login; never inspect credential values for diagnostics.

**Checks:** expired auth, changed workspace, unknown reset, weekly limit after short reset, unsupported subscription route, API fallback without allowance. **Accept:** A08/A21/A23/A26. **Compatibility:** missing metadata remains null/unknown; no fabricated quota arithmetic. **Rollback:** conservative manual readiness and checkpoint. **Effort:** Sol medium, 2–4 hours.

#### T24 · Implement crash-safe checkpoint and resume

**Own:** `continuation.py` core eligibility, runtime resume, invocation/lease migrations, recovery tests. Persist state before external effects; journal operation keys and uncertainty. Validate state store, execution mode, pins, authority, workspace, auth, quota, and cancellation on resume. Preserve valid completed work.

**Checks:** crash before/after send, write after crash, expired lease, stale owner result, partial file operation, unknown provider result, source change, active sibling. **Accept:** A13/A24/A39/A40. **Compatibility:** no blind replay or historical acceptance rewrite. **Rollback:** keep compatible reader; mark unsupported active tasks blocked with exportable checkpoint. **Effort:** Sol high, 4–8 hours.

#### T25 · Add optional supported wake-ups

**Own:** scheduler interface and Codex desktop/native scheduling integration or explicit supervisor adapter where available. Save scheduler ID, checkpoint ID, generation, eligibility basis, and stop conditions. Resume through T24 only. No required daemon for normal tasks. If host tool access cannot be bridged, expose a precise manual operation instead.

**Checks:** duplicate scheduled triggers, app restart/offline host, unknown reset, changed account, exhausted allowance, failed scheduler deletion, no supported event. **Accept:** A22/A23/A25/A27. **Compatibility:** explicit opt-in; use host-supported scheduling, not guessed event names. **Rollback:** disable scheduler and preserve manual continuation. **Effort:** Sol medium/high, 3–6 hours.

#### T26 · Test cancellation and failure recovery as behavior

**Own:** fault-injection suite and recovery troubleshooting guide. Inject failures at transaction/effect boundaries, scheduler wake, provider response, and worker cleanup. Check that cancel prevents new dispatch while already-started uncertain operations remain visible until reconciled.

**Checks:** process kill, repeated resume, cancel during write/check, stale wake epoch, corrupted checkpoint, disk full, network timeout, host shutdown. **Accept:** A13/A23/A24/A25/A26/A27/A33. **Compatibility:** tests use deterministic fixtures before separately authorized live smoke. **Rollback:** no production mutation from fixtures; retain redacted failure evidence. **Effort:** Sol high plus tools, 3–6 hours.

### 11.9 M5 and M6 task cards

#### T27 · Build the matched evaluation harness

**Own:** benchmarks manifest/task split, reporting script, baseline runners. Compare equivalent authority/tools/context and count all work, including failures and human repairs. Freeze held-out tasks and quality criteria before tuning. Separate simulated, offline deterministic, and live provider results.

**Checks:** duplicate task leakage, missing usage, excluded failed run, unfair baseline configuration, confidence interval/report correctness. **Accept:** A18/A30/A31/A46. **Compatibility:** existing qualification records remain valid only within their original conditions. **Rollback:** benchmark tooling is optional; runtime routes remain unchanged. **Effort:** Sol medium, 3–6 hours plus measurement time.

#### T28 · Enable qualified per-role effort and model selection

**Own:** resolver/profile adapter, subscription qualification schema, effective-route reporting. Add explicit Sol low/medium/high mapping only where supported; keep provider model selection separate. Rank eligible subscription routes by observed total effort and reliability. Retain existing strict API qualification unless deliberately versioned.

**Checks:** unknown model/effort, unavailable cheap route, cost uncertainty, inadequate context, qualification expiry, upfront strong planning, downshift after decision. **Accept:** A07/A08/A09/A18/A21. **Compatibility:** no silent config precedence or ignored `model.json`; one effective manifest. **Rollback:** pin the qualified single-model baseline. **Effort:** Sol high, 3–6 hours.

#### T29 · Prove local-tool and hook savings

**Own:** selected efficiency helpers, map invalidation, optional hook manifests, overhead reports. Reuse existing AST/reduction utilities after equivalence tests. Add a hook only for a measured problem and a verified host event. No model calls in routine hooks.

**Checks:** stale cache, truncated failures, duplicate event, recursion, slow hook, missing host event, unauthorized reference expansion. **Accept:** A10/A30/A31/A32/A33. **Compatibility:** explicit-tool fallback remains complete. **Rollback:** disable optimization flag/remove managed hook without changing authority. **Effort:** Sol medium, 3–6 hours.

#### T30 · Add concurrent mutation only if justified

**Own:** isolated workspace manager, task ownership/lease enforcement, integration coordinator, cross-process reservation tests. Start with two independent workers. One integration owner merges only base-pinned results. Shared-file work stays serial unless the owner explicitly sequences it.

**Checks:** overlapping edits, changed baseline, failing sibling, budget race, stale lease, cancellation propagation, merge conflict, final integrated regression. **Accept:** A12/A13/A34/A37 and measured benefit over serial on suitable tasks. **Compatibility:** feature off by default until qualified; do not alter provider concurrency claims without proof. **Rollback:** drain/checkpoint workers and return to serial. **Effort:** Sol high, 4–8 hours.

#### T31 · Promote only improvements that pass

**Own:** qualification report, versioned default profiles, rollback manifest, review sign-off. Evaluate held-out outcomes and overhead. Keep cost, usage, speed, and quality distinct. Remove optional infrastructure that does not improve accepted outcomes. Skill/routing proposals remain inactive until this review passes.

**Checks:** performance regression on XS, critical failure, inadequate sample, unknown-cost claim, provider version change, incompatible profile rollback. **Accept:** A18/A30 with evidence and declared limits. **Compatibility:** only new tasks use new profile; active tasks retain pins. **Rollback:** restore previous profile version, not old state DB. **Effort:** Sol high reviewer, 3–6 hours.

#### T32 · Extend compatibility one adapter at a time

**Own:** one named new host/provider/OS adapter per subtask, dated capability evidence, contract fixtures, operator guide. Select based on actual user need. Verify official interfaces, secure credential storage, isolation, billing, model/effort support, cancellation, and resume. Kimi/DeepSeek/GLM/API routes require explicit allowance and qualification; browser outputs remain manual unless executable access is demonstrated.

**Accept:** relevant A01–A48 cases, clean install, one live accepted task, and honest unsupported features. **Compatibility:** core contracts unchanged unless versioned first. **Rollback:** remove only selected adapter configuration and preserve project state. **Effort:** estimate 2–8 hours for a thin CLI projection; complex native/provider support needs a separate scoped estimate. No universal-support claim before testing.

### 11.10 Existing verification commands to preserve

These are **inspected existing commands**, not checks run during this planning session. They assume the repository's locked environment is available. Installation or live execution requires its own authorized implementation context.

From the Nexus repository root:

```sh
uv run --locked python -m pytest -q -p no:cacheprovider
uv run --locked python agents/ide/scripts/import_daily_coder_agents.py --check
uv run --locked python agents/ide/scripts/import_rf_agents.py --check
uv run --locked python agents/ide/scripts/sync_ide_agents.py --check
uv run --locked agent-nexus --repository . agents audit --check
uv run --locked ruff check --select F821,F822,F823,E9 agents/shared/agent-core/agent_core agents/coding/daily-coder-ecosystem/daily_coder agents/research/research-forge/src/research_forge agents/ide/bridge/ide_bridge gui/agent_dashboard
git diff --check
```

From `agents/coding/daily-coder-ecosystem`:

```sh
uv run --locked python -m unittest discover -s tests -v
uv run --locked python -m daily_coder validate
uv run --locked python -m pytest tests/test_stable_acceptance.py tests/test_implementer_approval_evidence.py tests/test_receipt_expansion.py tests/test_cli_actionable_status.py -q
uv run --locked python -m pytest tests/test_worker_integration.py tests/test_scripted_orchestration_integration.py -q
```

The Docker integration lane must actually execute; unavailable isolation is not a passing skip for release. `unittest` does not discover every module-level pytest test. Run targeted checks for each task first, then the relevant full release suites at milestone gates. Broaden testing when new changes or failures justify it.

Future Mark 2 checks (proposed): from `mark 2`, `python -m pytest tests/unit tests/contracts -q`, package integration/recovery suites, `python scripts/validate_resources.py`, `python scripts/generate_projections.py --check`, and `python scripts/verify_distribution.py`. Implement these commands with the owning tasks before documenting them as operational.

### 11.11 Migration and historical run policy

- Preserve old runs in their original engine/state stores, with engine and acceptance-gate versions visible.
- New Mark 2 runs start in the new project store. Import only explicit read-only summaries or verified artifacts with provenance; imported evidence does not automatically satisfy a new plan.
- Schema-8 legacy data cannot be opened by schema-7 code. Keep automatic backups and compatible readers; never overwrite active newer data with an old backup to make rollback appear successful.
- Freeze resource/model/policy versions for active tasks. A changed pin leads to a new compatible run or explicit replacement plan, not rewritten historical hashes.
- Keep old unknown provider reservations visible in migration reports. They are not Mark 2's budget to release.
- Change canonical role sources and regenerate their projections. Resolve Codex generation ownership before enabling its generated artifacts.
- Retire legacy entry points only after equivalent scenarios pass and a rollback interval is complete. Keep the current six Nexus user-facing orchestrators unchanged.

## 12. Decisions, alternatives, and sources

### 12.1 Retain, change, remove, defer

| Decision | Treatment | Rationale and proof required |
|---|---|---|
| Runtime authority, plan binding, receipts | Retain and extract | Failures demonstrate the need for accessible evidence and exact acceptance, not weaker enforcement |
| Existing stabilization changes | Preserve and verify | Dirty work includes useful fixes; tests/live proof must establish current status |
| Legacy mandatory small-task phase chain | Change | Combine responsibilities; tiny-task benchmark must show proportional overhead |
| One model/effort for every role | Change after qualification | First usable path can remain single-model; later routing must improve total outcomes |
| Cheapest-first-before-frontier policy | Change | Consequential decisions may need strength up front; no forced weak attempt |
| Ignored/duplicated model settings | Remove after migration | Effective route must have one owner and visible resolution |
| Monorepo path discovery in runtime | Replace | Copyable kit cannot depend on the original source checkout |
| Multiple active task ledgers in new runtime | Consolidate | One project authority reduces disagreement and recovery complexity |
| Existing legacy databases | Retain separately | Historical state must not be rewritten or silently merged |
| Universal/free compatibility claims | Remove from Mark 2 claims | Support is dated, tested, and account-specific |
| Broad research/lifestyle/personal products | Exclude | User requested a coder-only kit |
| Separate style/minimax/history agents | Do not add | Profiles, skills, and deterministic modules are sufficient |
| Always-on hooks/background services | Defer | Ordinary tasks should work without them; measure any benefit |
| Vector database/local inference/GPU | Defer | No demonstrated need for the minimum usable system |
| Distributed execution/new dashboard | Defer | Adds state, operations, and failure paths before core reliability |
| Prompt/skill self-improvement | Proposal only | Qualification and human-visible versioned promotion remain separate |

### 12.2 Alternatives considered

**A. Keep the full Nexus workspace and add better prompts.** Lowest initial packaging work, but preserves source-path coupling, extra products, and mandatory phase overhead. Useful as the M0 repair baseline; insufficient for the requested drop-in coder kit.

**B. Rewrite everything in a new framework.** Could produce a clean appearance, but discards valuable receipt/authority/recovery work and creates a large unverified system. Rejected. Replace only boundaries that prevent portability or simplicity, with behavior parity tests.

**C. Ship only a large prompt folder.** Easy to copy, but cannot reliably enforce budgets, preserve durable invocation outcomes, or certify actual checks. Retain a short manual fallback; do not present it as the complete runtime.

**D. Native IDE orchestration with unrestricted native tools.** Convenient, but cannot establish Mark 2's single gateway authority or uniform receipts. Use native orchestration/read access plus gateway execution, or label output as an imported unverified proposal.

**E. Always run many specialists.** Broad coverage can help hard decisions, but imposes cost and coordination on ordinary work. Use targeted angles, bounded probes, and conditional independent review.

**F. Shared installation only, no copyable kit.** Efficient locally but fails the user's preferred handoff. Support both from one build; local project history is excluded from either distribution.

### 12.3 Remaining evidence gaps and release blockers

| Gap | What is known | Resolution owner / when |
|---|---|---|
| Fresh accepted live run after handoff repair | Historical failure and offline evidence exist | T04; required before reference-route certification |
| Actual owner/workspace and reset metadata | Current CLI checks only login method; host surfaces may expose more | T23; use explicit unknown/manual confirmation when necessary |
| Installed wheel/resource independence | Source coupling observed | T05/T18; test outside Nexus with source unavailable |
| Exact installed host versions/events | Current docs/session capabilities available, not every installed IDE | T14/T15/T32; record build plus probe before claims |
| Codex projection generator | Existing TOML banners but no inspected generator target | T14; locate or establish canonical generator |
| Second host availability | Claude Code selected as target, owner's availability unverified | T15; qualification can wait without blocking M1 |
| Secure credential stores on Windows/Linux | Current production SecretBroker macOS-specific | T32; no production cross-OS auth claim before proof |
| True savings from cheaper routes/concurrency/hooks | Hypothesis only | T27–T31; keep baseline if inconclusive |
| Source licensing for extracted distribution | Must be checked during packaging | T05/T18; no public release until resolved |
| Current dirty tree's full test health | Tests were not run in this planning session | M0 checks; distinguish newly introduced failure from baseline |

These gaps do not prevent implementation of the bounded tasks. They prevent specific support/performance/release claims. No additional user preference is needed to begin M0 in a later implementation request.

### 12.4 Source register

Repository links below resolve in the current Nexus checkout. When this planning folder is moved alone, treat these as historical source locators; the inventory and coverage notes preserve their identities. The finished runtime must use packaged resources and its own documentation, not these links.

| ID | Source | Used for / evidence limit |
|---|---|---|
| S01 | [Root agent instructions](../AGENTS.md) | Six entry points, canonical generation, maintenance versus mission authority |
| S02 | [Original supplied brief](planning/source-brief.md) | Complete requested planning scope and operating preferences |
| S03 | [Stability record](../docs/nexus-stability.md) | Latest live failure, unknown provider outcome, gate-v2 semantics; a report, not newly executed proof |
| S04 | [Daily Coder workflow](../agents/coding/daily-coder-ecosystem/daily_coder/workflow.py) | Actual route vocabulary/phase structure |
| S05 | [Daily Coder orchestrator](../agents/coding/daily-coder-ecosystem/daily_coder/orchestrator.py) | Dispatch, context, route precedence, approval integration |
| S06 | [Acceptance](../agents/coding/daily-coder-ecosystem/daily_coder/acceptance.py) and [context](../agents/coding/daily-coder-ecosystem/daily_coder/context.py) | Dirty hardening, snapshot/check/grant semantics |
| S07 | [Supervised bridge](../agents/ide/bridge/ide_bridge/supervised.py) and [bridge CLI](../agents/ide/bridge/ide_bridge/cli.py) | Saved-mode/store preflight risks and doctor effects |
| S08 | [Shared authority](../agents/shared/agent-core/agent_core/runtime_authority.py) and [supervisor](../agents/shared/agent-core/agent_core/supervisor.py) | Root coupling, engine construction, lifecycle and reservations |
| S09 | [Codex provider](../agents/shared/agent-core/agent_core/providers/codex_cli.py) and [settings](../agents/shared/agent-core/agent_core/codex_settings.py) | Inference-only subscription path, serial behavior, identity limits |
| S10 | [Model resolver](../agents/shared/agent-core/agent_core/model_resolver.py) | Qualification and route eligibility; current default catalog not a production provider catalog |
| S11 | [Isolation](../agents/shared/agent-core/agent_core/isolation.py) | Worker resource and snapshot behavior |
| S12 | [Efficiency tools](../agents/shared/agent-core/agent_core/efficiency_tools.py) and [reference context](../agents/shared/agent-core/agent_core/reference_context.py) | Reusable deterministic helpers, explicit bounds/omissions |
| S13 | [IDE operator guide](../agents/ide/README.md), [generator](../agents/ide/scripts/sync_ide_agents.py), [KEEP-6 decision](../docs/decisions/ADR-TOKEN-TOPOLOGY-2026-09.md) | Canonical projections and topology |
| S14 | [Shared-role architecture](../docs/architecture/SHARED_SUBAGENT_ARCHITECTURE.md) | Logical responsibility, contracts, role/tool distinction |
| S15 | [Master specification](../docs/architecture/agent_orchestration_master_spec.md) | Architecture hypotheses and prior decisions; literature claims not revalidated wholesale |
| S16 | [Resident-context audit](../docs/guides/resident-context-audit.md) and [efficiency experiments](../docs/ide-agents/token-efficiency-experiments.md) | Selective loading, existing experimental gates |
| S17 | [Style profiles](../docs/shared-toolkit/style-profiles.md) | Reusable communication conventions |
| S18 | [Installation hub](../implementing/README.md) | Platform artifact inventory; guide presence is not live compatibility |
| S19 | [Root package configuration](../pyproject.toml), [shared package](../agents/shared/agent-core/pyproject.toml), [coder package](../agents/coding/daily-coder-ecosystem/pyproject.toml) | Workspace/resource packaging constraints |
| S20 | [Current CI](../.github/workflows/agentnexus.yml) | Existing checks and working directories |
| S21 | [GUI guide](../gui/README.md), [Research Forge guide](../agents/research/research-forge/README.md), [Daily Task guide](../agents/daily-task/README.md) | Product boundaries and excluded dependencies |
| W01 | [OpenAI model controls](https://learn.chatgpt.com/docs/models) | Fetched October 26, 2026; model and reasoning controls; actual account/host discovery still required |
| W02 | [OpenAI authentication](https://learn.chatgpt.com/docs/auth) | Fetched October 26, 2026; supported login/status and separate API billing |
| W03 | [Codex hooks](https://learn.chatgpt.com/docs/hooks) | Fetched October 26, 2026; candidate events/trust; installed build must be tested |
| W04 | [Scheduled tasks](https://learn.chatgpt.com/docs/automations) | Fetched October 26, 2026; supported continuation surfaces and local prerequisites |
| W05 | [Sign in with ChatGPT preview limitations](https://developers.openai.com/siwc/token-sharing-open-source/preview-limitations) | Fetched October 26, 2026; optional route has distinct protocol limitations |
| W06 | [Anthropic effective agents](https://www.anthropic.com/research/building-effective-agents) | Fetched October 26, 2026; historical simplicity/composition guidance, not current adapter support |
| W07 | [OpenAI evaluation guidance](https://developers.openai.com/api/docs/guides/evaluation-best-practices) | Fetched October 26, 2026; task-specific metrics and calibrated evaluation principles |
| W08 | [Aider repository map](https://aider.chat/docs/repomap.html) | Fetched October 26, 2026; bounded relevant repository-context precedent |

External research was limited to decisions that affect the proposed reference path. No universal vendor price comparison or benchmark saving is asserted. Other host/provider facts must be researched from their current primary documentation in the owning adapter task. The OpenAI Docs skill guided the official-source checks; it did not authorize implementation or spending.

## 13. Ready-to-use future instructions and worker examples

### 13.1 One short user instruction

After Mark 2 is implemented and initialized:

> Use Mark 2 Daily Coder for this task in the current repository. Load its small project profile and relevant history. Choose a proportional workflow and a qualified subscription route. Ask only for missing information that materially changes the result or authority. Complete the authorized work, verify it, and record the outcome. My objective is: [describe the task].

For a newly copied kit:

> Read `mark 2/README.md`, inspect this repository, and initialize Mark 2 using its preview/apply transaction. Preserve existing project instructions and configuration. Give this repository its own profile and history. Then handle this coding objective: [objective].

These instructions do not magically install the runtime or change model settings. The host uses available tools; missing prerequisites receive concrete diagnostics.

### 13.2 Scope, deactivation, and resume

Proposed CLI examples:

```sh
mark2 activate --project . --scope task
mark2 status --project . --json
mark2 deactivate --project . --scope chat
mark2 resume --project . --task TASK_ID --checkpoint CHECKPOINT_ID
mark2 cancel --project . --task TASK_ID
```

Natural equivalents: “Stop using Mark 2 for this chat,” “Resume Mark 2 task TASK_ID from its saved checkpoint,” and “Cancel TASK_ID, including pending continuation.” Deactivation stops routing new objectives through Mark 2; an active task is checkpointed/paused rather than silently abandoned. Cancellation prevents new dispatch and reconciles in-flight effects. Resume always revalidates eligibility.

Resident: short entry point, active-scope pointer, small project profile. Loaded on demand: role instructions, relevant code, selected skills, decision/evidence packets. Never resident by default: this full outline, old transcripts, all provider schemas, all specialists, every project fact, or the research corpus.

### 13.3 Filled example: small behavioral fix

**Illustrative fixture only.** The following repository and IDs are examples, not existing source or execution evidence. The runtime must replace illustrative authority/route references with validated real values before dispatch.

```yaml
schema: worker-task/v1
task_id: example-small-01
project_id: example-python-utils
run_id: example-run-small
plan_ref: example:small-plan
plan_hash: example:must-be-computed-before-dispatch
authorization_ref: example:must-be-bound-before-dispatch
objective: Return an empty list when split_labels receives an empty or whitespace-only string.
why: AC-01 requires no empty label entries.
acceptance_criteria:
  - {id: AC-01, statement: Empty and whitespace-only input returns an empty list.}
  - {id: AC-02, statement: Comma-separated nonempty labels are stripped and preserved in order.}
workspace:
  workspace_id: example-isolated-workspace
  expected_revision: example:fixture-base
  baseline_hash: example:computed-by-runtime
context:
  inline_critical:
    function: "split_labels(value: str) -> list[str]"
    existing_contract: String inputs only; split on commas; strip each label; omit empty labels.
  refs: []
dependencies: []
ownership: [src/sample_utils/labels.py, tests/test_labels.py]
allowed_changes:
  - Filter empty stripped elements in split_labels.
  - Add regression cases for empty, whitespace-only, and repeated commas.
invariants: [Preserve nonempty label order, Do not change the public signature]
exclusions: [Input type coercion, New dependencies, Unrelated formatting]
allowed_local_choices: [Use existing repository naming and test parametrization style]
style_refs: [example:project-python-style]
tools: [filesystem.read, patch.apply, tests.run]
route_pin:
  provider: example:authorized-subscription
  requested_model: example:discovered-sol
  confirmed_model: null
  requested_effort: low
  confirmed_effort: null
  confirmation_source: null
  identity_status: requested_only
  capability_manifest_hash: example:runtime-filled
verification:
  - id: V-01
    method_refs: [plan:AC-01, plan:AC-02]
    argv: [python, -m, pytest, tests/test_labels.py, -q]
    cwd: .
    timeout_seconds: 120
    expected_exit_code: 0
budgets: {max_attempts: 2, max_tool_calls: 12, deadline_ref: example:20-minute-envelope}
stop_conditions: [Function contract differs from packet, Required file outside owned scope]
return_schema: worker-result/v1
```

The example plan's methods use the explicit function contract as the oracle, run parameterized fixtures for the named empty/nonempty cases, and demonstrate that the empty-input regression fails on the old fixture implementation.

Expected workflow: brief and scoped plan, authorized edit, regression/boundary checks, actual diff review, acceptance. No brainstormer or independent architecture agent. A worker result reports actual outcomes; this example does not supply a pretend passing receipt.

### 13.4 Filled example: medium project-history feature

**Illustrative Mark 2 task after the relevant modules exist.** Frozen design: `lookup_facts(project_id, source_hashes)` returns only active facts for that project whose every declared source hash still matches. Missing hash means stale. History records remain preserved; lookup does not delete them. Database schema and storage API are already provided by predecessor W-HISTORY-STORE.

```yaml
schema: worker-task/v1
task_id: example-history-lookup
project_id: example-mark2-development
run_id: example-run-medium
plan_ref: example:history-feature-plan
plan_hash: example:computed-before-dispatch
authorization_ref: example:approved-history-scope
objective: Filter retrieved project facts by project identity and source freshness.
why: A29 and A32 require isolated and current fresh-chat context.
acceptance_criteria:
  - {id: AC-H1, statement: Facts from another project never appear.}
  - {id: AC-H2, statement: A changed or missing required source hash excludes the fact.}
  - {id: AC-H3, statement: Stale records remain stored for audit and can be superseded.}
workspace:
  workspace_id: example-worker-history
  expected_revision: example:store-interface-merged
  baseline_hash: example:computed-by-runtime
context:
  inline_critical:
    interface: lookup_facts(project_id, source_hashes) -> list[HistoryFact]
    ordering: Descending last_validated_at, then ascending fact_id for ties.
    side_effects: Read only; no deletion or source scanning inside lookup.
    empty_sources: Only explicitly source-independent approved conventions qualify.
  refs:
    - {id: example:history-fact-v1, hash: example:schema-hash, access_grant: example:read-grant}
dependencies: [W-HISTORY-STORE]
ownership: [src/mark2/history.py, tests/unit/test_history.py]
allowed_changes:
  - Implement the frozen freshness/project filter over the existing store query API.
  - Add isolation, missing-source, changed-source, and stable-order tests.
invariants: [No authority derived from facts, No database schema edits, No record deletion]
exclusions: [CLI wiring owned by integration worker, Embeddings, Personal memory]
allowed_local_choices: [Private helper names, Equivalent deterministic filter implementation]
style_refs: [example:mark2-project-profile]
tools: [filesystem.read, patch.apply, tests.run]
route_pin:
  provider: example:authorized-subscription
  requested_model: example:qualified-sol
  confirmed_model: null
  requested_effort: medium
  confirmed_effort: null
  confirmation_source: null
  identity_status: requested_only
  capability_manifest_hash: example:runtime-filled
verification:
  - id: V-H1
    method_refs: [plan:AC-H1, plan:AC-H2, plan:AC-H3]
    argv: [python, -m, pytest, tests/unit/test_history.py, -q]
    cwd: .
    timeout_seconds: 120
    expected_exit_code: 0
budgets: {max_attempts: 2, max_tool_calls: 25, deadline_ref: example:60-minute-envelope}
stop_conditions: [Store API differs, Schema change needed, Another worker edits owned files]
return_schema: worker-result/v1
```

The example plan's methods construct two project IDs and source maps with matching, changed, and missing hashes; expected inclusion/order comes from the frozen filter contract, and raw records are checked for preservation.

A separate integration owner wires the CLI after this task and runs the fresh-chat acceptance fixture on the merged revision. Passing the unit test alone does not satisfy the whole feature.

### 13.5 Filled example: complex recovery subtask

**Illustrative bounded slice of T24, after a strong planner has frozen the protocol.** The worker does not invent crash semantics. Existing `invocations` and `leases` tables already implement schema v1. The runtime starts external work only after durable admission; uncertain outcomes are never replayed automatically.

```yaml
schema: worker-task/v1
task_id: example-resume-fencing
project_id: example-mark2-development
run_id: example-run-recovery
plan_ref: example:recovery-decision-and-plan
plan_hash: example:computed-before-dispatch
authorization_ref: example:approved-recovery-scope
objective: Reject stale resume owners and prevent duplicate dispatch of an existing operation key.
why: A13 and A24 require safe continuation after a process crash.
acceptance_criteria:
  - {id: AC-R1, statement: Only the current fencing token can transition a work item to dispatched.}
  - {id: AC-R2, statement: An existing completed operation returns its saved result without a new effect.}
  - {id: AC-R3, statement: An uncertain operation returns RECONCILIATION_REQUIRED and retains reservation.}
  - {id: AC-R4, statement: Cancellation epoch mismatch prevents dispatch.}
workspace:
  workspace_id: example-worker-recovery
  expected_revision: example:state-v1-and-gateway-merged
  baseline_hash: example:computed-by-runtime
context:
  inline_critical:
    interface: admit_resume(task_id, work_item_id, operation_key, fencing_token, cancellation_epoch)
    outcomes: [ADMITTED, ALREADY_COMPLETE, RECONCILIATION_REQUIRED, STALE_OWNER, CANCELLED]
    transaction: Verify lease and epoch, inspect operation key, reserve and record admission in one SQLite transaction.
    external_effect: Outside transaction only after ADMITTED; gateway records outcome against same key.
    time_source: Persist UTC expiry; use monotonic time only for current-process elapsed deadlines.
  refs:
    - {id: example:recovery-decision-v1, hash: example:decision-hash, access_grant: example:decision-read}
    - {id: example:state-interface-v1, hash: example:interface-hash, access_grant: example:state-read}
dependencies: [W-STATE-LEASES, W-GATEWAY-IDEMPOTENCY]
ownership: [src/mark2/continuation.py, tests/recovery/test_resume_fencing.py]
allowed_changes:
  - Implement admission using the existing transaction API and frozen outcomes.
  - Add two-owner, completed-key, uncertain-key, and cancellation-epoch tests.
invariants:
  - No provider call inside admission.
  - No reservation release for uncertain outcomes.
  - No schema edits or historical record rewrites.
exclusions: [Scheduler integration, OAuth, Quota polling, CLI presentation]
allowed_local_choices: [Private helper organization without changing transaction boundaries]
style_refs: [example:mark2-project-profile]
tools: [filesystem.read, patch.apply, tests.run]
route_pin:
  provider: example:authorized-subscription
  requested_model: example:qualified-sol
  confirmed_model: null
  requested_effort: high
  confirmed_effort: null
  confirmation_source: null
  identity_status: requested_only
  capability_manifest_hash: example:runtime-filled
verification:
  - id: V-R1
    method_refs: [plan:AC-R1, plan:AC-R2, plan:AC-R3, plan:AC-R4]
    argv: [python, -m, pytest, tests/recovery/test_resume_fencing.py, -q]
    cwd: .
    timeout_seconds: 180
    expected_exit_code: 0
budgets: {max_attempts: 2, max_tool_calls: 30, deadline_ref: example:90-minute-envelope}
stop_conditions: [Transaction API cannot guarantee atomicity, Schema mismatch, Missing essential reference]
return_schema: worker-result/v1
```

The example plan's methods use a deterministic effect counter outside the admission transaction, two competing lease owners, a completed operation, an uncertain operation, and mismatched cancellation epochs. The frozen protocol defines expected outcomes; the fixture verifies no provider dispatch for denied/uncertain paths.

Independent review must inspect the transaction boundary and negative cases. Full recovery acceptance also injects crashes around the actual external effect and tests integration with cancellation, scheduler, and budget settlement. This worker's success is one part of that proof.

### 13.6 Definition of plan readiness and implementation completion

This planning package is ready to guide implementation when its links/examples are valid, the coverage limits are explicit, every supplied requirement is mapped, and each build task has dependencies, scope, checks, and rollback. It is not a deployed or qualified agent.

Mark 2's minimum usable release is complete only at M1's acceptance gate. Portable daily use is complete at M2's two-host/two-repository gate. Complex orchestration, continuation, and cost optimization have separate gates. A milestone may be accepted while later scope remains pending, but the full requested overhaul is complete only when all selected required milestones pass and deferred capabilities are clearly labeled.

The next implementation step is **T01**, followed by T02/T03 and the parallel packaging foundation. Use the compact worker procedure from Section 1.5. Keep this long outline as a reference and send each worker only the contracts and evidence needed for its assigned task.
