"""0.3.2 B: text that an older version stored unredacted can be removed in place."""
import os
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest import mock

from librarian import privacy, store
from librarian.api import Librarian
from librarian.config import policy_for

SECRET = "zqoldsecretvalue4417"


class V032Scrub(unittest.TestCase):
    def test_scrub_removes_what_old_redaction_missed(self):
        tmp = Path(tempfile.mkdtemp(prefix="nl-v032-scrub-")).resolve()
        self.addCleanup(shutil.rmtree, tmp, True)
        root = tmp / "repo"
        (root / "alpha").mkdir(parents=True)
        root.chmod(0o700)
        (root / "alpha/env.md").write_text(f"# settings\nDB_PASSWORD={SECRET}\nkeepme marker\n")
        (root / "alpha/ok.md").write_text("# other\nuntouched marker\n")
        with mock.patch.dict(os.environ, {"LIBRARIAN_HOME": str(tmp / "home")}):
            store.init(root, "s", policy_for(retain_history=True))
            app = Librarian("s")
            # Simulate 0.3.1, which let this format through to storage.
            with mock.patch.object(privacy, "_KV_SECRET", privacy.re.compile(r"(?!)")):
                app.scan(True)
                preview = app.history_import("alpha")
                app.history_import("alpha", preview_id=preview["preview_id"])

            def holding():
                return [p.name for p in app.ws.directory.glob("catalog.sqlite*")
                        if SECRET.encode() in p.read_bytes()]

            self.assertTrue(holding(), "positive control")
            result = app.scrub()
            self.assertEqual(result["compaction"], "complete")
            self.assertEqual(holding(), [])
            self.assertFalse(app.search(SECRET)["hits"])
            self.assertTrue(app.search("untouched")["hits"])
            self.assertTrue(app.search("keepme")["hits"])
            self.assertEqual(app.scrub()["changed"], {"chunks": 0, "active_chunks": 0,
                                                     "symbols": 0, "history_objects": 0})

    def test_upgrade_from_schema_13_scrubs_stored_text(self):
        tmp = Path(tempfile.mkdtemp(prefix="nl-v032-up-")).resolve()
        self.addCleanup(shutil.rmtree, tmp, True)
        root = tmp / "repo"
        root.mkdir(mode=0o700)
        (root / "env.md").write_text(f"DB_PASSWORD={SECRET}\nkeepme marker\n")
        with mock.patch.dict(os.environ, {"LIBRARIAN_HOME": str(tmp / "home")}):
            store.init(root, "u", policy_for())
            app = Librarian("u")
            with mock.patch.object(privacy, "_KV_SECRET", privacy.re.compile(r"(?!)")):
                app.scan(True)
            with app.ws.database() as db:
                db.execute("PRAGMA user_version=13")
            app = Librarian("u")  # reopening upgrades
            self.assertTrue(app.search("keepme")["hits"])
            self.assertFalse([p.name for p in app.ws.directory.glob("catalog.sqlite*")
                              if SECRET.encode() in p.read_bytes()])
            backups = list((app.ws.directory / "upgrade-backups").glob("*/catalog.sqlite"))
            self.assertTrue(backups, "the pre-upgrade copy is kept and still holds the old text")


if __name__ == "__main__":
    unittest.main()
