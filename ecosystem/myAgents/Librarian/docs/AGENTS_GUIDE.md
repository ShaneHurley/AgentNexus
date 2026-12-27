# Using the three agents

Run these commands from the **Librarian** folder inside myAgents. Each folder has its own Git history. Keep the parent as a plain directory.

| Repository | What it owns | What it returns |
| --- | --- | --- |
| Librarian | File organization, snapshots, SQL search, review decisions, agent registry and release selection | Copy previews, history, source passages, citations and accepted knowledge |
| AI-Documenter | Structured notes, aliases, conditions, dependencies and the compressor | A proposal for Librarian to review and store |
| Human-Documenter | Technical explanations, editable diagrams and suggested comments | A draft based on the original source and the selected myVoice release |

Librarian is the only database writer. Both documenters start from the cited source. A compressed note cannot silently turn into a technical guide. File organization is a replaceable Librarian function. It needs no separate service.

## Try the included example

```sh
./agents doctor
./agents index examples/dispatch
./agents find examples/dispatch reserve_questions
./agents get examples/dispatch queue_policy.py:4-14
./agents document examples/dispatch reserve_questions
./agents lookup examples/dispatch reserve_questions --budget 500
./agents status examples/dispatch
```

The `document` command runs offline. It reads one indexed section, checks the source and passes the original text to each writer. The result includes the AI proposal ID and the human draft folder. The folder's `review.json` links the two by ID. The guide uses the original evidence even if a compressor drops details. A failed guide can leave an unapproved proposal for review. Rerunning the same proposal keeps its existing review state. Use `ai` or `human` instead of `document` for a single writer.

Compare the proposal to the original. To accept it, replace ID with the returned identifier and run `./agents accept examples/dispatch ID`. Use `reject` to decline. Repeat the lookup by key or alias. A matching accepted answer includes its source. Other searches use exact excerpts. A citation with `omitted` means the text exceeded the budget. Exit 2 means no evidence fit. The token limit covers the serialized lookup JSON using cl100k_base. It excludes any surrounding model instructions.

Each command checks the project for changes. The index uses SQLite FTS5 and updates changed sections. Editing or deleting a source invalidates its drafts and answers on refresh. Changing the extractor also invalidates its earlier notes. `./agents history examples/dispatch` lists observed file hashes and deletions. Use the project’s Git history to restore file contents. `./agents status examples/dispatch` reports source freshness, whether the Markdown matches the original draft hash, and whether the extractor, writer and myVoice match the active versions. A null writer result means a component was unavailable. Details about the renderer and model are outside this comparison.

The index is intended for local, non-confidential projects. Use a project separate from Librarian’s workspace. The inventory excludes historical paths, symlinks, suspected secrets and unsupported or oversized text. Inspect exclusions returned by `index`. Checks can miss sensitive content. File scans still cost time on large folders. Parsing is most detailed for Python and Markdown. Other eligible text has a simpler fallback.

## Organize a copy

```sh
./agents preview examples/dispatch
```

Review every proposed path, duplicate, version and exclusion. Only if that specific plan is wanted, use `./agents copy examples/dispatch /path/to/new-folder --approve HASH` with its approval value and a new destination outside the source. Librarian checks the preview again, verifies copied bytes and leaves the original in place. This filing layout groups by type and retains earlier versions. Relative links or imports can break in a reorganized tree. Use the original project for execution.

## Write in myVoice

The offline command produces a factual draft and prepares the myVoice prompt. The live option sends the selected source, guidance and requested audience through the registered Nexus provider. This consumes provider quota. Run it only on material suitable for that provider.

```sh
./agents resolve myVoice
./agents human examples/dispatch reserve_questions --writer helium
```

Open the returned folder under `workspace/guides`. Review the Markdown, flowchart, code comment and cited lines before using them. The HTML and SVG are available when the Node dependencies are installed. The diagram reflects static control flow. Check exception paths, side effects and dynamic behavior by hand. Source files stay untouched. Prompts and model responses remain in the local run folder. The Human-Documenter repository includes an edited example in `example/index.html`.

## Find releases and replay a selection

[registry/locations.toml](../registry/locations.toml) stores locations relative to Librarian. Update that file if a checkout or release directory moves. myVoice and AgentNexus stay external. For a newly released myVoice in the same directory, the next unlocked run chooses the highest stable vX.Y.Z, checks the release manifest and package version, and loads its writing and technical instructions. A damaged newest release stops the run. A valid manifest verifies consistency with local files. Trust in the release publisher remains your decision.

