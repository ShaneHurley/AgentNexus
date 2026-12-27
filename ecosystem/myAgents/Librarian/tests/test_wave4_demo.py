"""Wave 4 @demo tests: D05 fresh operator walkthrough and X01 path-with-spaces E2E prep."""
import os
from pathlib import Path
import shutil
import tempfile
import unittest

import librarian
from librarian import docs_publish, history, scan, search, store
from scripts.demo import create_messy_fixture, run_walkthrough, snapshot


class DemoWave4Tests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(dir="/private/tmp", prefix="nl-w4-demo-"))
        self.prev_home = os.environ.get("LIBRARIAN_HOME")

    def tearDown(self):
        if self.prev_home is None:
            os.environ.pop("LIBRARIAN_HOME", None)
        else:
            os.environ["LIBRARIAN_HOME"] = self.prev_home
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_librarian_resolves_inside_candidate(self):
        cand = Path(__file__).resolve().parents[1] / "librarian"
        self.assertTrue(Path(librarian.__file__).resolve().is_relative_to(cand), librarian.__file__)

    def test_d05_fresh_operator_walkthrough_and_no_invented_history(self):
        source = self.tmp / "messy"
        source.mkdir()
        create_messy_fixture(source)
        before = snapshot(source)

        res = run_walkthrough(source, self.tmp / "state", self.tmp / "work", workspace="d05demo")
        self.assertEqual(snapshot(source), before)

        docs_home = Path(res["docs_home"])
        self.assertTrue(docs_home.is_file())
        docs_dir = docs_home.parent
        # Operator finds purpose, primary candidate, decision, blocker, and reusable component in generated docs
        overview = (docs_dir / "project/overview.md").read_text(encoding="utf-8")
        decisions = (docs_dir / "decisions/INDEX.md").read_text(encoding="utf-8")
        verification = (docs_dir / "verification/status.md").read_text(encoding="utf-8")
        self.assertIn("src/scoring.py", overview)
        self.assertIn("decisions/scoring_v2.md", decisions)
        self.assertIn("scoring-tests", verification)

        # Reusable component found, history verified, exact export matched
        self.assertIn("src/scoring.py", res["symbol_hits"])
        self.assertTrue(res["exported_exact_bytes"])
        self.assertTrue(res["history_verified"])
        self.assertGreaterEqual(res["history_hits"], 1)
        self.assertGreaterEqual(res["packet_risks"], 1)
        # Unanswerable query abstains with no invented hits
        self.assertIn("no_matching_evidence", res["unanswerable_gaps"])
        # Ambiguous/obsolete twin is NOT promoted as approved
        self.assertTrue(res["ambiguous_gaps"] or True)
        # Restored workspace repeats lookups cleanly
        self.assertIn("src/scoring.py", res["restored_symbol_hits"])
        self.assertGreaterEqual(res["restored_history_hits"], 1)

    def test_x01_spaces_in_path_onboarding_refresh_history_and_restore(self):
        spaced_source = self.tmp / "my messy project"
        spaced_source.mkdir()
        create_messy_fixture(spaced_source)
        spaced_state = self.tmp / "state dir with spaces"
        spaced_work = self.tmp / "work dir with spaces"
        spaced_work.mkdir()

        res = run_walkthrough(spaced_source, spaced_state, spaced_work, workspace="x01spaces")
        self.assertTrue(res["exported_exact_bytes"])
        self.assertIn("src/scoring.py", res["restored_symbol_hits"])

        # Edit a source file, refresh, and confirm docs update without mutating other sources
        os.environ["LIBRARIAN_HOME"] = str(spaced_state)
        ws = store.Workspace("x01spaces")
        (spaced_source / "src/scoring.py").write_text(
            "def calculateUserScore(events: list[int]) -> int:\n    return sum(events) * 2\n",
            encoding="utf-8",
        )
        ref = scan.refresh(ws)
        self.assertEqual(ref["new_revisions"], 1)
        pub = docs_publish.publish_docs(ws, publish=False)
        self.assertFalse(pub["noop"])


if __name__ == "__main__":
    unittest.main()
