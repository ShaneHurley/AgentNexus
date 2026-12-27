"""Targeted RC1 verification tests:
1. recovery.json quarantine blocks grants/exports/MCP/copy_apply/voice_export while allowing owner reads + recovery_acknowledge.
2. Schema 019 withdraw tombstone preserves audit row, advances RestrictionLedger, and hides withdrawn citation.
3. Cross-project contradicts edge never leaks or triggers gap:dispute_open in briefs._disputes_for_project().
4. D07 onboard -> scan -> resume works cleanly out of the box for owner without implicit default grant rows.
5. N10 100-case drift corpus achieves >=95% recall and >=90% precision via claim_links.detect_span_drift().
"""

import json
import os
from pathlib import Path
import sys
import tempfile
import unittest

from librarian import api, backup, briefs, claim_links, ledger, onboard, scope, server, store
from librarian.common import Error
from librarian.config import policy_for
import drift_corpus


class RC1FixesTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.base = Path(self._tmp.name).resolve()
        self.home = self.base / "home"
        self.root = self.base / "root"
        (self.root / "alpha").mkdir(parents=True)
        (self.root / "beta").mkdir(parents=True)
        (self.root / "alpha" / "a.md").write_text("Alpha decision.\nAlpha blocker.\n", encoding="utf-8")
        (self.root / "beta" / "notes.md").write_text("Private beta text.\n", encoding="utf-8")
        self._old_home = os.environ.get("LIBRARIAN_HOME")
        os.environ["LIBRARIAN_HOME"] = str(self.home)

    def tearDown(self):
        if self._old_home is None:
            os.environ.pop("LIBRARIAN_HOME", None)
        else:
            os.environ["LIBRARIAN_HOME"] = self._old_home
        self._tmp.cleanup()

    def test_d07_onboard_scan_resume_and_quarantine_enforcement(self):
        prev = onboard.preview_onboarding(self.root, "ws", mode="multi")
        onboard.confirm_onboarding(self.root, "ws", preview=prev, mode="multi")
        app = api.Librarian("ws")
        app.scan(True)
        with app.ws.database() as db:
            self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0], 19)
            self.assertEqual(db.execute("SELECT count(*) FROM project_grants WHERE grantee='default'").fetchone()[0], 0)
        # Owner resume works out of the box with zero legacy default grants.
        res = app.resume("alpha")
        self.assertEqual(res["project_key"], "ws:alpha")
        self.assertNotIn("recovery_warning", res)

        # Put workspace into unverified_freshness_read_only quarantine.
        rec_path = Path(app.ws.directory) / "recovery.json"
        rec_path.write_text(json.dumps({"recovery_mode": "unverified_freshness_read_only"}), encoding="utf-8")
        q_res = app.resume("alpha")
        self.assertIn("recovery_warning", q_res)
        with self.assertRaises(Error) as e1:
            app.grant_project("alpha", "agent-x", scope_name="read")
        self.assertEqual(e1.exception.code, "DENIED")
        with self.assertRaises(Error) as e2:
            app.method_grant("agent-x", "dest", "col", "debug")
        self.assertEqual(e2.exception.code, "DENIED")
        with self.assertRaises(Error) as e3:
            app.copy_apply("alpha", str(self.base / "out"))
        self.assertEqual(e3.exception.code, "DENIED")
        with self.assertRaises(Error) as e4:
            app.voice_export("alpha", "d1", "public", str(self.base / "v.json"))
        self.assertEqual(e4.exception.code, "DENIED")
        with self.assertRaises(Error) as e5:
            server.serve("ws")
        self.assertEqual(e5.exception.code, "DENIED")

        # Explicit owner acknowledge clears quarantine.
        ack = app.recovery_acknowledge("re-verified restrictions offline")
        self.assertEqual(ack["recovery_mode"], "owner_acknowledged")
        self.assertNotIn("recovery_warning", app.resume("alpha"))

    def test_schema_019_withdraw_tombstone_and_ledger_advance(self):
        store.init(self.root, "wt", policy_for())
        app = api.Librarian("wt")
        app.scan(True)
        app.project_root("alpha", "alpha")
        pv = briefs.run(
            app.ws, "remember", "alpha",
            source="alpha/a.md", line=1, kind="decision",
            target=None, destination=None, aliases=[], approve=None,
        )
        stored = briefs.run(
            app.ws, "remember", "alpha",
            source="alpha/a.md", line=1, kind="decision",
            target=None, destination=None, aliases=[], approve=pv["approval"],
        )
        cid = stored["id"]
        seq_before = ledger.workspace_ledger_head_readonly(app.ws)["restriction_seq"]
        wd = briefs.run(app.ws, "withdraw", "alpha", item=cid, reason="superseded")
        self.assertTrue(wd["withdrawn"])
        self.assertTrue(wd["tombstoned"])
        seq_after = ledger.workspace_ledger_head_readonly(app.ws)["restriction_seq"]
        self.assertEqual(seq_after, seq_before + 1)
        # Tombstone row survives in DB for audit, while resume excludes it completely.
        with app.ws.database() as db:
            row = db.execute("SELECT withdrawn_at, withdrawn_reason FROM citations WHERE id=?", (cid,)).fetchone()
            self.assertIsNotNone(row["withdrawn_at"])
            self.assertEqual(row["withdrawn_reason"], "superseded")
        res = app.resume("alpha")
        self.assertNotIn(cid, res["citations"])
        self.assertEqual(res["decision"], "")

    def test_cross_project_hidden_row_dispute_invariance(self):
        store.init(self.root, "cp", policy_for())
        app = api.Librarian("cp")
        app.scan(True)
        app.project_root("alpha", "alpha")
        app.project_root("beta", "beta")
        before = app.resume("alpha")
        # Add a contradicts edge from beta (foreign) into alpha.
        a_rev = app.search("Alpha", project="alpha")["hits"][0]["revision_id"]
        b_rev = app.search("Private", project="beta")["hits"][0]["revision_id"]
        app.relate(b_rev, a_rev, "contradicts", "secret beta rationale")
        after = app.resume("alpha")
        self.assertEqual(after["disputes"], before["disputes"])
        self.assertEqual(after["next_or_gap"], before["next_or_gap"])
        self.assertNotIn("redacted:cross_project", str(after))
        self.assertNotIn("secret beta rationale", str(after))

    def test_n10_100_case_drift_corpus_meets_thresholds(self):
        result = drift_corpus.evaluate_detector(
            lambda case: claim_links.detect_span_drift(
                case["old_text"], case["new_text"], case["support_span"]
            )["drifted"]
        )
        self.assertTrue(result["passed_n10"], msg=f"N10 failed: {result}")
        self.assertGreaterEqual(result["recall"], 0.95)
        self.assertGreaterEqual(result["precision"], 0.90)


if __name__ == "__main__":
    unittest.main()
