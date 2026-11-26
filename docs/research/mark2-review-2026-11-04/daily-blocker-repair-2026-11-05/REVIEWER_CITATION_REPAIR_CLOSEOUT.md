# Mark 2 reviewer citation repair — Candidate-5 maintenance closeout

**Observed:** 2026-11-05T20:08:57.628402-05:00 (America/Detroit).
**Result:** Maintenance and offline verification completed. Candidate-5 is separately installed and offline tested; fresh live qualification remains pending. No new live provider inference, account observation, live acceptance, route promotion or installation upgrade occurred.

## Root cause and repair

Candidate-4's actual reviewer packet instructed the model to inspect its frozen decision and supplied `decision_ref`. The completed judgment cited that exact decision alongside the actual diff, all three supplied sources, and the current passing check receipt. The validator admitted only diff/source/check references, causing `REVIEW_PROVENANCE`. The retained decision was the sole citation outside that old allowlist.

For `review-judgment/v1`, new review packets now publish `required_evidence_refs` (the actual diff) and a deterministic sorted `allowed_evidence_refs` list. Permitted citations are exactly the diff, supplied sources, current check receipt references and supplied frozen decision. A shared helper derives that set from admitted evidence fields both for input guidance and validation. The advertised list is not an authority input: editing it cannot admit unrelated references. The actual diff remains required even when citing the decision. Other packet hashes, nested receipt details/output hashes and invented references remain rejected.

Legacy `code-review/v2` retains its original packet shape, identity/snapshot/plan/independence checks, and diff/source-only citation rule. It gains no decision or check-receipt citations. Its schema bytes remain unchanged. No provenance binder, acceptance rule, provider journal/rejection persistence, accounting, replay gate or candidate-promotion gate was changed. The citation error wording now refers to evidence permitted by the judgment contract.

## Exact changes

| File | Change |
|---|---|
| `mark 2/src/mark2/review.py` | Shared exact citation derivation; explicit v1 packet lists/instructions; add only supplied decision to v1 allowance; mandatory diff and all provenance checks retained |
| `mark 2/src/mark2/resources/roles/code-reviewer.md` | Specify mandatory/permitted citations and excluded structural/nested hashes; distinguish unchanged legacy citations |
| `mark 2/src/mark2/resources/schemas/review-judgment.v1.json` | Describe evidence_refs semantics; schema version and validation constraints unchanged |
| `mark 2/docs/reviewer-provenance.md` | Document new v1 guidance, unchanged legacy rule, and historical rejection immutability |
| `mark 2/tests/test_review_citations.py` | 19 positive/negative regression cases, including exact retained Candidate-4 judgment and final serialized provider-envelope consumer |
| `mark 2/tests/fixtures/candidate4-review-citation.json` | Copy exact retained packet/judgment with origin references; no credentials/account metadata; not a historical task approval |
| `mark 2/tests/test_review_provenance.py` | Extend existing fake reviewer with decision, receipt and advertised-list responses; existing cases preserved |
| `mark 2/src/mark2/resources/runtime-integrity.json` | Regenerated through generate_projections.py for the changed review runtime |
| `mark 2/src/mark2/resources/manifest.json` | Regenerated resource hashes; 106 assets |
| `mark 2/src/mark2_coder.egg-info/SOURCES.txt` | Packaging-generated source listing updated by the wheel builder |

The complete patch is `evidence/audit-final/maintenance.diff` under `/Users/shurley/Documents/AgentNexus/mark 2/dist/reviewer-citation-repair-20261105`. Full before/after file hashes are in `evidence/audit-final/changes.json`; generated packaging metadata is separately identified. All other source/docs/test files are unchanged apart from interpreter cache files, if any, which are outside the runtime/source diff.

