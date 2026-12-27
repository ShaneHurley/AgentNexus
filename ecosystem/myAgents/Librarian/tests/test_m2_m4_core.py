"""Tests for M2-M4 core modules: RestrictionLedger, MethodStore, and schema 016-018."""

import os
from pathlib import Path
import tempfile
import unittest

from librarian import ledger, methods, store
from librarian.common import Error
from librarian.config import policy_for


class M2M4CoreTests(unittest.TestCase):
    def test_restriction_ledger_monotonic_epoch_and_one_use_approval(self):
        with tempfile.TemporaryDirectory() as td:
            db_path = Path(td).resolve() / "restrictions.sqlite"
            reg = ledger.RestrictionLedger(db_path)
            h0 = reg.head()
            self.assertEqual(h0["restriction_seq"], 0)
            self.assertEqual(h0["policy_epoch"], 1)

            appr = reg.create_approval(
                subject="owner", action="export", destination="/tmp/out.zip",
                selection_digest="a" * 64, output_digest="b" * 64,
                expires_at="2027-01-01T00:00:00Z",
            )
            # Wrong output digest rejected.
            with self.assertRaises(Error):
                reg.consume_approval(appr["approval_id"], expected_output_digest="c" * 64)
            # Exact match consumed once.
            consumed = reg.consume_approval(appr["approval_id"], expected_output_digest="b" * 64)
            self.assertEqual(consumed["state"], "consumed")
            # Replay rejected.
            with self.assertRaises(Error):
                reg.consume_approval(appr["approval_id"], expected_output_digest="b" * 64)

            # A restriction created after an approval invalidates pending approvals.
            appr2 = reg.create_approval(
                subject="owner", action="export", destination="/tmp/out2.zip",
                selection_digest="a" * 64, output_digest="d" * 64,
                expires_at="2027-01-01T00:00:00Z",
            )
            ev = reg.record_restriction("revoke", "doc-secret-1", scope="global")
            self.assertEqual(ev["seq"], 1)
            self.assertEqual(ev["policy_epoch"], 2)
            self.assertTrue(reg.is_restricted("doc-secret-1"))
            with self.assertRaises(Error):
                reg.consume_approval(appr2["approval_id"], expected_output_digest="d" * 64)

    def test_method_store_scoping_dedup_and_revoke(self):
        with tempfile.TemporaryDirectory() as td:
            db_path = Path(td).resolve() / "methods.sqlite"
            ms = methods.MethodStore(db_path)
            ms.add_method(
                method_id="m1", version=1,
                body="Reset connection between retries only for idempotent requests.",
                counterexample="Non-idempotent POST can duplicate writes.",
                test_hint="Run retry integration suite.",
                collection="net", aliases=["Retry   Reset", "conn-reset"],
                workspace_uid="ws-secret", project_id="proj-secret",
                span_id="sp-1", approval_id="ap-1",
            )
            # No grant -> empty.
            self.assertEqual(ms.lookup(
                subject="agent-a", destination="dest-1", purpose="debug",
                collection="net", query="retry reset", current_epoch=1,
            ), [])
            # Wildcard rejected.
            with self.assertRaises(Error):
                ms.grant_collection(
                    subject="*", destination="dest-1", collection="net",
                    purpose="debug", epoch=1, generation=1, expiry="2027-01-01T00:00:00Z",
                )
            gid = ms.grant_collection(
                subject="agent-a", destination="dest-1", collection="net",
                purpose="debug", epoch=1, generation=1, expiry="2027-01-01T00:00:00Z",
            )
            hits = ms.lookup(
                subject="agent-a", destination="dest-1", purpose="debug",
                collection="net", query="RETRY RESET", current_epoch=1,
            )
            self.assertEqual(len(hits), 1)
            self.assertEqual(hits[0]["status"], "proposal")
            # Private origin never leaks.
            self.assertNotIn("ws-secret", str(hits[0]))
            self.assertNotIn("proj-secret", str(hits[0]))
            # Wrong destination sees nothing.
            self.assertEqual(ms.lookup(
                subject="agent-a", destination="dest-other", purpose="debug",
                collection="net", query="retry reset", current_epoch=1,
            ), [])
            # Revoke immediately hides method.
            ms.revoke_collection(gid)
            self.assertEqual(ms.lookup(
                subject="agent-a", destination="dest-1", purpose="debug",
                collection="net", query="retry reset", current_epoch=1,
            ), [])
            oid = ms.record_outcome(
                project="dest-1", method_id="m1", version=1,
                state="accepted", test_ref="run-42",
            )
            self.assertTrue(oid)

    def test_schema_016_017_018_fresh_init_and_integrity(self):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td).resolve()
            root = base / "root"
            root.mkdir()
            old = os.environ.get("LIBRARIAN_HOME")
            os.environ["LIBRARIAN_HOME"] = str(base / "home")
            try:
                store.init(root, "w18", policy_for())
                ws = store.Workspace("w18")
                with ws.database() as db:
                    self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0], 19)
                    self.assertEqual(db.execute("PRAGMA integrity_check").fetchone()[0], "ok")
                    self.assertEqual(db.execute("PRAGMA foreign_key_check").fetchall(), [])
                    tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
                    for expected in (
                        "workspace_identity", "project_retention", "family_members",
                        "selection_events", "evidence_spans", "run_provenance",
                        "use_outcomes", "output_reviews", "output_journal",
                        "claims", "claim_support", "claim_queue",
                    ):
                        self.assertIn(expected, tables)
            finally:
                if old is None:
                    os.environ.pop("LIBRARIAN_HOME", None)
                else:
                    os.environ["LIBRARIAN_HOME"] = old


if __name__ == "__main__":
    unittest.main()
