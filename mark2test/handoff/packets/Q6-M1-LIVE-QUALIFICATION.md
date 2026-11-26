# Q6-M1-LIVE-QUALIFICATION task packet

Task ID: `Q6-M1-LIVE-QUALIFICATION`

Objective: Qualify the exact installed Codex subscription transport and complete one real accepted small task from a fresh standalone installation.

Author seat: GPT-5.6 Sol orchestrator (live/provider/acceptance authority).

Owned paths:
- qualification evidence under `mark 2/handoff/qualification/`
- narrowly required Codex qualification declarations/adapters under `mark 2/src/mark2/providers/` and `mark 2/src/mark2/resources/qualifications/`
- focused Codex/provider qualification tests
- generated resource manifests through `scripts/generate_projections.py`
- post-gate release evidence under `mark 2/docs/`
- internal `mark 2/dist/`, this packet, and the append-only ledger
- one disposable fresh project outside the repository under `$HOME/.mark2-orchestrator/`

Invariants:
- The installed executable/version/hash and generated protocol are exact evidence; no compatibility claim comes from an allowlist edit alone.
- Use the existing ChatGPT login only. No login/logout, credential inspection, auth-selector/storage change, account switch, API key, paid fallback, reset-credit action, or raw account payload retention.
- Make at most one live model task. It must use the exact candidate transport, declarative tool requests, real gateway effects, current pinned-Docker verification, and deterministic acceptance.
- Preserve requested and confirmed model/effort/billing observations separately. Unknowns remain unknown.
- Never mutate historical state/evidence, old schemas, baselines, or unrelated Nexus work. Public release remains blocked.

Acceptance checks:
- First-party version-specific schemas and local generated schemas agree on the methods/events used; unsupported/native tool events fail closed.
- Sanitized `account/read` reports ChatGPT and bounded `account/rateLimits/read` covers the declared route without exporting identity or credentials.
- Metadata and inference use the same captured environment/auth source and exact binary/config/catalog pins; a reviewed qualification artifact records the proof and limits.
- A fresh installed wheel initializes an unrelated disposable project, executes one small exact change through the provider/gateway, runs the approved check in the existing pinned Docker image, and reaches real `ACCEPTED` evidence with `provider_live_certified` only if every predicate holds.
- Focused tests, full 358+ suite with zero skips, projections/resources/Ruff, distribution verification, independent review, and scope audit pass.

Return format:
- Changed paths and summaries.
- Commands with exit codes and verbatim tail output.
- Sanitized observations only; no raw account/provider payloads.
- Deviations, unavailable checks, and exact remaining blockers.
