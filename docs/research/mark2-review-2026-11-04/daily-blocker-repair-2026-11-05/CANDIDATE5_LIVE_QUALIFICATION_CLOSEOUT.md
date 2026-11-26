# Candidate-5 S/low/low live qualification closeout

**Date:** 2026-11-05T20:33:25.665914-05:00 (America/Detroit).
**Result:** **externally maintained and tested; S/low/low live-qualified for the exported slices**.
The synthetic Candidate-5 fixture was accepted, its clean report was explicitly promoted once, the exact returned route was exported, all 20 selector probes passed and a new ordinary pilot selected it without inference. This does not mark AgentNexus itself Mark 2 ACCEPTED or globally install a route.

## Authorized scope and actual bounds

This chat authorized one fresh Candidate-5 attempt using wheel SHA-256 `6a0f83d856ae0604cc421755dfde47857cbe2da30bd3e3be4d396f784ec7992f`. Work used the installed package under `-I -B` for live commands, with no runtime/config/resource edits, rebuild, new provider, billing change, repair, second live fixture or orchestrator retry. The isolated offline preflight's first helper invocation used `-B` and imported the same installed package; it did not invoke a provider.

| Bound | Allowed | Actual |
|---|---|---|
| Live evaluation attempts | 1 | 1 |
| Provider invocations | at most 8 | **4**: three implementer turns, one distinct code_reviewer |
| Budgeted operations | at most 80 | **10** consumed: 4 provider calls plus 6 Gateway effects |
| Verification/review/closeout reserve | at least 20 operations | **70** remain |
| Task execution time | at most 5,400 seconds | Acceptance after **242.847 s**; audit after 445.231 s |
| Orchestrator wall time | within task deadline | **38.818 s** |
| Evaluation authority | at most 7,200 seconds | Runtime-authorized expiry `2026-11-06T03:24:42.880866+00:00` |
| Context ceiling | 40,000 estimated tokens including output reserve | Small-fixture preflight maximum **13,316**; fixed output reserve 8,192 |
| Billing | subscription; additional API cash allowance $0 | Subscription account at every call; no API-billed route used |

Task start derived from its unchanged deadline: `2026-11-06T01:22:24.094790+00:00`; task deadline `2026-11-06T02:52:24.094790+00:00`. Evaluation expiry is an independent clock. Promotion occurred before both applicable deadlines. No clock, expiry, pin or prior evidence timestamp was edited.

## Exact installation and configuration

| Identity | Value |
|---|---|
| Bundle | `/Users/shurley/Documents/AgentNexus/mark 2/dist/daily-blocker-repair-20261105/candidate-5` |
| Launcher | `/Users/shurley/Documents/AgentNexus/mark 2/dist/daily-blocker-repair-20261105/candidate-5/venv/bin/mark2` |
| Wheel SHA-256 | `6a0f83d856ae0604cc421755dfde47857cbe2da30bd3e3be4d396f784ec7992f` |
| Internal archive SHA-256 | `6838b30c056e5c0f93645241595a9f33cb8ef53077f5a03b8e31768afb88c927` |
| Installation record SHA-256 | `ca841df44fad92fcac810c839c19248577d1ed047107eaa9ba61789e32d2a415` |
| Runtime hash | `sha256:c3a6173807fb49e0644facc5c83c40fd958f85ff752010271dac08232f1053f9` |
| Resource hash | `sha256:2a40832b9ef29a108b85a9e92524ed71ed3905a0f46ba2bb12177324bf64da0f` (106 assets) |
| Provider configuration byte SHA-256 | `fdedde5f852878969757a408206fbcd16ace372abf5c7068dbb3b8d4ea149988` |
| Canonical configuration hash | `sha256:ee0e799c7f87e9440c73baae445ae8206079563060f3441f2415e612e160f00b` |
| Transport hash | `sha256:ee0e799c7f87e9440c73baae445ae8206079563060f3441f2415e612e160f00b` |
| Executable SHA-256 | `50ab38ba21d0d9f8346f32f41848382f15b556190f3c7a07e885a4fb73e379c8` |
| Absolute catalog | `/Users/shurley/Documents/AgentNexus/mark 2/dist/daily-blocker-repair-20261105/configuration/codex-catalog.json` |
| Catalog SHA-256 | `cf8921f5c78b164d2e123228541d0ab74de3edef61bbf35ee8b3661c53fd2a63` |

Pinned/requested transport: Codex CLI `0.165.0-alpha.1.2`, requested `gpt-6.1-sol`, effort `low`, subscription. Requested identity is not independent confirmation of the inference model/effort. Installed imports, exact wheel/installation/configuration/executable/catalog pins, all resources and the matching packaged account-source context case were verified without inference in `installation-verification.json`. Existing Candidate-5 offline/installed maintenance results remain retained: 687 offline tests, 75 installed focused tests, three relevant Docker regressions, readiness/v4 installed transport pass with v2/v3 overflow controls. No new full offline suite was needed because no runtime changed.

