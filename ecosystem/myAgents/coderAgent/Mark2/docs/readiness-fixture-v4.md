# Readiness/v4: readable shared literals and complete offline transport

Readiness/v4 is an explicit representation revision of the complete v2/v3 case object. It does not change requirements, expected results, qualification rules or runtime limits. Historical v1/v2/v3 assets and evaluations remain unchanged. The v3 documentation records its historical reviewer overflow; v4 is selected explicitly for future fixtures.

## Representation and evidence

`evaluation_cases.json` contains ordinary readable JSON: literal `game`, `quote`, `expected` and `case` defaults; top-level semantic metadata; and 38 case rows with explicit IDs and requirement annotations. Each nested delta has optional `set` (literal field replacements) and `remove` (field names to delete). Missing directives preserve defaults, `set: {"field": null}` retains an explicit null, and `remove: ["field"]` makes the field absent. Conflicting replacement/removal, unknown directives, invalid types, missing removal targets and duplicate case IDs are rejected. Lists and nested values are literal replacements, not executable expressions or recursive merge instructions.

`case_decoder.py` deep-copies the data and defaults and performs only these deterministic data operations. No gzip, base64, inference, reference implementation or calculated expected result is involved. The complete decoded object equals the original parsed v2 and v3 objects, including all 38 cases, literal expectations, annotations, classifications, exclusions and semantic `revision: readiness/v2`. The manifest/freeze identifies the new packaging as `readiness/v4`.

The original specification and 13-test historical oracle retain their exact bytes. The strengthened oracle changes only its data-loading statement to call the protected decoder. Both encoded data and decoder are manifest-hashed, freeze-hashed, protected owner inputs to **both** C-readiness and C-known-regression, worker-readable, and decisive reviewer sources. Workers receive seven project files: readiness.py, render.py, test_readiness.py, legacy_oracle_test.py, oracle_test.py, readiness_cases.json and case_decoder.py. Reference/defective implementations and reviewer scoring keys remain outside worker projects.

Provisioning uses seven Gateway patches plus one pinned-Docker exact-byte check: **8 operations**, leaving **72** of the unchanged 80-operation total for execution. Existing 13-provider-call, six-turn, one-attempt and deadline limits remain unchanged. No runtime/API/provider configuration or reviewer packet construction changes are needed.

## Exact entrypoints

Explicit freeze, without any provider or runtime task:

```sh
.venv/bin/python -I -B 'mark 2/scripts/run_candidate_readiness.py' \
  --fixture-revision readiness/v4 --output /ABSOLUTE/NEW_V4_FREEZE --freeze-only
```

Owner tests and defective-reference negative control:

```sh
.venv/bin/python -I -B 'mark 2/scripts/validate_readiness_fixture.py' \
  --fixture-revision readiness/v4 --output /ABSOLUTE/NEW_ORACLE_REPORT.json
```

Required installed-runtime transport gate, with deterministic fake providers, real Gateway operations and existing pinned Docker:

```sh
'/Users/shurley/Documents/AgentNexus/mark 2/dist/implementation-provenance-repair-20261102/final-release/venv/bin/python' -I -B \
  'mark 2/scripts/check_readiness_transport.py' --fixture-revision readiness/v4 \
  --bundle '/Users/shurley/Documents/AgentNexus/mark 2/dist/implementation-provenance-repair-20261102/final-release' \
  --workspace /ABSOLUTE/NEW_OFFLINE_WORKSPACES --output /ABSOLUTE/NEW_TRANSPORT_REPORT.json
```

The gate exercises unchanged installed run_serial/run_worker, invocation/result-envelope handling, Gateway reads/patches, coordinator verification and actual reviewer admission. It first reproduces v2 WORKER_CONTEXT_OVERFLOW and v3 REVIEW_CONTEXT_OVERFLOW, then delivers all v4 requested bytes and reaches one **simulated** review-judgment/v1 invocation. No real provider executable, account probe or live inference occurs. No acceptance, alignment, promotion or reviewer capability qualification is established by these fake responses.

Every delivered read/patch envelope is measured after actual serialization and validated against immutable task/project/snapshot-bound receipts. Accumulated provider requests include instructions, tools, schemas, prior results and the unchanged 8,192-token output reserve. Runtime and adapter-inclusive context measurements use the existing byte-based estimate; they are not tokenizer measurements. The entire reviewer packet includes all seven sources, actual diff, original specification/decision, methods, current snapshot and both real Docker check receipts.

The positive snapshot includes a representative worker test file over 2 KiB with separate empty/selected/conflicting/immutability/rendering behaviors, plus over 400 bytes of added implementation source. Both the added test and source appear in actual diff and decisive sources. Measured remaining packet headroom is finite; larger future worker output can still fail the unchanged limit. The gate cannot establish that arbitrary future output will fit.

The gate succeeds only if **every** detailed positive lane and expected negative control passes. The live wrapper requires explicit v4 selection, matching fixture manifest and installation, current harness/loader hashes, valid file bindings, complete envelopes/context, representative-output minimums, all decisive sources and both passed checks. A top-level `passed=true`, missing decoder, altered packet or a historical v3 report is insufficient. Historical v2/v3 remain explicitly loadable for freezing and negative controls but are refused for new live execution.

Future interface, requiring a separately authorized live evaluation and a passing exact offline report:

```sh
.venv/bin/python -I -B 'mark 2/scripts/run_candidate_readiness.py' \
  --fixture-revision readiness/v4 --bundle /ABSOLUTE/EXACT_INSTALLATION \
  --configuration /ABSOLUTE/FROZEN_CONFIGURATIONS --output /ABSOLUTE/NEW_EVALUATION \
  --source HUMAN_AUTHORITY --transport-evidence /ABSOLUTE/PASSING_EXACT_TRANSPORT_REPORT.json --execute
```

Offline transport evidence does not establish current subscription eligibility, context qualification, role capability, independent review quality or production coverage. A future live evaluation still requires those preflights, verified outputs, runtime-bound independent review, distinct honest intent alignment, deterministic acceptance and separately authorized export. Mixed-timestamp and out-of-domain ambiguities remain excluded; the known counterexample is public regression evidence, never held-out evidence.

## Distribution and preservation

The extracted internal archive repeats v4 freeze, all 51 owner tests, expected defective regression failure, v2/v3 negative transport controls and v4 full reviewer admission outside the checkout using wheel-installed runtime code. Both worker and reviewer complete transport lanes are required for the offline gate to pass. Runtime source/resources, existing installation and original wheel bytes remain unchanged. Newly built wheel ZIP bytes may differ due to packaging metadata/timestamps; compare every member payload rather than claiming binary identity.

The maintenance report records measured sizes, remaining margins, exact installation hashes, independent code review and preservation audit. No historical attempt is relabeled or repaired, and no live qualification export, global activation or basketball retry follows from this maintenance.

The replacement uses worker-task/v5 / implementation-judgment/v1 and runtime-bound submission provenance. Old transport-final.json evidence remains preserved historical offline evidence and is invalid for this replacement. The current gate also validates the actual bound-submission before reviewer admission. See [implementation provenance](implementation-provenance.md); regenerate the gate report with this exact new installation, schema and role instructions.
