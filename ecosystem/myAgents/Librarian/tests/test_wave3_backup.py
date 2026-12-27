"""Wave 3 @backup tests: H05 (consistent SQLite/md_* backup, clean-root restore, historical FTS rebuild, footprint) and X04 (upgrade/rollback consistency)."""
from contextlib import closing
from importlib.resources import files
import json
import os
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

import librarian
from librarian import backup, history, scope, store, upgrade
from librarian.api import Librarian
from librarian.common import Error, digest, packed, utc
from librarian.config import policy_for


class BackupWave3Tests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(dir="/private/tmp", prefix="nl-w3-bak-"))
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
        p = self.root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
        return p

    def test_librarian_resolves_inside_candidate(self):
        cand = Path(__file__).resolve().parents[1] / "librarian"
        self.assertTrue(Path(librarian.__file__).resolve().is_relative_to(cand), librarian.__file__)

    def test_h05_backup_clean_restore_md_search_rebuild_forget_and_footprint(self):
        self.put("p/readme.md", "# Project P\ncurrent readme\n")
        store.init(self.root, "demo", policy_for(retain_mib=4, allow_forget=True))
        app = Librarian("demo")
        app.scan(True)

        # Capture redundant Markdown versions (A -> B -> A + distinct versions + 1 forgotten version).
        repeated_block = ("Nexus Librarian lossless history compression block.\n" * 60).encode("utf-8")
        ver_a1_bytes = b"# Plan A\r\nalpha_unique_term\r\n" + repeated_block
        ver_b_bytes = b"# Plan B\r\nbeta_unique_term\r\n" + repeated_block
        ver_a2_bytes = ver_a1_bytes  # deduplicated md_object, 3rd md_version
        ver_c_bytes = b"# Forgotten Plan\ncanaryuniquetoken CANARY_BACKUP_FORGOT_99\n" + repeated_block

        with app.ws.writer(), app.ws.database() as db, store.transaction(db, write=True):
            g = store.current(db)
            scope.ensure_project(db, "p", canonical_name="p", generation=g)
        scope.grant_project(app.ws, "p", "default", scope="history", reason="test")
        scope.grant_project(app.ws, "p", "default", scope="read", reason="test")
        with app.ws.writer(), app.ws.database() as db, store.transaction(db, write=True):
            g = store.current(db)
            v_a1 = history.capture_version(db, "p", "doc-plan", "p/plan.md", ver_a1_bytes, generation=g, reason="v1")
            v_b = history.capture_version(db, "p", "doc-plan", "p/plan.md", ver_b_bytes, generation=g, reason="v2")
            v_a2 = history.capture_version(db, "p", "doc-plan", "p/plan.md", ver_a2_bytes, generation=g, reason="v3-back")
            v_c = history.capture_version(db, "p", "doc-forgot", "p/old_note.md", ver_c_bytes, generation=g, reason="temp")
            history.forget_version(db, app.ws, "p", v_c["version_id"], "forget sensitive draft")
        # forget_version advances policy_epoch; re-grant in the new epoch before post-restore reads.
        scope.grant_project(app.ws, "p", "default", scope="history", reason="re-grant post-forget epoch")
        scope.grant_project(app.ws, "p", "default", scope="read", reason="re-grant post-forget epoch")

        backup_dir = self.tmp / "backup_out"
        bak = app.backup(backup_dir)
        self.assertIn("footprint", bak)
        self.assertIn("residual_boundaries", bak)
        self.assertFalse(bak["residual_boundaries"]["sqlite_physical_erasure_guaranteed"])
        fp_bak = bak["footprint"]
        # Redundant Markdown + zlib must show concrete storage savings.
        self.assertGreater(fp_bak["raw_payload_bytes"], fp_bak["stored_object_bytes"])
        self.assertLess(fp_bak["compression_ratio"], 0.5)
        self.assertGreater(fp_bak["backup_bytes"], 0)
        self.assertGreater(fp_bak["fts_index_bytes"], 0)

        manifest = json.loads((backup_dir / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(manifest["history"]["versions_count"], 4)
        self.assertEqual(manifest["history"]["objects_count"], 3)  # A->B->A + C = 3 objects

        # Restore to a clean root & clean isolated LIBRARIAN_HOME.
        clean_root = self.tmp / "clean_root"
        shutil.copytree(self.root, clean_root)
        clean_home = self.tmp / "clean_home"
        with patch.dict(os.environ, {"LIBRARIAN_HOME": str(clean_home)}):
            dry = backup.restore(backup_dir, "demo")
            self.assertFalse(dry["restored"])
            self.assertTrue(dry["checked"])

            restored = backup.restore(backup_dir, "demo", clean_root)
            self.assertTrue(restored["restored"])
            self.assertGreater(restored["restore_ms"], 0)
            self.assertTrue(restored["history"]["verified"])
            self.assertIn("footprint", restored)

            restored_app = Librarian("demo")
            with restored_app.ws.database() as check:
                with self.assertRaises(Error) as denied:
                    history.search_history(check, "p", "alpha_unique_term")
                self.assertEqual(denied.exception.code, "DENIED")
            restored_app.recovery_acknowledge("verified restored backup restrictions in test")
            restored_app.grant_project("p", "default", scope_name="history")
            with restored_app.ws.database() as rdb:
                self.assertEqual(rdb.execute("PRAGMA integrity_check").fetchone()[0], "ok")
                self.assertEqual(rdb.execute("PRAGMA foreign_key_check").fetchall(), [])
                vh = history.verify_history(rdb, "p", raise_on_error=True)
                self.assertTrue(vh["ok"])
                # Byte-identical round trips on all non-forgotten versions.
                for vid, expected in (
                    (v_a1["version_id"], ver_a1_bytes),
                    (v_b["version_id"], ver_b_bytes),
                    (v_a2["version_id"], ver_a2_bytes),
                ):
                    ver_row = rdb.execute("SELECT content_key FROM md_versions WHERE version_id=?", (vid,)).fetchone()
                    obj_row = rdb.execute("SELECT * FROM md_objects WHERE project_id='p' AND content_key=?",
                                          (ver_row["content_key"],)).fetchone()
                    self.assertEqual(history.decode_object(obj_row), expected)

                # Historical FTS search works for non-forgotten versions and excludes forgotten version!
                hits_alpha = history.search_history(rdb, "p", "alpha_unique_term")
                self.assertEqual(len(hits_alpha["hits"]), 1)
                hits_beta = history.search_history(rdb, "p", "beta_unique_term")
                self.assertEqual(len(hits_beta["hits"]), 1)
                hits_forgot = history.search_history(rdb, "p", "canaryuniquetoken")
                self.assertEqual(hits_forgot["hits"], [])
                with self.assertRaises(Error) as fctx:
                    history.show_version(rdb, "p", v_c["version_id"])
                self.assertEqual(fctx.exception.code, "NOT_FOUND")

    def test_h05_negative_controls_tampered_backup_wrong_workspace_and_disk_full(self):
        self.put("p/a.md", "# A\nhello")
        store.init(self.root, "demo", policy_for())
        app = Librarian("demo")
        app.scan(True)

        backup_dir = self.tmp / "bad_bak"
        app.backup(backup_dir)

        # 1. Wrong workspace denied.
        with patch.dict(os.environ, {"LIBRARIAN_HOME": str(self.tmp / "h1")}):
            with self.assertRaises(Error) as ctx:
                backup.restore(backup_dir, "other")
            self.assertEqual(ctx.exception.code, "DENIED")

        # 2. Tampered manifest history digest fails restore.
        tampered_dir = self.tmp / "tampered_bak"
        shutil.copytree(backup_dir, tampered_dir)
        m_path = tampered_dir / "manifest.json"
        m = json.loads(m_path.read_text(encoding="utf-8"))
        m["files"]["policy.json"] = "0" * 64
        m_path.write_text(packed(m), encoding="utf-8")
        with patch.dict(os.environ, {"LIBRARIAN_HOME": str(self.tmp / "h2")}):
            with self.assertRaises(Error) as ctx:
                backup.restore(tampered_dir, "demo")
            self.assertEqual(ctx.exception.code, "INVALID")

        # 3. Simulated disk-full during backup leaves no partial destination directory.
        fail_dir = self.tmp / "diskfull_bak"
        with patch.object(os, "mkdir", side_effect=OSError(28, "No space left on device")):
            with self.assertRaises(OSError):
                app.backup(fail_dir)
        self.assertFalse(fail_dir.exists())

    def test_x04_schema6_to_10_upgrade_rollback_and_reupgrade(self):
        self.put("p/a.md", "# A\nalpha")
        home_dir = store.private_dir(self.home)
        ws_dir = store.private_dir(home_dir / "workspaces" / "x04ws")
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
                ("x04ws", str(self.root), dev_ino[0], dev_ino[1], packed(pol), pol_hash, 6),
            )
        cat = ws_dir / "catalog.sqlite"
        with closing(store.connect(cat)) as db:
            for num in range(1, 7):
                sql = files("librarian").joinpath(f"migrations/{num:03}.sql").read_text()
                db.executescript(f"BEGIN IMMEDIATE;\n{sql}\nPRAGMA user_version={num};\nCOMMIT;")
            with store.transaction(db, write=True):
                db.execute("INSERT INTO generations VALUES(0,NULL,?,?,?,'init')", (utc(), pol_hash, packed(store.EMPTY)))
                db.execute("INSERT INTO generation_files VALUES(0,0)")
                db.execute("INSERT INTO workspace(singleton,current_g,dirty) VALUES(1,0,0)")

        # Automatic upgrade 6 -> 10.
        ws = store.Workspace("x04ws")
        cons = upgrade.verify_upgrade_consistency(ws)
        self.assertEqual((cons["catalog_schema"], cons["registry_schema"], cons["integrity"]), (store.SCHEMA, store.SCHEMA, "ok"))

        # Post-upgrade grant + history version captured and exported cleanly.
        with ws.writer(), ws.database() as db, store.transaction(db, write=True):
            g1 = store.advance(db, ws, "scan")
            scope.ensure_project(db, "p", canonical_name="p", generation=g1)
        scope.grant_project(ws, "p", "default", scope="history", reason="post-up")
        with ws.writer(), ws.database() as db, store.transaction(db, write=True):
            g2 = store.current(db)
            history.capture_version(db, "p", "d1", "p/a.md", b"# Post upgrade\n", generation=g2, reason="post")
        exp = upgrade.export_since_upgrade(ws, self.tmp / "since.json")
        self.assertEqual(exp["records"]["md_versions"], 1)
        self.assertEqual(exp["records"]["project_grants"], 1)

        # Rollback restores BOTH catalog.sqlite and registry.sqlite consistently to schema 6.
        rb = upgrade.rollback_upgrade(ws)
        self.assertTrue(rb["rolled_back"])
        self.assertEqual(rb["schema_version"], 6)
        with closing(store.connect(ws.catalog)) as db:
            self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0], 6)
        with closing(store.registry(ws.home)) as reg:
            self.assertEqual(reg.execute("SELECT schema_version FROM roots WHERE name='x04ws'").fetchone()[0], 6)

        # Re-upgrade to the current schema succeeds cleanly.
        ws2 = store.Workspace("x04ws")
        cons2 = upgrade.verify_upgrade_consistency(ws2)
        self.assertEqual((cons2["catalog_schema"], cons2["registry_schema"], cons2["integrity"]), (store.SCHEMA, store.SCHEMA, "ok"))


if __name__ == "__main__":
    unittest.main()
