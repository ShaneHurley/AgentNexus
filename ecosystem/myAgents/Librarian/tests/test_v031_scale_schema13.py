import os
from pathlib import Path
import shutil
import tempfile
import unittest

from librarian import search, store
from librarian.api import Librarian
from librarian.config import policy_for


class V031Schema13(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(dir="/private/tmp", prefix="nl-v031-s12-")).resolve()
        self.root = self.tmp / "src"
        (self.root / "p").mkdir(parents=True)
        self.prev = os.environ.get("LIBRARIAN_HOME")
        os.environ["LIBRARIAN_HOME"] = str(self.tmp / "home")

    def tearDown(self):
        if self.prev is None:
            os.environ.pop("LIBRARIAN_HOME", None)
        else:
            os.environ["LIBRARIAN_HOME"] = self.prev
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_schema_is_13_with_symbol_indexes(self):
        (self.root / "p" / "a.md").write_text("alpha uniq1")
        store.init(self.root, "w", policy_for())
        app = Librarian("w")
        app.scan(True)
        with app.ws.database() as db:
            self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0], 19)
            names = {r[1] for r in db.execute("PRAGMA index_list(symbols)")}
            self.assertIn("symbols_norm_rev", names)
            self.assertIn("symbols_lraw_rev", names)
            plan = " ".join(str(tuple(r)) for r in db.execute(
                "EXPLAIN QUERY PLAN SELECT rev FROM symbols WHERE lower(raw_symbol)=? "
                "UNION SELECT rev FROM symbols WHERE normalized_symbol=?", ("x", "x")))
            self.assertIn("symbols_lraw_rev", plan)
            self.assertIn("symbols_norm_rev", plan)

    def test_exact_symbol_lookup_cost_does_not_grow_with_catalog(self):
        import statistics
        import time
        store.init(self.root, "w", policy_for())
        app = Librarian("w")

        def measure(start, total):
            for i in range(start, total):
                (self.root / "p" / f"f{i}.md").write_text(f"common words uniq{i}")
            app.scan(True)
            times = []
            for i in range(10):
                t = time.perf_counter()
                hits = app.search(f"uniq{i * 3}")["hits"]
                times.append((time.perf_counter() - t) * 1000)
                self.assertEqual(len(hits), 1)
            return statistics.median(times)

        small = measure(0, 300)
        large = measure(300, 3000)
        self.assertLessEqual(large, small * 2.5 + 2, (small, large))


if __name__ == "__main__":
    unittest.main()