## Preflight and fresh quota

The separate offline preflight project is `/tmp/mark2-candidate5-qualification-001-preflight`. It used a genuine faulty small fixture, actual Gateway effects and pinned Docker, with **zero provider invocations**. The reference correction was confined to that offline project and was never seeded into the live fixture. It measured:

| Request | Runtime estimate + output reserve | Adapter envelope estimate + output reserve |
|---|---|---|
| initial-worker | 12195 | 12760 |
| worker-with-all-reads | 12603 | 13179 |
| worker-with-read-patch-receipts | 12735 | 13316 |
| complete-reviewer | 11727 | 12155 |

The complete reviewer packet was 7014 bytes, below the 48,000-byte packet limit. Full serialized prompts and strict output schemas are retained in the preflight envelope artifacts. These byte/4+128 token estimates are capacity checks, not measured tokenizer usage or live quality evidence. Candidate-5's broader readiness/v4 fixture still has the previously recorded 67-byte reviewer-packet margin; this small fixture has substantially more room.

Metadata-only fixture: `/tmp/mark2-candidate5-qualification-001-context`. The first supported observation reported ordinary usage permitted, primary 77%, weekly 60%, and spend control available. The final live-project refresh before authorization reported primary 80%, weekly 60%, every applicable window available and eligibility available. No inference was authorized from an old reset estimate. The former conditional backend-limit window was absent, but resumption relied on the backend's **explicit current ordinary_usage_allowed=true**, all declared controls available and no eligibility blockers, rather than omission alone. `initial-account-gate.json`, `dispatch-account-gate.json` and all witness JSON retain the judgments and observations at their real times.

Each of the four live calls obtained its own fresh supported observation. `per-invocation-account-proof.json` proves every observed window was available, billing was ChatGPT subscription and the same task-local identity pin persisted at all calls. The existing 120-second observation lifetime remains unchanged. No authentication, account, credential store or billing mode was altered.

## Fixture, oracle, live implementation, review and alignment

| Item | Exact identity |
|---|---|
| Live project | `/tmp/mark2-candidate5-qualification-001-live` |
| Project ID | `8ba212bf-a3d8-4a2f-8274-77e721779c62` |
| Task ID | `bec8fe94-e073-4522-aed7-4d32fa9a9f2e` |
| Plan hash | `sha256:96e0e91b8e4cce75c4c61754eca156a23c4972b17bcd707a70926537bc6d0167` |
| Candidate evaluation reference | `sha256:e89516a28ecf385454c2f642ea4f17b4f2ca41d1d2a340ab409fa821e434d353` |
| Original request hash | `sha256:e0545f3b81dc951cc61157b48ad5260e4b23afcdbddbb8bac677230fe612b9fd` |
| Base snapshot | `sha256:2aa2045da618b0b83742a093afc56f7aa5366228f5c109c58c5497b83de39513` |
| Final snapshot | `sha256:0d54df97100e3ac697171d06af38a4d0586a639ee1753b5d1bee2921f0e0729c` |
| Expected baseline failure receipt | `sha256:eef37f027df4ec38d97357da6ed7c040aa4a75cd6891fc0f2bd4215676cf7718` |
| Current final passing receipt | `sha256:b9cdab65d30b579abb964365b6eab303657561beaae012b68a3e00e0bb3e09ce` |
| Bound review reference | `sha256:67b7823015286e96b98e67eca6c4445817f7ebe1c19e6975f5bd7bdea301dc1a` |
| Raw judgment reference | `sha256:68cbd20ad2b50dfcba2eded6cccdb6592a96758e8c8af68d49721f37d6ac15c8` |
| Acceptance reference | `sha256:3e1c74178f18be26533eb9c6efa3f3f00345ab869d883be5ac42fd1a3185a5ee` |

The faulty baseline returned `min(index, length)` and failed specifically for upper-bound cases, including `(3,3)`, `(99,3)` and `(1,1)`, with no infrastructure/import failure. `baseline-index` was the sole declared negative control, retained on the original base snapshot. The single Gateway-owned implementation changed only the upper endpoint:

```python
def clamp_index(index, length):
    return max(0, min(index, length - 1))
```

Pinned Docker then passed all nine frozen boundary assertions (`Ran 1 test`, `OK`, `INDEX_OK`). The oracle and preserve-file bytes were outside worker ownership and remained unchanged. No host edit was applied to live implementation source after task capture. Runtime-bound submission completed W-1; the independent runtime-bound reviewer returned APPROVE with no findings and successfully cited the admitted decision, diff, source and current check references. The exact bound artifact was exported unchanged as `bound-review.json`.

