# Evidence coverage and verification

This inventory covers every supplied file. Full-document and targeted review are distinguished. The code investigation traced the principal runtime boundaries and tests; it was not an exhaustive proof of every source line or every historical claim. Three bounded Luna researchers gathered independent evidence, and one reviewed the draft for factual/path/authority errors.

## Supplied sources

| ID | Source | Coverage | Use |
|---|---|---|---|
| U01 | [AgentNexus_Adversarial_Research_and_Optimization_2026-11-03 (1).md](</Users/shurley/Downloads/AgentNexus_Adversarial_Research_and_Optimization_2026-11-03 (1).md>) | substantive full-document review (308 lines) | Retrospective redesign synthesis; distinguishes claims from independent evidence. |
| U02 | [Repair selected-input transcript](</Users/shurley/.codex/attachments/ca3e411d-fc15-4268-b3e3-5ef5a047e33e/Pasted text.txt>) | heading/failure/status scan plus targeted chronology and closeout windows (11,157 lines) | Selected-input and provenance repair history; fixture revisions; late verification. |
| U03 | [Complete Mark 2 transcript](</Users/shurley/.codex/attachments/b1021678-ee62-45a8-b1f8-c06e21590f53/Pasted text.txt>) | heading/failure/status scan plus targeted chronology and closeout windows (9,597 lines) | Completion attempt and implementation/qualification trajectory. |
| U04 | [Adversarial engineering review](</Users/shurley/.codex/attachments/49c55900-7c33-4e8e-9460-eb3534a91c05/Pasted text.txt>) | substantive section review (465 lines) | Adversarial semantic failures, context, repair and stale snapshot findings. |
| U05 | [Deep research review](</Users/shurley/.codex/attachments/6677c072-1b29-40e6-ba74-ffd0df73ae73/Pasted text.txt>) | substantive section review (321 lines) | November research/optimization review; hypotheses rather than measured savings. |
| U06 | [README.md](</Users/shurley/Documents/AgentNexus/docs/README.md>) | full-document review (153 lines) | Documentation authority hierarchy and navigation. |
| U07 | [QUICKSTART_MAC.md](</Users/shurley/Documents/AgentNexus/docs/QUICKSTART_MAC.md>) | full-document review (49 lines) | Legacy environment/setup instructions, not successful-run evidence. |
| U08 | [nexus-stability.md](</Users/shurley/Documents/AgentNexus/docs/nexus-stability.md>) | full-document review (90 lines) | Legacy no-write failure, known token count, unresolved reservation and later fixes. |
| U09 | [agent_orchestration_research_brief.md](</Users/shurley/Documents/AgentNexus/docs/research/agent_orchestration_research_brief.md>) | section index and targeted passages (777 lines) | Research questions and design options; not Mark 2 qualification. |
| U10 | [agent_orchestration_research_library.md](</Users/shurley/Documents/AgentNexus/docs/research/agent_orchestration_research_library.md>) | section index and targeted passages (1,891 lines) | Large mixed-confidence literature corpus; no exhaustive primary-source reverification. |
| U11 | [AUTONOMOUS_EXECUTION_ROADMAP.md](</Users/shurley/Documents/AgentNexus/docs/research/AUTONOMOUS_EXECUTION_ROADMAP.md>) | full-document review (275 lines) | Older operational roadmap; claims require dated reconciliation. |
| U12 | [GAP_AND_COST_PLAN.md](</Users/shurley/Documents/AgentNexus/docs/research/GAP_AND_COST_PLAN.md>) | full-document review (251 lines) | Earlier Daily Coder gap/cost waves; separate product lineage. |
| U13 | [IMPLEMENTATION_TASKS_WITH_RESEARCH_LINKS.md](</Users/shurley/Documents/AgentNexus/docs/research/IMPLEMENTATION_TASKS_WITH_RESEARCH_LINKS.md>) | section index and targeted passages (424 lines) | Research-linked implementation proposals; not copied as current Mark 2 status. |
| U14 | [NEW_PAPERS_2026_SWEEP.md](</Users/shurley/Documents/AgentNexus/docs/research/NEW_PAPERS_2026_SWEEP.md>) | full-document review (170 lines) | Research candidates; benchmark assertions not independently reproduced. |
| U15 | [REFERENCES.md](</Users/shurley/Documents/AgentNexus/docs/research/REFERENCES.md>) | full-document review (179 lines) | Reference registry; not a performance result. |
| U16 | [research-draft-1.0.json](</Users/shurley/Documents/AgentNexus/docs/research/research-draft-1.0.json>) | full-document review (798 lines) | September partial draft targeting an older Windows tree. |
| U17 | [architecture_synthesis.md](</Users/shurley/Documents/AgentNexus/docs/research/sources/architecture_synthesis.md>) | full-document review (130 lines) | Partial architecture synthesis and blocking assumptions. |
| U18 | [next_agent_checklist.md](</Users/shurley/Documents/AgentNexus/docs/research/sources/next_agent_checklist.md>) | full-document review (124 lines) | Research closure/validation checklist, treated as historical content. |
| U19 | [original_corpus_S01-S26.md](</Users/shurley/Documents/AgentNexus/docs/research/sources/original_corpus_S01-S26.md>) | full-document review (334 lines) | Original research corpus summary. |
| U20 | [priority_additions_by_plan_gap.md](</Users/shurley/Documents/AgentNexus/docs/research/sources/priority_additions_by_plan_gap.md>) | full-document review (357 lines) | Gap-based additions; proposals mapped to present runtime only when supported. |
| U21 | [README.md](</Users/shurley/Documents/AgentNexus/docs/research/sources/README.md>) | full-document review (51 lines) | Source organization and evidence caveats. |

