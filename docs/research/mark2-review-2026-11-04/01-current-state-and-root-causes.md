# Mark 2: current state and root causes

Assessment date: November 4, 2026. This is a source-grounded investigation and improvement plan, not an implementation or production certification. The companion evidence inventory describes the coverage and limits.

## Recommendation

Evolve Mark 2 through a measured 2.x stabilization program. Keep its portable runtime, policy gateway, durable evidence, explicit uncertainty handling, and source-bound acceptance. Build a simpler coding workflow around that core. Call the resulting product Mark 3 only after it demonstrably completes a representative mix of real tasks with less total cost and no measured quality regression.

A rewrite now would discard substantial tested behavior while recreating the same difficult boundaries. Conversely, adding more prompts, specialist roles, qualification scripts, and research documents without measuring completed tasks would continue the pattern visible in the historical record.

The goal should be **reliable completion within a declared task envelope**, with explicit escalation when the envelope is exceeded. No finite suite or model can promise accuracy on every coding problem. Small versus large is only one dimension: a one-line authorization change can require more assurance than a large mechanical rename.

## What you have built

There are several related systems in this repository. Their evidence must stay separate:

| System | Location | What its evidence means |
|---|---|---|
| Earlier Daily Coder | `agents/coding/daily-coder-ecosystem/` | Historical orchestration, receipt, context, and acceptance work; some ongoing dirty repairs |
| Shared provider/runtime infrastructure | `agents/shared/agent-core/` | Earlier adapters, isolation, provider and supervisor behavior |
| IDE bridge and projections | `agents/ide/` | Entry points, policy and generated host agents; bridge includes Mark 2 selection |
| Portable Mark 2 | `mark 2/src/mark2/` | Current standalone runtime audited here |
| Research corpus | `docs/research/` | Design hypotheses and research evidence of varying age, not implementation status |
| Development and qualification history | `mark 2/docs/`, `mark 2/handoff/`, supplied transcripts | Bounded historical outcomes tied to particular source, host, provider, fixture and configuration |

The current Mark 2 source is untracked in this checkout, alongside extensive existing modifications elsewhere. The committed HEAD alone therefore does not describe what you are using. The audit recorded source and resource hashes rather than assigning current files to an old commit.

The portable core has meaningful protections:

- Immutable plans, events and finalized receipts; content-addressed artifacts; project identity and installation pins.
- Exact role/path/tool grants, project policy, preimage validation, source snapshots and fenced leases.
- Durable admission before effects, retained uncertain operations, and refusal to blindly replay an unknown remote result.
- Runtime-owned dependency readiness, serial work-item execution, bounded turns and attempts, checkpoints and manual continuation.
- Selected-input manifests with explicit approval, strict-superset expansion, baseline preservation and stale-authority rejection.
- Independent review bound to actual source/diff/check evidence, followed by separate alignment and deterministic acceptance.
- New implementation judgment separated from runtime-owned provenance. Models no longer need to manufacture authority fields in the current v5 submission path.

Key evidence: [state.py](</Users/shurley/Documents/AgentNexus/mark 2/src/mark2/state.py:147>), [authority.py](</Users/shurley/Documents/AgentNexus/mark 2/src/mark2/authority.py:19>), [submission.py](</Users/shurley/Documents/AgentNexus/mark 2/src/mark2/submission.py:17>), [acceptance.py](</Users/shurley/Documents/AgentNexus/mark 2/src/mark2/acceptance.py:40>).

The existing 48-scenario audit explicitly sets `full_goal_complete` to false. Its recorded distribution is 20 offline-proven, 22 partial, three disabled pending evidence, two narrowly live-qualified, and one unimplemented. That is an October 28 assessment, not a newly recomputed product score. Current resource validation reports 102 assets, versus 92 in the older implementation summary. The November provenance work and later fixtures make the older summary incomplete as a current release manifest.

## Reconcile the failures before deciding what to rebuild

