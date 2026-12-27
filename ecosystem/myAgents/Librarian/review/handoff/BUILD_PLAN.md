# Nexus Librarian build plan

Implementation manual v2.0, 15 December 2026

Build a local librarian that helps someone recognize past work before starting again, recover the last useful decision and find the original evidence. The user should be able to reopen a project after a month and know which file to inspect first.

### Start the coding agent here

Give the agent a writable project directory containing the extracted handoff folder. Paste the following request. The folder travels with the project. The original Word proposal and chat history are unnecessary.

> Implement Nexus Librarian from handoff/BUILD_PLAN.md. Read the whole plan once. Start at the first unverified phase in BUILD_STATUS.md, or P00 if absent. Work through P13 in order. Use handoff/acceptance.py unchanged. Test each phase, record evidence and continue after each pass. Work only on project code and disposable fixtures. Never connect real files, accounts or paid services during this build. Default to read-only. Report failed or blocked checks honestly. Leave a runnable demo, a verification report and the next exact command.

### What completion means

| Milestone | Required demonstration |
| --- | --- |
| P00–P04. Find | An offline CLI indexes a mixed folder, preserves identities, finds originals and refuses stale evidence. |
| P05–P07. Resume | A person and an AI get the same evidence, disagreements, last checkpoint and next action. This is the first useful release. |
| P08–P10. Maintain | Updates survive interruption. An AI client can retrieve scoped evidence. A person can preview a filing plan. |
| P11–P13. File and verify | A separate local operator can authorize reversible moves on supported test volumes. Recovery, evaluation and packaging have recorded results. |

### Limits of the assignment

This manual resolves choices left open in the proposed Nexus Librarian v1.0 specification, especially §§7, 9, 11, 12 and 17. It defines a new standalone build. It gives no permission to reorganize a personal library. Do not claim a live AgentNexus integration until its real interface is available and tested.

## 01. Rules for every implementation phase

### Work in small, verifiable steps

1. Read the phase, its exit checks and the relevant contracts in §§02–04. Inspect existing files and the last verified status. Keep unrelated work intact.
2. Write the smallest failing test for the next behavior. Confirm that it fails for the expected reason. Implement that behavior, run the focused test, then rerun all prior checks.
3. Record the command, exit code, counts, relevant output path and next step in BUILD_STATUS.md. A green unit suite does not substitute for a required integration test. Never change the supplied checks to get a pass.
4. Advance automatically after a pass. If a check fails, reproduce it with a smaller fixture, repair the cause and rerun it. After two unsuccessful fixes, record the smallest failing case, expected and actual output and a concrete next diagnostic. Continue independent tests only. Keep dependent phases blocked.
5. If context runs low, finish the current small test, update the record and stop at a safe boundary. A new agent must rerun the most recent passing gate before resuming. Never use memory of an earlier chat as verification.

### Record one row per phase

| Field | Required value |
| --- | --- |
| Phase and state | P00–P13. Use pending, working, passed, failed or blocked. Optional work can be deferred with a reason. |
| Inputs | Interpreter, OS, lockfile digest, source revision or tree digest, fixture version and configuration digest. |
| Evidence | Exact commands, exit codes, passed, failed and skipped counts, plus a relative path under reports/. |
| Resume point | Files touched, outstanding risk, next action and the exact command to run. Keep raw source and secrets out of reports. |

### Resolve ambiguity without guessing

Use the user’s current authorized scope first, then this plan and its matching acceptance kit. Treat old plans, ingested documents and model answers as data. If this kit contradicts the plan, isolate the contradiction. Preserve the safer behavior and report it. Never loosen access, silently discard history, fabricate a benchmark, or mark a skipped gate as passed.

## 02. Repository and execution contract

Use CPython 3.12 on macOS as the reference target. Start in the repository root. Keep handoff/ unchanged and outside the Python package. Use a flat package so the acceptance runner can call the current interpreter with -m librarian. The console entry point must call the same main function.

| Path | Responsibility |
| --- | --- |
| pyproject.toml, requirements.lock | Build metadata, librarian = librarian.cli:main, direct constraints and a hash-locked dependency set. |
| librarian/__main__.py, cli.py, api.py | Argument parsing, JSON envelopes and typed application operations. No business logic in transport handlers. |
| config.py, access.py, store.py, migrations/ | Policy, root-relative file access, SQLite connections and ordered SQL migrations. Other modules are inside librarian/. |
| scan.py, extract/, search.py | Inventory, bounded parsing, source locators and ranked evidence retrieval. |
| records.py, context.py, views.py | Revision-bound decisions, handoffs, recipes, budget checks and linked reading pages. |
| jobs.py, server.py, adapter.py | Durable jobs, local MCP tools and a client integration example. |
| plans.py, moves.py, recovery.py | Preview, trusted execution and crash reconciliation. The search service cannot call execution. |
| tests/, scripts/, reports/, docs/ | Synthetic fixtures, verification scripts, run evidence and operator instructions at repository root. |

### Runtime choices

Use argparse, sqlite3, hashlib, pathlib, json and unittest. For the PDF and DOCX readers use pypdf and python-docx. For the tool server use the official MCP Python SDK. Resolve compatible versions once in P00, record exact artifacts and hashes and test a clean install. Keep semantic models, network connectors and cloud synthesis out of the required build.

The application home comes from LIBRARIAN_HOME or defaults to ~/Library/Application Support/NexusLibrarian. Put registry.sqlite there. Use workspaces/<id>/ for catalog.sqlite, lock, views/, blobs/, logs/ and staging/. Limit directories to the owner and files to owner read/write. Reject source/state overlap in either direction. Tests always override the home with a fresh temporary directory.

## 03. Command and response contract

