import os
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

from librarian import jobs, moves, recovery, store
from librarian.api import Librarian
from librarian.common import Error
from librarian.config import policy_for


class V031JobsMovesPlans(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(dir="/private/tmp", prefix="nl-v031-s10-")).resolve()
        self.root = self.tmp / "src"
        (self.root / "docs" / "inbox").mkdir(parents=True)
        self.prev = os.environ.get("LIBRARIAN_HOME")
        os.environ["LIBRARIAN_HOME"] = str(self.tmp / "home")

    def tearDown(self):
        if self.prev is None:
            os.environ.pop("LIBRARIAN_HOME", None)
        else:
            os.environ["LIBRARIAN_HOME"] = self.prev
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _app(self):
        (self.root / "docs" / "a.md").write_text("# A\nsee [b](b.md)\n")
        (self.root / "docs" / "b.md").write_text("# B\nbody\n")
        (self.root / "docs" / "api_key.md").write_text("# Key\nLink to [a](a.md)\n")
        store.init(self.root, "w", policy_for())
        app = Librarian("w")
        app.scan(True)
        return app

    def test_unexpected_exception_does_not_leave_job_running(self):
        app = self._app()
        with patch("librarian.jobs.scan", side_effect=RuntimeError("boom")):
            with self.assertRaises(RuntimeError):
                app.scan(True)
        with app.ws.database() as db:
            states = [r["state"] for r in db.execute("SELECT state FROM jobs")]
        self.assertNotIn("running", states)

    def test_recover_interrupted_closes_journal_rows(self):
        app = self._app()
        with app.ws.writer(), app.ws.database() as db, store.transaction(db, write=True):
            if not db.execute("SELECT 1 FROM sqlite_master WHERE name='refresh_journal'").fetchone():
                self.skipTest("no refresh_journal")
            info = db.execute("PRAGMA table_info(refresh_journal)").fetchall()
            db.execute("DELETE FROM refresh_journal")
            use = {}
            for col in info:
                if col["notnull"] and col["dflt_value"] is None:
                    use[col["name"]] = 0 if "INT" in (col["type"] or "").upper() else "x"
            use.update({"op_id": "op1", "state": "started"})
            db.execute(f"INSERT INTO refresh_journal({','.join(use)}) VALUES({','.join('?' * len(use))})",
                       tuple(use.values()))
        jobs.recover_interrupted(app.ws)
        with app.ws.database() as db:
            states = [r["state"] for r in db.execute("SELECT state FROM refresh_journal")]
        self.assertNotIn("started", states)

    def test_filing_engine_denied_when_moves_disabled(self):
        app = self._app()
        with self.assertRaises(Error) as ctx:
            recovery.recover(app.ws, "x")
        self.assertEqual(ctx.exception.code, "DENIED")
        with self.assertRaises(Error) as ctx:
            moves.execute(app.ws, "x", object(), lambda r: None)
        self.assertEqual(ctx.exception.code, "DENIED")

    def test_reference_analysis_skips_secret_paths(self):
        from librarian import plans
        app = self._app()
        with app.ws.database() as db, app.ws.source() as src:
            out = plans.analyze_references(db, store.current(db), src)
        self.assertNotIn("docs/api_key.md", out["outbound"])

    def test_simulate_clone_preserves_exclude_prefixes(self):
        pol = policy_for(exclude_prefixes=["skipme"])
        (self.root / "skipme").mkdir()
        (self.root / "skipme" / "x.md").write_text("# x\n")
        (self.root / "docs" / "a.md").write_text("# A\n")
        store.init(self.root, "w2", pol)
        app = Librarian("w2")
        app.scan(True)
        before = os.environ["LIBRARIAN_HOME"]
        res = moves.simulate_relocation_on_clone(app.ws)
        self.assertEqual(os.environ["LIBRARIAN_HOME"], before)
        self.assertTrue(res["inverse_verified"])


if __name__ == "__main__":
    unittest.main()
