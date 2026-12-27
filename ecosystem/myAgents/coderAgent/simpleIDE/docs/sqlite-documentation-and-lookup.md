# Documenting and finding project knowledge in SQLite

Use a short index entry to decide what to read. Keep the full explanation, its provenance and the original file available. This guide covers two entry points: the portable document library shipped with this repository, and the project memory written by the installed simpleIDE CLI.

## Find the right document in three commands

From the AgentNexus repository root in a POSIX shell, define this convenience function. The catalog reader uses Python’s standard library.

```sh
nexusdocs() {
  python3 simpleIDE/tools/document_catalog.py \
    --db simpleIDE/docs/evidence/nexus-documents-2026-11-23.sqlite "$@"
}
nexusdocs catalog --tag start-here
nexusdocs catalog --tag primary --tag migration
nexusdocs show P27
```

For a migration question the second command returns P8 (how cutover works) and P27 (the implementation step). P27 includes the paragraph, source filename, recorded SHA-256, section ordinal, tags and document-version key. To inspect all sections of that edition, use its key with `catalog --task`. Continue from the numeric ID printed in the “more” line using the same filters and `--after`. Each page defaults to five records. Limits of 1–100 apply. Without tag filters the catalog includes untagged records. Ordering is persistent record ID, which supports resuming a scan; it is not a relevance score.

| Question | First lookup in the supplied edition |
|---|---|
| Where do I start reading? | `catalog --tag start-here`, then P2 for the paper or P20 for the reviewed plan |
| Who owns a governed run? | `show P7` |
| Can an old process write during migration? | `show P8` for the example and `show P27` for the implementation gate |
| What happens if the requirements change? | `show P28`, then P29 for scoped exceptions |
| What if close succeeded but the response was lost? | `catalog --tag replay`, then P30 |
| Which tests must pass before release? | `show P39`; P40 contains the schema fragment and code boundaries |
| What if I do not know the tag? | `search "browser waiver" --limit 5`; open a matching ID and check its edition |
| Which files and versions are actually present? | `sources` lists document keys, names, digests and byte counts |

The same P-number in an unrelated project can denote a different record. When passing a reference to another agent, include the catalog or project store identity, P-number and source digest or run ID. Test an imported claim against the authoritative engine receipt before using it to make a deployment or acceptance decision.

## Write a durable project record

In a project installation, use the rendered SX command from the installed rule. The example below assumes the shell is at that project's root. These commands write its normal project ledger. They are independent of the portable paper catalog.

```sh
python3 .simpleide/sx.py mem add decision 'Drain v1 writers before the schema upgrade' \
  --task ledger-upgrade --tags 'migration recovery' \
  --body 'Pause launches from the parent and linked worktrees. Wait for running checks before the final backup. A second connection can commit DDL while an old check is between transactions.' \
  --refs 'reviewed plan P27 in nexus-documents-2026-11-23.sqlite'
python3 .simpleide/sx.py mem catalog --task ledger-upgrade --tag migration
```

Use the project ID returned by the first command with `mem show`. For lengthy text use `--body -` and redirect a text file into the command. Put the conclusion and affected component in the title. Put reasoning, scope, failure cases and recovery instructions in the body. Put the exact artifact path, version, record ID or stable external citation in refs. A path is a locator; a restorable copy is necessary if future readers need the original bytes. The archive below provides this for Markdown and Word sources.

Use existing kinds such as goal, criteria, question, decision, test, finding and result. Keep task identity in the task field and source identity in refs. Use tags for reusable lookup facets. For example, tag a decision about retrying an interrupted bridge run with `delegation recovery`. Reserve `start-here` for entry points selected by a maintainer, `primary` for the reviewed baseline, `draft` for proposals and `background` for prior editions. A primary document can describe future work; read the body for implementation status. Prefer a small shared vocabulary, and record new terminology when it resolves a genuine ambiguity.

Record a changed decision as a new entry with the previous ID, date, reason and owner. Preserve objections and failed attempts in their own rows. A result, observation, waiver, approval and user verdict have different meanings. The author should identify which one a fact represents before sharing it. Project `mem add` deduplicates many kinds by kind, task and normalized title/body. Repeating it with only changed tags or refs can return the existing ID. For a legacy project entry needing new classification, add a distinct finding or note referencing the original ID. The portable catalog has its own additive tag command for archived sections.

## Capture and update original documents

```sh
nexusdocs import path/to/review.md --tag primary --tag verification
nexusdocs sources
nexusdocs catalog --tag verification --limit 5
```

Import accepts Markdown and DOCX. Use meaningful filenames. The archive stores the complete original bytes as a BLOB together with SHA-256. Each (basename, digest) identifies one edition. Identical bytes under the same basename are idempotent. Changed bytes produce a second edition and new section records. Earlier editions keep their own IDs and annotations. Each document commits in a single transaction. A batch can complete some files before a later file fails; rerun it after correcting the input.

The searchable projection indexes Markdown headings, numbered implementation steps, and Word title/first-level headings. It is a reading aid. Word formatting, headers, diagrams, relationships and embedded items remain in the original DOCX bytes. Markdown line endings and whitespace survive in the original as well. For a source move or a change of authority, add a dated record specifying the old and new document keys and the decision evidence. The `primary` tag denotes a reviewed source and does not automatically select a unique latest edition.

