# myAgents build assignments and acceptance checks

The command line is the integration point. Run from the Librarian checkout in myAgents. Local catalogs, logs, guides and temporary builds stay under its ignored workspace directory. The two sibling writers own their components. The myVoice releases and Nexus engine remain at their registered locations. The local project owner controls the catalog.

| Owner and task | Input and required output | Acceptance checks |
| --- | --- | --- |
| Helium · extract | Read one supplied text. Return exact numbered sections including code symbols and Markdown headings. | Compare every span with original lines. Exercise nested methods, syntax errors, async, fences and plain text. |
| Helium · filing | Turn selected paths, sizes and hashes into a stable, collision-free copy plan. Preserve every source. Mark duplicate origins and numeric versions. | Reverse input order, mix 1.9 and 1.10, add equal hashes, unsafe paths and case collisions. Preview alone writes no source files. |
| Helium · AI writer | Convert one cited section to a stable key, aliases, answer, dependencies and constraints. | Look up an exact symbol and alias. Preserve conditions, units and failures. Change line numbers and compare keys. |
| Helium · compact | Compress the original section while keeping its limits, exclusions, caller responsibilities and literal examples. | Test repeated fenced code, adjacent prose, multiline guards, caller locks and a missing symbol. |
| Helium · human writer | Produce a guide, diagram, proposed comment and model prompt from original evidence and the locked technical guide. | Exercise an early return and exception, escape untrusted text, check exact lines and keep style instructions out of the guide. |
| Integration · catalog | Use the existing Librarian privacy checks and meter. Store paths, versions and indexed evidence in project-scoped SQLite. Serve exact keys first, aliases second, and ranked FTS search third (returning accepted notes when present). | Edit, delete, rename and revert files. Reject stale evidence, unrelated projects, symlinks and secrets. Compare repeat indexing, inspect history, check citations. |
| Integration · organization | Validate the whole copy plan against its fingerprint and current files. Create a separate verified copy on explicit request. | Reject drift, overlapping paths and occupied targets. Compare all hashes. Originals stay in place. |
| Integration · registry | Register named agents, plugins and release locations. Reuse the verified manifest resolver. Lock selection per run. | Test numeric stable selection, changed bytes, missing skills, republishing, missing old versions, and the real local myVoice release. |
| Integration · compression | Swap `compact`, `structured`, and `verbatim` compressors. Measure serialized response cost with the local `cl100k_base` tokenizer. | Keep conditions, missing-symbol notices, fences, and references; omit whole records over budget with a path back to source. Compare the same questions under all settings. |
| Integration · connections | Wire the shared registry and catalog to both writers. Provide opt-in Nexus lookup and myVoice drafting. | Exercise offline and live paths separately. Check run locks, review status, rendered documents and source integrity. No automatic publication. |
| Oversight · release | Inspect Helium diffs and review reports, repair issues, test each module alone and as a group. Keep the checked build and evaluation evidence in myAgents. | Record exact checks, failures, limits and rerun commands. Reject a faulty component without changing the selected default. |

The five independent build jobs in `jobs.toml` each have their own worktree, allowlist and consumer test. `helium.py` reads the `[orchestration]` roster (`builders = ["helium", "helium-cursor"]`, `reviewers = ["sonnet", "carbon", "luna"]`), submits jobs to Agent Nexus, and asks the first available reviewer for review. The engine respects the installed provider concurrency limits and works in an isolated temporary repository. Inspect any candidate branch before porting a change to its owner. The maintainer rechecks the joined result. A successful process exit alone does not count as evidence that a generated explanation is correct.

## Run one job or one check

Read the exact job, roster and permitted paths first. `--verify-only` checks all five current components against the shared contract offline without spending quota. `--from-current` seeds isolated worktrees with the current components and unit tests for iterative Helium upgrades. Only failing jobs are sent to Nexus. Add a failing case to `consumer.py` and describe the expected behavior in `jobs.toml` before requesting a change. Omit the job name to check all five. Pass `--helium-only` to restrict the builder and the separate review call to Helium. The local wrapper blocks missing or malformed reviews and oversized diffs. The external Nexus runner is unchanged.

```sh
python3.12 -IB oversight/helium.py --describe
./.venv/bin/python -IB oversight/helium.py --verify-only
python3.12 -IB oversight/helium.py --from-current --helium-only human compact
```