| Changed file | Before SHA-256 | After SHA-256 |
|---|---|---|
| `mark 2/docs/reviewer-provenance.md` | `7f5808990610064f6548e7f5b47bef6312c5b1f284db6337e586d8485e85c225` | `19379177b2238345128c793228a27fe7bf6448157b8d4d0e26c91800d71f153b` |
| `mark 2/src/mark2/resources/manifest.json` | `668aea7fc980c69b35dcd7da5387092187c5b1b5e11f534e0b869e4d006ee61b` | `59ebf846f1587dfd3e4d30ce6174abd51f2b133aaf0f8ca689250310a714b3db` |
| `mark 2/src/mark2/resources/roles/code-reviewer.md` | `75a828faeb63bdea921f7cb78ff9eb0a18396e642eeb96191b8b777a267e0a50` | `bc1e0c620074092aa48ca24e326ed3a40e3adf3419fea25a7519202e7b6aa70a` |
| `mark 2/src/mark2/resources/runtime-integrity.json` | `a0e4905ae8335aea1d76521cb27319ee56ba9d7dbc9276c81986082ea9e43355` | `634fa16ac63ba17205767235edc5a6e154588f642153e8c742167f846c54b89a` |
| `mark 2/src/mark2/resources/schemas/review-judgment.v1.json` | `e5b4740e341a2b3c240f9ebeb193889d6b18ba453063db2407074aef87baea08` | `e51a37ea14cdb3110811e1f7f6244e425e71f269a0af2ea60ddb92509509d171` |
| `mark 2/src/mark2/review.py` | `88ae6deb9ad9d0cac52e682b59698bb601545aede1f81112a68e8defc358a49f` | `16e1ef7e6c8cf9233a5656ef8ede455b48c3c433304bf03b66f60f705cd97ef7` |
| `mark 2/src/mark2_coder.egg-info/SOURCES.txt` | `acf795db3a69b639630421f533bbfa1968700b92b82e0c025b3e43914b397763` | `3b01965c2cb03911cb9f0219f61ab7e56135b096ea430d7b7745ccff785065ef` |
| `mark 2/tests/fixtures/candidate4-review-citation.json` | `new file` | `703ba2dbbeb527276a3940617ac00febda7391e6f465e9c59f254372c040acaf` |
| `mark 2/tests/test_review_citations.py` | `new file` | `62945f66db848d8a0d48705f7f852126a13499631c7045e110cd8a74c9fcb1b3` |
| `mark 2/tests/test_review_provenance.py` | `e33847c903e6345b1cad7cffad6ca6dc291bc4577e9f9e419611826805488e60` | `df412993f5a5baa00a50a9c3f23db0c948684ae2c4d3467c15750b74f97be120` |

## Verification results

| Check | Actual result | Exit |
|---|---|---|
| TDD reproduction after test lock isolation | 3 expected failures: retained decision citation rejection, absent explicit citation lists, runtime rejection of decision citation | 1 (expected red) |
| Focused offline citation/provenance/candidate/lifetime suites | 75 passed, 3 lane exclusions | 0 |
| Full offline suite | **687 passed, 39 lane exclusions**, 726 collected; no failures/skips | 0 |
| Relevant Docker candidate/provenance regressions | **3 passed, 43 lane exclusions** | 0 |
| Installed copied citation/provenance/candidate/lifetime suites | **75 passed, 3 lane exclusions**, no warnings | 0 |
| Resource generation/check and schema/resource validation | VALID, 106 assets; no projection drift | 0 |
| Internal wheel/archive build and offline local-wheelhouse installation | PASS; no dependency download | 0 |
| New installed interpreter identity/resource/runtime/citation/pin checks | PASS; package imported from Candidate-5, no `/mark 2/src` on sys.path | 0 |
| Installed readiness/v4 worker/full-reviewer transport, fake providers + real pinned Docker | PASS; v2 WORKER_CONTEXT_OVERFLOW and v3 REVIEW_CONTEXT_OVERFLOW preserved | 0 |
| Final source/install byte comparison and protected-artifact audit | PASS | 0 |

