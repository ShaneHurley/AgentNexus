# Nexus Librarian documentation

[1.0.0 development guide](guides/RELEASE_ONE.md) · [Build and verify both archives](guides/BUNDLING.md)

## Start here

- [Quick Start & CLI/MCP Examples](guides/QUICK_START.md) | onboard, refresh, docs, lookup, history, and stdio MCP
- [Messy-Project Walkthrough (`DEMO.md`)](guides/DEMO.md) | end-to-end disposable demonstration (`scripts/demo.py`)
- [Privacy, Safety & Limitations](guides/PRIVACY_AND_LIMITATIONS.md) | read-only boundaries, redaction, forget limits, and non-goals

## Topics

- **Past releases and upgrades**
  - [Release Notes (0.3.2)](releases/RELEASE_0.3.2.md)
  - [Upgrade & Rollback Guide (0.3.2)](migrations/MIGRATION_0.3.2.md)
  - Earlier: [Release Notes (0.3.1)](releases/RELEASE_0.3.1.md) · [Upgrade Guide (0.3.1)](migrations/MIGRATION_0.3.1.md)
  - Earlier: [Release Notes (0.2.5 / 0.3.0)](releases/RELEASE_0.3.0.md) · [Upgrade Guide (0.3.0)](migrations/MIGRATION_0.3.0.md)
  - Earlier migrations: [0.2.0](migrations/MIGRATION_0.2.0.md) · [0.2.1](migrations/MIGRATION_0.2.1.md) · [0.2.2](migrations/MIGRATION_0.2.2.md) · [0.2.3](migrations/MIGRATION_0.2.3.md) · [0.2.4](migrations/MIGRATION_0.2.4.md)
- **Operator & Agent Reference**
  - [Operator Guide](guides/OPERATOR.md)
  - [Agent / MCP Integration](guides/AGENT_INTEGRATION.md)
  - [Supervised Trial Worksheet](guides/TRIAL.md)

## Keeping one folder tidy

`librarian upkeep` tidies a folder where it is, rather than making a copy. It was written for the layout of one workspace; the rules are a short table at the top of `librarian/upkeep.py`.

```sh
librarian upkeep preview                      # writes a plan and changes nothing else
librarian upkeep apply PLAN --approve ID      # the plan shows its own ID
librarian upkeep undo                         # reverses the last step
```

After an approved apply, the folder has `.librarian/lib` with `refresh`, `toc`, `find "words"`, `get "path#section"` and `context "question" --budget N`.
