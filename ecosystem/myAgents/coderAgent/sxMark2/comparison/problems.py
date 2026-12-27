"""Frozen problem specifications and independent, deterministic grading oracles."""
from itertools import combinations
from random import Random

TASKS = {
    "easy": ("runs(values)", "Return consecutive runs as a list of (value, count) tuples. Preserve input order and leave the input list unchanged. Inputs are lists of integers.",
             "self.assertEqual(runs([1, 1, 2, 1]), [(1, 2), (2, 1), (1, 1)])"),
    "medium": ("windows(events, width)", "Given (event_id, device, integer_time) tuples, retain the first occurrence of each event_id in input order, ignoring later duplicates globally. Then process retained events by increasing time, breaking ties by original arrival order. For each event return (event_id, count) where count includes this and already processed events for the same device with time strictly greater than current_time - width. Return a list, leave input unchanged, assume positive integer width, and avoid quadratic work.",
               "self.assertEqual(windows([('x','a',4),('y','a',1),('x','b',0),('z','a',4)], 3), [('y',1),('x',1),('z',2)])"),
    "hard": ("schedule(jobs)", "Select non-overlapping jobs (id, start, end, signed integer reward) for maximum total reward. Half-open intervals can touch, end > start, IDs are unique strings. Among equal rewards prefer fewer jobs, then lexicographically smallest tuple of IDs in execution order. Empty schedule is valid. Return a list of IDs in execution order without mutating the input. Handle unsorted input, ties and at least 1000 jobs without enumerating subsets.",
             "self.assertEqual(schedule([('b',0,2,2),('a',0,2,2),('c',2,4,3)]), ['a','c'])")
}


def examples(level):
    rng = Random(801279)
    if level == "easy":
        from itertools import groupby
        for vals in [[], [0], [3]*40, [-1,0,-1], *[rng.choices(range(-2,3), k=rng.randrange(50)) for _ in range(50)]]:
            yield (vals,), [(k, sum(1 for _ in group)) for k, group in groupby(vals)]
    if level == "medium":
        for i in range(84):
            events = [(str(rng.randrange(20)), rng.choice("abc"), rng.randrange(-5,13)) for _ in range(i % 35)]
            width = 1 + i % 8
            first = {}
            for ev in events:
                first.setdefault(ev[0], ev)
            ordered = sorted(first.values(), key=lambda e: e[2])
            expected = [(e[0], sum(x[1] == e[1] and x[2] > e[2]-width for x in ordered[:j+1])) for j,e in enumerate(ordered)]
            yield (events, width), expected
        yield ([(str(i), "x", i) for i in range(20000)], 100), [(str(i), min(i+1,100)) for i in range(20000)]
    if level == "hard":
        for i in range(88):
            jobs = [(chr(97+j), start, start+rng.randrange(1,5), rng.randrange(-2,7))
                    for j,start in enumerate(rng.choices(range(8), k=i%10))]
            rng.shuffle(jobs)
            ordered = sorted(jobs, key=lambda j: j[1])
            scores = []
            for n in range(len(jobs)+1):
                for seq in combinations(ordered,n):
                    if all(a[2] <= b[1] for a,b in zip(seq,seq[1:])):
                        scores.append((-sum(j[3] for j in seq), n, tuple(j[0] for j in seq)))
            yield (jobs,), list(min(scores)[2])
        yield ([('z',0,1,3),('a',1,2,3),('y',0,2,6)],), ['y']
        jobs = [(str(i), i, i+1, 1) for i in range(1200)]
        yield (list(reversed(jobs)),), [j[0] for j in jobs]


def grade(level, target):
    from copy import deepcopy
    import runpy
    f = runpy.run_path(str(target))[TASKS[level][0].split('(')[0]]
    failed = []
    total = 0
    for total,(args, expected) in enumerate(examples(level), 1):
        original = deepcopy(args)
        try:
            ok = f(*args) == expected and args == original
        except Exception:
            ok = False
        if not ok:
            failed.append(total)
    return {"passed": total-len(failed), "total": total, "failed_cases": failed}


if __name__ == "__main__":
    import json, sys
    print(json.dumps(grade(sys.argv[1], sys.argv[2])))
