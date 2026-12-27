# Requirement traceability

Prepared October 26, 2026. This maps the complete supplied brief and the latest user request to the implementation outline. “Designed” means specified in the plan, not built or verified live.

| Requirement | Outline location | Implementation tasks | Acceptance | Status |
|---|---|---|---|---|
| New `mark 2` folder and `mark2outline.md` | This planning package | Planning artifact | File/link validation | Created |
| Coder-only product | 1.1, 2.3, 4.3, 12.1 | T05,T14,T18 | A38 | Designed |
| GitHub-friendly layout and clear folder structure | Contents, 4.3–4.4 | T18 | A35,A38,A42 | Designed; planning layout created |
| Easy for Sol low through high to implement | 1.5, 7.4, 11 task cards, 13 examples | All tasks | A20,A34 | Designed |
| Light for easy/moderate work | 6.2–6.4, 10.4 | T11,T16,T27 | A03,A04,A05,A30 | Designed |
| Hard problems investigated from relevant angles | 6.5–6.6 | T19,T20,T22 | A06,A07,A20 | Designed |
| Small tests before expensive investigation | 6.6 | T19 | A20,A31 | Designed |
| Best total effort with acceptable downside | 1.3, 6.7–6.9, 10.5 | T27–T31 | A18,A30 | Designed; savings unverified |
| Portable folder, repo-specific agent/profile/history | 4.3–4.5, 5.4–5.6, 9.7 | T05,T08,T13–T18 | A02,A17,A29,A38,A42 | Designed |
| Brief §1 objective/subscription-first/on-demand | 1, 5, 6.8 | T08,T10,T11,T23 | A21,A28 | Designed |
| Brief §2 planning only | Opening status and coverage | No runtime changes | Planning scope check | Observed for this task |
| Brief §3 complete source-map coverage | 2 and coverage.md | T01 | Evidence labels | Indexed/targeted; limits explicit |
| Brief §4 present versus desired and contradictions | 2, 3.3 | T01–T06 | A16 | Designed with source evidence |
| Brief §5 bridge failure analysis | 3.1–3.2 | T02–T04 | A11,A39,A40 | Historical/source evidence; live repair proof pending |
| Brief §6 small portable core/component contracts | 4 | T05–T12 | A38 | Designed |
| Brief §7 host/provider capability matrix/modes | 5.1–5.3 | T10,T14,T15,T32 | A08,A09,A25 | Dated and qualified; many host capabilities unknown |
| Brief §8 bootstrap/activation/auth/upgrade | 5.4–5.7 | T08,T13,T14,T18,T23 | A01,A17,A26,A28,A42 | Designed |
| Brief §9 informal intake and steering | 1.5, 6.1, 6.9, 9.8 | T11,T16,T24 | A19 | Designed |
| Brief §10 personal voice/project conventions | 8 | T13,T17,T22 | A15 | Designed; no automatic personal learning |
| Brief §11 size/risk/uncertainty and reassessment | 6.1–6.5 | T11,T16,T20 | A03–A07,A19 | Designed |
| Brief §12 cheapest qualified route/effort/spending | 6.7–6.9 | T10,T23,T27,T28 | A08,A18,A21 | Designed; current route qualification limited |
| Brief §13 deterministic local work | 10.2 | T29 | A31,A32 | Designed from existing helpers |
| Brief §14 bounded context/compaction/recovery | 7.4–7.5 | T02,T17,T21,T24 | A10,A11,A24 | Designed |
| Brief §15 six entry points/all sixteen roles | 1.2, 7.1–7.2 | T14,T20 | Projection and contract tests | Designed; no seventh Nexus orchestrator |
| Brief §16 exact worker handoffs/three examples | 7.3–7.4, 13.3–13.5 | T06,T16,T21 | A20 | Designed with illustrative examples |
| Brief §17 parallelism/isolation/ownership | 7.6 | T16,T30 | A12,A34,A37 | Serial first; concurrent writes deferred to qualification |
| Brief §18 friction and authority | 9.1, 9.6 | T08,T09,T11 | A14,A36 | Designed; current gates preserved |
| Brief §19 evidence-based completion | 9.4–9.5, 10.6, 11.10 | T09,T12,T22 | A04,A16,A41 | Designed |
| Brief §20 recovery/continuation/cancel | 9.6, 9.8–9.9 | T24–T26 | A13,A23–A27 | Designed; scheduler not enabled |
| Brief §21 budgets/five-hour target/evaluation | 10.3–10.5 | T23,T27–T31 | A18,A22,A23,A30 | Targets/estimates labeled uncalibrated |
| Brief §22 minimal hooks/skills/memory | 7.1, 8, 9.7, 10.1 | T17,T20,T29 | A15,A29,A33 | Designed; optional hooks |
| Brief §23 targeted primary-source research | 5, 12.4 | T14,T15,T23,T32 | Adapter qualification | Reference-path sources fetched; broader research deferred by decision need |
| Brief §24 incremental file-aware migration | 11 | T01–T32 | Milestone gates | Designed |
| Brief §25 every listed scenario | 10.6 A01–A34 plus added A35–A48 | Task mappings | A01–A48 | Designed; not executed |
| Brief §26 decision-ready ordered package | Sections 1–13 | Planning review | Links/examples/traceability | Created and reviewed |
| Preserve unrelated current work | 2, 11.2, 11.11 | T01 and every task | A37 | Baseline recorded; source unchanged by planning |
| No model failure required before strong planning | 6.5, 6.7 | T20,T28 | A07,A20 | Designed |
| No universal free/API entitlement claims | 5.2–5.3, 6.8 | T10,T23,T32 | A08,A21 | Explicit |
| New repository does not inherit another's history | 4.4, 9.7 | T07,T13,T17,T18 | A02,A29 | Designed |
| No paid API use/installation/implementation now | Opening status and coverage | None in planning | Scope check | Observed |

