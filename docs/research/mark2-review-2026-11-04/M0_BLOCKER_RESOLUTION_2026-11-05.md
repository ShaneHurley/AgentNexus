# M0 blocker resolution and amended execution plan

Date: November 5, 2026. Status: plan revision only; no implementation, candidate evaluation, route edit or promotion performed.

## Diagnosis

The original mission had a bootstrap gap: it required a qualified Mark 2 executor to improve Mark 2, excluded new qualification from M0, and provided no alternative maintenance workflow. The reported stop correctly enforced those conditions. It is not evidence that ordinary repository maintenance is impossible.

There are two independent blockers and several related constraints:

1. **Expired and insufficient production route.** `/Users/shurley/Documents/AgentNexus/mark 2/handoff/qualification/codex-0.164-route.json` contains only gpt-5.6-sol, implementer, S, low risk, low effort, with expiry `2026-10-29T18:00:00+00:00`. This does not cover M0's broader work or required review. Changing only the date would fabricate renewal and still leave coverage gaps.
2. **Invalid host plan.** The user reports unsupported `Worker` and `Environment` roles. The rejected JSON was not supplied here, so that specific response is reported evidence; the canonical role enum confirms those names are invalid. No task/approval should be created from that plan. Fixing JSON does not qualify a provider route, and qualification does not fix JSON.
3. **No successful export from the cited candidate.** The readiness/v4 report records a rejected legacy snapshot handoff, no independent review, no accepted fixture and no qualification export. Its tested test-author slice cannot be promoted into general implementation/reviewer coverage. The later provenance repair is an implementation change, not a retroactive pass for that run.
4. **Two-hour coupling.** Both current source and the retained final-verified installation enforce candidate authority of at most 7,200 seconds. Exported production routes copy that same `expires_at`. Successful qualification therefore does not create a multi-day maintenance route. Preparation must precede the timed evaluation, and enough validity must remain for any subsequent production slice. Never assume renewal is implicit.
5. **Missing high-effort context witness.** The inspected packaged context evidence covers the recorded older transport configurations at low/medium effort; it does not establish a matching high-effort configuration. A high-effort candidate may need fresh metadata/account-source evidence packaged into a new immutable installation before live evaluation. `qualify-context` alone neither packages that evidence nor qualifies coding quality.
6. **Generated skill drift.** The cited DSH use-master SKILL.md still says newest Sol/Opus at highest tier and forbids downgrade for substantive specialists. The canonical use-master.md instead requires reviewed role-policy eligibility. Use the canonical edit source and verify/regenerate the actual installed projection before relying on its model policy. The audited-write restriction exists in both; this discrepancy is not permission to bypass it.

The user-reported baseline (HEAD, 91 entries, four passing checks and unchanged inventory) remains evidence of that stopped attempt. Refresh it before future writes; this review did not rerun those tests or assert that the current checkout is still identical.

## Recommended path: explicit external repository maintenance

For the immediate goal of repairing the product, use ordinary Codex repository maintenance for M0, outside the restricted use-master role. AGENTS.md explicitly permits Codex to edit Nexus source/tests/configuration directly when the user requests repository maintenance. Select this path with the companion NORMAL_CODEX_M0_MAINTENANCE_2026-11-05.txt message, in a normal Codex coding chat, without `/use-master`.

This changes the execution/assurance mode, not the implementation requirements. Preserve the detailed R01/R02/R03/R10 methods and tests, source identity, historical evidence, unchanged production routes and independent review. Do not call host-native edits Mark 2 Gateway receipts or claim Mark 2 ACCEPTED. The deliverable is an externally maintained and tested candidate whose runtime qualification remains a separate gate.

Order:

1. Confirm ordinary maintenance role/tool authority, capture current baseline and preserve the failed attempt's evidence. If hooks still identify the executor as use-master/read-only, stop and use the proper host maintenance role; do not change flags or hooks to evade that role.
2. Freeze a concrete file-level M0 plan from the full roadmap. Ordinary maintenance need not call master-orchestrator or invent a Mark 2 task. If canonical specialists are used, their grants and delegation rules still apply.
3. Implement R01 -> R02 -> R03 -> R10 using normal authorized repository tools, one active writer. Sol is the preferred substantive worker when available; Luna is optional for bounded evidence. This is a host choice, not Mark 2 qualification.
4. Run focused checks after each slice, required offline/installed/Docker/process checks against the final candidate, then independent source review and original-intent alignment. If independent review is unavailable, report that gate incomplete rather than self-certify it.
5. Build a separate candidate and report exact source/runtime/resource identities, results, defects, unknown usage and rollback implications. Keep the retained maintenance installation intact.
6. Prepare the separate qualification proposal against the resulting candidate. Do not launch live qualification, export routes, activate globally or begin M1 under this maintenance-only message.

