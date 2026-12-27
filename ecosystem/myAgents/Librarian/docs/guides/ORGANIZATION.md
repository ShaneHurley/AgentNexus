# Repository Organization Guide

Nexus Librarian keeps its own root compact: five loose files and six folders.

```text
nexus-librarian/
  README.md
  .gitignore
  librarian.sh
  pyproject.toml
  requirements.lock
  docs/
    README.md
    guides/
    project/
    releases/
    migrations/
  librarian/
  native/
  scripts/
  tests/
    regression/
  review/
    handoff/
    reports/
    baseline/
```

## Worked Layout Preview

Run the read-only layout preview against any registered project with an active read grant:

```sh
./librarian.sh layout --workspace trial --project demo --profile github --dry-run --json
```

The command writes a private review folder outside the source tree containing:

- `README.md` (suggested GitHub overview)
- `tree-before.txt` and `tree-after.txt`
- `moves.tsv` and `rows.json`
- `references.json`
- `manifest.json`

Nothing in the source project is moved, renamed, or deleted.
