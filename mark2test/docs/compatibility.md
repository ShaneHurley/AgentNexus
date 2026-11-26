# Compatibility and qualification

Evidence date: October 26, 2026. Vendor documentation is interface evidence, not a local live qualification.

| Path | Implemented behavior | Release evidence limit |
|---|---|---|
| Generic CLI, Python 3.10+ | Setup, plans, gateway, receipts, acceptance, history, recovery | Offline and real worker fixtures; provider completion is separate |
| Codex | Thin managed AGENTS block; inference-only extracted transport | Installed CLI 0.164.0-alpha.11.1 is admitted only for the packaged exact executable/catalog/account-source pin; unmatched environments fail closed |
| Claude Code | Generated read-only coordinator frontmatter and generic CLI handoff | Contract projection only; executable unavailable here; second-host live gate pending |
| Docker | Pinned existing image, no network, bounded resources, disposable snapshot | Actual isolated fixture must execute; skipped tests do not qualify |
| Local worker | Explicit opt-in, copied source, filtered environment, time/output bounds | Unisolated local evidence only; no claim of OS confinement |
| Windows | Normalized portable contract paths and argv | Native worker execution is not certified; selectors/process-group behavior needs a Windows adapter |
| Scheduler/hooks | Explicit CLI fallback | No scheduler or hooks installed; no automatic continuation claim |
| API/other providers | No adapter enabled | No paid fallback or assumed subscription entitlement |

Codex structured noninteractive output and sandbox options were checked against [official noninteractive documentation](https://learn.chatgpt.com/docs/non-interactive-mode) and [developer commands](https://learn.chatgpt.com/docs/developer-commands). A read-only sandbox alone does not establish an inference-only tool registry; executable/catalog/config isolation pins remain mandatory.

Claude frontmatter follows [the official subagent contract](https://code.claude.com/docs/en/sub-agents). The standalone delegate exposes only read/search tools; certified mutations are CLI gateway operations performed by the coordinating host under its existing permissions. The core does not infer native subagent/model/concurrency support from the existence of a config directory.

Per-role model/effort selection requires an explicit qualification record for role, class, risk, context capacity, supported effort and expiry. Routes are ranked only after eligibility; subscription routes have priority. Requested model/effort remain distinct from confirmed identity. Unknown owner/workspace/quota/cost fields remain null.

Optional hooks, concurrent mutations and additional provider/OS adapters remain disabled until measured benefit and adapter-specific release gates pass. The evaluation harness reports all attempts, matched conditions, evidence tiers and uncertainty; it does not activate its own proposals.

See [implementation submission and verification](implementation-verification-handoff.md) for worker-result/v2, explicit pending verification, restart/recovery semantics, legacy contract limits and candidate completion gates.

See [reviewer judgment and runtime provenance](reviewer-provenance.md) for review-judgment/v1, bound-review/v1, exact acceptance proof and completed-response rejection accounting. Raw judgment and runtime bindings are separate; historical invalid reviews remain invalid.

Current implementer assignments use [runtime-owned submission provenance](implementation-provenance.md): worker-task/v5, implementation-judgment/v1 and bound-submission/v1. Legacy v4/v2 schemas and validation remain unchanged. A complete admitted invocation and current Gateway source/receipt proof are required before coordinator verification. Recovered responses stay quarantined; no rejected/unknown result is replayed or refunded. New runtime/schema/instruction bytes require a separate installation and fresh readiness/v4 transport evidence before separately authorized live use.