| Recorded issue | Current interpretation | Response |
|---|---|---|
| Earlier Daily Coder spent 133,849 settled tokens without creating Hello World | Historical legacy run, recorded in `docs/nexus-stability.md`; inaccessible planner evidence and repeated retrieval are reported causes. Not a measured Mark 2 task cost | Preserve as a regression scenario; measure host and runtime costs together |
| Selected-input CLI/full-inventory problems | Current selected start/expansion and downstream context/history/receipt propagation have substantial code and regression coverage | Preserve these fixes; concentrate on dependency discovery and operator usability |
| Readiness v2 worker overflow and v3 reviewer overflow | Reproduced as negative controls in this audit's installed-package check. Readiness v4 fits the unchanged limits and reaches a simulated reviewer; no live qualification is implied | Keep the negative controls; solve general context admission rather than repeatedly shrinking one fixture |
| Tests and reviewer approved a semantically wrong readiness candidate | Reported in the supplied adversarial review; separate alignment stopped acceptance | Improve oracle coverage and failure-directed repair; passing tests plus reviewer agreement is not semantic proof |
| Implementer echoed a stale snapshot in readiness/v4 | Historical rejection retained. Current `worker-task/v5` + `implementation-judgment/v1` derives authority through `submission.py` | Do not rebuild that repair or reinterpret historical output; extend the pattern only where needed |
| Provider deadline left outcome unknown | The stop is protective behavior; remote acceptance cannot be inferred from local timeout | Improve recovery evidence and user-facing diagnosis; never replace uncertainty with automatic replay |
| Many offline checks but no general medium/large completion evidence | Still acknowledged in requirement audit and benchmark manifest | Make representative accepted tasks the next release gate |
| “Authored” triggered high-risk routing | Still present and locally reproduced in current source | Repair immediately with explicit lexical classification and negative cases |

Historical sources: [stability note](</Users/shurley/Documents/AgentNexus/docs/nexus-stability.md:43>), [qualification attempt](</Users/shurley/Documents/AgentNexus/mark 2/docs/m2-readiness-qualification-2026-10-29.md:54>), [provenance repair](</Users/shurley/Documents/AgentNexus/mark 2/docs/implementation-provenance.md>), [supplied adversarial review](</Users/shurley/.codex/attachments/49c55900-7c33-4e8e-9460-eb3534a91c05/Pasted text.txt:63>).

## Finding register

### F01 — Confirmed risk-classifier defect

`RISK_PATTERN` contains `auth(?:orization|entication)?` without token boundaries. Its optional suffix permits the substring `auth` inside “author” and “authored.” `assess()` promotes the task to high risk. Local probes reproduced both false positives, and the qualification history records a resulting `ROUTE_DOWNGRADE` failure.

This can spend more tokens through extra review/effort or prevent an otherwise eligible route from running. Do not solve it by weakening real security routing. Parse explicit risk terms and path segments, retain matched reasons, and test benign words alongside genuine authentication, authorization, secrets and permission changes. Source: [routing.py:11](</Users/shurley/Documents/AgentNexus/mark 2/src/mark2/routing.py:11>). Roadmap: R02.

### F02 — Runtime assurance is ahead of natural-language task orchestration

`mark2 start` records intent. A host still supplies decisions and a plan; authorization, execution, review, alignment and acceptance are separate operations. `run_serial()` consumes an admitted plan and can stop at review/alignment. Seventeen role resources do not mean seventeen implemented autonomous runtime stages. Direct provider responsibilities currently cover implementer, test author, documenter and reviewer.

This split is reasonable, but the product needs one visible controller that explains the current stage, prepares the next concrete artifact, and resumes the same task. Otherwise the operator or expensive host model repeatedly reconstructs protocol state. Sources: [CLI](</Users/shurley/Documents/AgentNexus/mark 2/src/mark2/cli.py:285>), [serial coordinator](</Users/shurley/Documents/AgentNexus/mark 2/src/mark2/orchestration.py:156>). Roadmap: R04, R05, R10.

### F03 — The verification contract binds evidence; it cannot establish arbitrary semantics

`verification.observe()` checks specified observations, process outcome, output truncation, empty test runs, and test counts. Acceptance requires method/criterion bindings and a nonempty counterexample description. Neither a string describing a negative control nor a green command proves the oracle actually distinguishes the intended behavior.

