"""Expanded M1 acceptance proof: real revision digest, task head, eligibility,
obligations, CLI vs API parity, budget fallback enforcement, and stale edits."""

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from librarian import api, briefs, records, scope, store
from librarian.common import Error
from librarian.config import policy_for


class ResumeOneTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.base = Path(self._tmp.name).resolve()
        self.home = self.base / "home"
        self.root = self.base / "root"
        (self.root / "controller" / "v2").mkdir(parents=True)
        (self.root / "controller" / "v3-plan").mkdir(parents=True)
        self.v2_doc = self.root / "controller" / "v2" / "notes.md"
        lines = [
            "Decision: keep v2 interface for deployed board b42",
            "Blocker: reconnection failed on second retry",
            "Next: reproduce failing retry on b42 before changing timeout",
            "Attempt: raising timeout already failed on b42",
        ] + [f"Fact {i}: routine telemetry check passed" for i in range(1, 14)]
        self.v2_doc.write_text("\n".join(lines) + "\n", encoding="utf-8")
        (self.root / "controller" / "v3-plan" / "proposal.md").write_text(
            "Proposal: draft v3 interface not yet approved\n", encoding="utf-8"
        )
        self._old_home = os.environ.get("LIBRARIAN_HOME")
        os.environ["LIBRARIAN_HOME"] = str(self.home)
        store.init(self.root, "ctrl", policy_for())
        self.app = api.Librarian("ctrl")
        self.app.scan(True)
        self.app.project_root("controller/v2", "ctrl-v2")
        self.app.project_root("controller/v3-plan", "ctrl-v3")
        with self.app.ws.writer(), self.app.ws.database() as db, store.transaction(db, write=True):
            g = store.current(db)
            epoch = store.current_policy_epoch(db)
            for p in ("ctrl-v2", "ctrl-v3"):
                pid = scope._resolve_project_id(db, p)
                db.execute(
                    "INSERT INTO project_grants VALUES(?,?,?,?,?,?,NULL,?,?,?)",
                    (f"g-{p}", pid, "default", "read", epoch, g, "m1-test", "owner", "2026-12-22T00:00:00Z"),
                )

    def tearDown(self):
        if self._old_home is None:
            os.environ.pop("LIBRARIAN_HOME", None)
        else:
            os.environ["LIBRARIAN_HOME"] = self._old_home
        self._tmp.cleanup()

    def _remember(self, line, kind):
        preview = briefs.run(
            self.app.ws, "remember", "ctrl-v2",
            source="controller/v2/notes.md", line=line, kind=kind,
            target=None, destination=None, aliases=[], approve=None,
        )
        return briefs.run(
            self.app.ws, "remember", "ctrl-v2",
            source="controller/v2/notes.md", line=line, kind=kind,
            target=None, destination=None, aliases=[], approve=preview["approval"],
        )

    def test_full_m1_scenario_parity_and_budget_enforcement(self):
        # Record a real task handoff so head is a real task event ID (not f"g{g}").
        h = records.handoff(
            self.app.ws,
            {
                "project": "ctrl-v2",
                "task_id": "T-b42",
                "goal": "stabilize reconnect on b42",
                "next": "reproduce failing retry on b42",
                "refs": ["controller/v2/notes.md"],
            },
            "h-b42",
        )
        self._remember(1, "decision")
        self._remember(2, "blocker")
        self._remember(3, "next")
        self._remember(4, "attempt")
        for line_no in range(5, 18):
            self._remember(line_no, "fact")

        result = self.app.resume("ctrl-v2", task_id="T-b42")
        self.assertEqual(result["project_key"], "ctrl:ctrl-v2")
        self.assertEqual(len(result["project_revision"]), 64)
        self.assertTrue(bool(result["head"]))
        self.assertNotEqual(result["head"], "g1")
        self.assertEqual(result["next_or_gap"], "gap:blocker_open")
        self.assertEqual(len(result["blockers"]), 1)
        self.assertIn("reconnection failed on second retry", result["blockers"][0]["text"])
        self.assertIn("keep v2 interface", result["decision"])

        # CLI resume executes the exact same canonical evaluator as Librarian.resume().
        env = dict(os.environ, LIBRARIAN_HOME=str(self.home))
        proc = subprocess.run(
            [sys.executable, "-m", "librarian", "resume", "--workspace", "ctrl",
             "--project", "ctrl-v2", "--task", "T-b42", "--json"],
            env=env, capture_output=True, text=True, check=True,
        )
        cli_data = json.loads(proc.stdout)["data"]
        self.assertEqual(cli_data["project_revision"], result["project_revision"])
        self.assertEqual(cli_data["head"], result["head"])
        self.assertEqual(cli_data["next_or_gap"], result["next_or_gap"])
        self.assertEqual(cli_data["blockers"], result["blockers"])

        # Serialized byte budget is strictly enforced after fallback.
        small = self.app.resume("ctrl-v2", task_id="T-b42", budget=512)
        encoded = json.dumps(small, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
        self.assertLessEqual(len(encoded), 512)
        self.assertEqual(small["next_or_gap"], "gap:budget_exceeded")

        # Impossible budget raises INVALID instead of returning oversized payload.
        with self.assertRaises(Error):
            self.app.resume("ctrl-v2", task_id="T-b42", budget=64)

        # Altering the cited document forces review_required gap with no stale action.
        self.v2_doc.write_text(
            self.v2_doc.read_text(encoding="utf-8").replace("second retry", "third retry"),
            encoding="utf-8",
        )
        stale = self.app.resume("ctrl-v2", task_id="T-b42")
        self.assertEqual(stale["next_or_gap"], "gap:review_required")
        self.assertEqual(stale["coverage"]["review_required"], 17)


if __name__ == "__main__":
    unittest.main()
