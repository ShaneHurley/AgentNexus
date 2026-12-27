"""Local, deterministic, one-run-per-database prototype. Python 3.10+."""
import argparse
import hashlib
import json
import sqlite3
import subprocess
import sys
import time
from contextlib import closing, contextmanager
from pathlib import Path

from routing import PROFILES, choose

GRAPH = {"locate": (), "inventory": (), "edit": ("locate",), "verify": ("edit",)}
GOAL = "Grant free shipping at and above 50 and preserve the threshold."
BASELINE = {"threshold": 50, "comparison": "greater"}
CASES = [(49, False), (50, True), (51, True)]


def encode(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"))


def digest(value):
    return hashlib.sha256(encode(value).encode()).hexdigest()


def verify(policy):
    results = []
    for amount, expected in CASES:
        if policy["comparison"] == "greater":
            actual = amount > policy["threshold"]
        elif policy["comparison"] == "at_least":
            actual = amount >= policy["threshold"]
        else:
            raise ValueError("unknown comparison")
        results.append(actual == expected)
    return results


@contextmanager
def transaction(db, *, create=False):
    mode = "rwc" if create else "rw"
    with closing(sqlite3.connect(Path(db).resolve().as_uri() + "?mode=" + mode,
                                 uri=True, timeout=10)) as conn:
        conn.row_factory = sqlite3.Row
        with conn:
            conn.execute("BEGIN IMMEDIATE")
            yield conn


def start(db, profile, budget, deadline, timeout):
    if timeout <= 0:
        raise ValueError("timeout must be positive")
    plan = choose(profile, budget, deadline)
    checkpoint = {"objective": GOAL, "baseline": BASELINE, "graph": GRAPH,
                  "route_plan": plan, "verifier_sha256": digest(CASES),
                  "baseline_checks": verify(BASELINE)}
    with transaction(db, create=True) as conn:
        # A repeated start fails without mutating an existing run.
        conn.execute("CREATE TABLE run (state TEXT, checkpoint TEXT, expires REAL, synthesis TEXT)")
        conn.execute("CREATE TABLE nodes (name TEXT PRIMARY KEY, state TEXT)")
        conn.execute("CREATE TABLE receipts (node TEXT PRIMARY KEY, body TEXT, sha256 TEXT)")
        conn.execute("CREATE TABLE events (id INTEGER PRIMARY KEY, kind TEXT, node TEXT)")
        conn.execute("INSERT INTO run VALUES ('WAITING', ?, ?, NULL)",
                     (encode(checkpoint), time.time() + timeout))
        for node, deps in GRAPH.items():
            conn.execute("INSERT INTO nodes VALUES (?, ?)", (node, "pending" if deps else "ready"))
        conn.execute("INSERT INTO events(kind) VALUES ('master_checkpointed')")
    return {"master": "exiting", "ready": ["locate", "inventory"]}


def result(conn, node):
    row = conn.execute("SELECT body, sha256 FROM receipts WHERE node=?", (node,)).fetchone()
    value = json.loads(row["body"])
    if digest(value) != row["sha256"]:
        raise ValueError("receipt digest mismatch")
    return value


def work(db, node, notify=True):
    # All fixture effects are bounded, local JSON writes inside this transaction.
    # A production CLI launch must instead occur outside the lock with a durable intent.
    with transaction(db) as conn:
        run = conn.execute("SELECT * FROM run").fetchone()
        row = conn.execute("SELECT state FROM nodes WHERE name=?", (node,)).fetchone()
        if row is None:
            raise ValueError("unknown node")
        previous = conn.execute("SELECT 1 FROM receipts WHERE node=?", (node,)).fetchone()
        if previous:
            return {"duplicate": node}
        if run["state"] != "WAITING" or time.time() >= run["expires"] or row["state"] != "ready":
            raise ValueError("node is not eligible")
        checkpoint = json.loads(run["checkpoint"])
        baseline = checkpoint["baseline"]
        if node == "inventory":
            body = {"original_sha256": digest(baseline), "keys": sorted(baseline)}
        elif node == "locate":
            body = {"field": "comparison", "before": baseline["comparison"]}
        elif node == "edit":
            finding = result(conn, "locate")
            body = {**baseline, finding["field"]: "at_least"}
        elif node == "verify":
            body = {"checks": verify(result(conn, "edit")), "verifier_sha256": digest(CASES)}
        conn.execute("INSERT INTO receipts VALUES (?, ?, ?)", (node, encode(body), digest(body)))
        conn.execute("INSERT INTO events(kind,node) VALUES ('receipt_saved',?)", (node,))
    return advance(db, "callback") if notify else {"saved_without_notification": node}


def advance(db, source="timer"):
    with transaction(db) as conn:
        run = conn.execute("SELECT * FROM run").fetchone()
        if run["state"] != "WAITING":
            return {"state": run["state"]}
        checkpoint = json.loads(run["checkpoint"])
        done = {r[0] for r in conn.execute("SELECT node FROM receipts")}
        for node, deps in checkpoint["graph"].items():
            if node in done:
                conn.execute("UPDATE nodes SET state='done' WHERE name=?", (node,))
            elif done.issuperset(deps):
                conn.execute("UPDATE nodes SET state='ready' WHERE name=?", (node,))
        if done == set(checkpoint["graph"]):
            state = "WAKE_READY"
        elif time.time() >= run["expires"]:
            state = "TIMED_OUT"
        else:
            return {"state": "WAITING"}
        conn.execute("UPDATE run SET state=?", (state,))
        conn.execute("INSERT INTO events(kind,node) VALUES (?,?)", (state.lower(), source))
        return {"state": state}


def resume(db):
    with transaction(db) as conn:
        run = conn.execute("SELECT * FROM run").fetchone()
        if run["synthesis"]:
            return json.loads(run["synthesis"])
        if run["state"] != "WAKE_READY":
            raise ValueError("join is not ready")
        checkpoint = json.loads(run["checkpoint"])
        witness = result(conn, "verify")
        inventory = result(conn, "inventory")
        accepted = (not all(checkpoint["baseline_checks"]) and all(witness["checks"])
                    and witness["verifier_sha256"] == checkpoint["verifier_sha256"]
                    and inventory["original_sha256"] == digest(checkpoint["baseline"])
                    and result(conn, "edit")["threshold"] == checkpoint["baseline"]["threshold"])
        state = "COMPLETE" if accepted else "FAILED"
        summary = {"state": state, "objective": checkpoint["objective"],
                   "baseline_checks": checkpoint["baseline_checks"], "final_checks": witness["checks"],
                   "checkpoint_sha256": digest(checkpoint), "route_plan": checkpoint["route_plan"]}
        conn.execute("UPDATE run SET state=?, synthesis=?", (state, encode(summary)))
        conn.execute("INSERT INTO events(kind) VALUES ('master_resumed')")
        return summary


def status(db):
    with transaction(db) as conn:
        return {"state": conn.execute("SELECT state FROM run").fetchone()[0],
                "nodes": dict(conn.execute("SELECT name,state FROM nodes ORDER BY name")),
                "events": [dict(r) for r in conn.execute("SELECT * FROM events ORDER BY id")]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("db", type=Path)
    commands = parser.add_subparsers(dest="command", required=True)
    init = commands.add_parser("start")
    init.add_argument("--profile", choices=PROFILES, default="AUTO")
    init.add_argument("--budget", type=int, default=10)
    init.add_argument("--deadline", type=int, default=9, help="simulated duration target in ticks")
    init.add_argument("--timeout", type=float, default=120, help="real waiter timeout in seconds")
    worker = commands.add_parser("work")
    worker.add_argument("node", choices=GRAPH)
    worker.add_argument("--drop-notify", action="store_true")
    for name in ("tick", "resume", "status"):
        commands.add_parser(name)
    args = parser.parse_args()
    if args.command == "start":
        response = start(args.db, args.profile, args.budget, args.deadline, args.timeout)
    elif args.command == "work":
        response = work(args.db, args.node, not args.drop_notify)
    else:
        response = {"tick": advance, "resume": resume, "status": status}[args.command](args.db)
    if args.command in ("work", "tick") and response.get("state") == "WAKE_READY":
        # A new process reads the checkpoint. A later tick can retry this handoff.
        child = subprocess.run([sys.executable, __file__, str(args.db), "resume"],
                               check=True, capture_output=True, text=True)
        response["resumed"] = json.loads(child.stdout)["state"]
    print(json.dumps(response, indent=2))


if __name__ == "__main__":
    try:
        main()
    except (ValueError, sqlite3.Error) as exc:
        sys.exit(str(exc))
