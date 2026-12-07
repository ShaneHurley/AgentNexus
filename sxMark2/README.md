# sxMark2

Start with the [implementation plan](PLAN.md). The first production deliverable is a verified Daily Coder job that can finish after its master process exits. This folder includes an executable local reference for that handoff and a [saved run](pilot-result.json).

## Run the pilot

From the AgentNexus checkout, with Python 3.10 or later:

```sh
python3 sxMark2/demo.py
python3 -m unittest discover -s sxMark2 -v
```

The demo creates a temporary SQLite database. One process saves the objective and exits. Independent Python workers locate and correct a free-shipping rule at its boundary of 50. An inventory worker can finish later. The verifier checks 49, 50 and 51 against frozen expectations. The demo suppresses the final worker notification and invokes a recovery tick. The tick starts a fresh coordinator process, which reads the checkpoint, checks the receipts and records the verdict. The fixture workers are deterministic. No credentials, model calls, network access or package installation are needed.

## Inspect the normal callback

Run from the repository root. The directory created by this example holds the database for inspection.

```sh
run_dir=$(mktemp -d)
db="$run_dir/run.sqlite"
python3 sxMark2/pilot.py "$db" start --profile AUTO --budget 10 --deadline 9
python3 sxMark2/pilot.py "$db" work locate
python3 sxMark2/pilot.py "$db" work edit
python3 sxMark2/pilot.py "$db" work inventory
python3 sxMark2/pilot.py "$db" work verify
python3 sxMark2/pilot.py "$db" status
```

The last worker starts the coordinator automatically. To exercise recovery in a fresh database, append `--drop-notify` to the last worker command, then run `python3 sxMark2/pilot.py "$db" tick`. A real waiter timeout defaults to 120 seconds. The `--deadline` option is a simulated routing target measured in ticks. The demo invokes the timer handler explicitly. Production needs a supervised watcher to schedule it.

## What the run established

| Observation | Recorded result |
|---|---|
| Boundary verification | Original checks passed, failed, passed. All three passed after the fixture edit. |
| Dependency scheduling | Verification became eligible while inventory was still outstanding. |
| Missed callback | A recovery tick found the committed receipt, woke a new process and completed the run. |
| Repeated completion | Four receipts, one ready-to-resume transition and one committed synthesis. |
| Routing | At a budget of 10 fixture units and a target of 9 ticks, AUTO spent 7 predicted units to meet the target. Only the edit moved to the quick route. |

The [regression tests](test_pilot.py) also exercise normal callback wakeup, competing workers and resumers, timeout, premature execution, a corrupted receipt, an incorrect edit and an insufficient budget. The [reference solver](routing.py) uses synthetic prices and durations. A verified fixture result establishes control flow. Real coding quality, provider latency, cache reuse and subscription savings require the paired experiment in the plan.
