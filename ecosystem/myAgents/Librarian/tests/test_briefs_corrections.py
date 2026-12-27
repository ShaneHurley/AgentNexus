"""Tests for the three required briefs.py corrections:
1. Cross-project contradiction leakage in briefs._disputes_for_project().
2. Real obligation fields from obligations.assess_obligations().
3. Safe handling of ambiguous or invalid task selection.
"""

import os
from pathlib import Path
import tempfile
import unittest

from librarian import api, briefs, obligations, records, scope, store
from librarian.common import Error
from librarian.config import policy_for


class BriefsCorrectionsTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.base = Path(self._tmp.name).resolve()
        self.home = self.base / "home"
        self.root = self.base / "root"
        (self.root / "alpha").mkdir(parents=True)
        (self.root / "beta").mkdir(parents=True)
        (self.root / "alpha" / "a1.md").write_text("Alpha doc one.\n", encoding="utf-8")
        (self.root / "alpha" / "a2.md").write_text("Alpha doc two.\n", encoding="utf-8")
        (self.root / "beta" / "b1.md").write_text("Beta secret doc one.\n", encoding="utf-8")
        (self.root / "beta" / "b2.md").write_text("Beta secret doc two.\n", encoding="utf-8")
        self._old_home = os.environ.get("LIBRARIAN_HOME")
        os.environ["LIBRARIAN_HOME"] = str(self.home)
        store.init(self.root, "bc", policy_for())
        self.app = api.Librarian("bc")
        self.app.scan(True)
        self.app.project_root("alpha", "alpha")
        self.app.project_root("beta", "beta")
        with self.app.ws.writer(), self.app.ws.database() as db, store.transaction(db, write=True):
            g = store.current(db)
            epoch = store.current_policy_epoch(db)
            for p in ("alpha", "beta"):
                pid = scope._resolve_project_id(db, p)
                db.execute(
                    "INSERT INTO project_grants VALUES(?,?,?,?,?,?,NULL,?,?,?)",
                    (f"g-{p}", pid, "default", "read", epoch, g, "test", "owner", "2026-12-23T00:00:00Z"),
                )

    def tearDown(self):
        if self._old_home is None:
            os.environ.pop("LIBRARIAN_HOME", None)
        else:
            os.environ["LIBRARIAN_HOME"] = self._old_home
        self._tmp.cleanup()

    def _rev(self, path):
        with self.app.ws.database() as db:
            g = store.current(db)
            row = store.get_member_at(db, g, path)
            return row["rev"], row["doc"]

    def _add_edge(self, edge_id, subj_rev, tgt_rev, relation="contradicts", basis="conflict", reviewed=1, revoked_g=None):
        with self.app.ws.writer(), self.app.ws.database() as db, store.transaction(db, write=True):
            g = store.current(db)
            db.execute(
                """INSERT INTO edges(id, subject, target, relation, basis, reviewed, valid_from, revoked_g)
                   VALUES(?,?,?,?,?,?,?,?)""",
                (edge_id, subj_rev, tgt_rev, relation, basis, reviewed, g, revoked_g),
            )

    def test_cross_project_contradictions_do_not_leak(self):
        a1, _ = self._rev("alpha/a1.md")
        a2, _ = self._rev("alpha/a2.md")
        b1, _ = self._rev("beta/b1.md")
        b2, _ = self._rev("beta/b2.md")

        # Contradiction wholly inside beta must NEVER appear in alpha's brief.
        self._add_edge("e-beta-only", b1, b2, basis="beta-confidential-reason")
        alpha_brief = self.app.resume("alpha")
        self.assertEqual(alpha_brief["disputes"], [])
        self.assertNotIn(b1, str(alpha_brief))
        self.assertNotIn(b2, str(alpha_brief))
        self.assertNotIn("beta-confidential-reason", str(alpha_brief))

        # Beta's own brief DOES see beta's contradiction and withholds action.
        beta_brief = self.app.resume("beta")
        self.assertEqual(len(beta_brief["disputes"]), 1)
        self.assertEqual(beta_brief["disputes"][0]["reason"], "beta-confidential-reason")
        self.assertEqual(beta_brief["next_or_gap"], "gap:dispute_open")

        # Cross-project edge touching alpha must be completely invisible (zero leakage).
        self._add_edge("e-cross", a1, b1, basis="secret-beta-filename.md")
        alpha_cross = self.app.resume("alpha")
        self.assertEqual(len(alpha_cross["disputes"]), 0)
        self.assertNotEqual(alpha_cross["next_or_gap"], "gap:dispute_open")
        self.assertNotIn("redacted:cross_project", str(alpha_cross))
        self.assertNotIn(b1, str(alpha_cross))
        self.assertNotIn("secret-beta-filename.md", str(alpha_cross))

        # Unreviewed or revoked edges inside alpha are excluded.
        self._add_edge("e-unrev", a1, a2, basis="unreviewed-note", reviewed=0)
        with self.app.ws.database() as db:
            g_now = store.current(db)
        self._add_edge("e-revoked", a2, a1, basis="revoked-note", reviewed=1, revoked_g=g_now)
        alpha_after = self.app.resume("alpha")
        reasons = [d["reason"] for d in alpha_after["disputes"]]
        self.assertNotIn("unreviewed-note", reasons)
        self.assertNotIn("revoked-note", reasons)

    def test_real_obligation_fields_withhold_action_and_deduplicate(self):
        # Record a real failing observation on alpha via outcomes + obligations.record().
        a1, _ = self._rev("alpha/a1.md")
        with self.app.ws.writer(), self.app.ws.database() as db, store.transaction(db, write=True):
            g = store.current(db)
            alpha_pid = scope._resolve_project_id(db, "alpha")
            report_obj = {
                "suite": "alpha-suite",
                "result": "failed",
                "ended_at": "2026-12-23T00:00:00Z",
                "collected": 1,
                "executed": 1,
                "skipped": 0,
            }
            import json
            db.execute(
                """INSERT INTO outcomes(id, rev, command, environment, result, actor, g, created, report)
                   VALUES(?,?,?,?,?,?,?,?,?)""",
                ("out-1", a1, "pytest -k alpha", "local", "FAILED", "owner", g,
                 "2026-12-23T00:00:00Z", json.dumps(report_obj)),
            )
            ob_id, _, _ = obligations.record(
                db, generation=g, project=alpha_pid, command="pytest -k alpha",
                environment="local", report=report_obj,
                result="FAILED", outcome_id="out-1", disputed=True,
                dispute_reasons=("exit_code_mismatch",),
            )
            self.assertIsNotNone(ob_id)

        records.handoff(
            self.app.ws,
            {"project": "alpha", "task_id": "T-a1", "goal": "ship alpha", "next": "release", "refs": ["alpha/a1.md"]},
            "h-a1",
        )
        brief = self.app.resume("alpha", task_id="T-a1")
        self.assertEqual(brief["next_or_gap"], "gap:obligation_open")
        self.assertEqual(brief["coverage"]["obligations_unresolved"], 1)
        self.assertEqual(brief["coverage"]["obligations_blocking"], 1)
        self.assertEqual(brief["coverage"]["obligations_waived"], 0)
        self.assertTrue(any(c.get("kind") == "unresolved_obligations" and c.get("count") == 1 for c in brief["changes"]))
        self.assertTrue(any(d.get("reason") == "disputed_obligation" for d in brief["disputes"]))

        # Beta must NOT see alpha's obligation.
        beta_brief = self.app.resume("beta")
        self.assertEqual(beta_brief["coverage"]["obligations_unresolved"], 0)

        # Waived obligation is still tracked under obligations_waived and unresolved count.
        with self.app.ws.writer(), self.app.ws.database() as db, store.transaction(db, write=True):
            db.execute("UPDATE obligations SET state='waived' WHERE id=?", (ob_id,))
        waived_brief = self.app.resume("alpha", task_id="T-a1")
        self.assertEqual(waived_brief["coverage"]["obligations_blocking"], 0)
        self.assertEqual(waived_brief["coverage"]["obligations_waived"], 1)
        self.assertEqual(waived_brief["coverage"]["obligations_unresolved"], 1)
        self.assertTrue(any(c.get("kind") == "waived_obligations" and c.get("count") == 1 for c in waived_brief["changes"]))

    def test_ambiguous_task_selection_fails_closed(self):
        records.handoff(
            self.app.ws,
            {"project": "alpha", "task_id": "T-1", "goal": "first goal", "next": "do one", "refs": ["alpha/a1.md"]},
            "h-1",
        )
        records.handoff(
            self.app.ws,
            {"project": "alpha", "task_id": "T-2", "goal": "second goal", "next": "do two", "refs": ["alpha/a2.md"]},
            "h-2",
        )
        # Omitted task_id with 2 active tasks must NOT silently pick one.
        ambig = self.app.resume("alpha")
        self.assertEqual(ambig["next_or_gap"], "gap:ambiguous_task")
        self.assertEqual(ambig["task_id"], "")
        self.assertEqual(ambig["head"], "")
        self.assertEqual(ambig["coverage"]["active_tasks"], 2)
        self.assertTrue(
            any(c.get("kind") == "ambiguous_tasks" and c.get("task_ids") == ["T-1", "T-2"] for c in ambig["changes"])
        )

        # Explicit task_id resolves unambiguously.
        one = self.app.resume("alpha", task_id="T-1")
        self.assertEqual(one["task_id"], "T-1")
        self.assertTrue(bool(one["head"]))

        # Unknown or cross-project task_id raises NOT_FOUND.
        with self.assertRaises(Error) as ctx:
            self.app.resume("alpha", task_id="T-missing")
        self.assertEqual(ctx.exception.code, "NOT_FOUND")
        with self.assertRaises(Error) as ctx2:
            self.app.resume("beta", task_id="T-1")
        self.assertEqual(ctx2.exception.code, "NOT_FOUND")


if __name__ == "__main__":
    unittest.main()