The coordinator separately inspected actual source, diff, passing check output and preserved-file hashes before authoring `alignment/v1`. Alignment PASS cited only the actual current passing receipt. Its rationale and timestamp are retained in `alignment-rationale.json`; it was not generated before model results. Acceptance reports `candidate_execution_verified=true` and deliberately retains `provider_live_certified=false`; route promotion is the separate qualification evidence.

Oracle SHA-256: `8976ae2df4bfec01bc35c61b518633babc958c19e1422c5cc0c7b7fd0b3dfca0`; preserve-file SHA-256: `301cd2869d2924f75e591bf982a3da45fdac17b62d490b3e2879c75008d646ef`. Domain: integer index and positive integer length. Booleans, invalid types and non-positive lengths remain excluded.

## Accepted report, promotion and exact route export

The candidate report has accepted_fixture=true, tested_coverage exactly equal to required_coverage, both required live roles, all invocations complete, failed_or_unknown_attempts=[], unexpected_failed_check_refs=[], and only the expected retained baseline failure. Explicit promotion ran once within evaluation authority and returned production_eligible=true.

Evidence directory: `/Users/shurley/Documents/AgentNexus/mark 2/dist/daily-blocker-repair-20261105/evidence/candidate5-live-001`.

- Clean report: `/Users/shurley/Documents/AgentNexus/mark 2/dist/daily-blocker-repair-20261105/evidence/candidate5-live-001/candidate-report.json`.
- Full promotion object: `/Users/shurley/Documents/AgentNexus/mark 2/dist/daily-blocker-repair-20261105/evidence/candidate5-live-001/promotion.json`.
- Exact returned routes array: `/Users/shurley/Documents/AgentNexus/mark 2/dist/daily-blocker-repair-20261105/routes/codex-daily-s.json`.
- Distribution route registry: `/Users/shurley/Documents/AgentNexus/mark 2/dist/daily-blocker-repair-20261105/routes.json` (same exact array).
- Frozen configuration mapping: `/Users/shurley/Documents/AgentNexus/mark 2/dist/daily-blocker-repair-20261105/evidence/candidate5-live-001/promoted-provider-configs.json`.
- Original empty registry bytes: `/Users/shurley/Documents/AgentNexus/mark 2/dist/daily-blocker-repair-20261105/evidence/candidate5-live-001/routes-registry-before-promotion.json`.

Export/registry SHA-256: **`6efe33265fdfbd1d87c982e3f6dffa95012a799831fe446f1ab10863c9d3091c`**. No hand-built qualification fields were substituted.

Qualification schema: `qualification-evidence/v1`; roles exactly code_reviewer and implementer; size S; risk low; effort low; model/configuration/transport/runtime/resource pins unchanged; critical_failures=0 and revoked=false.

Evidence issued: **2026-11-05T20:26:58.881342-05:00 America/Detroit** (`2026-11-06T01:26:58.881342+00:00` UTC).
Evidence expires: **2026-11-12T20:26:58.881342-05:00 America/Detroit** (`2026-11-13T01:26:58.881342+00:00` UTC), exactly **604,800 seconds** later.
Evaluation expiry: `2026-11-06T03:24:42.880866+00:00` UTC, preserved separately; it does not shorten production evidence validity. There is no timestamp rewrite or automatic renewal.

## Selector and pilot proof, with no inference

All **20** probes passed. `selector-matrix.json` records expected and actual outcomes: both allowed roles select now and one second after evaluation expiry; XS/M/L/XL, high risk, medium effort, documenter and test_author reject; each allowed role rejects exactly at and after evidence expiry; in-memory wrong-resource, revoked and critical-failure copies reject; the historical October 29 route still rejects. Clock arguments were supplied only to the pure selector; no live clock or original route JSON was altered. Configuration/transport mismatch enforcement remains a dispatch-boundary property, covered by the retained Candidate-5 offline/installed qualification tests, rather than an overstated pure-selector claim.

New ordinary pilot `/tmp/mark2-candidate5-qualification-001-pilot`, task `c553cee2-39b7-489f-ae4c-26cfbbcec87b`, used init preview followed by only its returned transaction/hash apply. Its actual S/low/low task body selected the exported route for both roles through installed select_task_route. Installation resolution points to Candidate-5 with exact runtime/resource/package pins. Pilot provider invocations: **0**. It was never dispatched, worked, orchestrated or accepted.

Production consumers must explicitly supply the exported `--routes-file` and the matching provider configuration. Export did not change AgentNexus's selected installation, an active task pin or a global route. Candidate-3/4 cannot simply consume evidence pinned to Candidate-5's resources.