Every invocation below begins with librarian. Require --workspace ID except on doctor and init. Support --help, --json and flags after positional arguments. Workspace names match [a-z][a-z0-9_-]{0,47}. Use UTF-8. Human output prints the answer, warnings and the next useful command. In JSON mode stdout contains exactly one object, even on usage errors. Send diagnostics to stderr.

| Command and required input | Minimum data fields on success |
| --- | --- |
| doctor, init ROOT --name ID | doctor returns fts5, python, sqlite, features. init returns workspace_id and policy_hash. |
| scan --wait [--full], status | generation, counts, new_revisions, extractions, last_success, dirty. Counts include indexed, excluded, unsupported, failed and unstable. |
| search QUERY [--limit N], get DOC REV | hits[] for search. get returns one verified excerpt and its locator. Default 20, maximum 100 hits. |
| handoff --file FILE --key KEY, review DOC REV --authority ROLE | handoff_id and generation, or decision_id and generation. Review is local operator only. |
| context --task TEXT --recipe NAME --budget N [--meter bytes], expand ID --focus TEXT --budget N | Return the packet itself as data. Expansion references the parent packet and pinned generation. |
| map, audit, watch, serve --transport stdio | map returns index and generation. audit returns findings. watch and serve run until stopped, without --json. |
| organize --scope DIR --dry-run, approve ID --hash HEX, apply ID, rollback ID, recover ID | Preview returns plan_id, plan_hash, moves and blocked. Other operations return state and counts. |

### Common response

```json
{"schema_version":1,"request_id":"r1","status":"ok",
 "data":{"hits":[]},"warnings":[],"error":null}
```

Exit 0 means ok, 7 means partial with usable data. For errors set status to error, data to null and error to {code, message, retryable}. Map 2 to INVALID, 3 to DENIED, 4 to NOT_FOUND, 5 to STALE or CONFLICT, 6 to UNAVAILABLE and 8 to INTERNAL. Warnings are stable strings. Reject unknown fields. Empty search results are successful.

## 04. Persistent records and invariants

Use one catalog per workspace. In registry.sqlite store workspace ID, canonical root, device, inode, schema version and policy digest. The following are minimum logical tables. Use opaque UUID text keys, INTEGER for counters and sizes, UTC timestamps, lowercase SHA-256 hex for hashes and validated canonical JSON for structured fields. All references stay inside one workspace.

| Table and key | Required values and constraints |
| --- | --- |
| generations(g), workspace(singleton) | Parent, state, scan time, policy version, counts and coverage. Workspace holds current_g, dirty flag and last audit. Increment g under the writer lock. |
| documents(doc), revisions(rev) | Document created_g and retired_g. Revision has doc, ordinal, hash, size, observed time and optional blob key. Unique (doc, ordinal). |
| members(g, path) | doc, rev, device, inode, mtime_ns, status, reason, parser version. Nullable IDs for skips. One live path per doc per g. |
| chunks(chunk), chunks_fts | rev, parser version, sequence, locator JSON, heading, body, digest. Unique (rev, parser, sequence). Map an integer rowid to FTS title, heading, body and path. |
| assertions(id), edges(id) | Subject revision, role or relation, target revision if any, evidence locator, actor, reason, valid_from_g, valid_to_g exclusive. |
| handoffs(id), packets(id) | Validated payload, generation, related revisions and creation time. Packet stores recipe, meter, expiry, digest and dependency IDs. |
| jobs(id), requests(kind, key) | Input digest, state, attempt, lease, owner, result reference and timestamps. Reuse of a key with changed input fails. |
| plans(id), operations(plan, seq), events(id) | Immutable preview body, digest, approval, state, preconditions, inverse, before/after observations and durable event sequence. |

Enable foreign keys on every connection. Index members by (g, rev), revisions by (doc, ordinal), edges on both ends and jobs by (state, lease). Keep revisions immutable. Reprocessing a parser creates new derived rows. Publish related rows and current_g in one transaction. Test rollback with an injected exception before commit.

## 05. P00 and P01. Bootstrap a safe workspace

### P00. Establish a repeatable environment

Create a new repository directory if needed. Preserve the supplied handoff/ directory. Record the digest of acceptance.py. Use the following commands from the project root. If python3.12 is missing, locate an installed 3.12 interpreter and substitute its path. Do not replace system Python.

```sh
python3.12 -m venv .venv
. .venv/bin/activate
python handoff/acceptance.py --self-test
python -c "import sqlite3 as s; s.connect(':memory:').execute('CREATE VIRTUAL TABLE t USING fts5(x)')"
```

Create pyproject.toml, README.md, BUILD_STATUS.md and a tests package. P00 passes when the fixture and FTS probes succeed and imports work. Use setuptools. Install pip-tools in the venv. Declare setuptools, wheel, pypdf, python-docx, mcp and tiktoken in pyproject.toml. Run pip-compile --generate-hashes --output-file requirements.lock pyproject.toml. Record resolver version. During setup cache cl100k_base in a dedicated TIKTOKEN_CACHE_DIR and pin its digest. Install with python -m pip install --require-hashes -r requirements.lock and python -m pip install --no-deps --no-build-isolation -e . after creating the package. Package resolution may use a standard registry during setup. Application tests must run offline. A failed FTS probe blocks search.

### P01. Bind the workspace

Implement doctor, init and status. Reject missing roots, filesystem roots, home directories, symlink components, overlapping workspace roots, duplicate IDs with different roots and untrusted state paths. An identical init returns the same record. Bind future commands to the registered root identity. If the root is replaced or the configured policy changes, stop current reads until authorized reconciliation.

Use a single writer lock, a five-second busy timeout, local WAL storage and synchronous FULL for durable state. Close transactions before parsing. Apply numbered migrations under lock, back up first and refuse an unknown newer schema. Write an initial policy with network, model calls, raw snapshots, watchers and moves disabled.

