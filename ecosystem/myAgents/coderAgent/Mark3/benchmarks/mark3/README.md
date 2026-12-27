# Mark 3 mixed-fix benchmark

Eight original, redistributable small Python applications for the first comparison. Each has a task brief, a deliberately defective starting version, a plausible incomplete fix, a reference fix and behavior checked through its command-line entry point. The restart fixture uses a fresh process for every call and preserves data between calls in a scenario.

## Running a case

From the AgentNexus repository root, run the following calibration with Python 3.9 or newer.

```sh
python3 -B benchmarks/mark3/benchmark.py self-check
```

To give a writer a bug, prepare an empty directory and give the writer that directory and its TASK.md. The grader remains with the evaluator. After the writer returns a candidate, grade exactly that candidate. For example:

```sh
python3 -B benchmarks/mark3/benchmark.py prepare resume-cursor /tmp/mark3-cursor-example
python3 -B benchmarks/mark3/benchmark.py grade resume-cursor /tmp/mark3-cursor-example
```

Grading the unedited baseline must exit 1. Grading a conforming version exits 0. Self-check exits 0 only when every original fails, every intentionally incomplete fix fails and every reference passes. The harness does not call a model. Its subprocess runner is for trusted synthetic examples; evaluate unknown agent-produced code in a separately qualified verifier sandbox. The repository contains the answer key. Give a trial worker only the prepared directory. A worker already exposed to these cases needs a fresh held-out set for promotion.

## Current calibration

Revision 2 adds 43 observations to the 32 in the original review packet. For seed 1207, all eight references passed 75/75 observations and the eight original defects and eight predefined incomplete repairs were each rejected. Three additional wrong candidates that passed revision 1 now fail. For summation, the new cases check cancellation and reordering. Quiet-window checks use an independently enumerated interval. Weighted-average checks include splitting a batch and zero-weight inputs. Five other tasks keep their original small regression sets. These are public development tests. Freeze a separately administered holdout after assigning the writer for a comparative trial. A different public seed exercises more inputs but does not establish independence.

Run `python3 -B benchmarks/mark3/benchmark.py self-check --seed 1207` and `python3 -B -m unittest discover -s benchmarks/mark3 -p test_grader.py -v` from the repository root. Pass `--seed` to `grade` to replay the same observations.

## Historical calibration from the first packet

Entries are observations passed. Each baseline and each incomplete fix fails at least one obligation.

| Case | Original | Incomplete fix | Reference | Distinguishing requirement |
|---|---:|---:|---:|---|
| empty-total | 3/4 | 3/4 | 4/4 | Empty total and preservation of negative totals |
| quoted-csv | 2/4 | 3/4 | 4/4 | Quoting, escaped quote, leading spaces and trailing empty field |
| filter-before-page | 2/3 | 2/3 | 3/3 | Filter before taking offset and limit |
| stable-priority | 2/3 | 2/3 | 3/3 | Priorities and input-order ties both matter |
| quiet-window | 4/6 | 5/6 | 6/6 | Overnight, excluded endpoint and disabled equal-endpoint case |
| resume-cursor | 3/5 | 4/5 | 5/5 | Correct persisted cursor after restart and a zero-size read |
| schema-upgrade | 1/3 | 2/3 | 3/3 | Ordered duplicates, extension fields and existing v2 input |
| weighted-merge | 3/4 | 3/4 | 4/4 | Weighted means, zero count, negatives and fractional output |

All eight reference fixes passed all 32 observations. The eight independent baseline tasks are the units for comparison. The 32 observations are nested within them. For speed–token trials, freeze the case, model, correctness gate and allowed effects. Record the preset, oversight mode, total and cached tokens separately, active operator minutes, elapsed verified time, retries, outcome and missing telemetry. Allocate fresh cases for adaptive-policy qualification. These fixtures calibrate an oracle; select separate multi-file, large, ambiguous and real interrupted tasks for the full-system trial. See the [system design](../../docs/architecture/mark3-revised-vision.md).