This avoids repeatedly spending subscription usage on broad qualification merely to change source. It does not establish that Mark 2 can autonomously perform M0, and does not remove production routing checks.

## Alternative: retain the audited use-master path

If Mark 2 must execute the maintenance itself, add **B0 — bootstrap and qualification** before M0. This is genuinely additional scope and needs its own explicit authorization. The companion USE_MASTER_B0_QUALIFICATION_PREP_2026-11-05.txt authorizes preparation only, so the operator can approve a concrete bounded evaluation instead of an unspecified attempt.

### B0.1 Resolve instruction and plan contracts

Read the canonical files under `/Users/shurley/Documents/AgentNexus/agents/ide/canonical/`. Determine the actual host projection being used. The DSH generator is `/Users/shurley/Documents/AgentNexus/agents/ide/deepseek-harness/default-workspace/agentnexus-dsh/build_skills.py`; its supported arguments include `--pack`, `--out` and `--check`. The general IDE synchronizer is separate. Do not assume running the general sync repairs DSH skills.

A read-only DSH check template, using a Python environment that already has PyYAML, is:

```sh
python /Users/shurley/Documents/AgentNexus/agents/ide/deepseek-harness/default-workspace/agentnexus-dsh/build_skills.py --pack /Users/shurley/Documents/AgentNexus --out /Users/shurley/Documents/AgentNexus/agents/ide/deepseek-harness/default-workspace/agentnexus-dsh/skills --check
```

Do not install dependencies or overwrite generated projections merely to inspect. If regeneration is necessary, generate into a staging directory, inspect the diff and refresh through an authorized maintenance path. Preserve canonical/current user edits.

Allowed Master DAG roles are exactly: researcher, sizer, master, brainstormer, planner, plan-reviewer, test-designer, implementer, test-author, test-executor, code-reviewer, alignment-checker, failure-diagnostician, documenter, skill-curator, frontier-advisor. `master-orchestrator` is the parent-invoked planner, not a DAG worker role. `Worker`, `Environment` and model names are invalid roles. Mark 2 runtime role strings such as `code_reviewer` are a different vocabulary from the host DAG's `code-reviewer`; map only at a supported adapter boundary.

Require raw canonical JSON, unique task IDs, valid dependency references, an acyclic graph, all required task fields, explicit file ownership/allowlists, valid scope authority, gates, stop conditions and integration order. Validate before dispatch. Permit one explicit contract-only correction of a rejected planner output in the new mission: return field errors and the allowed enum, retain the rejected output, preserve mission scope and require full revalidation. This bounded correction supersedes the old prompt's strict one-response limit only for formatting/schema repair. Do not blindly rename Worker or Environment: the task may need to be split or assigned differently. No repeated planning debate or silent parent rewrite.

### B0.2 Derive actual coverage, not desired model labels

For each proposed M0 slice, record actual size/risk and runtime-required roles/efforts, context, provider configuration, independent-review requirement and estimated duration. Inspect `dispatch.effort_for`: the retained runtime uses task effort intent for code_reviewer; non-reviewer effort is medium for high risk and low otherwise. Host “Sol medium” preferences do not override this formula. Do not falsify task risk/size to obtain a preferred effort. If required behavior cannot be expressed, make that an explicit capability gap.

Candidate authorization requires exactly one matching candidate route per required effort and rejects unused routes. It is not arbitrary per-role multi-model routing. Use the smallest exact configuration set that actually covers the frozen fixture. Defer the larger Luna/Sol/Astra matrix to R15/R14.

### B0.3 Prepare exact transport/context evidence

Inspect current executable/version/hash, catalog location/hash, account source, billing surface, role capabilities and quota through supported read-only preflights. An updated Codex binary or relocated catalog can invalidate older context pins; do not copy credentials or downgrade the app to force a match.

If matching context evidence is missing, the existing `qualify-context` command can produce a metadata witness with no inference. Packaging that witness requires a separately reviewed new installation and affected installed-transport checks. A retained installation is immutable. This is a possible maintenance prerequisite, not evidence that a pure qualification-only run can always unblock itself.

