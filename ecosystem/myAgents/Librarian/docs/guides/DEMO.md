# Messy-Project Walkthrough (`scripts/demo.py`)

`scripts/demo.py` creates a disposable, multi-component messy project in `/private/tmp`, runs the full `0.3.1` recovery lifecycle against an isolated `LIBRARIAN_HOME`, and verifies that every original source path and SHA-256 digest stays untouched.

## What the Demonstration Exercises
1. **Onboard & Preview (`onboard`):** Discovers project boundaries without executing project code, keeping `README.md`, `src/`, `tests/`, and `components/` in one project.
2. **Documentation & Operator Discovery (`docs_publish`):** Builds the private single `docs/` tree (`INDEX.md`, `project/overview.md`, `decisions/INDEX.md`, `verification/status.md`, `continuity/handoff.md`, `review/INDEX.md`, `history/INDEX.md`).
3. **Lookup & Disambiguation (`search.lookup`):**
   - Finds project purpose, primary candidate, approved decision, failing test blocker, and reusable symbol (`calculateUserScore`).
   - Flags an ambiguous/obsolete copy (`requires_review`) without promoting it as approved.
   - Abstains honestly on an unanswerable query (`no_matching_evidence`).
4. **Refresh & Lossless Markdown History (`scan.refresh`, `history`):** Edits a Markdown note, refreshes incrementally, searches removed historical text, diffs versions, exports exact original bytes to a fresh path, and runs `verify_history`.
5. **Backup & Clean-Root Restore (`backup.backup`, `backup.restore`):** Backs up catalog + history + policy, restores into a clean `LIBRARIAN_HOME` and copied root, and repeats lookups.

Run:

```sh
.venv/bin/python scripts/demo.py
```