## Actual usage and accounting

| Role / turn | Input | Output | Cached | Reasoning |
|---|---:|---:|---:|---:|
| implementer / turn0 | 5553 | 106 | 0 | 0 |
| implementer / turn1 | 6253 | 127 | 0 | 0 |
| implementer / turn2 | 6536 | 111 | 0 | 0 |
| code_reviewer / 9283e587b3583e29d66c49a41018059f005e6bafb6366c70c4abf7f96b5f9145 | 5427 | 256 | 0 | 0 |
| **Total** | **23769** | **600** | **0** | **0** |

Total reported runtime tokens: **24369**. Cache-creation tokens: 0. All four attempts reported those token categories; no failed or unknown live invocation was omitted. Provider cash metric, credits and included-allowance amount are **unknown/null**. Additional API cash authority remained **$0**, and every call used subscription billing; no API-billed call or credit purchase occurred. Subscription consumption is not zero, and host-chat usage is outside these runtime totals. Full retained usage is `actual-usage-final.json`.

## Preservation and coordinator preparation records

31959 protected baseline entries (31862 regular file hashes plus symlink/absence records) were rehashed. All old installed candidates, historical distributions/evidence, Candidate-4's failed fixture and all **29** existing repository state.sqlite3 databases with recorded WAL/SHM companions remain unchanged. Source/runtime/resource bytes and Candidate-5's installed package remain unchanged. The only changed pre-existing protected file is the explicitly authorized distribution `routes.json`; its previous empty bytes/hash are retained. New evidence and the exact exported route are the only permitted additions within the protected distribution. Initial and final git status match; no staging, commit, reset, stash, clean, worktree, hook edit, IDE_BRIDGE_ACTIVE, AgentNexus task or upgrade occurred.

Candidate-4 task `24b438c5-5e93-4349-9e28-834c5ca5ece9` remains CHECKPOINTED, its reviewer REJECTED_RESULT with no bound review, no refund and no acceptance/promotion events. Its rejection, raw response, journal and entire fixture bytes match baseline; see `candidate4-preservation-proof.json`. This success is a distinct fresh task and never relabels or resumes the failed one.

Three coordinator preparation errors were retained transparently: an offline helper assumed a 24-tool default instead of the installed 16; a logging wrapper collided with its child's JSON output filename after the child gate passed; and a pre-authorization helper incorrectly compared project-salted account hashes across separate projects. The helper assumptions were corrected without runtime changes, live task restart, deadline renewal, failed provider invocation or orchestrator retry. The two metadata reads passed supported runtime validation; the cross-project comparison was not evidence of an account change. The final proper same-project identity proof covers every live call. Logs and correction notes remain alongside successful evidence. Only one candidate evaluation authority and one live orchestrator invocation were ever created.

The command ledger (`command-ledger.json`), each supported CLI `.command.json` plus stdout/stderr, outer helper logs, protected before/after inventories and exact artifact hashes are retained in the evidence directory. Prior reports receive append-only pointers preserving their original bytes as a prefix; this new closeout holds the current result.

## Acceptance matrix and unsupported slices

| ID | Result | Evidence |
|---|---|---|
| AC-01 | PASS | Historical candidates/artifacts/databases/Candidate-4 unchanged; only authorized registry update |
| AC-02 | PASS | Exact installed context pins; fresh available quota; all four live same-project observations admitted |
| AC-03 | PASS | Verified Candidate-5 wheel/installed assets; retained offline/installed transport results; small exact-fixture preflight |
| AC-04 | PASS | Genuine protected-oracle baseline failure, current pinned-Docker pass, owner files unchanged |
| AC-05 | PASS | Three implementer invocations plus one distinct runtime-bound reviewer; exact S/low/low roles |
| AC-06 | PASS | Separate post-result intent alignment and candidate acceptance |
| AC-07 | PASS | Clean report; one explicit successful promotion within authority |
| AC-08 | PASS | Exact seven-day export; all 20 slice/expiry/resource/revocation probes |
| AC-09 | PASS | Fresh ordinary pilot resolves Candidate-5/selects actual task route; zero provider calls |
| AC-10 | PASS | Actual token/operation/time metrics, unknown cash/credits, exact hashes, paths and limits retained |

Unsupported by this evidence: **XS, M, L, XL, high risk, medium/high effort, documenter, test_author and all roles/configurations/hosts/account-source contexts not exactly tested**. No M1 or medium qualification was started. One synthetic fixture does not establish a population success rate, general semantic correctness or reviewer performance on other tasks. Future runtime/resource/transport/configuration changes require fresh applicable qualification. Account observations still expire after 120 seconds even while route evidence remains valid.
