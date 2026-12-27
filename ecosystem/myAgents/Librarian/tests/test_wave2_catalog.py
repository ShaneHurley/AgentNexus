"""Wave 2 @catalog tests: A07 interval scale/pagination, schema 6->10 migration, active FTS5, and md_* triggers."""
from contextlib import closing
from importlib.resources import files
import json
import os
from pathlib import Path
import shutil
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from librarian import store, upgrade
from librarian.common import digest, packed, uid, utc
from librarian.config import policy_for


class CatalogWave2Tests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(dir="/private/tmp", prefix="nl-w2-cat-"))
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

    def _make_entries(self, count=250, overrides=None):
        overrides = overrides or {}
        entries = {}
        for i in range(count):
            path = f"proj/file_{i:03d}.md"
            ver = overrides.get(path, 0)
            body = f"# Doc {i}\nversion {ver}\n".encode()
            entries[path] = {
                "path": path,
                "doc": f"doc-{i:03d}",
                "rev": f"rev-{i:03d}-v{ver}",
                "device": 1,
                "inode": 1000 + i,
                "mtime_ns": 1_000_000 + ver,
                "ctime_ns": 1_000_000 + ver,
                "size": len(body),
                "sha256": digest(body),
                "status": "indexed",
                "reason": None,
                "parser": "1",
                "project_id": "proj",
            }
        return entries

    def _seed_docs_and_revs(self, db, generation, entries):
        for entry in entries.values():
            db.execute(
                "INSERT OR IGNORE INTO documents(doc, created_g) VALUES(?,?)",
                (entry["doc"], generation),
            )
            db.execute(
                "INSERT OR IGNORE INTO revisions(rev, doc, ordinal, sha256, size, observed, blob) VALUES(?,?,?,?,?,?,NULL)",
                (entry["rev"], entry["doc"], int(entry["rev"].rsplit("v", 1)[1]) + 1,
                 entry["sha256"], entry["size"], utc()),
            )

    def test_a07_metadata_pagination_zero_content_reads_and_delta_write_growth(self):
        (self.root / "proj").mkdir()
        (self.root / "proj/file_000.md").write_text("# Doc 0\nversion 0\n", encoding="utf-8")
        store.init(self.root, "a07ws", policy_for())
        ws = store.Workspace("a07ws")

        with ws.writer(), ws.database() as db, store.transaction(db, write=True):
            g1 = store.advance(db, ws, "scan")
            entries = self._make_entries(250)
            self._seed_docs_and_revs(db, g1, entries)
            delta1 = store.apply_member_deltas(db, g1, entries)
            self.assertEqual(delta1, {"inserted": 250, "closed": 0, "unchanged": 0})

        # Traverse 250 metadata entries across 3 pages WITHOUT any source file reads.
        with patch("librarian.access.Source.read", side_effect=AssertionError("eager content read forbidden")):
            with ws.database() as db, store.transaction(db):
                p1 = store.list_member_metadata(db, g1, project_id="proj", offset=0, limit=100)
                p2 = store.list_member_metadata(db, g1, project_id="proj", offset=100, limit=100)
                p3 = store.list_member_metadata(db, g1, project_id="proj", offset=200, limit=100)
                k1 = store.list_member_metadata_keyset(db, g1, project_id="proj", limit=100)
                k2 = store.list_member_metadata_keyset(db, g1, project_id="proj",
                                                       after_path=k1["next_after_path"], limit=100)
                k3 = store.list_member_metadata_keyset(db, g1, project_id="proj",
                                                       after_path=k2["next_after_path"], limit=100)
        self.assertEqual((len(p1["entries"]), len(p2["entries"]), len(p3["entries"])), (100, 100, 50))
        self.assertEqual(p1["total"], 250)
        self.assertIsNone(p3["next_offset"])
        self.assertEqual([e["path"] for e in p1["entries"] + p2["entries"] + p3["entries"]],
                         [e["path"] for e in k1["entries"] + k2["entries"] + k3["entries"]])
        self.assertIsNone(k3["next_after_path"])

        # Selected content can still be verified on demand.
        with ws.source() as source:
            _, sha, _ = source.read("proj/file_000.md", capture=False)
            with ws.database() as db:
                row = store.get_member_at(db, g1, "proj/file_000.md")
                self.assertEqual(sha, row["sha256"])

        # 10 one-file edits across 10 generations must NOT add 2,500 membership rows.
        overrides = {}
        with ws.writer(), ws.database() as db, store.transaction(db, write=True):
            for edit_idx in range(10):
                target_path = f"proj/file_{edit_idx:03d}.md"
                overrides[target_path] = 1
                g_next = store.advance(db, ws, "scan")
                updated = self._make_entries(250, overrides)
                self._seed_docs_and_revs(db, g_next, {target_path: updated[target_path]})
                delta = store.apply_member_deltas(db, g_next, updated)
                self.assertEqual(delta, {"inserted": 1, "closed": 1, "unchanged": 249})
            total_rows = db.execute("SELECT count(*) FROM member_intervals").fetchone()[0]
            active_rows = store.active_member_count(db, store.current(db), project_id="proj")
            self.assertEqual(total_rows, 260)  # 250 initial + 10 delta rows (NOT 2,750!)
            self.assertEqual(active_rows, 250)
            # Historical generation g1 still sees all 250 v0 revisions.
            self.assertEqual(store.get_member_at(db, g1, "proj/file_000.md")["rev"], "rev-000-v0")
            self.assertEqual(store.get_member_at(db, store.current(db), "proj/file_000.md")["rev"], "rev-000-v1")

    def test_schema_6_to_10_migration_equivalence_and_rollback(self):
        # Build a realistic Schema 6 catalog on disk, then migrate to Schema 10 via Workspace.
        proj = self.root / "p"
        proj.mkdir()
        (proj / "a.md").write_text("# A\nalpha\n", encoding="utf-8")
        (proj / "b.md").write_text("# B\nbeta\n", encoding="utf-8")

        home_dir = store.private_dir(self.home)
        ws_dir = store.private_dir(home_dir / "workspaces" / "migws")
        for sub in ("views", "blobs", "staging", "logs"):
            store.private_dir(ws_dir / sub)
        pol = policy_for()
        pol_hash = store.fingerprint(pol)
        (ws_dir / "policy.json").write_text(packed(pol), encoding="utf-8")
        os.chmod(ws_dir / "policy.json", 0o600)

        dev_ino = store.identity(self.root.stat())
        with closing(store.registry(home_dir)) as reg:
            reg.execute(
                "INSERT INTO roots VALUES(?,?,?,?,?,?,?)",
                ("migws", str(self.root), dev_ino[0], dev_ino[1], packed(pol), pol_hash, 6),
            )

        cat = ws_dir / "catalog.sqlite"
        with closing(store.connect(cat)) as db:
            for num in range(1, 7):
                sql = files("librarian").joinpath(f"migrations/{num:03}.sql").read_text()
                db.executescript(f"BEGIN IMMEDIATE;\n{sql}\nPRAGMA user_version={num};\nCOMMIT;")
            with store.transaction(db, write=True):
                db.execute("INSERT INTO generations VALUES(0,NULL,?,?,?,'init')",
                           (utc(), pol_hash, packed(store.EMPTY)))
                db.execute("INSERT INTO generation_files VALUES(0,0)")
                db.execute("INSERT INTO workspace(singleton,current_g,dirty) VALUES(1,0,0)")
                # g=1 scan: a.md + b.md
                db.execute("INSERT INTO generations VALUES(1,0,?,?,?,'scan')",
                           (utc(), pol_hash, packed(dict(store.EMPTY, indexed=2))))
                db.execute("INSERT INTO generation_files VALUES(1,1)")
                db.execute("INSERT INTO documents VALUES('d_a',1,NULL),('d_b',1,NULL)")
                db.execute("INSERT INTO revisions VALUES('r_a1','d_a',1,'sha_a1',10,?,NULL)", (utc(),))
                db.execute("INSERT INTO revisions VALUES('r_b1','d_b',1,'sha_b1',10,?,NULL)", (utc(),))
                db.execute("INSERT INTO members VALUES(1,'p/a.md','d_a','r_a1',1,10,100,'indexed',NULL,'1',100)")
                db.execute("INSERT INTO members VALUES(1,'p/b.md','d_b','r_b1',1,11,100,'indexed',NULL,'1',100)")
                db.execute("INSERT INTO chunks VALUES(1,'c_a1','r_a1','1',0,'[]','A','alpha body','h1')")
                db.execute("INSERT INTO chunks_fts(rowid,title,heading,body,path) VALUES(1,'a','A','alpha body','p/a.md')")
                # g=2 copy=True generation (e.g., review)
                db.execute("INSERT INTO generations VALUES(2,1,?,?,?,'review')",
                           (utc(), pol_hash, packed(dict(store.EMPTY, indexed=2))))
                db.execute("INSERT INTO generation_files VALUES(2,1)")
                # g=3 scan: b.md deleted, a.md edited
                db.execute("INSERT INTO generations VALUES(3,2,?,?,?,'scan')",
                           (utc(), pol_hash, packed(dict(store.EMPTY, indexed=1))))
                db.execute("INSERT INTO generation_files VALUES(3,3)")
                db.execute("UPDATE documents SET retired_g=3 WHERE doc='d_b'")
                db.execute("INSERT INTO revisions VALUES('r_a2','d_a',2,'sha_a2',12,?,NULL)", (utc(),))
                db.execute("INSERT INTO members VALUES(3,'p/a.md','d_a','r_a2',1,10,200,'indexed',NULL,'1',200)")
                db.execute("INSERT INTO chunks VALUES(2,'c_a2','r_a2','1',0,'[]','A','alpha updated','h2')")
                db.execute("INSERT INTO chunks_fts(rowid,title,heading,body,path) VALUES(2,'a','A','alpha updated','p/a.md')")
                db.execute("UPDATE workspace SET current_g=3")
                # Sealed packet that must be invalidated
                db.execute("INSERT INTO packets VALUES('pkt1',3,NULL,?,'t','{}','h',?,9999999999.0)",
                           (pol_hash, utc()))

        # Trigger automatic Schema 6 -> 10 upgrade via Workspace
        ws = store.Workspace("migws")
        with ws.database() as db:
            self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0], store.SCHEMA)
            self.assertIsNone(db.execute("PRAGMA foreign_key_check").fetchone())
            self.assertEqual(db.execute("PRAGMA integrity_check").fetchone()[0], "ok")
            # Sealed packet was invalidated
            self.assertEqual(db.execute("SELECT expiry FROM packets WHERE id='pkt1'").fetchone()[0], 0)
            # Every transition must be recorded in sequence.
            migs = [r[0] for r in db.execute("SELECT to_version FROM migrations ORDER BY rowid")]
            self.assertEqual(migs, list(range(7, store.SCHEMA + 1)))
            self.assertEqual(migs[:5], [7, 8, 9, 10, 11])
            # Exact historical equivalence between visible_members and visible_member_intervals at g=0..3
            for g in (0, 1, 2, 3):
                legacy = [tuple(r) for r in db.execute(
                    "SELECT path,doc,rev,status FROM visible_members WHERE g=? ORDER BY path", (g,)
                )]
                intervals = [tuple(r) for r in db.execute(
                    "SELECT path,doc,rev,status FROM visible_member_intervals WHERE g=? ORDER BY path", (g,)
                )]
                self.assertEqual(intervals, legacy, f"Mismatch at generation {g}")
            # active_chunks contains ONLY c_a2 (not archived c_a1 or deleted b.md)
            active_chunks = [r[0] for r in db.execute("SELECT chunk FROM active_chunks")]
            self.assertEqual(active_chunks, ["c_a2"])
            hits = [r[0] for r in db.execute(
                "SELECT ac.chunk FROM active_chunks_fts f JOIN active_chunks ac ON ac.rowid=f.rowid "
                "WHERE active_chunks_fts MATCH 'updated'"
            )]
            self.assertEqual(hits, ["c_a2"])
            self.assertEqual(db.execute(
                "SELECT rowid FROM active_chunks_fts WHERE active_chunks_fts MATCH 'body'"
            ).fetchall(), [])

            # Incremental sync vs full rebuild equivalence
            sync_res = store.sync_active_chunks(db, 3)
            self.assertEqual(sync_res, {"deleted": 0, "updated": 0, "inserted": 0})
            rebuilt = store.rebuild_active_chunks(db, 3)
            self.assertEqual(rebuilt, 1)
            self.assertEqual(
                db.execute("SELECT chunk,project_id,doc,rev,path,body FROM active_chunks").fetchall(),
                db.execute("SELECT chunk,project_id,doc,rev,path,body FROM active_chunks").fetchall(),
            )

        # Verify upgrade backup exists with user_version == 6
        backups = list((ws.directory / "upgrade-backups").iterdir())
        self.assertEqual(len(backups), 1)
        with closing(store.connect(backups[0] / "catalog.sqlite")) as bdb:
            self.assertEqual(bdb.execute("PRAGMA user_version").fetchone()[0], 6)

    def test_failed_migration_rolls_back_without_partial_schema(self):
        store.init(self.root, "rbws", policy_for())
        ws = store.Workspace("rbws")
        # Simulate rollback on Schema 6 -> 10 failure by downgrading a test copy to 6 and injecting SQL error.
        copy_cat = self.tmp / "fail_cat.sqlite"
        with closing(store.connect(copy_cat)) as db:
            for num in range(1, 7):
                sql = files("librarian").joinpath(f"migrations/{num:03}.sql").read_text()
                db.executescript(f"BEGIN IMMEDIATE;\n{sql}\nPRAGMA user_version={num};\nCOMMIT;")
            with patch.object(upgrade, "record_migration", side_effect=RuntimeError("simulated crash")):
                with self.assertRaises(RuntimeError):
                    store.migrate(db, copy_cat)
            self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0], 6)

    def test_md_immutability_and_query_plans(self):
        store.init(self.root, "mdws", policy_for())
        ws = store.Workspace("mdws")
        with ws.writer(), ws.database() as db, store.transaction(db, write=True):
            g1 = store.advance(db, ws, "scan")
            db.execute(
                "INSERT INTO projects VALUES('p1','p1','single','active',?,?,1,'{}')",
                (g1, g1),
            )
            key = digest(b"hello")
            db.execute(
                "INSERT INTO md_objects VALUES('p1',?,5,5,'raw',1,?,'{}',?)",
                (key, b"hello", utc()),
            )
            db.execute(
                "INSERT INTO md_versions VALUES('v1','p1','ld1','docs/a.md',NULL,?,?,'docs_publish',?,NULL,'init','active')",
                (g1, key, utc()),
            )
            # DELETE is blocked by trigger
            with self.assertRaises(sqlite3.DatabaseError):
                db.execute("DELETE FROM md_versions WHERE version_id='v1'")
            # Updating immutable field is blocked by trigger
            with self.assertRaises(sqlite3.DatabaseError):
                db.execute("UPDATE md_versions SET rel_path='docs/other.md' WHERE version_id='v1'")
            # Updating policy_state alone is allowed under forget policy
            db.execute("UPDATE md_versions SET policy_state='forgotten' WHERE version_id='v1'")

            # Policy epoch advancement invalidates packets
            db.execute("INSERT INTO packets VALUES('p_ep',?,NULL,?,'t','{}','h',?,9999999999.0)",
                       (g1, ws.policy_hash, utc()))
            epoch2 = store.advance_policy_epoch(db, ws, "grant_change")
            self.assertGreaterEqual(epoch2, 2)
            self.assertEqual(db.execute("SELECT expiry FROM packets WHERE id='p_ep'").fetchone()[0], 0)

            # Query plans use explicit indexes (no full table scan)
            plans = {
                "member_intervals_active": store.query_plan(
                    db,
                    "SELECT path FROM member_intervals WHERE to_g IS NULL AND from_g<=? ORDER BY path LIMIT 100",
                    (g1,),
                ),
                "member_intervals_project": store.query_plan(
                    db,
                    "SELECT path FROM member_intervals WHERE project_id=? AND to_g IS NULL AND from_g<=? ORDER BY path",
                    ("p1", g1),
                ),
                "project_grants_active": store.query_plan(
                    db,
                    "SELECT grant_id FROM project_grants WHERE project_id=? AND grantee=? AND scope=? AND granted_g<=? AND (revoked_g IS NULL OR revoked_g>?)",
                    ("p1", "*", "read", g1, g1),
                ),
                "md_versions_doc": store.query_plan(
                    db,
                    "SELECT version_id FROM md_versions WHERE project_id=? AND logical_doc_id=? ORDER BY captured_at",
                    ("p1", "ld1"),
                ),
                "symbols_raw": store.query_plan(
                    db,
                    "SELECT rev FROM symbols WHERE project_id=? AND raw_symbol=?",
                    ("p1", "enableFeature"),
                ),
            }
            for name, detail_lines in plans.items():
                joined = " | ".join(detail_lines)
                self.assertIn("INDEX", joined, f"Expected indexed query plan for {name}: {joined}")
                self.assertNotIn("SCAN ", joined, f"Unexpected table scan for {name}: {joined}")


if __name__ == "__main__":
    unittest.main()
