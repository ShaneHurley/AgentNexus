"""Wave 2 @inventory tests: A05 (staleness, safe/ambiguous rename, path reuse, deltas/symbols) and P02 (no-op, crash recovery, races, unreadable subtrees, writer contention)."""
from contextlib import closing
import json
import os
from pathlib import Path
import shutil
import tempfile
import threading
import unittest
from unittest.mock import patch

import librarian
from librarian import jobs, scan, store
from librarian.access import Source
from librarian.api import Librarian
from librarian.common import Error, digest, packed, utc
from librarian.config import policy_for


class InventoryWave2Tests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(dir="/private/tmp", prefix="nl-w2-inv-"))
        self.home = self.tmp / "home"
        self.root = self.tmp / "repo"
        self.root.mkdir(mode=0o700)
        self.prev_home = os.environ.get("LIBRARIAN_HOME")
        os.environ["LIBRARIAN_HOME"] = str(self.home)

    def tearDown(self):
        # Ensure any chmod 0 test dirs are restored before rmtree.
        for path in self.root.rglob("*"):
            if path.is_dir():
                try:
                    os.chmod(path, 0o755)
                except OSError:
                    pass
        if self.prev_home is None:
            os.environ.pop("LIBRARIAN_HOME", None)
        else:
            os.environ["LIBRARIAN_HOME"] = self.prev_home
        shutil.rmtree(self.tmp, ignore_errors=True)

    def put(self, rel: str, text: str) -> Path:
        p = self.root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
        return p

    def open_app(self, files: dict[str, str], name="invws") -> Librarian:
        for rel, body in files.items():
            self.put(rel, body)
        store.init(self.root, name, policy_for())
        app = Librarian(name)
        app.scan(True)
        return app

    def test_librarian_resolves_inside_candidate(self):
        cand = Path(__file__).resolve().parents[1] / "librarian"
        self.assertTrue(Path(librarian.__file__).resolve().is_relative_to(cand), librarian.__file__)

    def test_a05_dirty_tracking_staleness_surface_and_refresh_clears(self):
        app = self.open_app({"p/alpha.md": "# Alpha\ninitial alpha"})
        cached_map = app.map()
        self.assertTrue(Path(cached_map["index"]).is_file())

        with app.ws.database() as db:
            fresh = scan.check_staleness(db, app.ws)
            self.assertEqual(fresh["freshness"], "fresh")
            self.assertFalse(fresh["stale"])

        # Add a new file while map is cached -> surface pending/stale before trusting map.
        self.put("p/new_added.md", "# Added\nbrand new content")
        with app.ws.database() as db:
            stale = scan.check_staleness(db, app.ws)
            self.assertEqual(stale["freshness"], "pending")
            self.assertTrue(stale["stale"])
            self.assertIn("p/new_added.md", stale["pending_paths"])

        # Explicit dirty_paths coalescing (5 identical events -> 1 row).
        with app.ws.writer(), app.ws.database() as db, store.transaction(db, write=True):
            for _ in range(5):
                scan.record_dirty(db, ["p/new_added.md", "p/alpha.md"], reason="fs-event")
            count = db.execute("SELECT count(*) FROM dirty_paths").fetchone()[0]
            self.assertEqual(count, 2)

        # Refresh reconciles and clears pending dirty state.
        refreshed = scan.refresh(app.ws)
        self.assertEqual(refreshed["freshness"], "reconciled")
        with app.ws.database() as db:
            after = scan.check_staleness(db, app.ws)
            self.assertEqual(after["freshness"], "fresh")
            self.assertFalse(after["stale"])
            self.assertEqual(db.execute("SELECT count(*) FROM dirty_paths").fetchone()[0], 0)
        self.assertEqual([h["path"] for h in app.search("brand new")["hits"]], ["p/new_added.md"])

    def test_a05_safe_vs_ambiguous_rename_and_path_reuse_no_silent_approval(self):
        app = self.open_app({
            "p/approved_plan.md": "unique approved plan alpha",
            "p/move_src.md": "unique journaled move source",
            "p/orig.md": "shared ambiguous bytes",
            "p/reused.md": "first occupant at reused path",
        })
        # Approve p/approved_plan.md, p/move_src.md, and p/reused.md.
        for path, q in (("p/approved_plan.md", "approved plan"), ("p/move_src.md", "journaled move"),
                        ("p/reused.md", "first occupant")):
            h = app.search(q)["hits"][0]
            app.review(h["document_id"], h["revision_id"], "approved", "reviewed")
        old_hit = app.search("approved plan")["hits"][0]

        # 1. Unreviewed 1->1 rename on disk: NO silent identity or approval transfer, old handle STALE.
        (self.root / "p/approved_plan.md").rename(self.root / "p/renamed_plan.md")
        res1 = scan.refresh(app.ws)
        new_hit = app.search("approved plan")["hits"][0]
        self.assertEqual(new_hit["path"], "p/renamed_plan.md")
        self.assertNotEqual(new_hit["document_id"], old_hit["document_id"])
        self.assertNotEqual(new_hit["authority"], "approved")
        with self.assertRaises(Error) as ctx:
            app.get(old_hit["document_id"], old_hit["revision_id"])
        self.assertEqual(ctx.exception.code, "STALE")
        self.assertTrue(any(
            c["status"] == "unambiguous_candidate" and c["old_path"] == "p/approved_plan.md"
            and c["new_path"] == "p/renamed_plan.md" and not c["approval_transferred"]
            for c in res1["rename_candidates"]
        ), res1["rename_candidates"])

        # 2. Approved 1->1 move_map DOES preserve doc, rev, and approved authority.
        move_src_hit = app.search("journaled move")["hits"][0]
        (self.root / "p/move_src.md").rename(self.root / "p/move_dst.md")
        scan.scan(app.ws, move_map={"p/move_dst.md": "p/move_src.md"})
        moved_hit = app.search("journaled move")["hits"][0]
        self.assertEqual(moved_hit["path"], "p/move_dst.md")
        self.assertEqual(moved_hit["document_id"], move_src_hit["document_id"])
        self.assertEqual(moved_hit["revision_id"], move_src_hit["revision_id"])
        self.assertEqual(moved_hit["authority"], "approved")

        # 3. Ambiguous move_map (1->N or N->1) is rejected with CONFLICT.
        with self.assertRaises(Error) as mctx:
            scan.scan(app.ws, move_map={"p/x.md": "p/move_dst.md", "p/y.md": "p/move_dst.md"})
        self.assertEqual(mctx.exception.code, "CONFLICT")

        # 4. Ambiguous 1->N and N->1 unreviewed copies/renames stay unresolved.
        (self.root / "p/orig.md").unlink()
        self.put("p/copy_a.md", "shared ambiguous bytes")
        self.put("p/copy_b.md", "shared ambiguous bytes")
        res_1n = scan.refresh(app.ws)
        self.assertTrue(any(c["status"] == "ambiguous_unresolved" for c in res_1n["rename_candidates"]),
                        res_1n["rename_candidates"])

        (self.root / "p/copy_a.md").unlink()
        (self.root / "p/copy_b.md").unlink()
        self.put("p/merged.md", "shared ambiguous bytes")
        res_n1 = scan.refresh(app.ws)
        self.assertTrue(any(c["status"] == "ambiguous_unresolved" for c in res_n1["rename_candidates"]),
                        res_n1["rename_candidates"])

        # 5. Path reuse after deletion: new occupant gets new doc and NO silent approval transfer.
        reused_old = app.search("first occupant")["hits"][0]
        (self.root / "p/reused.md").unlink()
        scan.refresh(app.ws)
        self.put("p/reused.md", "second occupant at reused path")
        res_reuse = scan.refresh(app.ws)
        reused_new = app.search("second occupant")["hits"][0]
        self.assertNotEqual(reused_new["document_id"], reused_old["document_id"])
        self.assertNotEqual(reused_new["authority"], "approved")
        self.assertTrue(any(
            r["path"] == "p/reused.md" and reused_old["document_id"] in r["previous_docs"]
            and not r["approval_transferred"]
            for r in res_reuse["path_reuses"]
        ), res_reuse["path_reuses"])

    def test_a05_delta_intervals_active_chunks_fts_and_symbols(self):
        files = {f"p/f{i:02d}.md": f"# Doc {i}\noldtoken{i}" for i in range(50)}
        files["p/code.py"] = (
            "class HTTPServer:\n"
            "    def enableFeature(self):\n"
            "        sha256Digest = 'ok'\n"
            "def calculate_user_score():\n"
            "    return 1\n"
            "def caféHandler():\n"
            "    return 2\n"
        )
        app = self.open_app(files)
        with app.ws.database() as db:
            initial_intervals = db.execute("SELECT count(*) FROM member_intervals").fetchone()[0]
            self.assertEqual(initial_intervals, 51)
            # Verify symbols extracted and active_chunks_fts updated.
            syms = {r[0]: r[1] for r in db.execute("SELECT raw_symbol, split_tokens FROM symbols WHERE path='p/code.py'")}
            self.assertIn("enableFeature", syms)
            self.assertIn("enable", syms["enableFeature"])
            self.assertIn("feature", syms["enableFeature"])
            self.assertIn("HTTPServer", syms)
            self.assertIn("http", syms["HTTPServer"])
            self.assertIn("calculate_user_score", syms)
            self.assertIn("caféHandler", syms)

            fts_hits = db.execute(
                "SELECT ac.path FROM active_chunks_fts f JOIN active_chunks ac ON ac.rowid=f.rowid "
                "WHERE active_chunks_fts MATCH 'enable AND feature'"
            ).fetchall()
            self.assertEqual([r[0] for r in fts_hits], ["p/code.py"])

        # 10 one-file edits must add 10 interval rows, NOT 510!
        for i in range(10):
            self.put(f"p/f{i:02d}.md", f"# Doc {i}\nnewtoken{i}")
            scan.refresh(app.ws)

        with app.ws.database() as db:
            total_intervals = db.execute("SELECT count(*) FROM member_intervals").fetchone()[0]
            self.assertEqual(total_intervals, 61)
            # Archived chunks from edited files must NOT remain in active_chunks_fts.
            stale_fts = db.execute(
                "SELECT count(*) FROM active_chunks_fts WHERE active_chunks_fts MATCH 'oldtoken0'"
            ).fetchone()[0]
            self.assertEqual(stale_fts, 0)
            fresh_fts = db.execute(
                "SELECT count(*) FROM active_chunks_fts WHERE active_chunks_fts MATCH 'newtoken0'"
            ).fetchone()[0]
            self.assertEqual(fresh_fts, 1)

    def test_p02_noop_refresh_and_missed_events(self):
        app = self.open_app({"p/a.md": "alpha text", "p/b.md": "beta text"})
        g1 = app.status()["generation"]
        with app.ws.database() as db:
            revs_before = db.execute("SELECT count(*) FROM revisions").fetchone()[0]
            intervals_before = db.execute("SELECT count(*) FROM member_intervals").fetchone()[0]

        # Timestamp-only touch + no-op refresh: 0 new revisions, 0 new generations, 0 new intervals.
        p = self.root / "p/a.md"
        st = p.stat()
        os.utime(p, ns=(st.st_atime_ns, st.st_mtime_ns + 1_000_000))
        noop1 = scan.refresh(app.ws)
        noop2 = scan.refresh(app.ws)
        self.assertEqual(noop1["generation"], g1)
        self.assertEqual(noop2["generation"], g1)
        self.assertEqual((noop1["new_revisions"], noop2["new_revisions"]), (0, 0))

        with app.ws.database() as db:
            self.assertEqual(db.execute("SELECT count(*) FROM revisions").fetchone()[0], revs_before)
            self.assertEqual(db.execute("SELECT count(*) FROM member_intervals").fetchone()[0], intervals_before)

        # Missed events (add, edit, delete directly on disk without dirty tracking): refresh reconciles all.
        self.put("p/c.md", "gamma added")
        self.put("p/a.md", "alpha modified")
        (self.root / "p/b.md").unlink()
        rec = scan.refresh(app.ws)
        self.assertGreater(rec["generation"], g1)
        self.assertEqual(sorted(h["path"] for h in app.search("alpha OR gamma OR beta")["hits"]),
                         ["p/a.md", "p/c.md"])

    def test_p02_interrupted_journal_recovery_and_incremental_vs_full_rebuild_equivalence(self):
        app = self.open_app({"p/one.md": "one", "p/two.md": "two"})
        # Simulate crash during refresh() via before_publish fault.
        def boom():
            raise RuntimeError("simulated power loss")

        with self.assertRaises(RuntimeError):
            scan.refresh(app.ws, before_publish=boom)

        # Simulate stale running job + started refresh_journal row.
        with app.ws.writer(), app.ws.database() as db, store.transaction(db, write=True):
            g_cur = store.current(db)
            db.execute(
                "INSERT INTO refresh_journal VALUES('orphan-op',?,NULL,'refresh','started','{}',?,NULL)",
                (g_cur, utc()),
            )
            stale = scan.check_staleness(db, app.ws)
            self.assertTrue(stale["stale"])
            self.assertEqual(stale["reason"], "interrupted_refresh")

        rec_info = jobs.recover_interrupted(app.ws)
        self.assertIn("orphan-op", rec_info["interrupted_journal"])

        # Add an unindexed file before recovery refresh.
        self.put("p/three.md", "three new")
        recovered = scan.refresh(app.ws)
        self.assertEqual(recovered["freshness"], "reconciled")

        with app.ws.database() as db:
            states = dict(db.execute("SELECT op_id, state FROM refresh_journal").fetchall())
            self.assertEqual(states["orphan-op"], "recovered")
            inc_chunks = db.execute(
                "SELECT chunk, project_id, doc, rev, path, body, symbols FROM active_chunks ORDER BY chunk"
            ).fetchall()
            inc_intervals = db.execute(
                "SELECT path, doc, rev, status FROM member_intervals WHERE to_g IS NULL ORDER BY path"
            ).fetchall()
            inc_syms = db.execute(
                "SELECT path, raw_symbol, split_tokens FROM symbols WHERE rev IN "
                "(SELECT rev FROM member_intervals WHERE to_g IS NULL) ORDER BY path, raw_symbol"
            ).fetchall()

        # Compare against full rebuild + fresh workspace full scan.
        with app.ws.writer(), app.ws.database() as db, store.transaction(db, write=True):
            store.rebuild_active_chunks(db)
            rebuilt_chunks = db.execute(
                "SELECT chunk, project_id, doc, rev, path, body, symbols FROM active_chunks ORDER BY chunk"
            ).fetchall()
        self.assertEqual([tuple(r) for r in inc_chunks], [tuple(r) for r in rebuilt_chunks])

        tmp2 = Path(tempfile.mkdtemp(dir="/private/tmp", prefix="nl-w2-full-"))
        try:
            os.environ["LIBRARIAN_HOME"] = str(tmp2 / "home")
            root2 = tmp2 / "repo"
            shutil.copytree(self.root, root2)
            store.init(root2, "fullws", policy_for())
            app2 = Librarian("fullws")
            full_res = app2.scan(True)
            self.assertEqual(recovered["counts"], full_res["counts"])
            with app2.ws.database() as db2:
                full_intervals = db2.execute(
                    "SELECT path, status FROM member_intervals WHERE to_g IS NULL ORDER BY path"
                ).fetchall()
                full_syms = db2.execute(
                    "SELECT path, raw_symbol, split_tokens FROM symbols ORDER BY path, raw_symbol"
                ).fetchall()
            self.assertEqual([(r[0], r[3]) for r in inc_intervals], [tuple(r) for r in full_intervals])
            self.assertEqual([tuple(r) for r in inc_syms], [tuple(r) for r in full_syms])
        finally:
            os.environ["LIBRARIAN_HOME"] = str(self.home)
            shutil.rmtree(tmp2, ignore_errors=True)

    def test_p02_modified_while_hashing_and_unreadable_subtree_preserves_records(self):
        app = self.open_app({"p/volatile.md": "stable initial", "p/locked/restricted_note.md": "inside locked dir"})
        orig_doc = app.search("inside locked")["hits"][0]["document_id"]

        # 1. File modified during hashing -> marked unstable without corrupting catalog.
        real_read = Source._read

        def flaky_read(self_src, fd, name, capture, limit):
            if name == "volatile.md":
                raise Error("STALE", "Source changed during read")
            return real_read(self_src, fd, name, capture, limit)

        with patch.object(Source, "_read", flaky_read):
            res = scan.refresh(app.ws)
        self.assertTrue(res["partial"])
        self.assertEqual(res["freshness"], "unknown")
        self.assertEqual(res["counts"]["unstable"], 1)
        with app.ws.database() as db:
            m = store.get_member_at(db, res["generation"], "p/volatile.md")
            self.assertEqual((m["status"], m["reason"]), ("unstable", "source-changing"))

        # Once stabilized, refresh indexes cleanly.
        res_ok = scan.refresh(app.ws)
        self.assertFalse(res_ok["partial"])
        self.assertEqual(res_ok["freshness"], "reconciled")

        # 2. Real chmod 0 directory -> unreadable-subtree preserves prior doc (NOT tombstoned).
        locked_dir = self.root / "p/locked"
        os.chmod(locked_dir, 0o000)
        try:
            res_locked = scan.refresh(app.ws)
            self.assertTrue(res_locked["partial"])
            self.assertEqual(res_locked["freshness"], "unknown")
            self.assertIn("p/locked", res_locked["unreadable_subtrees"])
            with app.ws.database() as db:
                row = store.get_member_at(db, res_locked["generation"], "p/locked/restricted_note.md")
                self.assertEqual((row["doc"], row["status"], row["reason"]),
                                 (orig_doc, "failed", "unavailable-subtree"))
                retired = db.execute("SELECT retired_g FROM documents WHERE doc=?", (orig_doc,)).fetchone()[0]
                self.assertIsNone(retired)
        finally:
            os.chmod(locked_dir, 0o755)

        res_restored = scan.refresh(app.ws)
        self.assertFalse(res_restored["partial"])
        self.assertEqual(app.search("inside locked")["hits"][0]["document_id"], orig_doc)

    def test_p02_simultaneous_writers_and_managed_docs_exclusion(self):
        app = self.open_app({
            "docs/human_guide.md": "# Human Guide\nhuman authored documentation",
            "docs/INDEX.md": "# Managed Home\ngenerated content",
            "docs/staging_area/temp.md": "transient staging file",
        })
        # Register docs/INDEX.md in docs_manifests (published) and docs/staging_area in md_publications.
        with app.ws.writer(), app.ws.database() as db, store.transaction(db, write=True):
            g = store.current(db)
            db.execute(
                """INSERT INTO docs_manifests(manifest_id,project_id,generation,mode,docs_root,home_path,
                   renderer_version,files_json,manifest_hash,active,created_at)
                   VALUES('m1','docs',?,'published','docs','docs/INDEX.md',1,?,'h1',1,?)""",
                (g, packed({"INDEX.md": "abc"}), utc()),
            )
            db.execute(
                """INSERT INTO md_publications(pub_id,project_id,generation,destination,expected_old_hash,
                   new_hash,temp_location,operation_id,state,recovery_outcome,created_at,updated_at)
                   VALUES('pub1','docs',?,'docs',NULL,'h2',?,'op1','staging',NULL,?,?)""",
                (g, str(self.root / "docs/staging_area"), utc(), utc()),
            )

        res = scan.refresh(app.ws)
        self.assertEqual([h["path"] for h in app.search("human OR Managed OR transient")["hits"]],
                         ["docs/human_guide.md"])
        with app.ws.database() as db:
            idx_row = store.get_member_at(db, res["generation"], "docs/INDEX.md")
            self.assertEqual(idx_row["status"], "excluded")

        # Simultaneous writer contention -> bounded lock wait raises Error("UNAVAILABLE").
        entered = threading.Event()
        release = threading.Event()

        def hold_lock():
            with app.ws.writer():
                entered.set()
                release.wait(timeout=2.0)

        t = threading.Thread(target=hold_lock)
        t.start()
        self.assertTrue(entered.wait(timeout=2.0))
        try:
            with self.assertRaises(Error) as wctx:
                scan.refresh(app.ws, lock_timeout=0.05)
            self.assertEqual(wctx.exception.code, "UNAVAILABLE")
            with self.assertRaises(Error) as jctx:
                jobs.request_scan(app.ws, True, False, lock_timeout=0.05)
            self.assertEqual(jctx.exception.code, "UNAVAILABLE")
        finally:
            release.set()
            t.join(timeout=2.0)


if __name__ == "__main__":
    unittest.main()
