# Mark2 and SimpleIDE live comparison

One Sol coding session per system per problem, December 5, 2026. Both passed 229 of 229 held-out cases. Mark2's implementation runs used 25.6% fewer total provider-reported tokens. Most of that difference was cached input. The difference in uncached input plus output was 6.7%. Subscription quota consumption and dollar cost were unmeasured.

| Problem | Hidden cases per system | Mark2 host seconds | SimpleIDE host seconds | Mark2 total tokens | SimpleIDE total tokens | Mark2 closeout | SimpleIDE closeout |
|---|---:|---:|---:|---:|---:|---|---|
| Easy · group consecutive equal values | 54/54 | 16.62 | 19.45 | 96,476 | 124,560 | Accepted | Accepted by assistant |
| Medium · deduplicate out-of-order events and count per-device sliding windows | 85/85 | 20.95 | 25.08 | 119,833 | 177,153 | Independent review required | Accepted by assistant |
| Hard · maximum-reward interval scheduling with two tie-break rules | 90/90 | 31.35 | 27.98 | 121,052 | 151,770 | Independent review required | Accepted by assistant |

## What each run exercised

The underlying CLI was the installed ChatGPT-authenticated Codex command. The harness used the executable selected by `nexus codex --preview` and its noninteractive `codex exec --json` interface. Model selection was fixed at `gpt-6.2-sol`, medium effort. Mark2 used the standalone Portable Daily Coder in the repository's `mark 2` folder. SimpleIDE used the current checkout's Codex installation and project-local ledger.

The harness supplied the task, scope, public check and per-system setup. Sol implemented the changes. Mark2 received a frozen plan and authorized single-file patch gateway. Its model-originated edits and verification produced native receipts. SimpleIDE received a bound checks-required task, used native edits and ran its public check through its task ledger. Each session could inspect code and run the public check. Both were instructed to use a single implementer. Mark2's built-in provider dispatcher, automatic planning, multi-agent review and the sxMark2 offline pilot were outside this trial.

Each pair started with identical committed source and public-test trees. The first system alternated by problem. The hidden verifier stayed outside the targets, and no recorded host shell command named the grader. Original stubs failed the visible test and all hidden cases. Grading checked return values and input mutation, including 20,000 events in the medium problem and 1,200 compatible jobs in the hard problem. For small hard cases the oracle enumerated valid subsets. All six outputs reproduced their scores in fresh directories with only the submitted file and original visible test.

## Interpretation

- Both produced identical easy implementations. Both hard implementations sorted by start time, found successors by binary search and used suffix dynamic programming to choose by reward, then count, then first selected ID. With unique IDs this last comparison resolves a take/skip tie. Both use O(n log n) time and O(n) auxiliary space for fixed-cost ID comparisons.
- SimpleIDE finished the hard implementation 3.37 seconds faster. Mark2 finished the easy and medium implementations faster. The host totals were 68.92 and 72.51 seconds respectively. These measurements end when the implementation session exits. They exclude fixture setup, external grading and outstanding reviews.
- Mark2 reported 335,334 input tokens, including 294,016 cached, and 2,027 output tokens. SimpleIDE reported 451,421 input tokens, including 407,040 cached, and 2,062 output tokens. No subscription-window or billing telemetry accompanied the trials. Cached tokens are included once in totals.
- Mark2's small task earned local unisolated acceptance. The medium and large task plans require a separately proven independent reviewer. The single-implementer protocol left those two tasks open. SimpleIDE recorded assistant-attributed closure on all three. These outcomes apply different acceptance rules.
- The SimpleIDE pack showed pre-existing untracked installation files and lacked a captured request record in these generated fixtures. The task ledger and host prompt supplied the objective. The pack instructions and short Mark2 gateway helper also differ in overhead. Difficulty, cache state, order, and model variation limit the conclusion from one task at each level.
- The original benchmark runner read the wrong Mark2 field during closeout. Closeout was replayed from saved native receipts with the corrected original-request hash. No inference was repeated. Host timings and CLI usage come from the original six runs.

## Evidence and reproduction

[Results, submitted solutions, model usage and receipt references](results.json) · [Frozen problems and verifier](problems.py) · [Benchmark runner](run.py) · [Mark2 setup and gateway helper](mark_support.py)

To run a new six-session live comparison from the AgentNexus root, use the repository virtual environment and a new temporary directory. This consumes subscription usage.

```sh
run_dir=$(mktemp -d)
.venv/bin/python -B sxMark2/comparison/run.py "$run_dir"
```

Each trial writes its Codex event stream, invocation, repository, native ledger and result under that directory. The saved results file also identifies the original local evidence directory. The tested systems were installed only in temporary fixtures.
