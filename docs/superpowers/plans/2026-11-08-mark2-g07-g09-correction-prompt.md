# Worker assignment: correct G09 policy enforcement and G07 readiness

This correction supersedes the G10/G08 assignment until the regressions below are fixed. The existing implementation remains valuable: 28 focused tests pass and the active installation validates. These new reproductions reopen only G09/G07; they do not invalidate or reopen every completed gap.

```text
Use /mark2 and applicable Superpowers debugging, testing, and verification guidance.

Work in /Users/shurley/Documents/AgentNexus; runtime source is mark2test/.
Implement these two corrections before beginning G10/G08. This authorizes repository maintenance and offline verification, not just a plan. One writer, no subagents. Preserve unrelated edits. No live provider calls, global installation, commits, pushes, historical mark 2 edits, or IDE_BRIDGE_ACTIVE override.

Read the root AGENTS.md and these retained audit artifacts:
- docs/superpowers/plans/evidence/2026-11-08-mark2-g07-g09-followup/probe.py
- docs/superpowers/plans/evidence/2026-11-08-mark2-g07-g09-followup/probe-results.json
- docs/superpowers/plans/2026-11-08-mark2-readiness-gap-ledger.md

Audited source and installed runtime hash:
sha256:542306de690a0f37b726bfed54e7db20da2d80fde1e492dbc7c15ae2344a0244
Resources: 111 assets; sha256:a0ba6dd88625efcb8c870d14820649ce9a02213fb900f2dc09bdf3193069a2d7
Installation: mark2test/dist/g07-g09-20261108.
Recheck identity before editing; do not overwrite concurrent work.

1. G09 — enforce project policy before discovery reads; enforce actual discovery limits.

Reproduced:
- Canonical policy.denied() denies Private/parser.py for deny_paths=["private"], but discovery reads and returns that file; preflight also calls its scope READY.
- Malformed policies.json is swallowed and discovery still returns source symbols.
- discover_scope invokes inventory before policy/exclusion checks, hashing file contents before deciding whether access is allowed.
- With 4,100 small Python files and max_files=32, discovery reads all 4,100 and returns 32 while reporting bounded=true. The documented 4,096-file/32 MB scan and 16-candidate hard caps are not implemented; inventory instead uses its broader snapshot limits. max_characters is also unused.

Required corrections:
- Reuse canonical restrictions()/denied() semantics, including Unicode/case handling and normalized path boundaries. Invalid policy must block before source-content access; no permissive exception fallback.
- Filter denied/excluded paths and reject symlink escapes before hashing, reading, or AST parsing. Share the canonical policy decision with preflight. Preserve snapshot semantics elsewhere; give discovery its own bounded traversal if needed.
- Enforce scan file/byte limits while traversing and before content reads, independently of result limits. Enforce the documented hard candidate ceiling and define/implement or remove the unused character-budget API. Return truthful limit/truncation diagnostics and align documentation with the final contract.
- Test instrumented read counts and zero reads of restricted files, malformed policy, case/Unicode aliases, exclusion handling, symlinks, file/byte boundary crossings, and result-cap overrides. A test asserting only len(files) is insufficient.

2. G07 — make readiness consistently block invalid selected execution configuration.

Reproduced:
- A subscription-billed mock route with the wrong configured model reports provider.status=INVALID and a mismatch blocker, yet status=READY and execution_ready=true.
- A newly set-up local project with no routes/provider config reports live_ready=true.
- run resolves routes_file only after preflight; the direct API can inspect different route inputs from the CLI.

Required corrections:
- Resolve and validate supplied route/config inputs before the authoritative preflight, without storing credentials or creating task/dispatch state on failure.
- Determine offline/live requirements from the selected provider/capability, not billing alone: subscription providers can be remote. Preserve legitimate local preparation and fake-provider workflows.
- Invalid required configuration must produce BLOCKED, execution_ready=false, an actionable cause, and zero worker calls. No supplied provider configuration must not imply live readiness or live qualification.
- Test returned status/readiness as well as condition messages; test CLI and direct run with equivalent inline/file-based inputs, invalid models, malformed configurations, and unavailable/unauthorized selected routes. Prove blocking occurs before task creation/dispatch.
- Preserve G02's evidence-only delayed acceptance with exhausted operation budget and the existing saved-state continuation behavior.

Verification and delivery:
- Add failing regressions for the retained reproductions, implement the smallest coherent fixes, then run the focused G07/G09 and G06/G02 tests.
- Run the full offline regression suite on the final frozen source. Regenerate resources through existing scripts as required; never patch hashes manually.
- Build and validate a fresh isolated installation, then rerun decisive CLI/API reproductions outside the checkout with PYTHONPATH cleared. Use disposable projects and fake providers only.
- Keep original evidence immutable; save new corrected probe outputs separately. Report commands, counts, source/build identities, changed files, and remaining limitations. Update the gap ledger and next-worker prompt accurately.
- Stop after these two corrections. Next feature priorities remain G10 (real project tests and baseline attribution), G08 (bounded repair), then G11 (installed daily-use qualification; live calls require separate authorization).
```

Independent verification for this follow-up:

```sh
cd /Users/shurley/Documents/AgentNexus/mark2test
env PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src /Users/shurley/Documents/AgentNexus/.venv/bin/python -m pytest -q -p no:cacheprovider --lane offline --tb=short tests/test_g07_preflight_setup.py tests/test_g09_scope_discovery.py tests/test_g07_g09_integrated_acceptance.py tests/test_g06_g02_acceptance.py
```

Observed: **28 passed in 15.14 seconds**. The worker-reported 910-test full-suite result was not rerun in this follow-up. No runtime source was edited during this audit.
