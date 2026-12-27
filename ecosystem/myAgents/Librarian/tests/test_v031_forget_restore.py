"""Wave 1 Task 3 tests (B05, B11, B14): forget filtering, symbols purge, filter_output, restore non-resurrection."""
import os
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest import mock

from librarian import backup, history, privacy, scope, search, store
from librarian.api import Librarian
from librarian.common import Error
from librarian.config import policy_for


class V031ForgetRestoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(dir="/private/tmp", prefix="nl-v031-forget-"))
        self.home = self.tmp / "home"
        self.root = self.tmp / "repo"
        self.root.mkdir(mode=0o700)
        self.prev_home = os.environ.get("LIBRARIAN_HOME")
        os.environ["LIBRARIAN_HOME"] = str(self.home)

    def tearDown(self):
        if self.prev_home is None:
            os.environ.pop("LIBRARIAN_HOME", None)
        else:
            os.environ["LIBRARIAN_HOME"] = self.prev_home
        shutil.rmtree(self.tmp, ignore_errors=True)

    def put(self, rel: str, text: str) -> Path:
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def _open_ws(self):
        self.put("proja/forget_path.py", "def forgotten_zebra_fn():\n    return 'zephyr_path_tok'\n")
        self.put("proja/forget_doc.py", "def forgotten_doc_fn():\n    return 'zephyr_doc_tok'\n")
        self.put("proja/keep.py", "def kept_alpha_fn():\n    return 'zephyr_keep_tok'\n")
        self.put("projb/b_forget.py", "def b_forget_fn():\n    return 'zephyr_projb_tok'\n")
        pol = policy_for()
        pol.setdefault("privacy", {})["allow_forget"] = True
        store.init(self.root, "fgws", pol)
        app = Librarian("fgws")
        app.scan(True)
        return app

    def test_forget_by_path_suppressed_in_sql_and_search_get(self):
        app = self._open_ws()
        hit_path = app.search("zephyr_path_tok", project="proja")["hits"][0]
        with app.ws.writer(), app.ws.database() as db, store.transaction(db, write=True):
            privacy.record_forget_event(
                db, app.ws, "proja", "path", "proja/forget_path.py",
                reason="forget by path", purge=False,
            )
        with app.ws.database() as db:
            g = store.current(db)
            self.assertEqual(
                search._symbol_matches(db, g, g, "proja", "forgotten_zebra_fn", set()),
                [],
            )
            exact_rows, _ = search._exact_path_matches(
                db, g, g, "proja", "proja/forget_path.py", set()
            )
            self.assertEqual(exact_rows, [])
            shortlist = search._fetch_shortlist_rows(
                db, g, g, "proja", ["zephyr_path_tok"], set(), None, True, 20
            )
            self.assertEqual(shortlist, [])
            with self.assertRaises(Error) as ctx:
                search.get(db, app.ws, hit_path["document_id"], hit_path["revision_id"], project="proja")
            self.assertEqual(ctx.exception.code, "DENIED")

    def test_forget_document_purge_false_clears_derived_indexes_including_symbols(self):
        app = self._open_ws()
        hit_doc = app.search("zephyr_doc_tok", project="proja")["hits"][0]
        rev = hit_doc["revision_id"]
        doc = hit_doc["document_id"]
        with app.ws.database() as db:
            self.assertGreater(db.execute("SELECT count(*) FROM symbols WHERE rev=?", (rev,)).fetchone()[0], 0)
            self.assertGreater(db.execute("SELECT count(*) FROM active_chunks WHERE rev=?", (rev,)).fetchone()[0], 0)
        with app.ws.writer(), app.ws.database() as db, store.transaction(db, write=True):
            privacy.record_forget_event(db, app.ws, "proja", "document", doc, reason="forget doc", purge=False)
        with app.ws.database() as db:
            self.assertEqual(db.execute("SELECT count(*) FROM active_chunks WHERE rev=?", (rev,)).fetchone()[0], 0)
            self.assertEqual(
                db.execute(
                    "SELECT count(*) FROM active_chunks_fts WHERE active_chunks_fts MATCH 'forgotten_doc_fn'"
                ).fetchone()[0],
                0,
            )
            self.assertEqual(
                db.execute(
                    "SELECT count(*) FROM chunks_fts WHERE chunks_fts MATCH 'zephyr_doc_tok'"
                ).fetchone()[0],
                0,
            )
            self.assertEqual(db.execute("SELECT count(*) FROM symbols WHERE rev=?", (rev,)).fetchone()[0], 0)

    def test_purge_unreferenced_bytes_with_none_project_clears_all_projects(self):
        app = self._open_ws()
        hit_a = app.search("zephyr_doc_tok", project="proja")["hits"][0]
        hit_b = app.search("zephyr_projb_tok", project="projb")["hits"][0]
        with app.ws.writer(), app.ws.database() as db, store.transaction(db, write=True):
            # Insert a forget_event directly without pre-clearing active_chunks to isolate purge_unreferenced_bytes(project_id=None).
            g = store.current(db)
            ep = store.current_policy_epoch(db)
            db.execute(
                "INSERT INTO forget_events VALUES('fe-a','proja','document',?,NULL,?,?,'fg a','op','2026-01-01T00:00:00Z')",
                (hit_a["document_id"], g, ep),
            )
            db.execute(
                "INSERT INTO forget_events VALUES('fe-b','projb','document',?,NULL,?,?,'fg b','op','2026-01-01T00:00:00Z')",
                (hit_b["document_id"], g, ep),
            )
            res = privacy.purge_unreferenced_bytes(db, app.ws, project_id=None)
            self.assertGreaterEqual(res["chunks_purged"], 2)
            self.assertEqual(
                db.execute("SELECT count(*) FROM chunks WHERE rev IN (?,?)",
                           (hit_a["revision_id"], hit_b["revision_id"])).fetchone()[0],
                0,
            )
            self.assertEqual(
                db.execute("SELECT count(*) FROM active_chunks WHERE rev IN (?,?)",
                           (hit_a["revision_id"], hit_b["revision_id"])).fetchone()[0],
                0,
            )

    def test_forget_shared_md_version_preserves_active_sibling(self):
        app = self._open_ws()
        hit_keep = app.search("zephyr_keep_tok", project="proja")["hits"][0]
        shared_bytes = b"# Shared\n\nSharedSiblingUniqueToken42\n"
        with app.ws.writer(), app.ws.database() as db, store.transaction(db, write=True):
            v1 = history.capture_version(
                db, "proja", "doc-s1", "proja/s1.md", shared_bytes,
                origin="capture", reason="v1", source_rev=hit_keep["revision_id"],
            )
            v2 = history.capture_version(
                db, "proja", "doc-s2", "proja/s2.md", shared_bytes,
                origin="capture", reason="v2", source_rev=hit_keep["revision_id"],
            )
            self.assertEqual(v1["content_key"], v2["content_key"])
            privacy.record_forget_event(
                db, app.ws, "proja", "version", v1["version_id"], reason="forget v1 only", purge=False
            )
            ft = privacy.forgotten_targets(db, "proja")
            self.assertIn(v1["version_id"], ft["versions"])
            self.assertNotIn(hit_keep["revision_id"], ft["revisions"])
            self.assertNotIn(v1["content_key"], ft["content_keys"])
            # Sibling md_search entry must remain searchable.
            hits = db.execute(
                "SELECT count(*) FROM md_search WHERE md_search MATCH 'SharedSiblingUniqueToken42'"
            ).fetchone()[0]
            self.assertGreater(hits, 0)

    def test_backup_restore_does_not_resurrect_forgotten_rows_and_rebuilds_once(self):
        app = self._open_ws()
        hit_doc = app.search("zephyr_doc_tok", project="proja")["hits"][0]
        hit_path = app.search("zephyr_path_tok", project="proja")["hits"][0]
        hit_keep = app.search("zephyr_keep_tok", project="proja")["hits"][0]
        with app.ws.writer(), app.ws.database() as db, store.transaction(db, write=True):
            v_fg = history.capture_version(
                db, "proja", "doc-vhist", "proja/vhist.md",
                b"# ForgottenVersionUniqueToken\n", origin="capture", reason="fg ver",
            )
            privacy.record_forget_event(db, app.ws, "proja", "document", hit_doc["document_id"], reason="fg doc", purge=False)
            privacy.record_forget_event(db, app.ws, "proja", "path", "proja/forget_path.py", reason="fg path", purge=False)
            privacy.record_forget_event(db, app.ws, "proja", "version", v_fg["version_id"], reason="fg ver", purge=False)

        bkp_dir = self.tmp / "bkp"
        backup.backup(app.ws, bkp_dir)
        new_home = self.tmp / "restored_home"
        orig_rebuild = store.rebuild_active_chunks
        rebuild_calls = 0

        def counting_rebuild(*args, **kwargs):
            nonlocal rebuild_calls
            rebuild_calls += 1
            return orig_rebuild(*args, **kwargs)

        with mock.patch.object(backup, "rebuild_active_chunks", counting_rebuild):
            os.environ["LIBRARIAN_HOME"] = str(new_home)
            backup.restore(bkp_dir, "fgws", root=self.root)

        self.assertEqual(rebuild_calls, 0, f"backup.restore should rely on reindex() instead of duplicate rebuild_active_chunks (got {rebuild_calls})")
        restored = Librarian("fgws")
        with restored.ws.database() as db:
            for rev in (hit_doc["revision_id"], hit_path["revision_id"]):
                self.assertEqual(db.execute("SELECT count(*) FROM active_chunks WHERE rev=?", (rev,)).fetchone()[0], 0)
                self.assertEqual(db.execute("SELECT count(*) FROM symbols WHERE rev=?", (rev,)).fetchone()[0], 0)
            self.assertEqual(
                db.execute("SELECT count(*) FROM chunks_fts WHERE chunks_fts MATCH 'zephyr_doc_tok'").fetchone()[0], 0
            )
            self.assertEqual(
                db.execute("SELECT count(*) FROM chunks_fts WHERE chunks_fts MATCH 'zephyr_path_tok'").fetchone()[0], 0
            )
            self.assertEqual(
                db.execute("SELECT count(*) FROM md_search WHERE md_search MATCH 'ForgottenVersionUniqueToken'").fetchone()[0], 0
            )
            # Kept row must still exist!
            self.assertGreater(
                db.execute("SELECT count(*) FROM active_chunks WHERE rev=?", (hit_keep["revision_id"],)).fetchone()[0], 0
            )

    def test_filter_output_preserves_dict_shaped_omissions(self):
        pol = policy_for()
        pol.setdefault("privacy", {}).setdefault("canaries", []).append("CANARY_XYZ_123")
        payload = {
            "hits": [{"document_id": "d1", "path": "proja/a.md", "quote": "hello CANARY_XYZ_123"}],
            "omissions": {"total": 2, "by_reason": {"budget": 2}, "reasons": ["budget"]},
        }
        filtered = privacy.filter_output(payload, surface="local", policy=pol)
        self.assertIsInstance(filtered["omissions"], dict)
        self.assertIn("total", filtered["omissions"])
        self.assertIn("by_reason", filtered["omissions"])
        self.assertIn("reasons", filtered["omissions"])
        self.assertIn("budget", filtered["omissions"]["reasons"])

    def test_filter_output_dict_omissions_increments_existing_total(self):
        pol = policy_for()
        pol.setdefault("privacy", {}).setdefault("canaries", []).append("CANARY_TOT_1")
        payload = {
            "hits": [{"quote": "CANARY_TOT_1"}],
            "omissions": {"total": 5, "by_reason": {"budget": 2}, "reasons": ["budget"]},
        }
        filtered = privacy.filter_output(payload, surface="local", policy=pol)
        self.assertEqual(filtered["omissions"]["total"], 6)
        self.assertEqual(filtered["omissions"]["by_reason"]["canary"], 1)

    def test_content_key_forget_purges_owner_immediately_and_preserves_other_project_on_rebuild(self):
        self.put("proja/shared_dup.md", "shared identical bytes token omega555")
        self.put("projb/shared_dup.md", "shared identical bytes token omega555")
        pol = policy_for()
        pol.setdefault("privacy", {})["allow_forget"] = True
        store.init(self.root, "ckws", pol)
        app = Librarian("ckws")
        app.scan(True)
        with app.ws.database() as db:
            sha = db.execute(
                "SELECT r.sha256 FROM revisions r JOIN visible_members m USING(rev) WHERE m.g=? AND m.path='proja/shared_dup.md'",
                (store.current(db),),
            ).fetchone()[0]
        with app.ws.writer(), app.ws.database() as db, store.transaction(db, write=True):
            privacy.record_forget_event(db, app.ws, "proja", "content_key", sha, "forget alpha only", purge=False)
            paths_after_forget = [r[0] for r in db.execute("SELECT path FROM active_chunks ORDER BY path").fetchall()]
            self.assertNotIn("proja/shared_dup.md", paths_after_forget)
            self.assertIn("projb/shared_dup.md", paths_after_forget)
            store.rebuild_active_chunks(db)
            paths_after_rebuild = [r[0] for r in db.execute("SELECT path FROM active_chunks ORDER BY path").fetchall()]
            self.assertNotIn("proja/shared_dup.md", paths_after_rebuild)
            self.assertIn("projb/shared_dup.md", paths_after_rebuild)
            search.reindex(db)
            fts_paths = [r[0] for r in db.execute("SELECT path FROM chunks_fts ORDER BY path").fetchall()]
            self.assertNotIn("proja/shared_dup.md", fts_paths)
            self.assertIn("projb/shared_dup.md", fts_paths)

    def test_forget_resolves_project_id_and_canonical_name_aliases(self):
        self.put("alpha_canon/a.md", "alpha canon doc token psi888")
        pol = policy_for()
        pol.setdefault("privacy", {})["allow_forget"] = True
        store.init(self.root, "aliasws", pol)
        app = Librarian("aliasws")
        app.scan(True)
        with app.ws.writer(), app.ws.database() as db, store.transaction(db, write=True):
            g = store.current(db)
            scope.ensure_project(db, "proj-alpha-id", canonical_name="alpha_canon", generation=g)
            privacy.record_forget_event(db, app.ws, "proj-alpha-id", "path", "alpha_canon/a.md", "forget by pid", purge=False)
            self.assertTrue(privacy.is_forgotten(db, "alpha_canon", path="alpha_canon/a.md"))
            self.assertTrue(scope.is_forgotten(db, project_id="alpha_canon", path="alpha_canon/a.md"))
            self.assertTrue(privacy.is_forgotten(db, "proj-alpha-id", path="alpha_canon/a.md"))
            self.assertTrue(scope.is_forgotten(db, project_id="proj-alpha-id", path="alpha_canon/a.md"))

    def test_md_version_forget_does_not_mark_other_project_row_forgotten(self):
        app = self._open_ws()
        with app.ws.writer(), app.ws.database() as db, store.transaction(db, write=True):
            g = store.current(db)
            va = history.capture_version(db, "proja", "da", "shared_name.md", b"same md bytes 999", generation=g, reason="a")
            vb = history.capture_version(db, "projb", "db", "shared_name.md", b"same md bytes 999", generation=g, reason="b")
            privacy.record_forget_event(db, app.ws, "proja", "version", va["version_id"], "forget proja v", purge=False)
            ft = privacy.forgotten_targets(db)
            self.assertTrue(privacy.row_is_forgotten(ft, project_id="proja", sha256=va["content_key"]))
            self.assertFalse(privacy.row_is_forgotten(ft, project_id="projb", sha256=vb["content_key"]))


if __name__ == "__main__":
    unittest.main()
