"""Differential checks against an exhaustive, independent byte reference."""
import os
from pathlib import Path
import random
import shutil
import tempfile
import unittest
from unittest.mock import patch

from librarian.api import Librarian
from librarian.config import policy_for
from librarian.store import init


class OracleAdapterTests(unittest.TestCase):
    # Frozen before running the product. Every content item is a single word,
    # so substring membership and the product's exact lexical match agree.
    SEEDS = (7, 91, 20261221)
    WORDS = ("cobaltneedle", "saffronneedle", "violetneedle")

    def test_pagination_exhausts_all_matches(self):
        with tempfile.TemporaryDirectory(prefix="oracle-pages-") as temporary:
            base = Path(temporary).resolve()
            root = base / "project"
            (root / "p").mkdir(parents=True)
            expected = {f"p/f{i:03}.md" for i in range(125)}
            for path in sorted(expected):
                (root / path).write_bytes(b"cobaltneedle\n")
            with patch.dict(os.environ, {"LIBRARIAN_HOME": str(base / "state")}):
                init(root, "trial", policy_for())
                app = Librarian("trial")
                app.refresh()
                self.assertEqual(self.pages(app, "cobaltneedle", limit=7), expected)

    def test_edit_copy_rename_and_rebuild(self):
        for seed in self.SEEDS:
            with self.subTest(seed=seed), tempfile.TemporaryDirectory(prefix="oracle-adapter-") as temporary:
                base = Path(temporary).resolve()
                root = base / "project"
                (root / "p").mkdir(parents=True)
                expected = {}
                randomizer = random.Random(seed)
                with patch.dict(os.environ, {"LIBRARIAN_HOME": str(base / "state")}):
                    init(root, "trial", policy_for())
                    app = Librarian("trial")
                    # Each operation is chosen only from the frozen seed and
                    # the oracle's own path-to-bytes map.
                    for step in range(18):
                        action = randomizer.choice(("edit", "copy", "rename"))
                        occupied = sorted(expected)
                        unused = [f"p/f{i:02}.md" for i in range(12) if f"p/f{i:02}.md" not in expected]
                        if action == "edit" or not occupied or not unused:
                            path = randomizer.choice([f"p/f{i:02}.md" for i in range(12)])
                            raw = (randomizer.choice(self.WORDS) + "\n").encode()
                            (root / path).write_bytes(raw)
                            expected[path] = raw
                        else:
                            original, target = randomizer.choice(occupied), randomizer.choice(unused)
                            if action == "copy":
                                shutil.copyfile(root / original, root / target)
                                expected[target] = expected[original]
                            else:
                                (root / original).rename(root / target)
                                expected[target] = expected.pop(original)
                        app.refresh()
                        for word in self.WORDS:
                            wanted = {path for path, raw in expected.items() if word.encode() in raw}
                            self.assertEqual(self.pages(app, word), wanted, (seed, step, action, word))
                    # A fresh catalog built from the same files must agree with
                    # the reference and incremental catalog at the final state.
                    with patch.dict(os.environ, {"LIBRARIAN_HOME": str(base / "rebuilt-state")}):
                        init(root, "fresh", policy_for())
                        fresh = Librarian("fresh")
                        fresh.refresh()
                        for word in self.WORDS:
                            wanted = {path for path, raw in expected.items() if word.encode() in raw}
                            self.assertEqual(self.pages(fresh, word), wanted, (seed, word))

    def pages(self, app, word, limit=2):
        paths, seen, cursor = [], set(), None
        for _ in range(50):
            result = app.lookup(word, mode="reuse", project="p", limit=limit, cursor=cursor)
            paths.extend(item["path"] for item in result["hits"])
            cursor = result["next_cursor"]
            if cursor is None:
                self.assertEqual(len(paths), len(set(paths)), "duplicate results")
                return set(paths)
            self.assertNotIn(cursor, seen, "cursor cycle")
            seen.add(cursor)
        self.fail("pagination did not terminate")