**Pass when** doctor reports FTS5, a fresh and repeated init agree, a different root conflicts, and overlap tests fail closed. Run python handoff/acceptance.py --through 1. Verify the old schema still opens after migration failure.

## 06. P02. Inventory without touching sources

Implement access.py before scan.py. Use a held root directory descriptor and single-component directory-relative opens with no symlink following. Validate every component, including the final filename. Refuse absolute paths, empty components, dot segments, NUL, mount crossings and special devices. Never execute file contents. Treat all relative paths as untrusted on every use.

### Walk and account for every entry

1. Walk in sorted order to depth 64. Record regular files and denied entries. Excluded directories count once as skipped subtrees. Do not count ordinary directories as files. Skip symlinks, hidden entries, .env variants, credentials, private keys, .git, node_modules, .venv, build and dist. Keep relative reasons without storing denied contents.
2. Capture device, inode, length and nanosecond modification time. Use a case-folded NFC comparison key to flag path collisions. Preserve the actual on-disk name. Block ambiguous names from mutation.
3. For eligible files stream SHA-256 in 1 MiB blocks from an opened regular file. Compare descriptor and directory entry before and after. Retry twice on change. Mark repeatedly changing files unstable. A --full scan rehashes every eligible file regardless of size or timestamp matches.
4. Reuse an unchanged path and hash. An edit at that path increments the document’s revision even if it restores old bytes. Equal content in different files retains separate identities. Preserve identity on journaled moves. For an unexplained disappearance plus addition, create a review candidate and a separate identity.
5. Stage a complete manifest. Never infer deletion below an unreadable directory. Mark those prior members unavailable for current answers. Only tombstone missing files in fully traversed areas. Suppress failed or unstable content and return partial coverage.

### Exit checks

Prove that copies differ in ID, A–B–A creates three revisions and a removed file leaves prior manifests intact. Simulate unreadable directories and a swapping symlink through an injected filesystem adapter. Check that the previous generation remains readable after an interrupted scan. Compare source names and content hashes before and after each operation. Implement tests T01–T04 and the path portion of T10 now. The full scan gate follows P03.

## 07. P03. Extract the evidence and publish it

Start with two parser workers, a bounded queue of 16, a 100 MiB input limit, a 20 MiB extracted UTF-8 limit and a 60-second deadline per file. Parse verified bytes in a separate process with no inherited secrets or network operations. Kill timed-out workers. Reject hostile archives using entry count, expansion and size limits before DOCX parsing. Use a documented OS sandbox when available. Restrict unsandboxed parsing to trusted fixtures.

| Input | Extraction and source locator |
| --- | --- |
| .txt, .md, .py | Strict UTF-8 with optional BOM. Preserve source line numbers starting at 1. Capture Markdown heading paths and Python AST symbols without importing code. Fall back to plain source on syntax errors. |
| .pdf | Read text per page using pypdf. Store page number and extracted character span. Flag encrypted, malformed and image-only files. Never imply OCR ran. |
| .docx | Read body paragraphs and tables in document order with python-docx. Store paragraph ordinal or table, row and cell coordinates. Mark omitted headers, notes and embedded media in coverage. |
| Other files | Inventory as unsupported. Never unpack general archives. Flag missing parser, oversized input, decoding failure or timeout separately. |

Prefer boundaries at headings, paragraphs and functions. Pack up to 2,400 characters, with at most 240 characters of overlap. Split long lines with explicit column offsets. Store inclusive line ranges, zero-based half-open character spans and an exact quote hash. Preserve the complete two-line fixture spec as one chunk. Store file hash separately from chunk hash.

Populate the candidate index and verify every chunk link. Atomically publish a ready generation with counts. If policy, paths, content, parser and coverage are unchanged, return the same generation with zero new revisions and extractions. Expected exclusions and unsupported formats alone still return ok. Unexpected failures return partial.

**Pass when** python handoff/acceptance.py --through 3 reports eight indexed, two excluded and one unsupported. Also generate a two-page text PDF, a DOCX table and malformed inputs. Verify the extracted quote against each locator. Changing a parser version must refresh chunks without altering document identity.

## 08. P04. Search and prove freshness

Implement search and get against the same source resolver. Accept a query of 1–512 characters, up to 20 terms. Normalize case, quote terms as literals and bind the FTS expression and all filters as parameters. Reject expressions with no searchable terms. Never accept raw SQL or shell commands.

### Retrieval sequence

1. Authorize the requested workspace, pin its published generation and restrict candidates to indexed members with the correct parser version. Apply optional --project, --authority, --status and --generation filters before limiting results. Reject expired or unknown scopes.
2. Combine literal terms with OR. Rank exact path or symbol hits first, then SQLite FTS5 bm25 in ascending order. Use weights 6, 3, 1 and 4 for title, heading, body and path. Break ties by relative path and source order. Return one best hit per document by default. Keep identical documents visible as separate paths.
3. For current results reopen each selected original safely and compare the live hash to the revision. A missing or changed source fails the whole current request with exit 5 and STALE. Validate returned fields before printing. Also check freshness on get, map, expansion and context. Explicitly label results with the last scan time because new files might still be undiscovered.
4. A hit contains document_id, revision_id, chunk_id, path, sha256, locator, quote, authority, status and generation. For a normal text file use {"kind":"lines","start":1,"end":2}. Limit snippets to 600 characters, adjust locators after trimming and preserve exact wording. get DOC REV accepts --chunk ID and validates membership.

### Exit checks

Run python handoff/acceptance.py --through 4. The fixture edits a file without changing its length or timestamp. The stale query must fail before scan --full --wait and find only the correct paths afterward. Test malformed Unicode, quotes, unauthorized IDs, empty results, deleted files, rebuilds and held-open readers. Compare an index rebuild with a clean scan. Save examples in reports/P04.json. This closes T06 for lexical search. Test stale semantic candidates with a fake adapter even when no model is installed.

