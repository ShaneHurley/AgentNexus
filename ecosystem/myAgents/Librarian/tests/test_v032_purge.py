"""0.3.2 B: a purged phrase must not remain in the catalog files."""
import os
from pathlib import Path
import shutil
import sqlite3
import tempfile
import unittest

from librarian import store
from librarian.api import Librarian
from librarian.common import Error
from librarian.config import policy_for

GONE, KEPT = b"zqforgottenphrase4417", b"zqkeptphrase9921"


class V032Purge(unittest.TestCase):
    def setUp(self):
        tmp = Path(tempfile.mkdtemp(prefix="nl-v032-purge-")).resolve()
        self.addCleanup(shutil.rmtree, tmp, True)
        previous = os.environ.get("LIBRARIAN_HOME")
        os.environ["LIBRARIAN_HOME"] = str(tmp / "home")
        self.addCleanup(lambda: os.environ.__setitem__("LIBRARIAN_HOME", previous) if previous
                        else os.environ.pop("LIBRARIAN_HOME", None))
        root = tmp / "repo"
        self.root = root
        (root / "alpha").mkdir(parents=True)
        root.chmod(0o700)
        (root / "alpha/gone.md").write_bytes(b"# gone\n" + GONE + b"\n")
        (root / "alpha/keep.md").write_bytes(b"# keep\n" + KEPT + b"\n")
        store.init(root, "p", policy_for(allow_forget=True, retain_history=True))
        self.app = Librarian("p")
        self.app.scan(True)
        preview = self.app.history_import("alpha")
        self.app.history_import("alpha", preview_id=preview["preview_id"])
        self.version = next(v for v in self.app.history_list("alpha")["versions"]
                            if v["rel_path"].endswith("gone.md"))["version_id"]

    def holding(self, phrase):
        return sorted(p.name for p in self.app.ws.directory.glob("catalog.sqlite*")
                      if phrase in p.read_bytes())

    def test_purge_removes_the_phrase_from_every_catalog_file(self):
        self.assertTrue(self.holding(GONE), "positive control")
        result = self.app.history_forget("alpha", self.version, "synthetic", purge=True)
        self.assertEqual(result["purge"]["compaction"], "complete")
        self.assertEqual(self.holding(GONE), [])
        self.assertTrue(self.app.search(KEPT.decode())["hits"])

    def test_busy_reader_leaves_cleanup_pending_and_resumable(self):
        reader = sqlite3.connect(self.app.ws.catalog, isolation_level=None)
        self.addCleanup(reader.close)
        reader.execute("BEGIN")
        reader.execute("SELECT count(*) FROM chunks").fetchone()
        result = self.app.history_forget("alpha", self.version, "synthetic", purge=True)
        self.assertEqual(result["purge"]["compaction"], "pending")
        reader.execute("COMMIT")
        self.assertEqual(self.app.compact()["compaction"], "complete")
        self.assertEqual(self.holding(GONE), [])

    def test_path_preview_then_apply_survives_rescan(self):
        preview = self.app.forget_preview("alpha", "path", "alpha/gone.md")
        self.assertIn("alpha/gone.md", preview["paths"])
        self.assertTrue(self.app.search(GONE.decode())["hits"], "preview changes nothing")
        result = self.app.forget("alpha", "path", "alpha/gone.md", "synthetic",
                                 preview_id=preview["preview_id"])
        self.assertEqual(result["purge"]["compaction"], "complete")
        self.assertEqual(self.holding(GONE), [])
        self.app.scan(True)
        self.assertFalse(self.app.search(GONE.decode())["hits"])
        self.assertEqual(self.holding(GONE), [])
        self.assertTrue(self.app.search(KEPT.decode())["hits"])

    def test_changed_preview_is_refused(self):
        preview = self.app.forget_preview("alpha", "project", "alpha")
        (Path(self.root) / "alpha/new.md").write_text("later file")
        self.app.scan(True)
        with self.assertRaises(Error) as ctx:
            self.app.forget("alpha", "project", "alpha", "synthetic", preview_id=preview["preview_id"])
        self.assertEqual(ctx.exception.code, "STALE")
        self.assertTrue(self.app.search(KEPT.decode())["hits"])

    def test_existing_workspace_is_switched_on_with_an_audit_record(self):
        other = self.root.parent / "plain"
        other.mkdir(mode=0o700)
        (other / "a.md").write_text("plain note")
        store.init(other, "plain", policy_for())
        app = Librarian("plain")
        app.scan(True)
        app.project_root(".", "all")
        with self.assertRaises(Error):
            app.forget_preview("all", "path", "a.md")
        app.enable_forget("operator asked")
        self.assertTrue(Librarian("plain").forget_preview("all", "path", "a.md")["preview_id"])
        with app.ws.database() as db:
            codes = [r[0] for r in db.execute("SELECT code FROM events")]
        self.assertTrue(any(c.startswith("forget-enabled") and "operator asked" in c for c in codes))


if __name__ == "__main__":
    unittest.main()
