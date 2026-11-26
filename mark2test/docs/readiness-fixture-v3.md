# Readiness/v3 packaging and offline transport gate

**Worker transport repaired; aggregate reviewer transport remains blocked. Do not start a live evaluation with this fixture.** Compact JSON alone cannot make the complete required reviewer packet fit the unchanged 48,000-byte bound. The new required offline gate fails closed and the live entrypoint refuses its failed evidence.

## Preserved semantics and explicit revision

`readiness/v3` is a packaging revision of the same semantic fixture. Its deterministic case bytes are `json.dumps(parsed_v2, ensure_ascii=False, sort_keys=True, separators=(',', ':')) + '\n'`. The entire parsed object equals v2, including all 38 case identities, literal expected reports, requirement annotations and existing `revision: readiness/v2` metadata. The packaging manifest/freeze identifies v3; the semantic metadata is not rewritten to manufacture a new case set.

All other v3 fixture assets are byte-identical copies of v2. The specification, 13 historical oracle tests, 38 owner cases, corrected reference, defective reference, known-regression classification and documented mixed-timestamp/out-of-domain exclusions are unchanged. v1/v2 files and every historical evaluation/installation remain preserved. No case is held out, omitted or truncated, and no runtime limit/API changed.

Explicit freeze only:

```sh
.venv/bin/python -I -B 'mark 2/scripts/run_candidate_readiness.py' \
  --fixture-revision readiness/v3 --output /ABSOLUTE/NEW_V3_FREEZE --freeze-only
```

The loader verifies raw file hashes, v2/v3 parsed equivalence and original legacy byte hashes. The wrapper still passes an independent whole-freeze digest to the copied runner. Historical v2 remains available explicitly for freeze/negative comparison; it is refused for a new live execution.

## Actual installed-runtime boundary test

Run the gate through the existing exact installed runtime, with a new output/workspace:

```sh
'/Users/shurley/Documents/AgentNexus/mark 2/dist/reviewer-provenance-repair-20261030/final/venv/bin/python' -I -B \
  'mark 2/scripts/check_readiness_transport.py' \
  --bundle '/Users/shurley/Documents/AgentNexus/mark 2/dist/reviewer-provenance-repair-20261030/final' \
  --workspace /ABSOLUTE/NEW_OFFLINE_WORKSPACES --output /ABSOLUTE/NEW_TRANSPORT_REPORT.json
```

This performs **zero live inference**. Only provider responses are deterministic fakes (`simulated=True`). The installed `run_serial`, `run_worker`, `invoke_role`, Gateway, context compiler, handoff validation, Docker verification and review packet builder execute unchanged. No acceptance or qualification export occurs. Disposable offline workspaces are retained with their real receipts and accounting.

The test author first reads its test file, then requests `legacy_oracle_test.py`, `oracle_test.py` and `readiness_cases.json`. v2 reproduces the original overflow after two fake responses; v3 reaches the subsequent provider invocation with all four reads intact. Each result is checked against its immutable receipt, exact source bytes and base/result snapshot bindings. Every later patch-result envelope is measured too. Accumulated next-call context uses the actual supplied packet, schemas, tool declarations, role instructions and unchanged 8,192-token output reserve. Both the existing runtime byte-based estimate and an adapter-inclusive estimate are reported against 40,000; neither is claimed as actual tokenizer usage.

The fake implementer writes the unchanged corrected reference via Gateway and submits worker-result/v2. The coordinator runs both required real pinned-Docker checks before attempting review. The actual final review packet includes all six decisive inputs, actual source/diff, unchanged specification/decision, methods and both check receipts. No required source or annotation is dropped to shrink it.

Measured reference results:

| Boundary | Size / estimate | Limit | Margin |
|---|---:|---:|---:|
| v2 case file | 57,679 bytes | — | — |
| v2 actual case read envelope | 65,249 bytes | 48,000 | **−17,249** |
| v3 case file | 34,620 bytes | — | — |
| v3 actual case read envelope | 39,885 bytes | 48,000 | **8,115** |
| Largest accumulated runtime context estimate, including reserve | 24,342 | 40,000 | **15,658** |
| Largest adapter-inclusive context estimate, including reserve | 24,940 | 40,000 | **15,060** |
| Full required reviewer packet | 60,040 bytes | 48,000 | **−12,040** |

The reviewer snapshot is an optimistic representative: unchanged narrow reference plus only a 227-byte synthetic worker test, with a shorter plan description than a future live run. Its decisive-source collection alone is 48,077 bytes. Larger actual author outputs can add pressure. The failure is captured from the existing runtime exception's actual packet value; the limit is not increased or bypassed and no reviewer invocation follows it.

The gate exits **3** with `passed:false` for this aggregate-review blocker. It must not be presented as full fixture compatibility merely because the worker handoff and both reference checks passed. Future execution requires every worker/context/reviewer measurement to pass, exact fixture/runtime binding and separate live authority. Flipping the report's top-level `passed` flag cannot hide the failing detailed lane.

## Remaining design boundary

Deterministic compact JSON is already minimal for the unchanged parsed case object. Splitting the same inputs into more files does not reduce the review builder's union of check `required_inputs`. The complete packet cannot fit by compacting this file alone. Dropping requirement annotations or required inputs, silently replacing decisive source with references/compressed content, or increasing review limits would exceed this repair's constraints.

A separately scoped decision is needed for how complete review evidence can be represented within existing limits. This maintenance introduces no new runtime API or workaround and does not declare the fixture live-ready.

## Other offline checks and future command form

Owner-oracle validation remains explicit:

```sh
.venv/bin/python -I -B 'mark 2/scripts/validate_readiness_fixture.py' \
  --fixture-revision readiness/v3 --output /ABSOLUTE/NEW_ORACLE_REPORT.json
```

It retains the defective implementation's expected exact-regression failure and verifies all 51 owner tests against the corrected reference. The archive distribution lane repeats freezing, oracle validation and the actual transport probe outside the checkout. Package verification may pass while the **live transport gate remains BLOCKED**; these are different claims.

The future entrypoint is versioned and gate-protected:

```sh
.venv/bin/python -I -B 'mark 2/scripts/run_candidate_readiness.py' \
  --fixture-revision readiness/v3 --bundle /ABSOLUTE/EXACT_INSTALLATION \
  --configuration /ABSOLUTE/FROZEN_CONFIGURATIONS --output /ABSOLUTE/NEW_EVALUATION \
  --source HUMAN_AUTHORITY --transport-evidence /ABSOLUTE/PASSING_EXACT_TRANSPORT_REPORT.json --execute
```

**There is currently no passing v3 report for this complete fixture.** This command is a gated interface description, not authorization or a claim that it can run now. No new live evaluation, reviewer challenge, qualification export, global activation, basketball retry or M2 completion follows from offline evidence. Runtime/resources/wheel payloads remain unchanged; only external fixture/scripts/tests/docs change.
