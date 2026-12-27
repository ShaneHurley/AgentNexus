"""v0.3.2 documents: managed docs publication and Markdown history on synthetic data."""
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from librarian import docs_publish, history, scan, store
from librarian.api import Librarian
from librarian.common import Error, digest
from librarian.config import policy_for


def tree(root: Path) -> dict:
    return {p.relative_to(root).as_posix(): digest(p.read_bytes())
            for p in sorted(root.rglob("*")) if p.is_file() and not p.is_symlink()}


class Base(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(dir="/private/tmp", prefix="nl-v032-docs-")
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name).resolve()
        self.root = self.base / "root"
        self.root.mkdir(mode=0o700)
        env = patch.dict(os.environ, {"LIBRARIAN_HOME": str(self.base / "state")})
        env.start()
        self.addCleanup(env.stop)

    def put(self, rel, data):
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data.encode("utf-8") if isinstance(data, str) else data)
        return path

    def open_ws(self, files):
        for rel, data in files.items():
            self.put(rel, data)
        store.init(self.root, "v032", policy_for())
        app = Librarian("v032")
        app.scan(True)
        return app

    def assert_code(self, code, fn, *args, **kwargs):
        with self.assertRaises(Error) as ctx:
            fn(*args, **kwargs)
        self.assertEqual(ctx.exception.code, code, str(ctx.exception))


class DocsPublishTests(Base):
    FILES = {"p/src/app.py": "def run():\n    return 1\n", "p/notes.md": "# Notes\nhello\n"}

    def preview(self, app, project=None):
        with app.ws.database() as db:
            return docs_publish.preview_docs_publish(db, app.ws, project_id=project, publish=True)

    def publish(self, app, preview, project=None, **kwargs):
        return docs_publish.publish_docs(app.ws, project_id=project, publish=True,
                                         preview_id=preview["preview_id"], **kwargs)

    def test_stale_preview_after_refresh_is_refused(self):
        app = self.open_ws(self.FILES)
        preview = self.preview(app)
        self.put("p/src/more.py", "def more():\n    return 2\n")
        scan.refresh(app.ws)
        self.assert_code("STALE", self.publish, app, preview)
        self.assertFalse((self.root / "docs").exists())

    def test_stale_preview_after_unrefreshed_source_edit_is_refused(self):
        app = self.open_ws(self.FILES)
        preview = self.preview(app)
        self.put("p/notes.md", "# Notes\nchanged without refresh\n")
        self.assert_code("STALE", self.publish, app, preview)
        self.assertFalse((self.root / "docs").exists())

    def test_destination_created_after_preview_is_not_overwritten(self):
        app = self.open_ws(self.FILES)
        preview = self.preview(app)
        mine = self.put("docs/project/overview.md", "mine\n")
        self.assert_code("STALE", self.publish, app, preview)
        self.assertEqual(mine.read_bytes(), b"mine\n")

    def test_collision_is_refused_in_every_resolution_mode(self):
        self.put("docs/project/overview.md", "human page\r\n")
        app = self.open_ws(self.FILES)
        for mode in (None, "keep_human", "overwrite"):
            with self.subTest(mode=mode):
                preview = self.preview(app)
                self.assertIn("project/overview.md", [c["path"] for c in preview["conflicts"]])
                before = tree(self.root)
                if mode == "keep_human":
                    # keeps the human page; may publish the non-conflicting pages
                    try:
                        self.publish(app, preview, resolve_conflicts=mode)
                    except Error as error:
                        self.assertEqual(error.code, "CONFLICT")
                else:
                    self.assert_code("CONFLICT", self.publish, app, preview, resolve_conflicts=mode)
                    self.assertEqual(tree(self.root), before)
                self.assertEqual((self.root / "docs/project/overview.md").read_bytes(), b"human page\r\n")

    def test_directory_at_page_path_is_refused_without_writes(self):
        (self.root / "docs/project/overview.md").mkdir(parents=True)
        app = self.open_ws(self.FILES)
        self.assert_code("CONFLICT", self.preview, app)
        self.assertEqual(tree(self.root / "docs"), {})

    def test_symlinked_page_directory_is_not_followed(self):
        outside = self.base / "outside"
        outside.mkdir()
        (self.root / "docs").mkdir()
        os.symlink(outside, self.root / "docs/project")
        app = self.open_ws(self.FILES)
        self.assert_code("DENIED", self.preview, app)
        self.assertEqual(list(outside.iterdir()), [])

    def test_publish_and_rerun_are_idempotent_and_sources_unchanged(self):
        app = self.open_ws(self.FILES)
        source = tree(self.root)
        first = self.publish(app, self.preview(app))
        self.assertFalse(first["noop"])
        published = tree(self.root / "docs")
        for _ in range(2):
            again = self.publish(app, self.preview(app))
            self.assertTrue(again["noop"], again)
            self.assertEqual(again["versions_created"], 0)
            self.assertEqual(tree(self.root / "docs"), published)
        self.assertEqual({k: v for k, v in tree(self.root).items() if not k.startswith("docs/")}, source)

    def test_used_preview_cannot_be_replayed(self):
        app = self.open_ws(self.FILES)
        preview = self.preview(app)
        self.publish(app, preview)
        self.assert_code("STALE", self.publish, app, preview)

    def test_human_edit_of_published_page_survives(self):
        app = self.open_ws(self.FILES)
        self.publish(app, self.preview(app))
        page = self.root / "docs/project/overview.md"
        page.write_bytes(b"\xef\xbb\xbfhuman \xc3\xa9\r\n")
        preview = self.preview(app)
        self.assert_code("CONFLICT", self.publish, app, preview)
        self.assertEqual(page.read_bytes(), b"\xef\xbb\xbfhuman \xc3\xa9\r\n")

    def test_private_destinations_are_separate_per_project(self):
        app = self.open_ws({"a/one.py": "x = 1\n", "b/two.py": "y = 2\n"})
        source = tree(self.root)
        a = docs_publish.publish_docs(app.ws, project_id="a")
        a_tree = tree(Path(a["docs_root"]))
        b = docs_publish.publish_docs(app.ws, project_id="b")
        self.assertNotEqual(a["docs_root"], b["docs_root"])
        self.assertEqual(tree(Path(a["docs_root"])), a_tree)
        self.assertNotIn("two.py", (Path(a["docs_root"]) / "project/overview.md").read_text())
        self.assertNotIn("one.py", (Path(b["docs_root"]) / "project/overview.md").read_text())
        self.assertEqual(tree(self.root), source)

    def test_second_project_publish_does_not_overwrite_first(self):
        app = self.open_ws({"a/one.py": "x = 1\n", "b/two.py": "y = 2\n"})
        self.publish(app, self.preview(app, "a"), "a")
        first = tree(self.root / "docs")
        preview = self.preview(app, "b")
        self.assert_code("CONFLICT", self.publish, app, preview, "b")
        self.assertEqual(tree(self.root / "docs"), first)


