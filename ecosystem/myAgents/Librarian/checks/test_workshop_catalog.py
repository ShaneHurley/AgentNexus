from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch
from engine.catalog import Catalog
from engine.runtime import Run


class WorkshopCatalog(unittest.TestCase):
    def test_external_parallel_readers_and_writer(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / 'source'
            root.mkdir()
            f = root/'x.py'
            f.write_text('def sample(): return 123\n')
            path = Path(tmp)/'data #1.sqlite'
            run = Run(roles={"extract","rank"})
            def lookup(readonly):
                with Catalog(root, run, db_path=path, readonly=readonly) as db:
                    if readonly:
                        with self.assertRaises(sqlite3.OperationalError):
                            db.db.execute("DELETE FROM files")
                    return db.search("sample")[0]["body"]
            expected = lookup(False)
            with ThreadPoolExecutor(13) as pool:
                self.assertEqual(list(pool.map(lookup,[True]*12+[False])),[expected]*13)
            with patch("engine.catalog.inventory",side_effect=AssertionError("rescan")):
                self.assertEqual(lookup(True),expected)
                f.write_text("def sample(): return 321\n")
                with self.assertRaises(ValueError):
                    lookup(True)
            self.assertEqual(list(root.iterdir()),[f])
            with self.assertRaises(ValueError):
                Catalog(root,run,db_path=root/"internal.sqlite")