The [machine-readable index](</Users/shurley/Documents/AgentNexus/docs/research/mark2-review-2026-11-04/evidence-index.json>) records source SHA-256 hashes and byte/line counts. Embedded prompts were treated as historical material. The two long transcripts were indexed and selectively inspected, not read linearly; historical chronology can still contain unexamined detail.

## Current code investigation

Runtime/CLI/selected input: `cli.py`, `runtime.py`, `inputs.py`, `planning.py`, `orchestration.py`, `execution.py`, `handoff.py`, `submission.py`, `continuation.py` and their tests. Cost/context/provider: `context.py`, `history.py`, `symbols.py`, `routing.py`, `dispatch.py`, `budgeting.py`, `telemetry.py`, `evaluation.py`, provider adapter/journal/outcome/lifecycle modules and related tests. Authority/verification: `state.py`, `authority.py`, `policy.py`, `tools.py`, `project.py`, `workers/`, `review.py`, `acceptance.py`, `verification.py`, `probes.py`, `candidates.py`. Resource profiles/contracts, package/CI configuration, current implementation docs, readiness docs and distribution scripts were also inspected.

The original research plans refer to other AgentNexus trees as well as Mark 2. They were reconciled by system and date, rather than treated as current implementation requirements.

## Fresh verification

| Check | Observed result | Limit |
|---|---|---|
| Initial sandboxed source suite | 538 passed, 7 failed, 32 skipped | One forbidden `ps` operation and six Docker availability failures |
| Focused rerun with required environment access | All seven passed in 7.35 seconds | Isolates the environment cause; does not constitute a whole-suite run |
| Full source suite with existing pinned Docker image | **560 passed, 17 skipped**, 213.06 seconds | Explicit installed bundle was not selected for 3 v3 and 14 v4 tests |
| Fresh wheel/source archive distribution script | **DISTRIBUTION_VERIFIED**, exit 0 | Offline fixture evidence; no live provider calls |
| Installed readiness transport | v2 and v3 fail for expected overflow; v4 passes at 46,724 bytes, margin 1,276 | Simulated provider responses with real Docker checks, not live acceptance or route promotion |
| Resources and projections | 102 valid assets; no projection drift | Does not establish end-to-end product quality |
| Risk regex probe | author/authored incorrectly match auth | Local confirmed defect; no source repair made |

The separate distribution run loads the wheel/archive outside the source checkout, exercises selected CLI and provenance behavior, performs two Docker-isolated acceptance fixtures, checks a diagnostic FAIL, validates the 51-case owner oracle, and executes readiness transport. The seventeen skipped pytest tests remain skipped in the recorded suite; the separate distribution gate provides additional overlapping evidence, not a rewritten test count.

## Retained records

- [Source suite output](</Users/shurley/Documents/AgentNexus/docs/research/mark2-review-2026-11-04/evidence/source-suite.log>)
- [JUnit result](</Users/shurley/Documents/AgentNexus/docs/research/mark2-review-2026-11-04/evidence/source-suite.xml>)
- [Distribution output](</Users/shurley/Documents/AgentNexus/docs/research/mark2-review-2026-11-04/evidence/distribution.log>)

The distribution script creates temporary installations and task stores and removes them on exit. The logs retain emitted hashes and outcome summaries; the private fixture stores were not copied. Those fixture receipt hashes are evidence of the executed check, not reusable task authority.

## Snapshot

Repository HEAD: `cd4d44a`; extensive dirty/untracked files present. Current Mark 2 source/scripts/tests hash: `sha256:d69ad4cf1fd4980224e416b64461515a218283249d9c89a9a8667fedb2cb3759` (241 files by the repository hash script). Runtime hash: `sha256:7570a103d00c4e578f72926c7e9b29831d507cf77a831e9a212e0fd70534ce10`. Resource hash: `sha256:9e4e8e0477742fafeb03518fca46d6ca5002297825dfea350dd0d3a1eb6c2936`.

## Reproduction

Use the repository Python environment and the **existing** digest-pinned image; these commands do not authorize new live model spending. Process/Docker access is required for the relevant tests.

```sh
cd '/Users/shurley/Documents/AgentNexus'
PYTHONDONTWRITEBYTECODE=1 MARK2_DOCKER_IMAGE='python@sha256:a6e34c598f2467ed0e9a8d349809fcd8b5c603269512df273a0bb1784edc11b1' .venv/bin/python -m pytest -q -r s -p no:cacheprovider 'mark 2/tests'
PYTHONDONTWRITEBYTECODE=1 MARK2_DOCKER_IMAGE='python@sha256:a6e34c598f2467ed0e9a8d349809fcd8b5c603269512df273a0bb1784edc11b1' .venv/bin/python 'mark 2/scripts/verify_distribution.py'
.venv/bin/python 'mark 2/scripts/validate_resources.py'
.venv/bin/python 'mark 2/scripts/generate_projections.py' --check
.venv/bin/python 'mark 2/scripts/source_tree_hash.py'
```

## What remains unknown

No live coding benchmark, subscription account probe, model entitlement test, second-host check, production feature retry, public-license review, or historical uncertain-operation reconciliation was performed. No percentage token saving or universal reliability claim follows from this audit. Official web sources were checked only for the cited concepts/model-credit guidance; the entire historical bibliography was not reverified.
