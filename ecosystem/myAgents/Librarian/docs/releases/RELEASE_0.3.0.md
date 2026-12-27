# Release Notes — 0.2.5 Corrective & 0.3.0 Recovery

## 0.2.5 Corrective Checkpoint (Schema 7)
- Unified candidate vs `catalog_validated` decisions across `authority.py`, `eligibility.py`, `context.py`, `views.py`, `api.py`, and MCP (`authorization: "not_evaluated"` always explicit).
- Fixed obsolete-twin filtering parity (`R04`) and full non-empty mandatory `governed_by` verification (`R05`).
- Enforced task creation/transition invariants (`R02`, `R03`): explicit blockers, explicit unblock/reopen reasons, replay/stale checks, and preserved imported uncertainty.
- Hardened test observation ingestion (`R06`–`R11`): strict `argv`/environment checks, append-only `execution_occurrences` for conflicting duplicate IDs, conservative unstructured failure parsing, over-budget inventory/governing-chunk bounds, and version-bound obligation waivers.
- Enforced shared active-edge generation bounds (`reviewed=1 AND valid_from<=g AND (revoked_g IS NULL OR revoked_g>g)`) in `graph.py` across `related`, `context`, and `plans` (`A01`).

## 0.3.0 Project Recovery (Schemas 8–12)
- **Identity, Boundaries & Grants (`008.sql`):** Logical `projects`, `components`, `component_roots`, `project_grants`, `policy_epochs`, `discovery_previews`, `forget_events`, and `redaction_rules`. Whole-project vs component/multi-project preview & confirm (`onboard`), reversible splits/merges/rebinds, and project grants intended to control lookups, counts, caches, and historical `--generation` queries. Cross-surface verification remains open.
- **Scale & Retrieval (`009.sql`):** Path-validity `member_intervals`, metadata pagination, `active_chunks_fts` with scoped scoring, identifier and symbol indexes, `dirty_paths`, and `refresh_journal`.
- **Bounded Context & Meters:** Priority reservation of blockers/disputes/citations/omissions/expansion handles, exact `bytes`/`tokens` metering (no silent fallback), and typed `insufficient_budget` errors with `minimum_required`. Cross-interface serialized-budget verification remains open.
- **Single `docs/` & Lossless Markdown History (`010.sql`):** Private-by-default single `docs/` tree with human-`INDEX.md` fallback (`docs/LIBRARIAN.md`), conflict preview, reviewed publication previews (`md_publications`); replacement of existing published files is blocked pending safe conditional replacement, and project-local lossless `md_objects`/`md_versions`/`md_heads`/`md_search` (stdlib `zlib` + `raw` fallback, exact byte export).

- **Schema 11:** Adds an index on `active_chunks(rev, path)`.
- **Schema 12:** New refresh generations use membership intervals in place of full membership snapshots. Original snapshots remain readable. The `members` and `visible_members` views expose legacy and interval-backed rows for compatibility. Dependency manifests and active-index synchronization still have whole-corpus costs.
