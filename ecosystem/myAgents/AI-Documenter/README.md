# AI Documenter

From this directory, run a proposal on the sample with the sibling Librarian.

    ./ai-doc ../Librarian/examples/dispatch reserve_questions
    python3.12 -B -m unittest discover -s tests

## Components & contracts

| Plugin | File | Contract & behavior |
| --- | --- | --- |
| `ai = "structured"` | `components/ai.py` | Pure `propose(section: dict) -> dict` returning `key`, `aliases`, `answer`, `conditions`, and `references`. Control-flow inference is approximate; verify the original source before accepting a draft. |
| `compress = "compact"` (default) | `components/compact.py` | Pure `compress(note: dict, section: dict) -> str`. Retains Python declarations, docstring summaries, paragraphs containing recognized constraints, multiline match guards, numeric limits, exits, and `…` markers for omitted spans. For Markdown/text, preserves inline literals, fenced code blocks, tables, and indented code verbatim while compacting spacing, decorative rules, and adjacent duplicate paragraphs. An explicit missing-symbol warning can exceed the source length. Treat the outline as a reference. Always check original lines before executing or approving a change. |
| `compress = "structured"` | `components/structured_full.py` | Pure `compress(note: dict, section: dict) -> str` returning the full uncompressed `ai.propose` answer (`signature` + `docstring` + `body` + `Conditions:`). |
| `compress = "verbatim"` | `components/verbatim.py` | Pure `compress(note: dict, section: dict) -> str` returning raw source lines as the baseline (still preserving `(not found in section)` notices). |

## Invariants for any replacement compressor

Any new compressor plugin must remain pure (no I/O, no model calls, no database access) and preserve:
- missing-symbol safety notices ending with `(not found in section)`,
- guards, exceptions, negations, and numeric values with units,
- fenced code blocks, table rows, and indented code verbatim,
- explicit `…` markers wherever implementation lines are omitted.

Aliases and citations remain owned by Librarian so changing compression never alters source links or drops traceability.

## How to swap, improve, and benchmark a compressor

1. Add a trusted Python file under `components/` implementing `compress(note: dict, section: dict) -> str`.
2. Register it in `../Librarian/registry/locations.toml` under `[plugins.compress]`.
3. Test it against the same source and 20-question benchmark before promoting it:

    python3.12 -B -m unittest discover -s tests
    ../Librarian/agents --use compress=compact check compress
    ../Librarian/agents --use compress=verbatim ai ../Librarian/examples/dispatch reserve_questions
    ../Librarian/agents --use compress=structured ai ../Librarian/examples/dispatch reserve_questions
    ../Librarian/agents --use compress=compact ai ../Librarian/examples/dispatch reserve_questions
    ../Librarian/check-agents.sh benchmark
    ../Librarian/agents switch compress=compact

The library and its tests run independently. The CLI uses Librarian for indexing, review, and the SQLite catalog.
