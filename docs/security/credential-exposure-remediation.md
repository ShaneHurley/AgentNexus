# Credential exposure remediation checklist

This checklist records the response for the credential-like value found in historical request material. The value is intentionally omitted. Its validity has not been tested.

- [ ] Credential owner identifies the provider/account without copying the value into an issue, log, or chat.
- [ ] Owner revokes or rotates the credential through the provider's trusted account interface.
- [ ] Owner confirms revocation and checks recent provider activity for unexpected use.
- [ ] Search current files, Git history, generated artifacts, and backups using redacted findings only; do not print matches.
- [ ] Replace retained examples with an environment-variable or secret-store reference.
- [ ] Record completion date and credential category here without recording the secret or a reversible fingerprint.
- [ ] Decide separately whether any history rewrite is needed; do not rewrite Git history as part of this checklist.

Status: provider identified 2026-11-25. Owner decision (Shane, 2026-11-25): this is a testing-only key, not shared, so revocation is deferred. The owner accepts the risk. The push hold still applies, and the key must be revoked or rotated before any publication.

## Findings, 2026-11-25 (redacted scan; the value was not printed, copied or hashed)

- Category: OpenRouter API key (`sk-or-v1-` prefix, 73 characters).
- Present now in the working tree. All of these files are gitignored and untracked:
  - `ORIGINAL_REQUEST.md` line 77 (the request text that gave the key to agents)
  - `.agents/teamwork/ORIGINAL_REQUEST.md`
  - `.agents/teamwork/orchestrator_5/plan.md`
  - `agents/coding/daily-coder-ecosystem/.daily-coder/secrets.json` (field `OPENROUTER_API_KEY.value`)
- Present in git history only in local commits `85bf938` and `c37dce1`. Those are reachable from these refs:
  - `refs/archive/2026-10-12/codex/recovery-baseline-local`
  - `refs/codex/snapshots/3ab79a04…`
  - `refs/codex/snapshots/91ef0585…`
  - `refs/backup/pre-secret-cleanup-db25eb9b331c`
- Not present in HEAD (`d52f433`), in `refs/backup/20261125-165957`, or in any `refs/remotes/origin/*` ref as last fetched.
- Because the request text was sent to model agents, treat the key as exposed whatever git shows. Revocation is required.
- Not yet scanned for this key: `~/Documents/AgentNexus-evidence` and other backups.
- The T0 scan reported 357 pattern hits. None of the hits in current files is a real key: they are test fixtures, low-entropy placeholders, scanner patterns or code identifiers.
