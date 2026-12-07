import sqlite3
import json
import subprocess
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

import pilot
from demo import demonstrate
from routing import choose


class PilotTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.db = Path(directory.name) / "run.db"
        pilot.start(self.db, "AUTO", 10, 9, 120)

    def test_subprocess_restart_and_missed_callback(self):
        self.assertEqual(demonstrate()["final"]["final_checks"], [True] * 3)

    def test_last_worker_wakes_new_master_process(self):
        for node in ("inventory", "locate", "edit"):
            pilot.work(self.db, node)
        cli = [sys.executable, str(Path(pilot.__file__)), str(self.db), "work", "verify"]
        callback = json.loads(subprocess.check_output(cli, text=True))
        self.assertEqual(callback, {"state": "WAKE_READY", "resumed": "COMPLETE"})
        wake = next(e for e in pilot.status(self.db)["events"] if e["kind"] == "wake_ready")
        self.assertEqual(wake["node"], "callback")

    def test_join_and_dependency_checks(self):
        with self.assertRaisesRegex(ValueError, "not eligible"):
            pilot.work(self.db, "edit")
        with self.assertRaisesRegex(ValueError, "not ready"):
            pilot.resume(self.db)
        with self.assertRaises(sqlite3.OperationalError):
            pilot.start(self.db, "FAST", 20, 6, 10)
        self.assertEqual(pilot.status(self.db)["nodes"]["edit"], "pending")

    def test_racing_workers_and_resumers(self):
        with ThreadPoolExecutor(max_workers=4) as pool:
            list(pool.map(lambda n: pilot.work(self.db, n), ["locate", "inventory"] * 2))
            pilot.work(self.db, "edit")
            list(pool.map(lambda _: pilot.work(self.db, "verify"), range(4)))
            summaries = list(pool.map(lambda _: pilot.resume(self.db), range(4)))
        self.assertEqual(len({s["checkpoint_sha256"] for s in summaries}), 1)
        kinds = [e["kind"] for e in pilot.status(self.db)["events"]]
        self.assertEqual(kinds.count("wake_ready"), 1)
        self.assertEqual(kinds.count("master_resumed"), 1)
        self.assertEqual(kinds.count("receipt_saved"), 4)

    def test_timeout_is_terminal(self):
        with patch("pilot.time.time", return_value=10**12):
            self.assertEqual(pilot.advance(self.db)["state"], "TIMED_OUT")
        with self.assertRaises(ValueError):
            pilot.work(self.db, "locate")
        with self.assertRaises(ValueError):
            pilot.resume(self.db)

    def test_bad_patch_fails_verifier(self):
        pilot.work(self.db, "locate")
        pilot.work(self.db, "edit")
        # Fault injection represents a worker returning a well-formed, incorrect edit.
        with pilot.transaction(self.db) as conn:
            conn.execute("UPDATE receipts SET body=?, sha256=? WHERE node='edit'",
                         (pilot.encode(pilot.BASELINE), pilot.digest(pilot.BASELINE)))
        pilot.work(self.db, "inventory")
        pilot.work(self.db, "verify")
        self.assertEqual(pilot.resume(self.db)["state"], "FAILED")

    def test_corrupt_receipt_stops_dependent_work(self):
        pilot.work(self.db, "locate")
        with pilot.transaction(self.db) as conn:
            conn.execute("UPDATE receipts SET body='{}' WHERE node='locate'")
        with self.assertRaisesRegex(ValueError, "digest mismatch"):
            pilot.work(self.db, "edit")

    def test_routing_budget_and_critical_path(self):
        eco, balanced, fast, auto = [choose(p, 10, 9) for p in ("ECO", "BALANCED", "FAST", "AUTO")]
        self.assertLess(eco["predicted_cost_units"], fast["predicted_cost_units"])
        self.assertLess(fast["predicted_ticks"], eco["predicted_ticks"])
        self.assertEqual(fast["routes"]["inventory"], "economy")
        self.assertTrue(auto["meets_target"])
        self.assertEqual(auto["routes"]["edit"], "quick")
        self.assertLessEqual(balanced["predicted_cost_units"], auto["predicted_cost_units"])
        self.assertFalse(choose("AUTO", 4, 6)["meets_target"])
        with self.assertRaisesRegex(ValueError, "budget"):
            choose("FAST", 3, 9)


if __name__ == "__main__":
    unittest.main()
