"""0.3.2 C: narrowing a broad search keeps rare matches and leaves small results unchanged."""
import os
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest import mock

from librarian import search, store
from librarian.api import Librarian
from librarian.config import policy_for


class V032Narrowing(unittest.TestCase):
    def setUp(self):
        tmp = Path(tempfile.mkdtemp(prefix="nl-v032-narrow-")).resolve()
        self.addCleanup(shutil.rmtree, tmp, True)
        root = tmp / "src"
        root.mkdir(mode=0o700)
        for i in range(60):
            (root / f"f{i:02d}.md").write_text(f"# ledger {i}\nledger report " + "report " * (i % 5) + "\n")
        # Short files outrank the long one for the rare word, so ranking alone would drop it.
        for i in range(25):
            (root / f"g{i:02d}.md").write_text("ledger zqrare\n")
        (root / "zz.md").write_text("ledger " + "filler " * 60 + "zqrare\n")
        env = mock.patch.dict(os.environ, {"LIBRARIAN_HOME": str(tmp / "home")})
        env.start()
        self.addCleanup(env.stop)
        store.init(root, "w", policy_for())
        self.app = Librarian("w")
        self.app.scan(True)

    def paths(self, query, cap, rare=200, limit=5):
        with mock.patch.object(search, "SHORTLIST_CAP", cap), mock.patch.object(search, "RARE_TERM", rare):
            return [hit["path"] for hit in self.app.search(query, limit=limit)["hits"]]

    def candidates(self, rare):
        seen = set()
        real = search._fetch_shortlist_rows

        def spy(*args, **kwargs):
            rows = real(*args, **kwargs)
            seen.update(row["path"] for row in rows)
            return rows

        with mock.patch.object(search, "_fetch_shortlist_rows", spy):
            self.paths("ledger report zqrare", 20, rare=rare)
        return seen

    def test_rare_word_survives_narrowing(self):
        self.assertNotIn("zz.md", self.candidates(0), "positive control: ranking alone drops it")
        self.assertIn("zz.md", self.candidates(200))

    def test_narrowing_still_fills_the_requested_hits(self):
        wide = self.paths("ledger report", 5000)
        narrow = self.paths("ledger report", 20)
        self.assertEqual(len(narrow), 5)
        self.assertEqual(narrow[:3], wide[:3])


if __name__ == "__main__":
    unittest.main()