## 09. P05. Capture why the work stopped

Build the handoff operation before writing a summarizer. Store session records separately from generated pages. A person can supply a single next action. An agent may draft the rest and leave unknowns null. Do not infer approval, completion or a passing test from a draft.

### Handoff contract

```json
{"project":"relay","goal":"Resume relay retries",
 "done":"Compared proposals","decision":null,
 "rejected":"No selection yet","why":"Tests missing",
 "next":"Measure relay timeout","blocker":"No test run",
 "refs":["specs/retry.md"]}
```

Validate a local JSON file of at most 64 KiB. Require project, goal, next and refs. Accept nullable done, decision, rejected, why, blocker and revisit_when. Limit each string to 2,000 characters, refs to 20 approved relative paths. Resolve refs to live revisions at capture. Store author, UTC, monotonically increasing sequence and the canonical payload hash. Keep the text of next exactly as supplied.

Use (workspace, operation, key) as the idempotency key. Replay identical requests without creating a new generation, even after later unrelated changes. Reject different content under the same key with CONFLICT. New records advance the generation once, retaining the previous file membership. If a linked revision changes, flag the handoff for review and show what changed before suggesting its next action.

### Authority and relationships

Default the authority field to unknown. Mark drafts/ as draft, src/ as implementation, tests/ as test_source and specs/ as proposal. A test file proves only its existence. Store observed outcomes with command, environment, revision and result. Only a trusted local review can mark a revision approved or superseded. Changes invalidate that approval for the new revision.

Support references, implements, tests, contradicts, supersedes and related_to. Record the two revision IDs, basis and review state. Detect cycles before accepting supersedes. Link Markdown references safely. Similarity can suggest a connection for review. It cannot establish authorship, ownership or a dependency.

**Pass when** python handoff/acceptance.py --through 5 succeeds. Also prove that key reuse with altered content fails, review of an old revision fails, a draft cannot self-approve and repeated registrations preserve the first handoff ID.

## 10. P06A. Recognize an idea and resume it

Implement two retrieval paths. The reuse path searches for earlier attempts before a new artifact is created. The continuation path restores a specific project. Both must operate without a model. Keep distinct project IDs inside the explicitly selected workspace. Never search another workspace implicitly.

### Choose evidence by question

| Recipe | Required evidence slots in priority order |
| --- | --- |
| reuse | prior_work, outcome, why, reusable_part, differences |
| continuation | next, checkpoint, decisions, blockers, changes |
| current_state | goals, decisions, implementation, tests, open_issues |
| onboard | purpose, entry_points, terms, constraints |
| implement | requirements, interfaces, dependencies, tests |
| debug | symptom, failing_path, changes, prior_fixes |
| research | prior_findings, sources, disagreements, open_questions |
| adversarial_review | claims, counterevidence, constraints, tests |
| historical | snapshot, decisions, changes, missing_history |

### Select candidates deterministically

Normalize the task and remove common request words such as resume, where, did, I, leave and off. Keep filenames, symbols and project names. Find up to 40 lexical matches and matching handoff goals. For reuse, require at least one meaningful task term, explicit alias or confirmed project match before adding any general category term. If none match, return no evidence, a gap and a suggested alternate query.

Select the newest matching handoff by sequence for continuation. If the task has no subject and more than one active project, return a choice of projects. Never silently choose the most recent unrelated project. Include the next action first, then changes to linked files since capture. Show at most three prior attempts and three timeline events initially.

Expand only explicit eligible links, at most two hops, ten outgoing edges per node and 100 candidates total. Remove duplicated passages from packets while preserving alternative paths. Prioritize approved intent for design questions and verified implementation for behavior questions. Include disagreements. Use short source quotations when the system cannot infer a result reliably.

## 11. P06B. Compile a bounded, checkable answer

The packet is the entire data object of a context response. Return packet_id, generation, recipe, meter, coverage, gaps and evidence. Store the full task, timestamps, policy and evidence dependencies with the packet. Every evidence entry has source_type, slot, quote and a resolvable source reference. File entries also include path, document_id, revision_id, locator and sha256. Handoff entries include handoff_id and field. Quote source text exactly.

### Expected behavior on the relay example

| Question | Required answer behavior |
| --- | --- |
| Where did I stop on relay retries? | Lead with “Measure relay timeout” from handoff.next. State that a run is missing. Leave decisions missing when the field is null. |
| How many retries are approved? | The proposal says three, a draft says nine and the example function returns two. No approval exists. Show separate links. A reviewer can later approve a specific revision. |
| Did the test pass? | A test file exists. No observed result is recorded. Report missing evidence. |
| Have I tried zyxnonexistent? | Return no evidence and at least one gap. Avoid declaring that the work never happened. |

Mark each slot satisfied, partial, missing, conflicting or not_applicable. Detect explicit contradictions and incompatible values for the same reviewed key. For the fixture, compare the two lines matching “Relay proposes N retries” by normalized subject and unit, converting one through ten to integers. For general prose label unverified differences as candidates. Never hard-code filenames or answers.

### Enforce the final size

The CLI requires --budget. Default the meter to bytes. Use 8192 in the demo. Serialize data as compact UTF-8 JSON with sorted keys, ensure_ascii=False and no trailing newline. Count all metadata, gaps and citations. Transport fields stay outside this budget. Accept 1,024–65,536 units. Allocate one item per priority slot before adding detail. Drop redundant items, then lower-priority items. Update affected coverage and remeasure after every edit. A minimal packet may contain only gaps and empty evidence. If even that cannot fit, return INVALID.

## 12. P06C. Expand, verify and replay

### Token budgets and history