| Command from Librarian | What to inspect |
| --- | --- |
| `./check-agents.sh filing` | 18 path, duplicate, collision and version cases |
| `./check-agents.sh extract` | 8 section and source range cases |
| `./check-agents.sh registry` | 9 release checks including independent Git tags, dirty checkouts, locked versions and tampering |
| `./check-agents.sh oversight` | 4 offline checks for job descriptions, consumer checks, review format and skipping passing jobs |
| `./check-agents.sh ai` | 38 authoring and compression checks (`compact`, `structured`, `verbatim`) |
| `./check-agents.sh human` | 29 prompt, prose, diagram, comment and rendering checks with the Node dependencies installed |
| `./check-agents.sh integration` | 20 cases covering cross-agent lookup priority, FTS accepted-note return, review, drift, copy controls, prompt selection, switching and locks |
| `./check-agents.sh benchmark` | Rebuild a temporary index of seven selected Nexus files and compare the same 20 questions across `plain+verbatim`, `weighted+verbatim`, `weighted+structured`, and `weighted+compact`. Inspect each row in `workspace/evaluation.json`. |
| `./check-agents.sh legacy` | Run the original Librarian suite separately. |
| `./check-agents.sh` | Run all agent checks and the benchmark, without the legacy suite. |

## Local build of December 24

Nexus run `1224-001238` built the human writer and compressor in isolated worktrees. Helium made two changes and reviewed both in separate calls. The integration review also fixed conditional expressions that can return non-Boolean values, dividers between code samples, multiline strings, and omitted caller responsibilities. The three agent repositories keep separate versions and there is no parent Git history.

The local checks passed across 126 agent tests and 647 existing Librarian tests. The weighted ranker found the target first for all 20 small-suite questions. The full AgentNexus suite found 34 of 36 targets first and all 36 within five results. Two targets ranked second, the command builder and the pre-commit test check. Compact answers used 12,754 tokens versus 13,987 with verbatim answers. All 16 required strings survived. These checks cover selected facts and cannot establish full semantic accuracy.

Run `./run-agentnexus-audit.sh --offline` for an isolated audit. It creates temporary catalogs, simulates review decisions there, then saves the results under `workspace/audits/<run>/`. The run named in `workspace/audits/latest.json` has the latest completed dashboard, release lock and five guides. The offline run uses real myVoice files locally. It skips the model-backed writer. Omit `--offline` only to send selected code and the writing guidance to the configured model.

Use `./run-nexus-system-review.sh --dry-run` to prepare a separate review snapshot and inspect the orchestration locally. The snapshot contains the filtered Nexus project, selected agent code, file hashes and exported guides. Provider logs and private writing prompts stay outside it. Inspect it before an external review. A live system review uses the registered providers and their quotas. These review folders live under `workspace/reviews/`.

## Earlier build records

Nexus run `1223-170802` assigned extraction, filing, AI writing and human writing to Helium. Luna reviewed the isolated work. The run stopped for review after retries. The integrating maintainer corrected the remaining findings and added tests, including conditional definitions, Markdown fences, numerical version ordering, nested guards and exception paths. The original Nexus jobs remain marked for attention. No automatic merge or independent sign-off is claimed. The local record lives in `workspace/oversight`, outside source control.

After upgrading lookup priority, `compact`/`structured`/`verbatim` compressors, `helium.py` (`[orchestration]`, `--from-current`, `--verify-only`), and `tests/test_v033_paths.py`, all 90 agent checks and all 647 existing Librarian legacy tests passed:

| Ranker + Compressor | Top-1 | Top-5 | Omissions | Answer tokens (`cl100k_base`) | Raw excerpt tokens |
| --- | --- | --- | --- | --- | --- |
| `plain` + `verbatim` | 19/20 | 20/20 | 0 | 6,226 | 5,874 |
| `weighted` + `verbatim` | 20/20 | 20/20 | 0 | 6,226 | 5,874 |
| `weighted` + `structured` | 20/20 | 20/20 | 0 | 7,593 | 5,874 |
| `weighted` + `compact` | 20/20 | 20/20 | 0 | 5,491 | 5,874 |

This is a small, selected set with exact names and three explicit content checks. It measures retrieval and payload sizes. Review each omission (`…`) against the source before judging accuracy.

