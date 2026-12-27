# Proposed extraction for review

No files have moved. The two previews use different filing rules. The older upkeep preview proposed zero moves and five generated items. Do not apply it to AgentNexus. The active Librarian preview describes an organized copy. It does not authorize a move.

The custom report at `~/.nexus/workshop/review/candidates.json` lists proposed absolute source paths, destinations and SHA-256 digests. Rebuild it with `python3.12 workshop/migration_preview.py` whenever the tree changes. This candidate list deliberately omits excluded files, links, collisions and runtime data. It is incomplete for a live cutover.

| Current location under AgentNexus | Proposed location under myAgents | Candidates | Dependencies to resolve before approval |
| --- | --- | ---: | --- |
| agents/ide/mark3, matching scripts, tests and fixtures | Mark3, retaining internal paths | 42 | Nexus imports the launcher, queue and adapters directly. Resolve host manifest, role paths, test fixtures and omitted scripts. |
| mark2test | Mark2 | 347 | Rebuild the active installation and update the bridge, resources and Compose mounts. Keep the legacy mark 2 tree separate. |
| sxMark2 | sxMark2 | 12 | Retest the subprocess handoff and recovery timer using the new path. |
| agents/coding/daily-coder-ecosystem | Daily-Coder | 177 | Preserve workspace dependencies, audit gates and IDE projections. |
| agents/research/research-forge | Research-Forge | 310 | Resolve agent-core, schemas, config and bridge references. |

Keep core, orchestration definitions, the host bridge, shared skills and IDE projections in the workshop. Hold nested AgentNexus-routing-build and AgentNexus-sx-upgrade Git projects, evidence, unrelated material and legacy copies for owner review. Keep independent agent repositories separate. Avoid moving Python environments, credentials or Git metadata with a general filing tool.

## Cutover sequence

1. Review excluded dependencies and reconcile uncommitted source with repository history. Resolve every missing runtime file and test fixture. Rebuild previews and check destination collisions.
2. Replace direct imports and fixed mounts with registered locations. Prove the new locations work in disposable copies first.
3. Obtain approval for an exact batch before moving any originals. Preserve the original checkout and use reversible location settings. If validation fails, restore the previous settings and run the previous checkout.
4. Run the Nexus and Librarian tests, Mark3 witness test, retrieval benchmark, Docker probes and all four MCP checks after each batch. Require a separate approval to retire any originals.

The next integration milestone is a complete audited agent job through each runtime. Start with offline fixtures, then test a single bounded provider invocation. Enable recurring provider calls only after reviewing spend and recovery behavior.
