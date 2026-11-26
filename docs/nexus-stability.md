# Nexus execution stabilization

Nexus repository maintenance uses Codex's ordinary owner-authorized file access.
Engineering missions use the bridge and PolicyGateway, with approval bound to the
reviewed plan hash. Do not export IDE_BRIDGE_ACTIVE manually or alter hook identity.
The repository retains SubagentStart context and Stop auditing. Hook inventory
reports on-disk sources; it cannot certify the running session's loaded hooks.

## Before dispatch

Run from /Users/shurley/Documents/AgentNexus:

```sh
./.venv/bin/ide-bridge doctor --no-budget-limit --profile XS
```

This previews the explicit Codex subscription override used by the smoke test.
The default command, without --no-budget-limit, previews bounded execution.
Neither command performs model inference. Read the effective route, budget mode,
worker readiness, and blockers. Historical warnings do not themselves prevent an
independent run; unresolved reservations remain visible and reserved.

Doctor accepts --run with an actual saved ID to inspect resume eligibility.
Approval is a normal gate, and completed runs cannot resume. Source or workflow
changes require a replacement run; never rewrite historical hashes.

## Verification contract, gate version 2

New plans may keep verification_commands as argv arrays or use objects containing
argv, optional exact stdout, and optional files entries with path and UTF-8 content.
Every approved command needs a successful durable test_executor receipt for the
same run and plan, captured after the latest write, using the current worker
snapshot and pinned image. Exact output expectations fail if output was truncated.
The latest matching execution is authoritative; unrelated or historical success
cannot substitute. Repository inventory and write receipts establish changed scope.
A blocked implementer requires a review resolution naming saved evidence receipts.

All execution/review roles receive the complete plan up to 24,000 serialized
characters. Larger plans must be split before inference. Compacted results retain
receipt references. Cross-role receipt access requires a runtime-issued hash-bound
grant and filesystem.read permission; it does not grant command execution.
Tool-round, repair, transport, and provider account limits remain separate from
Nexus's optional task-token override. Subscription dollar cost is unknown unless
independently reported. Requested model identity is labeled separately from
provider-confirmed identity.

## Spend ceilings (D1, set 2026-11-25)

- Per mission: 120,000 tokens. A mission that would exceed it stops and asks; it is not raised by the run itself.
- Unattended, per calendar month: 1,000,000 tokens across all unattended Nexus runs.
  Unattended acceptance remains off (D13) until a protected evaluator is demonstrated,
  so this ceiling bounds spend only; it does not authorize unattended acceptance.
- Ceilings are in tokens. Subscription dollar cost stays unknown unless independently reported.
- Nexus live runs stay frozen until 7 Dec 2026 regardless of these ceilings.

## Historical provider uncertainty

```sh
./.venv/bin/ide-bridge daily-coder recover df8a26cc-9451-46f7-836e-f47147489033 --kind provider-call --supervisor-dir /Users/shurley/Documents/AgentNexus/.agentnexus
```

The saved failure has unknown remote acceptance. Its 80,000-token reservation
cannot be released without verified rejection or completion and usage evidence.
This inspector deliberately refuses commit. Do not use historical-read recovery
or manually edit SQLite to close an unknown provider call.

## Release verification and rollback

Run shared-core, bridge, and Daily Coder pytest suites; the Daily Coder unittest
suite; daily-coder validate; and git diff --check. The Docker integration lane must
pass; an unavailable daemon is a failure. Include approval denial, exact command
binding, scope checks, saved-result expansion, and interrupted-write replay.

The maintenance checkpoint under .agentnexus/maintenance-checkpoints contains a
scoped patch, file hashes, and test evidence. It excludes unrelated browser and
research changes. Restore that checkpoint only after comparing its manifest with
current files. To remove the whole accumulated maintenance patch, first run
`git apply --reverse --check` against its patch and review the resulting scope;
apply the reverse only when that complete rollback is intended. Preserve the
checkpoint and current local changes first. Never use git reset --hard, discard
unrelated changes, delete run evidence, or change historical acceptance records.
Existing pre-version-2 acceptance records retain gate version 1 semantics.

Database schema 8 adds receipt grants. Preserve its automatic pre-v8 backup and all
new evidence. A code rollback to a schema-7 runtime cannot open the schema-8 live
database. Use a compatible runtime or a separate read-only historical copy; never
replace the live database with an older backup to make diagnostics appear healthy.

## Latest live validation

Run f70a82fd-ecb2-40f3-91fc-103b3ddec418 failed before any write. The implementer
was denied planner receipts referenced in the approved plan, repeatedly retrieved
compacted evidence, and reached the repetition guard. Its 133,849 reported tokens
are settled; no new Hello World file was created. The failed run and approval stay
intact. Subsequent repairs grant approved-plan read references, keep small complete
receipts inline, and supply actual denial/approval evidence to diagnosis. These
handoff corrections are deterministically tested and remain unverified by another
live mission. A fresh run and fresh plan approval are required for later live proof;
there is no automatic retry or permission broadening.