New regression coverage accepts each actual diff/source/receipt/decision category, preserves raw judgment bytes and valid bound review, and accepts the retained Candidate-4 citation set as copied offline input. It rejects missing diff/empty refs, unrelated hashes, plan/snapshot/baseline hashes, nested details/stdout hashes and advertised-list poisoning. Legacy positive source citation and negative decision/receipt citation cases pass. Existing tests continue to reject forged identities, stale source/snapshots/packets/epochs, imported bindings, uncertain or unretained completions, and rejected-review candidate coverage; rejection consumption and same-key replay prohibition remain covered.

The first exploratory regression run revealed missing test dispatch-lock isolation, then the corrected harness reproduced the three intended failures before the repair. The first installed run passed 74 tests and failed one because its temporary copy omitted the historical October 29 route data; the corrected harness copies that data and registers lane markers, then all 75 tests passed. The initial Docker probe was sandbox-denied, and the approved local-daemon probe succeeded. The first preservation audit found no protected changes but halted on the expected packaging-generated SOURCES.txt addition; the final audit explicitly records it and passes. All failed and successful logs remain retained; no runtime/package repair was needed for these harness corrections.

Literal argv, working directory, start/end time, exit code and full output for each verification command are stored in `/Users/shurley/Documents/AgentNexus/mark 2/dist/reviewer-citation-repair-20261105/evidence` as matching `.json`/`.log` files. Evidence scripts retain installation and copied-test paths. The source/installed tests use synthetic subprocesses, and Docker tests use disposable stores; their synthetic acceptance/promotion operations confer no live route qualification.

The installed transport's v4 reviewer packet is **47,933 / 48,000 bytes**, leaving **67 bytes** of headroom. The 40,000 estimated-token ceiling and 8,192 output reserve remain unchanged. This passes the existing representative fixture gate but leaves very little reviewer-packet growth capacity; it is not a claim of arbitrary-task headroom or live reviewer quality.

## Candidate-5 identity

Bundle: `/Users/shurley/Documents/AgentNexus/mark 2/dist/daily-blocker-repair-20261105/candidate-5`. Launcher: `/Users/shurley/Documents/AgentNexus/mark 2/dist/daily-blocker-repair-20261105/candidate-5/venv/bin/mark2`. Built with the existing repository environment; new Python 3.10 venv and declared dependencies installed exclusively from retained local wheels. All installed package source/resource bytes match final maintenance source bytes. No old environment was borrowed or changed.

| Artifact / identity | Exact value |
|---|---|
| Wheel SHA-256 | `6a0f83d856ae0604cc421755dfde47857cbe2da30bd3e3be4d396f784ec7992f` |
| Internal archive SHA-256 | `6838b30c056e5c0f93645241595a9f33cb8ef53077f5a03b8e31768afb88c927` |
| installation.json SHA-256 | `ca841df44fad92fcac810c839c19248577d1ed047107eaa9ba61789e32d2a415` |
| Runtime hash | `sha256:c3a6173807fb49e0644facc5c83c40fd958f85ff752010271dac08232f1053f9` |
| Resource hash | `sha256:2a40832b9ef29a108b85a9e92524ed71ed3905a0f46ba2bb12177324bf64da0f` |
| Provider JSON SHA-256 | `fdedde5f852878969757a408206fbcd16ace372abf5c7068dbb3b8d4ea149988` |

The file-only provider pin/context checks passed for the unchanged provider-low configuration and its existing packaged context case. No fresh quota, account, sign-in, entitlement or model-identity claim was made. Requested configuration remains gpt-6.1-sol / low / subscription, Codex 0.165.0-alpha.1.2, exact executable SHA-256 `50ab38ba21d0d9f8346f32f41848382f15b556190f3c7a07e885a4fb73e379c8`, and the original absolute catalog with SHA-256 `cf8921f5c78b164d2e123228541d0ab74de3edef61bbf35ee8b3661c53fd2a63`. Fresh observations are still required before future live inference.

## Historical evidence and dirty checkout preserved

