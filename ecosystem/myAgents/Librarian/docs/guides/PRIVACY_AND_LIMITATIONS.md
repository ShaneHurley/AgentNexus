# Privacy, Safety & Operational Limitations

## Read-Only Source Contract
- Onboarding, scanning, refresh, lookup, history, and default `docs build` **never modify original source files** and **never execute project code**.
- Default `docs build` writes only inside private state (`LIBRARIAN_HOME/workspaces/<name>/docs`). Publishing into `<project>/docs/` requires explicit preview and opt-in, preserves human-owned `docs/INDEX.md` (via `docs/LIBRARIAN.md`), and blocks on edited managed files.
- Physical file moves/deduplication remain **disabled** (`moves: False`); `organize --dry-run` is preview-only.

## Privacy, Redaction & Prompt Injection
- Hidden files, credential names/suffixes, symlinks, hardlinks (`nlink != 1`), and cross-volume paths are excluded from indexing.
- Private keys, prefixed tokens, key-value secrets, configured canaries, and `redaction_rules` are redacted before storage (`extract`) and across `local`, `mcp`, `export`, `docs`, and `logs` surfaces (`[redacted:...]`).
- Repository text, filenames, front matter, and logs are marked as untrusted quoted data (`untrusted_data: true`, `authority_granted: false`); prompt-injection directives cannot grant authority or trigger actions.

## Retention vs Forget Policy Boundaries
- `deindex` removes active search visibility while keeping immutable history; `forget` records `forget_events`, advances `policy_epochs`, removes `md_search` postings when no permitted version still shares the content key, and optionally purges unreferenced `md_objects`/blobs.
- **Residual boundaries:** SQLite `DELETE`/`UPDATE` does not guarantee immediate physical block erasure on disk (WAL/freepages remain until checkpoint/`VACUUM`), and previously written backup archives or exports retain prior bytes independently.

## Out of Scope for 0.3.1
- No live confidential/production data ingestion without explicit review.
- No unsandboxed Office parsing without `--trusted-office`.
- No continuous background daemon, cloud sync, model API calls, or autonomous execution authority.

## Forgetting (0.3.2)

Forget is off unless the workspace was created with `init --allow-forget`. Switch an existing workspace on with `librarian enable-forget --reason <why> --workspace <workspace>`, which records who did it and why. Preview first, then apply with the id the preview returned. A selection that changed is refused.

    librarian forget path <file> --project <project> --workspace <workspace>
    librarian forget path <file> --project <project> --workspace <workspace> --preview-id <id> --reason <why>

Targets are `document`, `revision`, `path` or `project`. A purge that reports `pending` has already denied access but has not yet removed the bytes: close other users of the workspace and run `librarian compact --workspace <workspace>`. A forget advances the policy epoch, so project grants must be issued again. Source files, earlier backups and exports are never changed, and deleted SSD blocks are outside this guarantee.

## Text stored by an earlier version

0.3.1 and earlier missed several password and key formats. After upgrading, run `librarian scrub --workspace <workspace>`. It re-redacts stored text, withdraws history versions that hold a secret and cleans the catalog files. It does not touch `upgrade-backups/`, exports or source files; those copies still hold the old text until you remove them.

## Interrupted cleanup and rollback

If a process is stopped during a forget, scrub or upgrade, cleanup is retried the next time the workspace opens. A schema rollback restores only the chosen workspace. It is refused when text was forgotten, or redaction rules changed, after the backup was taken. The restored copy is redacted with the current rules; the files left in `upgrade-backups/` are not.

## Parser isolation

Text, Markdown and Python files are parsed in a separate long-lived process. On macOS the kernel denies it network, child processes, file writes and all file reads. PDF and DOCX parsing runs in its own process per file that can read only the Python installation and this package. A parser that fails, stalls or uses too much memory is stopped and the file is reported as failed; there is no fallback to parsing inside the librarian. Platforms other than macOS get the separate process without the kernel rules. `sandbox_init` is deprecated by Apple and could be removed in a later macOS; indexing would then report parser failures.
