import os
from pathlib import Path
import shutil
import tempfile
import unittest

from librarian import obligations, store
from librarian.api import Librarian
from librarian.common import Error
from librarian.config import policy_for
from librarian.eligibility import infer_task_kind
from librarian import authority, records


class V031ObligationsAuthority(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(dir="/private/tmp", prefix="nl-v031-s8-")).resolve()
        self.root = self.tmp / "src"
        self.root.mkdir()
        self.prev = os.environ.get("LIBRARIAN_HOME")
        os.environ["LIBRARIAN_HOME"] = str(self.tmp / "home")
        (self.root / "a.md").write_text("# A\nhello\n")
        store.init(self.root, "w", policy_for())
        self.app = Librarian("w")
        self.app.scan(True)

    def tearDown(self):
        if self.prev is None:
            os.environ.pop("LIBRARIAN_HOME", None)
        else:
            os.environ["LIBRARIAN_HOME"] = self.prev
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_weak_and_deselected_passes_do_not_claim(self):
        ws = self.app.ws
        hit = self.app.search("hello")["hits"][0]
        mk = self._report
        self.app.observe(hit["document_id"], hit["revision_id"], "pytest", "local", "1 failed",
                         report=mk(outcome="failed", exit_code=1, passed=0, failed=1, suite="s"),
                         log=self._log("f.log", "1 failed"))
        # 5 collected, 1 executed, 0 skipped: a deselected run is partial and must not claim.
        self.app.observe(hit["document_id"], hit["revision_id"], "pytest", "local", "1 passed",
                         report=mk(collected=5, executed=1, passed=1, skipped=0, suite="s"),
                         log=self._log("p.log", "1 passed"))
        with ws.database() as db:
            states = [r["state"] for r in db.execute("SELECT state FROM obligations")]
            self.assertTrue(states)
            self.assertNotIn("resolution_claimed", states)
            self.assertIn("open", states)

    def _report(self, **overrides):
        from datetime import datetime, timezone
        now = datetime.now(timezone.utc).isoformat()
        base = {"outcome": "passed", "exit_code": 0, "runner": "pytest", "argv": ["pytest"],
                "started": now, "ended": now, "collected": 1, "executed": 1, "passed": 1, "failed": 0,
                "errors": 0, "skipped": 0, "suite": "suite-a", "attested": False}
        base.update(overrides)
        return base

    def _log(self, name, text):
        path = self.tmp / name
        path.write_text(text)
        return str(path)

    def test_infer_task_kind_prefers_release_over_incidental_fix(self):
        self.assertEqual(infer_task_kind(None, {"goal": "Release v2 and fix bug in tests", "next": "go"}), "release")
        self.assertEqual(infer_task_kind(None, {"goal": "tag v2.0 and upload wheel", "next": "x"}), "release")
        self.assertEqual(infer_task_kind(None, {"goal": "repair failing suite", "next": "x"}), "repair")

    def test_handoff_accepts_task_kind(self):
        rec = records.handoff(self.app.ws, {"project": "p", "goal": "g", "next": "n", "refs": ["a.md"],
                                            "task_kind": "release"}, "k1")
        self.assertTrue(rec)
        with self.assertRaises(Error):
            records.handoff(self.app.ws, {"project": "p", "goal": "g2", "next": "n", "refs": ["a.md"],
                                          "task_kind": "bogus"}, "k2")

    def test_path_of_old_is_generation_bounded(self):
        self.assertIn("was.g<=m.g", authority._PATH_OF_OLD)


if __name__ == "__main__":
    unittest.main()