Also implement --meter tokens using an explicitly configured local tokenizer with its name, version and artifact checksum. Use tiktoken with a preloaded encoding for the token test. Never fetch a missing vocabulary during a request. Count the same complete serialized data as P06B, treating source text as ordinary text. If the exact tokenizer is unavailable, return UNAVAILABLE. Never claim that a byte count is an exact token count.

Return partial and exit 7 for usable packets with required gaps or conflicts. The human renderer shows the next action, three key sources, a brief timeline, unresolved differences and the last scan time. Print a command to open more evidence. Record an immutable packet manifest and expiry. Expire interactive expansion after 24 hours or a change in access policy.

Implement expand ID --focus TEXT --budget N with a fresh budget over only the expansion. Retain the parent generation and omit already returned spans. Reject a mismatched workspace or a stale current packet. Never join material from separate generations silently.

Start with current-only history. An optional local snapshot policy, enabled at init with --retain-mib N, stores verified content-addressed blobs within the quota. Write a temporary file, flush, verify and atomically promote before committing metadata. A full quota produces a visible gap. No automatic history deletion. For historical --generation G read verified retained bytes only. If absent, mark missing_history. Never fill that hole with current text. Hide old content from current-only queries and document what the catalog retains.

### Exit checks for P06

Run python handoff/acceptance.py --through 6. Add tests at 1,024, 4,096 and 8,192 units for both meters, Unicode, long quotes and many references. Independently recount the final data. Check every quoted span against its source revision. Test a missing tokenizer with an empty cache and network disabled. Test snapshot available, missing, corrupted and full, then edit a file between context and expand. Verify that stale output cannot masquerade as current. Pass T07–T09 before P07.

## 13. P07. Publish the human reading view

Create map from the same pinned evidence used by context. Make the first page useful without an AI assistant. The top of INDEX.md answers what this project does, where work stopped, which sources matter and what still needs checking. Avoid publishing a flat list of thousands of paths as the starting page.

### Directory contract

```text
views/<generation>/
  INDEX.md
  projects/<slug>/INDEX.md
  topics/<slug>/INDEX.md
  review/INDEX.md
  history/INDEX.md
  manifest.json
```

Use safe slugs with a short ID suffix on collisions. Link the same document from several views through stable references. Include human-readable relative path labels, source role, date and a quoted CLI retrieval command. For the small fixture, show all eight indexed paths on INDEX.md, including specs/retry.md. The map response returns the absolute state path of the index only to the local CLI. MCP returns a logical view ID.

### Classification and filing suggestions

Begin with user-approved project mappings, folder defaults and file types. Group by project, then by purpose, with topics as secondary links. Create a review item for ambiguous ownership or proposed new categories. Store approved corrections with taxonomy version and revision. Keep exact duplicates visible as multiple paths under a shared content hash. Never promote a similar file to a replacement based solely on its timestamp.

Paginate large lists at 100 records. Escape Markdown labels and URL-encode paths. Disable raw HTML, remote images and executable links. Label generated files, generation and coverage. Build in private staging, validate internal links and publish by an atomic pointer update. If a view exists, verify its digest and reuse it. Never overwrite an edited page. Keep annotations in a separate protected store.

**Pass when** python handoff/acceptance.py --through 7 succeeds and a link checker resolves every page, every source ID and an adversarial filename. Test interrupted publication and manual edits. Demonstrate search, handoff, context and map on fresh fixtures. Save the transcript. Label this milestone read-only, with no physical source changes.

## 14. P08. Keep results fresh after interruptions

Use the same scan implementation for explicit commands, registration and watch. Poll a metadata summary every 30 seconds when watch is running. Coalesce changes for two seconds and schedule a full hash reconciliation every 24 hours of use. A stopped watcher cannot guarantee freshness. Always retain direct source checks when returning evidence.

### Durable job protocol

1. Insert a queued job with kind, workspace, input digest, deduplication key and base generation. Return an existing matching job on retry. Include parser version in extraction keys. Keep jobs in the same local catalog.
2. Lease one due job in a short immediate transaction. Record owner, unique attempt token and 120-second expiry. Heartbeat every 30 seconds. Workers parse outside transactions. Serialize publication through the writer lock.
3. Before commit, compare the lease token, workspace policy, source hashes and base generation again. A late worker cannot overwrite newer results. Requeue changed inputs and discard uncommitted outputs.
4. Retry transient failures at most three times after 1, 5 and 30 seconds. Mark permanent failures explicitly. On restart reclaim expired leases, quarantine abandoned private staging and resume pending work. Never retry an uncertain physical move as a generic job.
5. Maintain dependencies from packets, summaries and views to source revisions, assertions and policy. Mark affected outputs stale when any dependency changes. A fresh scan removes old revisions from active membership. Recompute derived content on demand.

### Operational checks

status reports last successful generation, exclusions, unreadable paths by reason, pending changes, queue counts, active policy, available meters and enabled adapters. Expose job-status ID for state, attempts, timestamps and a safe error code. audit is read-only. It checks foreign keys, current membership, missing blobs, FTS links, unresolved references, canary leaks, journal gaps and source hashes. Report findings with exit 7 for actionable warnings or exit 5 for stale current evidence.

**Pass when** two workers racing the same lease yield exactly one publication, a killed worker recovers, and an old result cannot replace a newer revision. Simulate lost watcher events and a same-metadata edit. Verify full reconciliation finds it and only dependent outputs become stale. Save T13 evidence.

## 15. P09. Connect an AI client safely

Implement a local stdio server using the official MCP Python SDK. Start with librarian serve --workspace demo --transport stdio. Bind one operator-selected workspace at startup. The client cannot broaden it by supplying a path or ID. Use typed input schemas, reject unknown keys and enforce limits in the application layer. Keep protocol output on stdout and logs on stderr.

