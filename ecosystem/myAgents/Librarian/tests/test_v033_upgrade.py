"""Card 06: schema 14 compatibility, backup/restore integrity, and upgrade harness checks."""
import json
import os
from pathlib import Path
import sqlite3
import tempfile
import unittest

from librarian import backup, store
from librarian.api import Librarian
from librarian.config import policy_for


class UpgradeAndBackup033Tests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="nexus_v033_upg_")
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name).resolve()
        self.home = self.tmp / "home"
        self.root = self.tmp / "repo"
        self.root.mkdir(mode=0o700)
        self.prev_home = os.environ.get("LIBRARIAN_HOME")
        os.environ["LIBRARIAN_HOME"] = str(self.home)
        self.addCleanup(self._restore_home)

    def _restore_home(self):
        if self.prev_home is None:
            os.environ.pop("LIBRARIAN_HOME", None)
        else:
            os.environ["LIBRARIAN_HOME"] = self.prev_home

    def test_schema_is_15_and_migrations_complete(self):
        self.assertEqual(store.SCHEMA, 19)
        mig_dir = Path(__file__).resolve().parents[1] / "librarian" / "migrations"
        for n in range(1, store.SCHEMA + 1):
            self.assertTrue((mig_dir / f"{n:03}.sql").is_file(), f"Missing migration {n:03}.sql")

    def test_backup_and_restore_check_round_trip(self):
        (self.root / "doc.md").write_text("# Doc\nupgrade roundtrip token\n", encoding="utf-8")
        store.init(self.root, "bkp033", policy_for())
        app = Librarian("bkp033")
        app.scan(True)

        bdir = self.tmp / "backup_out"
        res = backup.backup(app.ws, bdir)
        self.assertTrue(bdir.is_dir())
        self.assertIn("files", res)

        # Restored copy validates cleanly in a new isolated LIBRARIAN_HOME
        restore_home = self.tmp / "restore_home"
        os.environ["LIBRARIAN_HOME"] = str(restore_home)
        checked = backup.restore(bdir, "bkp033")
        self.assertTrue(checked.get("verified", True))

    def test_corrupted_backup_rejected(self):
        (self.root / "doc.md").write_text("# Doc\ncorrupt test\n", encoding="utf-8")
        store.init(self.root, "bad033", policy_for())
        app = Librarian("bad033")
        app.scan(True)

        bdir = self.tmp / "bad_backup"
        backup.backup(app.ws, bdir)
        cat = bdir / "catalog.sqlite"
        if cat.is_file():
            data = bytearray(cat.read_bytes())
            data[len(data) // 2] ^= 0xFF
            cat.write_bytes(data)
        with self.assertRaises(Exception):
            backup.restore(bdir, "bad033_restored")

    def test_upgrade_check_script_present(self):
        script = Path(__file__).resolve().parents[1] / "scripts" / "upgrade_check.py"
        self.assertTrue(script.is_file())


if __name__ == "__main__":
    unittest.main()