29547 protected inventory entries (29453 regular file hashes plus symlink/absence records) match for all pre-existing entries. All **29 repository state.sqlite3 databases**, their recorded WAL/SHM companions, retained installed candidates (including Candidate-4), distribution evidence, historical route and all captured `/tmp/mark2-daily*` trees are unchanged. Only the new Candidate-5 tree was added under the existing protected distribution. `protected-before.json` and `audit-final/protected-after.json` retain the inventories.

Candidate-4 task `24b438c5-5e93-4349-9e28-834c5ca5ece9` at `/tmp/mark2-daily-s-live-002` remains **CHECKPOINTED**. Its completed reviewer record remains **REJECTED_RESULT**, without a bound review or operation refund, and with zero acceptance/promotion events. Exact preserved references:

- Rejection: `sha256:b2ecf5a87a96162bb62b6fd6b0e8a1547834166c68e8d6f401777fcf23a5bc72`.
- Raw response envelope: `sha256:2c286b45d5d20c9cd6ef0f8351ab16dc3717cb327e553324ad5f79389758b055`.
- Provider journal: `sha256:59e35074b1227bafafc69250fc97f568b0836993d0149f7d8856ed34b415083b`.
- Raw judgment digest: `sha256:8401afd974c380b88172237e39d12fee088044f55789afe030902bdc52137116`.

The old task/store was accessed only by direct artifact reads and immutable read-only SQLite inspection; no Store initialization, resume, rebind, acceptance, report mutation or promotion was performed against it. It is not repaired retroactively by the new citation rule. Candidate-4's historical four provider invocations and reported usage remain historical; this maintenance made **0 new live invocations**, **0 new account metadata observations**, and spent **$0 additional API cash**. Host-chat usage is outside this runtime audit. No new provider token/credit metrics were emitted, and no live model capability is certified.

The dirty checkout remains in place. No staging, commits, stash, reset, clean, hook edits, IDE_BRIDGE_ACTIVE, AgentNexus task, production binding change or installation upgrade occurred. Existing research reports were preserved; this report is a new file. No global route was installed, and routes.json remains the original empty array. Candidate-5 has no production route or evidence expiry. All S/low/low slices remain pending fresh live qualification; XS/M/L/XL, high risk, medium effort, documenter, test_author and every other untested slice remain unsupported by this maintenance.

## Proposed fresh qualification command — not executed

After separate explicit qualification authority, use the new installed launcher and a new metadata-only fixture. The concrete proposal is retained in:

`/Users/shurley/Documents/AgentNexus/mark 2/dist/reviewer-citation-repair-20261105/evidence/fresh-qualification-proposal.sh`

It requires `QUALIFICATION_AUTHORITY` to contain the actual future instruction and runs these supported commands with Candidate-5, the frozen provider-low.json and route-s.json:

```sh
"$BUNDLE/venv/bin/python" -I -B "$BUNDLE/venv/bin/mark2" candidate-init \
  --project /tmp/mark2-candidate5-context-001 --source "$QUALIFICATION_AUTHORITY"
"$BUNDLE/venv/bin/python" -I -B "$BUNDLE/venv/bin/mark2" qualify-context \
  --project /tmp/mark2-candidate5-context-001 \
  --provider-config "$CONFIG" --route-file "$ROUTE" --source "$QUALIFICATION_AUTHORITY"
```

The proposal script defines the exact BUNDLE/CONFIG/ROUTE paths. The fresh project path was absent during closeout and must still be unused when run. Retain the complete witness; require ordinary_usage_allowed true, eligibility available and every applicable quota window available, explicitly reconciling the historical backend limit. Never infer availability from old timestamps or omitted limiting windows.

A future **live** attempt additionally requires its own explicit live budget/authority, separate fresh S/low/low fixture/task/plan/evaluation, protected oracle baseline failure, refreshed quota immediately before dispatch and promotion only after clean independently reviewed/aligned acceptance. Preserve the prior 8-invocation/80-operation bounds, 20-operation reserve, one attempt/no repair-retry policy, subscription-only billing and zero additional API cash. Do not reuse or promote Candidate-4's failed task. Candidate-5's changed runtime/resource pins require its own qualification. This maintenance neither starts nor authorizes that live attempt.