## Latest goal: verified output with less wasted effort

| Requirement | Design and evidence standard | Build ownership | Acceptance |
|---|---|---|---|
| Maximize useful output, not activity | Outline 6.10 and 10.5.1 define accepted outcomes per hour, full retry/review cost, and matched comparisons | T27,T28,T31 | A18,A30,A46 |
| Minimize wasted tokens and coordination | Smallest sufficient action, repeated-action guard, conditional delegation, bounded context, local tools, measured cache benefit | T11,T16,T21,T29 | A03,A30,A31,A32,A34,A45 |
| Verify the correct method was used | Outline 9.5.1 requires criterion-specific method, independent expected result, applicable environment, negative controls, freshness | T06,T12,T22,T27 | A43,A44,A48 |
| Check best practice against actual evidence | Primary-source principles in W06–W08 plus repository failure records; no popularity or benchmark claims substituted for local proof | T19,T27–T31 | A18,A47 |
| Finish the planning, not prematurely implement | Detailed task contracts, dependency checks, requirements audit, valid examples/links; runtime capabilities labeled proposed | Planning validation report | Document checks only |

## Deferred with explicit reasons

- Wider IDE/native provider certification: M6, because broad compatibility is not required to prove the first useful system. The matrix exposes unknowns rather than claiming support.
- Concurrent mutation: T30 after serial correctness and benchmarks, because it adds ownership, merge, and budget races.
- Automatic continuation: M4 after durable eligibility/cancellation, because a wake-up without safe resume can duplicate work.
- Vector stores, local models/GPU, distributed queues, new dashboard: optional future decisions requiring measured benefit; no task depends on them.
- Skill/routing self-improvement activation: requires held-out qualification and versioned promotion; proposals alone do not change defaults.
- Historical provider settlement: blocked on verified remote outcome evidence; unrelated to completing this planning artifact.