Document-wide tags are supplied at first import. Heading keywords can add acceptance, recovery, delegation, measurement, verification and storage. Examine the actual sections and pin important exceptions manually. For example, `nexusdocs tag P29 waiver acceptance` adds tags to that archived section. A repeat is harmless. It preserves body, refs, original bytes and previous tags. Tags accept word characters and hyphens. Catalog filtering is case-insensitive, treats whitespace and commas as separators, and requires every repeated tag to match an entire token. `pin` does not match `pinned`. The optional full-text index searches title, body and tags. The existing search routine falls back to text matching where FTS is unavailable. For an exhaustive review, enumerate the source’s sections even after finding promising ranked hits.

## Keep the prompt small and the evidence reachable

1. Start from the task or question and retrieve a few titles. For known entities use task and tags. For unfamiliar wording search for terms from the evidence. If a narrow query misses, remove a tag, use full text, then enumerate the edition.
2. Open only records needed to settle the current decision. Look for contradictory findings or an amended decision. Include source ID and edition when briefing a worker. Expand to neighboring sections when definitions or exceptions cross a section boundary.
3. Retrieve the original before quoting exact wording, interpreting tables, or validating a file checksum. Do not place the whole BLOB or its base64 encoding in an agent prompt.
4. Evaluate cost together with accuracy. Record the question, expected evidence IDs, returned IDs, opened IDs, correct decision, missing evidence, input tokens and elapsed time. Test an easy lookup, an untagged legacy record, a superseded decision and a question requiring two sections. If compact retrieval misses decisive evidence, broaden it and count the additional calls.

On 23 November 2026, the two migration titles used 29 tokens and the P27 detail used 238. All section bodies of the reviewed plan in ID order used 5,339. The comparison counts text with tiktoken’s o200k_base encoding and excludes instructions, message framing, tool schemas and outputs generated by a model. It measures retrieval payload for one question. For live measurements, use provider-reported input tokens and record covered calls, including retries. Shorter prompts improve latency by differing amounts across workloads. [OpenAI Developers guidance](https://developers.openai.com/api/docs/guides/latency-optimization)

The rationale for selective retrieval also has an empirical limit. Liu and colleagues found that the position of relevant information affected model performance on their long-context tasks. Pendar verified the bibliographic record. Test retrieval quality on Nexus questions before treating a local payload reduction as a quality or cost improvement. [Liu et al., Lost in the Middle](https://doi.org/10.1162/tacl_a_00638)

## Back up, restore and verify

The document archive is one database, separate from the project and shared lesson ledgers. Check `mem stats` for their actual locations. Use the SQLite backup API for each live database. Preserve separately referenced artifacts, code, runtime and the documents themselves where they are external to the database. Coordinate a quiet interval when multiple databases and external files need a mutually consistent recovery point. Keep a verified copy in a separate failure domain according to the project's retention needs. [SQLite online backup API](https://www.sqlite.org/backup.html)

From the repository root this drill creates a fresh recovery directory, backs up the catalog, restores one source into a new file and compares it with the working copy.

```sh
backup_dir=$(mktemp -d)
python3 - "$backup_dir" <<'PY'
from pathlib import Path
import sqlite3, sys
original = Path("simpleIDE/docs/evidence/nexus-documents-2026-11-23.sqlite").resolve()
destination = Path(sys.argv[1]) / "catalog.sqlite"
with sqlite3.connect(original.as_uri() + "?mode=ro", uri=True) as src, sqlite3.connect(destination) as dst:
    src.backup(dst)
    assert dst.execute("PRAGMA integrity_check").fetchone() == ("ok",)
PY
python3 simpleIDE/tools/document_catalog.py --db "$backup_dir/catalog.sqlite" \
  restore doc-d8d137cc4690e3533088 "$backup_dir/paper.docx"
cmp "$backup_dir/paper.docx" simpleIDE/docs/how-agentnexus-and-simpleide-work-2026-11-22.docx
```

A successful restore checks the stored digest before writing and refuses an existing destination. For a full drill, enumerate every row from `sources`, restore each to a distinct path, compare each digest and exercise both tag and text lookup on the backup. Inspect missing or corrupt sources before replacing a working store. The example provides a point-in-time copy, so later edits need a subsequent backup. Keep older snapshots for recovery from mistaken deletions. The existing project `mem forget` command deletes records. Use linked corrections for historical material.

If the helper is unavailable, SQLite itself can enumerate records without loading document contents. Read the catalog with `sqlite3 -readonly` and query `SELECT id, kind, substr(title,1,96) FROM rec ORDER BY id LIMIT 5;`. Full text is in `rec.body`, locators in `rec.refs`, and archival originals in `document_source.original`. Existing indexed task and kind columns narrow ordinary lookups. Exact tag filtering currently scans the surviving metadata rows. Measure query time at the target corpus size before introducing a separate indexed tag table. Back up tags as well as original bytes: later editorial tags are independent of the source file.