A separate live test used only the synthetic dispatch function and the registered myVoice v4.1.0 guidance. Helium returned a cited draft and a caller-lock comment. The original draft displayed a Python declaration without its trailing colon. The edited example in Human-Documenter uses executable calls instead. Check examples and boundary behavior against the source on every live run.

## Full-monorepo AgentNexus audit (`./run-agentnexus-audit.sh`)

Ran read-only against `../../AgentNexus` (`HEAD` `ed0ae2b973`, `status_identical: true` before and after):

- **Scale & indexing**: `3,227` text files indexed (`16,790` spans, `7,796` named symbols, `544` excluded including `.env`, `.git`, `.venv`, symlinks, and 49 suspected secrets), `0.95s` warm refresh (`changed=0`), clean JSON `stdout` (`tidy.survey` progress redirected to `stderr`).
- **Organization preview & disposable copy**: `3,356` binary+text files (`code: 1146`, `data: 790`, `docs: 1307`, `other: 113`), `1,062` duplicates, `174` version groups; `16/16` SHA-256 verified disposable slice copy with bad approval hash rejected.
- **250-span stress test**: `250` real spans across `AgentNexus` processed through `ai.propose`, all 3 compressors, and `human.render` in `1.43s` (`compact`: `297,261` chars vs `verbatim`: `349,235` vs `structured`: `390,769`), zero exceptions, line-shift-invariant keys, no voice leakage.
- **Review lifecycle, drift, guides & bridge**: `6` drafted (`5` accepted, `1` rejected), key/alias/FTS accepted lookups verified, tight budget (`110`) and tiny budget (`3 -> None`) verified, pre-refresh drift blocked, stale detection & deletion history (`8` events) verified, `5` offline + `1` live (`sonnet`, `myVoice` `v4.1.0`) HTML+SVG guides rendered and CSP/XML checked, helper bridge verified, `nexus models` exited `0`.

| Full-monorepo 36-question matrix (16,790 spans) | Top-1 | Top-5 | Omissions | Answer tokens (`cl100k_base`) | Raw excerpt tokens |
| --- | --- | --- | --- | --- | --- |
| `plain` + `verbatim` | 23/36 | 35/36 | 0 | 13,987 | 13,330 |
| `lexical` + `verbatim` | 29/36 | 34/36 | 0 | 13,987 | 13,330 |
| `weighted` + `verbatim` | 34/36 | 36/36 | 0 | 13,987 | 13,330 |
| `weighted` + `structured` | 34/36 | 36/36 | 0 | 16,509 | 13,330 |
| `weighted` + `compact` | **34/36** | **36/36** | **0** | **12,544** | 13,330 |

The audit also caught that `compact.py` dropped `CHECK_SECONDS` inside `Queue.check`; adding case-sensitive `UPPER_SNAKE_CASE` constant preservation brought omissions to `0/36` for just `+7` tokens (`12,537 -> 12,544`). Dashboard: `workspace/agentnexus-audit/index.html`.

## Multi-model Agent Nexus system review (`./run-nexus-system-review.sh`)

Run `1223-190322` staged `1,873` active text files from `../../AgentNexus` (plus `myagents-evidence/`) into `workspace/agentnexus-target` (commit `f0f54a1`) so untracked `core/`, `orchestrations/`, and `nexus` were visible to workers while keeping `../../AgentNexus` untouched (`HEAD` `ed0ae2b973`).

- **Execution & failover**: `core-pack` ran on `sonnet` (3 `LOOK UP:` calls answered by `haiku`); `runtime-evidence` tried `carbon-cursor` (failed with unknown model ID `gemini-4-carbon-high`), skipped resting `helium`, and failed over cleanly to `sonnet` (2 `LOOK UP:` calls answered by `haiku`); `verdict` ran on `opus`.
- **Helper bridge proof**: all 5 `haiku` researcher prompts (`calls/004.prompt`–`008.prompt`) received `LOCAL EXCERPTS` injected by `engine/nexus_bridge.py`, with SQLite FTS5 cached per worktree (only 2 `Progress: 1000` scans across 5 parallel lookups).
- **Token totals**: `sonnet` `4` calls (`487,852`), `haiku` `5` calls (`123,553`), `opus` `1` call (`439,279`), `carbon-cursor` `2` failed calls (model ID mismatch).
- **Artifacts**: `workspace/agentnexus-audit/nexus-run/core-pack.md`, `runtime-evidence.md`, `verdict.md`, `events.jsonl`.