The observed semantic escapes are therefore consistent with the design's explicit limits, not evidence that all receipt logic is broken. Add executable oracle qualification, boundary/interaction cases, and criterion-specific mutations for behavior that matters. Keep author tests useful, but prevent author code or assertions from redefining the required result. Sources: [verification.py](</Users/shurley/Documents/AgentNexus/mark 2/src/mark2/verification.py:10>), [acceptance.py:113](</Users/shurley/Documents/AgentNexus/mark 2/src/mark2/acceptance.py:113>). Roadmap: R08.

### F04 — Normal coding repair still creates too much operator work

Workers have turn and attempt limits, and the coordinator persists progress. A failed check or partial output frequently leads to a checkpoint and diagnosis/replan action. Boundedness is valuable; the missing product behavior is an explicit distinction between a safe, fully observed failed test and an uncertain effect or invalid authority.

A deterministic failed assertion after a known write can often receive one focused repair within existing scope, followed by fresh checks and review. A provider timeout with unknown acceptance cannot. Implement that distinction as runtime policy, not a prompt saying “try again.” Source: [orchestration.py](</Users/shurley/Documents/AgentNexus/mark 2/src/mark2/orchestration.py:226>). Roadmap: R09.

### F05 — Context is repeated, tightly bounded, and measured approximately

`compile_packet()` includes the original request, interpretation, methods, frozen decision and constraints. `compose_input()` wraps the compiled input with several of the same semantic fields. Each transport call serializes that input with instructions, tool declarations, schemas and accumulated results. The CLI invocation is ephemeral. This is a direct source-level opportunity to remove duplication; the amount of actual token savings remains unmeasured.

Worker protected packets and complete reviewer packets use 48,000-byte limits. Review includes both the actual diff and decisive source contents. The dispatch estimate uses UTF-8 bytes divided by four plus an allowance and an 8,192-token output reserve; it is not exact tokenizer accounting and does not directly render the adapter's entire final envelope. A large model context window does not remove these earlier packet limits.

This audit's installed-package check reproduced the v4 reviewer packet at 46,724 bytes with 1,276 bytes remaining, using simulated providers and real Docker checks. That is a fixture measurement, not general capacity. The [retained distribution log](</Users/shurley/Documents/AgentNexus/docs/research/mark2-review-2026-11-04/evidence/distribution.log>) contains the result. Preflight the complete rendered request before spending on work; report largest components and a coherent split suggestion. Sources: [context.py](</Users/shurley/Documents/AgentNexus/mark 2/src/mark2/context.py:49>), [dispatch.py](</Users/shurley/Documents/AgentNexus/mark 2/src/mark2/dispatch.py:278>), [adapter](</Users/shurley/Documents/AgentNexus/mark 2/src/mark2/providers/codex_subscription.py:433>), [review.py](</Users/shurley/Documents/AgentNexus/mark 2/src/mark2/review.py:55>). Roadmap: R06, R07, R12.

### F06 — Large-repository safety and usability pull in different directions

Full inventory hashes nonexcluded files, including ignored/untracked inputs, with 50,000-file and 256 MB bounds. Many admission/freshness paths inspect inventory again. Unrelated edits can invalidate a full-scope task. Selected mode removes the need to observe everything, but deliberately cannot assert preservation or dependency closure outside the selected set.

Keep this honest distinction. Introduce bounded dependency proposals covering imports, consumers, build configuration, fixtures and project conventions. Show unresolved dynamic dependencies explicitly. Automatic discovery proposes scope; it does not authorize new reads/writes or certify semantic completeness. Do not replace content hashes with mtime-only freshness for authoritative inputs. Sources: [project.py](</Users/shurley/Documents/AgentNexus/mark 2/src/mark2/project.py:41>), [inputs.py](</Users/shurley/Documents/AgentNexus/mark 2/src/mark2/inputs.py:135>). Roadmap: R11, R12.

### F07 — Cost measurement misses part of the actual job

Successful invocation results carry usage. Journals preserve some completed usage even when results are invalid. Generic uncertain outcomes retain evidence references but do not provide a uniform normalized usage ledger. Runtime phase timing explicitly excludes host planning/research and earlier preparation.