class HistoryTests(Base):
    UNI = "\ufeff# Café 🚀\r\n日本語 zebraword\r\nno final newline".encode("utf-8")

    def imported(self, files):
        app = self.open_ws(files)
        preview = history.import_markdown(app.ws, "p")
        result = history.import_markdown(app.ws, "p", preview_id=preview["preview_id"])
        return app, result, {v["rel_path"]: v["version_id"] for v in result["versions"]}

    def damage(self, db, key, sql, *args):
        with store.transaction(db, write=True):
            db.execute(f"UPDATE md_objects SET {sql} WHERE content_key=?", (*args, key))

    def test_import_search_export_restore_keep_exact_bytes(self):
        big = b"\xef\xbb\xbf" + "# Répété\r\nline ü\r\n".encode() * 500
        files = {"p/uni.md": self.UNI, "p/big.md": big, "p/mixed.md": b"a\rb\r\nc\n\n"}
        app, result, ids = self.imported(files)
        source = tree(self.root)
        self.assertEqual(result["versions_created"], 3)
        with app.ws.database() as db:
            for rel, raw in files.items():
                out = self.base / ("out-" + Path(rel).name)
                history.export_version(db, app.ws, "p", ids[rel], out)
                self.assertEqual(out.read_bytes(), raw, rel)
            hits = history.search_history(db, "p", "zebraword")["hits"]
            self.assertEqual([h["rel_path"] for h in hits], ["p/uni.md"])
            with store.transaction(db, write=True):
                restored = history.restore_version_as_head(db, "p", ids["p/uni.md"], "test restore")
            out = self.base / "restored.md"
            history.export_version(db, app.ws, "p", restored["version_id"], out)
            self.assertEqual(out.read_bytes(), self.UNI)
            self.assertTrue(history.verify_history(db, "p")["ok"])
        self.assertEqual(tree(self.root), source)

    def test_duplicates_share_one_object_and_reimport_is_noop(self):
        app, result, ids = self.imported({"p/a.md": self.UNI, "p/b.md": self.UNI})
        self.assertEqual(result["versions_created"], 2)
        preview = history.import_markdown(app.ws, "p")
        again = history.import_markdown(app.ws, "p", preview_id=preview["preview_id"])
        self.assertEqual(again["versions_created"], 0)
        with app.ws.database() as db:
            self.assertEqual(db.execute("SELECT count(*) FROM md_objects").fetchone()[0], 1)
            self.assertEqual(db.execute("SELECT count(*) FROM md_versions").fetchone()[0], 2)

    def test_diff_separates_lines_without_final_newline(self):
        app = self.open_ws({"p/x.md": "x\n"})
        with app.ws.database() as db:
            with store.transaction(db, write=True):
                old = history.capture_version(db, "p", "d", "p/d.md", b"a\nold")
                new = history.capture_version(db, "p", "d", "p/d.md", b"a\nnew")
            diff = history.diff_versions(db, "p", old["version_id"], new["version_id"])["diff"]
        self.assertIn("-old", diff.splitlines(), repr(diff))
        self.assertIn("+new", diff.splitlines(), repr(diff))

    def test_damaged_objects_fail_closed(self):
        raw = b"# Damaged\r\n" + b"repeated compressible line\r\n" * 200
        app, _, ids = self.imported({"p/d.md": raw})
        key = digest(raw)
        with app.ws.database() as db:
            original = bytes(db.execute("SELECT payload FROM md_objects WHERE content_key=?", (key,)).fetchone()[0])
            cases = {
                "truncated": original[:-4],
                "garbage": b"\x00" * len(original),
                "trailing": original + b"x",
            }
            for name, payload in cases.items():
                with self.subTest(name):
                    self.damage(db, key, "payload=?, stored_bytes=?", payload, len(payload))
                    out = self.base / f"{name}.md"
                    self.assert_code("INTERNAL", history.export_version, db, app.ws, "p", ids["p/d.md"], out)
                    self.assertFalse(out.exists())
                    self.assert_code("INTERNAL", history.show_version, db, "p", ids["p/d.md"])
                    with self.assertRaises(Error), store.transaction(db, write=True):
                        history.restore_version_as_head(db, "p", ids["p/d.md"], "bad")
                    self.assertFalse(history.verify_history(db, "p")["ok"])
            self.assertEqual(db.execute("SELECT count(*) FROM md_versions").fetchone()[0], 1)

    def test_duplicate_of_damaged_object_is_not_reported_as_captured(self):
        app, _, _ = self.imported({"p/d.md": self.UNI})
        with app.ws.database() as db:
            self.damage(db, digest(self.UNI), "payload=?, stored_bytes=?", b"x", 1)
            with self.assertRaises(Error), store.transaction(db, write=True):
                history.capture_version(db, "p", "other", "p/copy.md", self.UNI)
        preview = history.import_markdown(app.ws, "p")
        with self.assertRaises(Error):
            history.import_markdown(app.ws, "p", preview_id=preview["preview_id"])

    def test_reimport_over_damaged_object_is_recorded(self):
        app, _, _ = self.imported({"p/d.md": self.UNI})
        with app.ws.database() as db:
            self.damage(db, digest(self.UNI), "payload=?, stored_bytes=?", b"x", 1)
        preview = history.import_markdown(app.ws, "p")
        try:
            again = history.import_markdown(app.ws, "p", preview_id=preview["preview_id"])
        except Error as error:
            self.assertEqual(error.code, "INTERNAL")
            return
        self.assertEqual(again["versions_created"], 0)
        self.fail("a damaged copy was reported as captured")

    def test_export_refuses_existing_symlink_and_source_destinations(self):
        app, _, ids = self.imported({"p/d.md": self.UNI})
        existing = self.base / "existing.md"
        existing.write_bytes(b"keep")
        link = self.base / "link.md"
        os.symlink(self.base / "nowhere.md", link)
        source = tree(self.root)
        with app.ws.database() as db:
            for dest in (existing, link, self.root / "p/new.md"):
                with self.subTest(dest=dest.name):
                    self.assert_code("DENIED", history.export_version, db, app.ws, "p", ids["p/d.md"], dest)
        self.assertEqual(existing.read_bytes(), b"keep")
        self.assertFalse((self.base / "nowhere.md").exists())
        self.assertEqual(tree(self.root), source)


if __name__ == "__main__":
    unittest.main()
