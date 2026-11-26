# Worker assignment: finish G07 CLI/API validation parity

The previous G09 fixes and five original reproductions now pass against the final source identity. Independent follow-up reran the 35 focused tests: **35 passed in 16.12 seconds**. The active installed launcher validates with runtime `sha256:c73acb36ea16032aeefe3ce53997dd2045c8839392a8150ab16a2ce7f596467d` and resource hash `sha256:f684014e32dfeba2ac4dbe5541bcf3711ddbbda4a5dce8f335381f74f1fc98c1` (111 assets). The worker-reported 917-test suite was not independently rerun in this follow-up.

One remaining G07 defect is reproduced through the actual installed CLI. This is a correction to the existing requirement, not a new feature or another G09 assignment.

```text
Use /mark2 and applicable Superpowers debugging, testing, and verification guidance.
Work in /Users/shurley/Documents/AgentNexus; active runtime is mark2test/.

Finish the remaining G07 public CLI validation defect. Implement and test the correction, not just a plan. One writer, no subagents; preserve unrelated edits. No live provider calls, global installation, historical mark 2 edits, commits, pushes, or IDE_BRIDGE_ACTIVE override.

Read the root AGENTS.md and:
- docs/superpowers/plans/evidence/2026-11-09-mark2-g07-cli-followup/probe.py
- docs/superpowers/plans/evidence/2026-11-09-mark2-g07-cli-followup/probe-results.json

Confirmed failure on source and installed runtime c73acb36...6467d:
- The same subscription mock route/config with mismatched model is BLOCKED by controller.run and creates zero tasks.
- Installed `mark2 run --routes-file ... --provider-configs ... --execution-mode local --json`, outside the checkout with PYTHONPATH removed, returns AWAITING_AUTHORIZATION / WAITING_APPROVAL, exit 0, and creates one task.
- No execution authority was supplied and no provider call was made in this reproduction.

Cause:
cli.py constructs and passes provider_factory whenever routes/config files are supplied. preflight.py treats any provider_factory as READY and skips the route/config model validation in its elif branch. Thus the real CLI follows a different path from the new direct-API tests.

Required correction:
1. Validate explicitly supplied routes/configuration even when a provider factory is present. A factory must not override an INVALID/MISSING configuration condition or imply offline capability. Preserve legitimate injected offline test workers when no config is required by that supported API contract.
2. Keep CLI/API input handling consistent. Invalid selected configuration must block before task creation, authorization, budget reservation, or dispatch; do not rely on a late provider-factory exception. Do not construct/contact a live provider to validate metadata.
3. Add regression coverage for direct API with a factory and the public CLI. Use identical mismatched inputs and assert BLOCKED, a meaningful configuration error, zero created tasks/reservations/invocations, and zero factory/worker calls. Include an authorized invocation to prove it cannot advance into dispatch. Retain a valid-config control and genuine injected-worker coverage.
4. Preserve all G09 corrections and G02 evidence-only delayed acceptance/continuation behavior. Do not reopen or rewrite working discovery.

Verification:
- Show the new regression fails before the correction, then passes.
- Run the existing 35-test focused set plus new regressions, required offline regression suite, and relevant bridge/installation checks on the frozen final source. Generate resources with the existing scripts if needed.
- Build a fresh isolated release and rerun the installed CLI reproduction outside the checkout with PYTHONPATH removed. Test valid and invalid configuration paths; verify exact source/build identities.
- Keep prior evidence immutable and save corrected results separately. Update the ledger and next-worker prompt to record G09 closed, G07 closed only after this public-path gate passes, and G10/G08 as the next feature priorities.
- Report exact commands/counts, changed files, source/build hashes, and remaining limitations. Stop after this bounded correction; no broad roadmap audit.

After this gate passes, the next feature sequence is G10 (real project test execution and baseline failure attribution), G08 (bounded diagnosis/repair), then G11 (representative installed daily-use qualification; live calls need separate authorization).
```
