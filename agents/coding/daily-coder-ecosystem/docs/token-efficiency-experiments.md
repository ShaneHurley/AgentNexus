# Token-efficiency experiments (Daily Coder)

Feature flags for this package live under `config/`. Full cross-repo guide:

**[docs/ide-agents/token-efficiency-experiments.md](../../docs/ide-agents/token-efficiency-experiments.md)**

Quick reference:

| Flag / field | File | Default |
|--------------|------|---------|
| `documentation_curator_after_document` | `config/token_experiments.json` | `false` |
| `early_stop_min_cards` | `config/budgets.json` (per profile; **M** pins `2`) | `2` if omitted |

## Small approved file creates

For a disposable live CSV trial, pass `--exact-create` to `ide-bridge daily-coder run` with `--live`, `--supervisor-dir` and an explicit `--limit-tokens`. Review the emitted plan and approve its exact hash before resuming. The option is pinned to the run. It applies to profile S when the approved plan names one literal create, its full content, a matching one-file allowlist, verification commands and no unresolved questions. Other plans use their ordinary route.

The compact route uses the existing write gateway, isolated test executor, independent code review, alignment and final acceptance checks. Its write receipt includes the approved plan identity. A matching replay uses that receipt. An intervening edit requires a fresh review. Git observations cover staged, unstaged and nonignored untracked changes. Ignored paths have no general inventory coverage. The runtime checks explicit plan targets separately.

Inline Python verification is compiled during live plan validation inside the configured worker. A successful syntax check still needs a successful post-write behavioral check. Per-call `provider_admission` artifacts record input character counts by component, estimated adapter overhead, configured output allowance and requested tokens. Compare them with the `provider_usage` artifact for the same operation key. A denied token reservation records the remaining capacity at the transaction boundary. Earlier runs can lack these fields.
