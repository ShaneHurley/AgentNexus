"""Original Mark 3 coding fixtures. Keep this catalog outside candidate workspaces."""
from dataclasses import dataclass
from random import Random
from textwrap import dedent


@dataclass(frozen=True)
class Case:
    slug: str
    brief: str
    source: str
    before: str
    after: str
    near_miss: str
    # Each scenario is a sequence of calls sharing a data directory across fresh processes.
    scenarios: tuple


def calls(*pairs):
    return tuple((pair,) for pair in pairs)


CASES = (
    Case(
        "empty-total",
        "The JSON summary reports no total for an empty list. Return zero and preserve negative totals.",
        "def run(values):\n    return sum(values) if values else None\n",
        "sum(values) if values else None", "sum(values)", "max(0, sum(values))",
        calls(([], 0), ([1, 2], 3), ([-9, 2], -7), ([0], 0)),
    ),
    Case(
        "quoted-csv",
        "Parse one CSV record. Quoted commas and escaped quotes are data. Preserve leading spaces and trailing empty fields.",
        "import csv\n\ndef run(line):\n    return line.split(',')\n",
        "line.split(',')", "next(csv.reader([line]))", "next(csv.reader([line], skipinitialspace=True))",
        calls(('x,"a,b",', ["x", "a,b", ""]), ('"a""b",z', ['a"b', "z"]), ("x, y", ["x", " y"]), ("x", ["x"])),
    ),
    Case(
        "filter-before-page",
        "Return the requested page of active records in input order. Offset counts active records; zero limit yields an empty list.",
        dedent("""\
            def run(q):
                rows, offset, limit = q["rows"], q["offset"], q["limit"]
                return [name for name, active in rows[offset:offset + limit] if active]
        """),
        "[name for name, active in rows[offset:offset + limit] if active]",
        "[name for name, active in rows if active][offset:offset + limit]",
        "[name for name, active in rows if active][:limit]",
        calls(({"rows": [["z", False], ["a", True], ["b", True]], "offset": 0, "limit": 2}, ["a", "b"]),
              ({"rows": [["a", True], ["b", True]], "offset": 1, "limit": 1}, ["b"]),
              ({"rows": [["a", True]], "offset": 0, "limit": 0}, [])),
    ),
    Case(
        "stable-priority",
        "Dispatch names in descending priority. Preserve submission order for ties, even when timestamps match.",
        dedent("""\
            def run(jobs):
                ranked = sorted(jobs, key=lambda job: (-job["priority"], job["name"]))
                return [job["name"] for job in ranked]
        """),
        '(-job["priority"], job["name"])', '-job["priority"]', '0',
        calls(([{"name": "z", "priority": 2}, {"name": "a", "priority": 2}], ["z", "a"]),
              ([{"name": "old", "priority": 1}, {"name": "new", "priority": 3}], ["new", "old"]),
              ([], [])),
    ),
    Case(
        "quiet-window",
        "Given whole local hours 0–23, treat quiet hours as [start,end), including overnight windows. Equal endpoints disable quiet hours.",
        "def run(q):\n    start, end, hour = q\n    return start <= hour < end\n",
        "return start <= hour < end",
        "return start <= hour < end if start <= end else hour >= start or hour < end",
        "return start <= hour < end if start < end else hour >= start or hour < end",
        calls(([23, 7, 0], True), ([23, 7, 23], True), ([23, 7, 7], False),
              ([9, 17, 9], True), ([9, 17, 17], False), ([6, 6, 11], False)),
    ),
    Case(
        "resume-cursor",
        "The reader repeats a delivered row after a process restart. Persist the next unread offset. A zero-size read consumes nothing.",
        dedent("""\
            import pathlib

            def run(q):
                state = pathlib.Path("offset")
                start = int(state.read_text()) if state.exists() else 0
                page = q["rows"][start:start + q["size"]]
                state.write_text(str(max(0, start + len(page) - 1)))
                return page
        """),
        "max(0, start + len(page) - 1)", "start + len(page)", "start + max(1, len(page))",
        ((({"rows": ["a", "b", "c"], "size": 2}, ["a", "b"]),
          ({"rows": ["a", "b", "c"], "size": 1}, ["c"]),
          ({"rows": ["a", "b", "c"], "size": 2}, [])),
         (({"rows": ["x", "y"], "size": 0}, []),
          ({"rows": ["x", "y"], "size": 1}, ["x"]))),
    ),
    Case(
        "schema-upgrade",
        "Upgrade v1 tasks (a list of names) into v2 items preserving order and duplicates. Preserve extension fields and already-upgraded v2 documents exactly.",
        dedent("""\
            def run(doc):
                if doc.get("v") == 2:
                    return doc
                items = [{"name": name} for name in sorted(set(doc["tasks"]))]
                return {**{k: v for k, v in doc.items() if k != "tasks"}, "v": 2, "items": items}
        """),
        'sorted(set(doc["tasks"]))', 'doc["tasks"]', 'dict.fromkeys(doc["tasks"])',
        calls(({"v": 1, "tasks": ["z", "a"], "tag": 8},
               {"v": 2, "items": [{"name": "z"}, {"name": "a"}], "tag": 8}),
              ({"v": 1, "tasks": ["x", "x"]}, {"v": 2, "items": [{"name": "x"}, {"name": "x"}]}),
              ({"v": 2, "items": [{"name": "x", "custom": 5}], "tag": 8},
               {"v": 2, "items": [{"name": "x", "custom": 5}], "tag": 8})),
    ),
    Case(
        "weighted-merge",
        "Combine nonnegative-count batches into their sample-weighted mean. Empty batches have no weight, and no samples returns null. Preserve numeric precision.",
        dedent("""\
            def run(batches):
                used = [(count, mean) for count, mean in batches if count]
                if not used:
                    return None
                return sum(mean for count, mean in used) / len(used)
        """),
        "sum(mean for count, mean in used) / len(used)",
        "sum(count * mean for count, mean in used) / sum(count for count, mean in used)",
        "round(sum(count * mean for count, mean in used) / sum(count for count, mean in used))",
        calls(([[1, 0], [3, 8]], 6), ([[1, 1], [1, 2]], 1.5), ([[0, 99]], None),
              ([[0, 100], [2, -1]], -1)),
    ),
)

def additional_scenarios(slug, seed):
    """Independent, replayable behavior checks for the three challenged contracts."""
    rng = Random(seed)
    if slug == "empty-total":
        pairs = [([4, 5], 9)]
        for _ in range(4):
            left, right = rng.sample(range(2, 100), 2)
            pairs.extend([([left, right], left + right), ([right, left], left + right),
                          ([left, right, -left], right)])
        return calls(*pairs)
    if slug == "quiet-window":
        pairs = [([23, 7, 1], True)]
        for _ in range(4):
            start = rng.randrange(24)
            length = rng.randrange(1, 24)
            end = (start + length) % 24
            quiet = {(start + offset) % 24 for offset in range(length)}
            for hour in (start, (start + 1) % 24, end, (start - 1) % 24):
                pairs.append(([start, end, hour], hour in quiet))
        return calls(*pairs)
    if slug == "weighted-merge":
        pairs = [([[2, 4]], 4)]
        for _ in range(4):
            count = rng.randrange(2, 20)
            mean = rng.randrange(-25, 26)
            pairs.extend([([[count, mean]], mean),
                          ([[1, mean], [count - 1, mean], [0, mean + 20]], mean),
                          ([[count, mean], [count, mean + 1]], mean + 0.5)])
        return calls(*pairs)
    return ()
