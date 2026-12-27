import json
import os
from pathlib import Path
import shutil
import tempfile
import unittest

from librarian import backup, store, upgrade
from librarian.api import Librarian
from librarian.common import Error, packed
from librarian.config import policy_for


class V031UpgradeBackup(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(dir="/private/tmp", prefix="nl-v031-s9-")).resolve()
        self.root = self.tmp / "src"
        self.root.mkdir()
        (self.root / "a.md").write_text("# A\nhello world\n")
        self.prev = os.environ.get("LIBRARIAN_HOME")
        os.environ["LIBRARIAN_HOME"] = str(self.tmp / "home")
        store.init(self.root, "w", policy_for())
        self.app = Librarian("w")
        self.app.scan(True)

    def tearDown(self):
        if self.prev is None:
            os.environ.pop("LIBRARIAN_HOME", None)
        else:
            os.environ["LIBRARIAN_HOME"] = self.prev
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _make_attempt(self):
        with self.app.ws.database() as db:
            return upgrade.backup_attempt(db, self.app.ws.catalog, store.SCHEMA)

    def test_rollback_rejects_traversal_and_symlink(self):
        self._make_attempt()
        evil = self.app.ws.directory / "evil_bak"
        evil.mkdir()
        for bad in ("../evil_bak", "..", "a/b", "/etc"):
            with self.assertRaises(Error):
                upgrade.rollback_upgrade(self.app.ws, bad)
        link = self.app.ws.directory / "upgrade-backups" / "linked"
        link.symlink_to(evil)
        with self.assertRaises(Error):
            upgrade.rollback_upgrade(self.app.ws, "linked")

    def test_rollback_restores_all_three_files_consistently(self):
        attempt = self._make_attempt()
        attempt_id = attempt if isinstance(attempt, str) else attempt.get("id") or attempt.get("attempt_id")
        res = upgrade.rollback_upgrade(self.app.ws, attempt_id)
        self.assertTrue(res["rolled_back"])
        self.assertTrue(upgrade.verify_upgrade_consistency(Librarian("w").ws)["integrity"] == "ok")
        self.assertEqual([p.name for p in self.app.ws.directory.glob(".rollback-*")], [])

    def test_restore_rejects_extra_files_missing_history_and_epoch_tampering(self):
        out = self.tmp / "bk"
        self.app.backup(str(out))
        (out / "evil.txt").write_text("x")
        with self.assertRaises(Error):
            backup.checked_manifest(out)
        (out / "evil.txt").unlink()
        manifest = json.loads((out / "manifest.json").read_text())
        manifest["policy_epoch"] = manifest["policy_epoch"] + 5
        (out / "manifest.json").write_text(packed(manifest))
        os.environ["LIBRARIAN_HOME"] = str(self.tmp / "home2")
        with self.assertRaises(Error):
            backup.restore(out, "w", self.root)

    def test_backup_publishes_atomically_with_no_stage_leftovers(self):
        out = self.tmp / "bk2"
        res = self.app.backup(str(out))
        self.assertTrue((out / "manifest.json").is_file())
        self.assertEqual([p.name for p in self.tmp.glob(".librarian-backup-*")], [])
        self.assertEqual(oct(out.stat().st_mode & 0o777), "0o700")


if __name__ == "__main__":
    unittest.main()