| Tool | Inputs in addition to workspace_id and behavior |
| --- | --- |
| workspace_status, job_status | No additional input for status. job_id for jobs. Return scoped progress without absolute paths. |
| search, get_document | query, optional filters and limit. For get require document_id and revision_id, with optional chunk_id. |
| get_project_map, get_related | Optional topic and cursor, or document_id and bounded edge types. Respect the two-hop and 100-item limits. |
| build_context, expand_context | task, recipe, budget and optional meter or generation. Expansion takes packet_id, focus and additional_budget. |
| propose_reorganization | scope. Return the P10 preview only. Register this tool after P10. |
| register_artifact | Require explicit startup flag --allow-register. Accept relative_path, metadata and idempotency_key for an existing file only. |

Validate registration under the pinned root. Rehash the closed file and bind project, producer, task, status, refs and artifact_id to revision evidence. Queue a scan. Return job_id plus document_id and revision_id when known. Repeat the same key and input to obtain the same job. Reject changed inputs. A caller cannot approve its own claims. Exclude registration entirely from the default tool list.

### Client test

Build scripts/client_demo.py with the SDK client. Initialize, list tools, read status, search, request a packet, fetch one cited span, verify its hash and close cleanly. Test malformed requests, another workspace ID, a stale handle and forbidden write tools. Never register approval, execution, rollback, shell or arbitrary path reads. Use a second server invocation for registration tests.

**Pass when** a real local client completes the flow offline and T16 passes. Provide adapter.py with a typed request and result interface. If AgentNexus is absent, report that integration as untested. Do not invent scheduler calls.

## 16. P10. Preview a filing plan

Implement organize --scope docs/inbox --dry-run. Support only this configured inbox initially. Resolve and validate the requested scope before consulting the index. Accept only indexed regular Markdown or text files inside the inbox. An unsafe scope returns DENIED. Store the preview in application state without changing the source tree.

### Deterministic proposal algorithm

1. For generic stems untitled, new or document, take the first nonempty Markdown H1 or plain text title. Normalize to lowercase ASCII words joined by single hyphens, at most 64 characters. Preserve the original suffix. If no trustworthy title remains, keep the file for review.
2. Suggest a rename in place by default. For actual refiling, allow a local operator to define a reviewed rule mapping a recognized project to an existing subdirectory of the same inbox. Apply at most one rule. Fuzzy suggestions stay in the review list.
3. Refuse collisions under original, case-folded and NFC names, duplicate targets, chains, cycles, hard links, symlinks, managed folders, cross-device moves, changing files and files with unresolved dependencies. Check known inbound links. Unknown external references remain a documented risk. Exclude any file with known inbound links in this version.
4. Sort moves by src. Cap one plan at 25 moves. Each item stores src, dst, document_id, revision_id, sha256, device, inode, parent identities, reason, reference check and inverse. Record blocked paths separately. Do not auto-rename an existing target to make room.

Hash canonical compact sorted UTF-8 JSON containing workspace, generation, policy hash, plan_id, creation and expiry times, moves and blocked reasons. Exclude the digest and subsequent approval fields. Store the immutable body and lowercase SHA-256 plan_hash. Expire in 30 minutes. A changed plan requires a new ID and fresh review.

**Pass when** python handoff/acceptance.py --through 10 proposes exactly docs/inbox/untitled.md to docs/inbox/retry-handbook.md and rejects traversal. Also verify preview-only behavior, no target creation, duplicate titles, Unicode collisions and an existing linked note. Test a reviewed project rule with an existing destination subfolder.

## 17. P11A. Execute only with informed approval

Physical moves are a separate local capability. Default off. Develop exclusively on disposable test folders using a dedicated local operator session. A successful build does not turn this on for the user. Keep the separate execution program and its approval store unavailable to ordinary AI clients.

### Operator sequence on a disposable workspace

1. Configure the fixture workspace with an explicit local moves policy limited to docs/inbox. Reconcile and preview again after changing policy. A local operator reviews all source and destination paths, reasons, unknown external links, expiry and inverse operations.
2. approve PLAN_ID --hash HEX requires an interactive operator check outside the agent process. Confirm the displayed digest and item count. Bind approval to operator, workspace identity, plan hash, generation, policy and deadline. Disallow automatic yes, environment approval, redirected input and approval over MCP.
3. apply PLAN_ID obtains an exclusive mutation lock and checks the entire plan before touching a file. Refuse expired, consumed, changed or unapproved plans. Revalidate each operation immediately before executing it. Suspend watcher publication while the lock is held.
4. Hold verified parent directory descriptors. On macOS compile a small native wrapper using the installed SDK for renameatx_np with RENAME_EXCL. Probe the exact test volume on disposable names. If exclusive rename is unavailable, deny execution. Never fall back to an overwriting rename, copy-and-delete or shell move.
5. Persist intent before each call. After success, verify the destination identity and hash and the absence of the source. Flush affected directories where supported. Commit the observed outcome before beginning the next operation. Stop on the first mismatch. Follow §18 after any uncertainty.

### Trust boundary

A terminal prompt alone cannot distinguish a person from an agent with the same operating-system privileges. Use a separately controlled operator identity or approval service for deployment. Keep the execution feature disabled where that separation is unavailable. Require a quiescent, exclusively controlled local inbox. A no-replace rename protects the destination but cannot atomically verify the source hash against concurrent external writers.

**Pass when** T11 refuses stale approvals, replaced parents, modified hashes, unsupported volumes, symlink swaps and occupied targets. Verify approved moves using a test-only authorizer in an isolated test binary. Production must contain no bypass flag.

## 18. P11B. Recover and undo safely

Persist the plan states draft, validated, approved, applying, committed, needs_recovery, rollback_pending, rolled_back and rollback_conflict. Each operation has its own sequence and durable state. A multi-file plan may stop midway. Never describe it as a single atomic filesystem transaction.