Prepare current exact installed-runtime transport evidence, including the current submission contract and complete reviewer request. The older v4 live failure occurred on an earlier installation. Use the retained final-verified identity only after rechecking its current applicability; do not substitute report hashes from a different final/final-verified bundle.

### B0.4 Prepare a bounded disposable candidate

Before spending, freeze the fixture specification, public cases, protected oracle, exact role/size/risk/effort coverage, provider configs, Docker image, time/operation/provider-call caps, verification reserve, source identities and remaining qualification window. Use a representative synthetic maintenance fixture, not the production AgentNexus repository relabeled as a disposable project. Do not claim one fixture qualifies all M0 changes.

Command sequence from the implemented candidate interface, to be concretized against the installed CLI after explicit authority:

1. `candidate-init --project NEW_EMPTY_FIXTURE --source ACTUAL_AUTHORITY_REFERENCE`
2. Prepare allowed fixture content, task and exact plan through the supported interfaces.
3. `candidate-authorize --project FIXTURE --task ID --file CANDIDATE_JSON --source ACTUAL_AUTHORITY_REFERENCE`
4. `authorize --project FIXTURE --task ID --plan-hash HASH --source ACTUAL_AUTHORITY_REFERENCE --execution-mode docker`
5. Execute the frozen candidate with the supported worker/orchestrate/check/review/alignment flow.
6. `candidate-report --project FIXTURE --task ID`
7. Only after accepted evidence and a distinct explicit promotion decision: `candidate-promote --project FIXTURE --task ID --source ACTUAL_PROMOTION_AUTHORITY_REFERENCE`.

These are templates, not executable filled commands or grants. Every command uses the exact retained launcher via the supported bridge. A nonempty --source string cannot manufacture user approval. Do not infer promotion permission from evaluation permission.

No automatic repeat on failure. Preserve rejected/unknown attempts, perform bounded diagnosis and request a separately scoped evaluation if needed. Never reuse expired candidate authority, delete adverse evidence, refund uncertain exposure or manually extend a route timestamp.

### B0.5 Admit M0 only after coverage and time fit

Check exported route/config evidence against every required slice immediately before dispatch. The candidate's <=2-hour expiry leaves less time after evaluation. Select a genuinely bounded maintenance slice only when sufficient time remains for checks/review/reserve. Do not start a long M0 on a nearly expired route or promise continuation through expiry.

If the lifetime/capability constraint makes the audited plan impractical, report that concrete design limitation and offer the external-maintenance path. Do not run repeated live qualification loops as a substitute for resolving it.

## Future R15 design addition: independent lifetimes

Separate the short evaluation authorization window from the validity period of successfully reviewed qualification evidence in a future explicit design. This is not permission to lengthen current timestamps. Candidate evaluation permission, observed account/quota freshness, evidence validity and active-task authority are different lifetimes. Model/config/runtime/tool changes and critical failures must invalidate the corresponding claims. Existing expired routes stay expired.

Affected files to inspect/design: `/Users/shurley/Documents/AgentNexus/mark 2/src/mark2/candidates.py` (authorize/frozen/report), `routing.py` (select_route), `provider_lifecycle.py`, `providers/account_status.py`, `resources/schemas/candidate-evaluation.v1.json` and qualification contracts, plus `tests/test_candidates.py`, `tests/test_qualification_layers.py` (planned), and `docs/candidate-qualification.md`. Prefer a new versioned contract for changed semantics. Tests must cover evaluation expiry, independent qualification expiry, revocation/config drift, metadata staleness, active task behavior, restart and no unapproved renewal. Freeze the actual validity policy before implementation; do not invent a universal long TTL.

## What the operator actually needs to do

Recommended: paste NORMAL_CODEX_M0_MAINTENANCE_2026-11-05.txt into a normal Codex coding chat. That explicitly selects ordinary repository maintenance and authorizes only M0 source/tests/docs and its validation. No route JSON edits, API key purchase or manual database initialization are required.

Audited alternative: paste USE_MASTER_B0_QUALIFICATION_PREP_2026-11-05.txt into use-master. Let it prepare the exact candidate, evidence gaps, budgets and approval action. Supply interactive login/Docker startup only if current preflight actually reports that need. Approve a concrete candidate evaluation and, separately, any evidence-backed promotion. Neither is presumed authorized by the present request to revise the plan.

No rollback is required for the reported stopped M0 because it made no implementation changes. Preserve its evidence and invalid plan. The full original twenty-package roadmap remains intact; this amendment fixes how work may begin.