The expensive host may therefore spend heavily before the measured runtime starts. Acceptance's zero additional cash value is a configured policy/report field; it is not proof of zero subscription consumption or an independently observed total bill. Unknown usage must remain unknown. Track runtime, host and human effort separately, then aggregate without double-counting. Sources: [telemetry.py](</Users/shurley/Documents/AgentNexus/mark 2/src/mark2/telemetry.py:18>), [provider_outcomes.py](</Users/shurley/Documents/AgentNexus/mark 2/src/mark2/provider_outcomes.py:62>), [acceptance.py:129](</Users/shurley/Documents/AgentNexus/mark 2/src/mark2/acceptance.py:129>). Roadmap: R03, R13.

### F08 — Cheap-first routing is not yet an empirically qualified product capability

The selector filters authorization, availability, billing, effort/context and qualification before choosing a route. This is good. Its ordering uses subscription preference and observed seconds per accepted task, not a complete expected-cost model. Worker effort is low unless task-level risk is high; complexity at an individual work item is not a first-class effort decision.

The transport pins one exact model catalog entry per configuration. The app's ability to run Luna or Astra does not establish that Mark 2 has corresponding qualified routes. Constructor support for additional effort names also exceeds what the current route and account-qualification path admits. Build explicit model/effort coverage; never silently substitute a model or assume an entitlement. Sources: [routing.py:44](</Users/shurley/Documents/AgentNexus/mark 2/src/mark2/routing.py:44>), [dispatch.py:274](</Users/shurley/Documents/AgentNexus/mark 2/src/mark2/dispatch.py:274>), [adapter pins](</Users/shurley/Documents/AgentNexus/mark 2/src/mark2/providers/codex_subscription.py:346>). Roadmap: R14, R15.

### F09 — There is no evidence-backed “already correct” completion path

Gateway patches must change bytes, and acceptance requires a nonempty change set. That protects against fake work, but a legitimate diagnosis or already-satisfied requirement should not induce a pointless edit. A separate terminal outcome needs its own evidence contract and must never masquerade as an implemented change. Sources: [tools.py:90](</Users/shurley/Documents/AgentNexus/mark 2/src/mark2/tools.py:90>), [acceptance.py:50](</Users/shurley/Documents/AgentNexus/mark 2/src/mark2/acceptance.py:50>). Roadmap: R16.

### F10 — Test lanes and release identity need clearer operational boundaries

The current CI file labels the job offline, but some tests use Docker unconditionally while others skip without explicit image or installed-bundle configuration. It does not provision the pinned Docker lane. The first audit run reproduced environment-related failures; all seven passed with process/Docker access. This is evidence for separating test lanes, not for weakening assertions.

Older implementation reports, current source, and installed release artifacts also have different identities. Emit a single generated release evidence manifest tying test results and resource/runtime/source hashes to an exact distribution. Keep development tests, installed transport tests, live candidate runs and second-host qualification distinct. Sources: [workflow](</Users/shurley/Documents/AgentNexus/.github/workflows/mark2.yml>), [selected evidence tests](</Users/shurley/Documents/AgentNexus/mark 2/tests/test_selected_evidence_propagation.py:20>), [implementation status](</Users/shurley/Documents/AgentNexus/mark 2/docs/implementation-status.md>). Roadmap: R01, R17.

### F11 — There is still no held-out cost/quality baseline

`benchmarks/manifest.json` is explicitly unfrozen and contains ten training fixtures. `evaluation.compare()` already requires frozen held-out tasks and retains failures, which is useful groundwork. It currently assumes three named systems and reports attempt medians, rather than a complete task-level paired experiment and operator burden.

Do not promote a smaller model, longer context policy, extra reviewer, concurrency, or a new “Mark 3” on intuition alone. Compare against the simplest capable single-agent workflow under equal permissions, tools, context access and acceptance criteria. Source: [evaluation.py](</Users/shurley/Documents/AgentNexus/mark 2/src/mark2/evaluation.py:20>). Roadmap: R13, R18.

## Root-cause synthesis

The recurring pattern is **expensive reconstruction of protocol and context, followed by evidence or qualification blockers, while semantic completion remains under-tested**. Several blockers correctly prevent false success. The improvement is to prepare better evidence earlier, reduce unnecessary protocol work, and enable narrowly safe repair—not to remove the protections that detected the errors.

Keep the core. Reduce the number of model calls needed to use it. Treat tests, independent review and alignment as different checks with different failure modes. Freeze one realistic task at a time, finish it through the supported path, and use the complete trajectory to decide the next change.