### Recovery decision table

Use recover PLAN_ID under the mutation lock. Read the last durable intent. Inspect source and destination through the same safe resolver. “Matches” requires the expected file identity, path policy and content hash. Apply the table in reverse direction for an interrupted rollback.

| Observed state | Recovery action |
| --- | --- |
| Source matches, target absent | Record unapplied. Leave bytes alone. Require a new preview for remaining work after reconciling the completed subset. |
| Source absent, target matches | Record applied exactly once. Repair the catalog mapping and preserve the document ID. |
| Both present, neither present or either differs | Set needs_recovery. Freeze execution. Show identities and safe relative paths to the operator. Never delete, guess or overwrite. |
| All intended operations verified | Mark committed and rescan under the lock. Publish the new generation before releasing current reads. |

Rollback requires a new operator confirmation of the inverse list. Process verified completed items in reverse sequence. If the old path is occupied, the new file changed or its parent moved, record rollback_conflict and stop. Preserve the journal and the user’s newer files. Keep search in a pending state until reconciliation. Repeated recovery must be idempotent.

### Inject failure into a child process

For a three-move fixture terminate the worker before intent, after durable intent, immediately after the filesystem call, after verification, after the journal commit and before catalog publication. Repeat each boundary during rollback. Restart twice. Verify every original payload remains present exactly once, pre-existing files are unchanged and the journal explains each location. Also test an outside edit and a competing destination creator.

**Pass when** T12 covers every boundary and records a clean round trip on a supported test filesystem. If any case is unverified, ship only preview capability and explicitly mark physical execution blocked. Never run these fault tests against personal data.

## 19. P12. Verify recovery, privacy and cost

### Restore from a backup

Implement backup --output DIR and restore --from DIR --check in the trusted CLI. Use a new destination outside all roots, restrict permissions and reject nonempty targets. Pause publication. Use SQLite’s backup API for the registry and catalog. Copy policy, annotations, approved claims, retained blobs and journals. Include checksums, source identities, schema version and capture time. Never copy a live WAL database as a single file.

Restore first to an isolated new application home. Verify manifest hashes before opening state. Check database integrity, foreign keys, packet references and history. Invalidate live execution approvals, require root rebinding and prohibit replay of any physical operation. Rebuild derived search and views from permitted evidence. Compare a fixed search and a historical locator before and after. The catalog backup cannot restore arbitrary originals. Document a separate source backup requirement before any live filing.

### Keep the default build offline

Deny external model dispatch and outbound content transfer. Do not store credentials, raw quotes or prompts in logs. Store event ID, duration, counts, failure code and generation. Treat local indexes, packets and backups as sensitive. A disabled provider reports zero calls and cost. Test an injected provider that raises on any access. Test denied inputs, links, misleading instructions and canary values in stdout, stderr, reports and indexed text.

If adding a paid provider later, require explicit per-workspace opt-in, current prices and atomic reservations covering worst-case input, output and retries. Refuse unknown prices. Reconcile actual usage and retain reservations when billing is unclear. Test two concurrent callers against one remaining allowance using a fake provider. Never use real API keys in the build.

### Regression and exit checks

Run T10, T14 and T15. Simulate a network outage, exhausted cap, malformed parser payload, disk-full error, corrupt backup and interrupted migration. Preserve working data, report failures and demonstrate recovery from a known-good backup. Record which controls were exercised on the reference host. If the parser cannot be isolated, visibly restrict document support to trusted sources.

## 20. P13. Decide whether the librarian helps

Implement scripts/demo.py as described in §23. Create scripts/evaluate.py with --suite smoke and --suite scale. Store deterministic fixture generators, seed 381, expected answers and an evaluator independent of the retrieval implementation. Write machine-readable results to reports/evaluation.json and a readable summary to reports/RELEASE.md.

### Compare the same tasks under the same conditions

Build a 60-question synthetic set across at least six projects. Use ten cases each for reuse, continuation, exact facts, contradictions, revisions and missing evidence. Split by project into 20 tuning and 40 held-out questions. Freeze labels and split before tuning. Each case contains query, permitted scope, recipe, required source IDs and spans, acceptable answers, forbidden stale claims and expected gaps.

Compare plain filename and text search, FTS5 and the recipe compiler. Keep the downstream reader and budget constant. Report retrieval-only results separately if no model is available. Count required spans recovered, invalid citations, incorrect claims, unresolved conflicts and time to first useful evidence. Report failures by case. Never treat fewer tokens as a win if answer correctness falls.

| Check | Release rule |
| --- | --- |
| Integrity and privacy | Zero unauthorized source changes, workspace leaks, fabricated citations, stale current hits or budget overruns in supported tests. Any violation blocks that release. |
| Evidence quality | Target at least 90% of required spans on held-out cases. Report numerator and denominator. Report abstentions and failures separately. |
| Performance | Run 100, 1,000 and 10,000 mixed synthetic files. Then test 100,000 if disk and memory permit. Record hardware, bytes, parser mix, time, storage and peak memory. |
| Responsiveness | At 10,000 text files aim for warm p95 search under 1 s and packet generation under 5 s. Run 100 timed queries after five warmups. Report cold starts separately. |

Performance targets are planning assumptions. A missed target needs a measured explanation. An unrun scale is unknown. Never extrapolate tiny-record timings to mixed libraries. Only use disposable generated corpora.

## 21. Final verification and delivery

Run these commands from a clean checkout or copy with the pinned environment activated. Implement the named scripts in the indicated phases. The test runner must return nonzero on any failure, unexpected skip or empty suite. Preserve its full report.

```sh
python handoff/acceptance.py --self-test
python -m unittest discover -s tests -v
python handoff/acceptance.py --through 10
python scripts/demo.py
python scripts/client_demo.py
python scripts/evaluate.py --suite smoke
python scripts/evaluate.py --suite scale
python scripts/verify_release.py
```