```sh
./agents registry
./agents resolve librarian
./agents resolve ai_documenter
./agents resolve human_documenter
mkdir -p workspace
./agents lock > workspace/selected-run.json
./agents --lock workspace/selected-run.json doctor
./agents --lock workspace/selected-run.json document examples/dispatch reserve_questions
```

The default policy follows verified stable releases in the registered directory. To allow only releases you have explicitly reviewed, add a `[packages.myVoice.approved]` table to the registry with one entry per approved version. Each key is a quoted version such as `"v4.1.0"` and the value is the quoted 64-character `manifest_sha256` from a trusted release. Librarian selects the highest installed entry on that list and rejects altered manifests, including during replay.

Agent resolution reports the newest stable **local** tag, the checkout commit and uncommitted changes. Librarian uses `myagents-vX.Y.Z` for its integration, leaving the inherited package version separate. Documenters use `vX.Y.Z`. There is no fetch, automatic checkout or push. A lock checks the selected plugin file hashes and package manifest. Restore the recorded revision in its own repository if replay reports drift. It does not freeze the model, project, host engine or renderer.

## Change one component

Use `check` to test one implementation against a fixed source. It loads just that role. Use `doctor` to test all six roles together and verify the local myVoice release.

```sh
./agents --use compress=verbatim check compress
./agents --use compress=verbatim ai examples/dispatch reserve_questions
./agents --use rank=plain find examples/dispatch "queue lock"
./check-agents.sh benchmark
./agents switch compress=verbatim
./agents switch compress=compact
```

Use `--use` to compare one invocation. `switch` runs the shared smoke check before saving a selection in `workspace/active.json` for subsequent invocations. An existing run keeps its loaded functions. Switching the compressor or AI writer back restores eligibility for the previous accepted notes if their source is unchanged.

To try a new implementation, put a trusted Python file in the owning repository’s `components` folder. Give it a new name in the corresponding `[plugins.ROLE]` table. Preserve the function contract below. Plugin files run as local code. Keep them self-contained. Never load plugins from a project being indexed.

| Role | Function and result |
| --- | --- |
| extract | `extract(path, text)` returns sections with title, symbol, exact body, start and end lines |
| filing | `plan(files)` returns one row per file with target path, category, duplicate and version metadata |
| rank | `score(query, section, relevance)` returns a number, higher first |
| ai | `propose(section)` returns key, aliases, answer, conditions and references |
| compress | `compress(note, section)` returns answer text. Librarian attaches the citation and source hash. |
| human | `render(section, voice, audience)` returns markdown, diagram, comment and prompt strings |

For compression, start with `AI-Documenter/components/verbatim.py`. Keep guards, limits, negative conditions and error behavior visible. Mark omissions. Compare matched answers and token totals before promotion. Test a new project with `./agents --use compress=compact evaluate PROJECT QUESTIONS.json` using the [example question format](../oversight/questions.json). Inspect the missed facts as well as ranking and token counts. The included benchmark compares the three bundled compressors on the same sources.

## Agent Nexus and maintenance

`./agents nexus models` launches the installed engine through the local bridge. For jobs launched through `./agents nexus`, read-only Nexus lookup helpers receive cited evidence from their own working directory using a temporary SQLite index per worktree. The helper rescans for file changes on every question and reuses unchanged sections. They do not inherit another folder’s private decisions. Ordinary Nexus launches are unchanged. The helper bridge uses the installed engine’s Python calling convention. Retest it after a Nexus upgrade.

See the [build assignments and checks](../oversight/BUILD.md) for the Helium tasks, Luna review, exact test commands, evidence and limitations. Runtime data in `workspace` is ignored by Git. Set `MYAGENTS_HOME` to a separate, private folder for isolated catalogs and plugin settings. The audit uses a fresh temporary folder for every run. Back it up privately if you need the review history or original drafts.

On a fresh Mac checkout, use Python 3.12 with SQLite FTS5. Create the environment with `python3.12 -m venv .venv`, then run `.venv/bin/python -m pip install --require-hashes -r requirements.lock`. If the tokenizer is missing, run `.venv/bin/python -c 'from librarian.meter import preload; preload()'` to download and verify its vocabulary. Run `npm ci --ignore-scripts` in Human-Documenter for the local renderer. Check the registered paths, then run `./agents doctor` and `./check-agents.sh` in Librarian.