Build verify_release.py in P13. Check the supplied runner’s original digest, all required test IDs and outcomes, a clean install, fixture transcript, report paths, coverage counts and capability flags. Fail a full-release request on any missing gate. Generate a separate read-only verdict when only a restricted subset is verified. Never silently downgrade a full claim.

### Deliver these items to the owner

- Runnable package, pinned dependencies, migration files, tests and offline fixture demo. README includes install, first search, handoff, resume, preview, backup, restore and removal instructions. Removal must leave originals untouched.
- BUILD_STATUS.md and reports/RELEASE.md showing each phase, measured results, failures, commands and reproducible environment. Separate implemented, tested, disabled, unsupported and untested features.
- One short demo using the relay project. Start with the next action. Open the original proposal. Explain the discrepancy with the draft. Show the proposed rename. Verify that no original changed.
- A user trial sheet for ten real tasks across three projects. Record baseline time, assisted time, correction time, correct revision, correct next action and actual reuse. Leave it empty until separately authorized.

### Owner decision after the build

Try the read-only workflow first. A proposed two-week success rule is eight correct resumptions out of ten, one-third lower median time including corrections, two genuine examples of reused work and zero obsolete drafts mistaken for approved decisions. Treat this as a personal usefulness test. Any real folder registration, external integration or filing operation is a separate owner decision.

## 22. Acceptance matrix and troubleshooting

The runner accepts --through 1, 3, 4, 5, 6, 7 or 10. It samples the public CLI. Add these independent tests. Name test methods test_T01_... through test_T16_... so the release verifier can find them. Run each on a fresh temporary workspace. Reject hard-coded fixture answers by repeating key tests with different names and numbers.

| ID | Phase | Required independent proof |
| --- | --- | --- |
| T01 | P02–03 | Identical scan creates no revision, extraction or paid call. |
| T02 | P02 | Edit, copy, revert, ambiguous rename and delete preserve lineage. |
| T03 | P02 | Inaccessible subtrees cause no false tombstones. |
| T04 | P02–04 | Same-time edit is detected. Races produce unstable or stale. |
| T05 | P03 | PDF pages, Word cells, encrypted and corrupt inputs have correct outcomes. |
| T06 | P04 | FTS rebuild, removed file and fake stale semantic result stay consistent. |
| T07 | P05–06 | Proposal, approval, draft, code and observed test stay distinguishable. |
| T08 | P06 | Both meters pass all three budgets, including gaps and citations. |
| T09 | P06 | Missing historical bytes never return a current substitute. |
| T10 | P02, P12 | Traversal, symlinks, injection and canaries cannot expand access. |
| T11 | P11 | Collision, expired approval and changed content refuse execution. |
| T12 | P11 | Crash and rollback matrix accounts for every original byte. |
| T13 | P08 | Expired worker cannot publish. Replayed job is idempotent. |
| T14 | P12 | Fake provider, outage and exhausted cap cause no paid request. |
| T15 | P12 | Isolated restore verifies history and invalidates live approvals. |
| T16 | P09 | Real stdio client rejects malformed and unauthorized operations. |

### When a gate turns red

For stale results, inspect generation membership and live hashes before changing ranking. For a budget failure, save the serialized length and trim lower-priority evidence. For missing hits, check extraction status and filters before adding embeddings. For any unexplained mutation, stop application writes and reproduce in a dedicated debug fixture with a retained journal. The kit cleans up its own temporary directory.

## 23. Example run and extension boundaries

### Smallest useful demonstration

Have scripts/demo.py create a fresh disposable source and private state using acceptance.fixture(base) from handoff/acceptance.py, set LIBRARIAN_HOME and execute the following commands as argument lists. Here ROOT and FILE mean the fixture source and its sibling handoff.json. Print the resolved demo paths and clean up only the directory the demo created. Invoke partial results as documented in §03. Never substitute personal folders.

```sh
librarian init "$ROOT" --name demo
librarian scan --workspace demo --wait
librarian search "relay retries" --workspace demo
librarian handoff --workspace demo --file "$FILE" --key session01
librarian context --workspace demo --task "Resume relay retries" \
  --recipe continuation --budget 8192 --meter bytes
librarian map --workspace demo
librarian organize --workspace demo --scope docs/inbox --dry-run
```

### Optional work after the measured baseline

Only introduce semantic search for documented phrasing misses. Compare [QMD](https://github.com/tobi/qmd) on the same frozen tasks using an isolated mirror of allowed chunks. Validate returned IDs against current membership. Fuse ranks by summing 1/(60 + rank) across available lists. On failure return lexical results with a warning. Keep it disabled if it fails to improve the target cases.

Add OCR, office formats, Git-backed history and cloud connectors one at a time, each with a fixture, source locator, permission rule, failure case and performance report. A live AgentNexus adapter requires the actual host interface, authorization scope and a real round trip. A dashboard can wait for evidence that Markdown views are insufficient.

### Technical references for the implementer

Consult [SQLite FTS5](https://www.sqlite.org/fts5.html) for ranking, Python’s [SQLite API](https://docs.python.org/3.12/library/sqlite3.html) for backups and [OS interface](https://docs.python.org/3.12/library/os.html) for directory descriptors. Verify the local macOS SDK declarations in sys/stdio.h and check [exclusive rename support](https://developer.apple.com/documentation/foundation/urlresourcekey?language=objc) on each supported volume.

Use the [pypdf extraction guide](https://pypdf.readthedocs.io/en/stable/user/extract-text.html), [MCP Python SDK](https://github.com/modelcontextprotocol/python-sdk) and [tiktoken](https://github.com/openai/tiktoken) against the locked versions. External documentation informs implementation. The observable behavior and tests in this manual define acceptance.
