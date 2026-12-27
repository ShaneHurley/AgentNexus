"""Wave 3 scoped tests for H01-H04 (lossless Markdown history, provenance, search/diff/export/restore, corruption guards)."""
import os
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch
import zlib

import librarian
from librarian import config, history, privacy, store
from librarian.api import Librarian
from librarian.common import Error, digest, utc

CAND_ROOT = Path(__file__).resolve().parents[1]


class Wave3HistoryTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(dir="/private/tmp", prefix="nexus-wave3-history-")
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name).resolve()
        self.root = self.base / "root"
        self.root.mkdir(parents=True)
        self.home = self.base / "state"
        self.home.mkdir(mode=0o700, parents=True)
        env = patch.dict(os.environ, {"LIBRARIAN_HOME": str(self.home)})
        env.start()
        self.addCleanup(env.stop)

    def open_ws(self, **policy_kwargs) -> Librarian:
        (self.root / "p").mkdir(exist_ok=True)
        (self.root / "p/seed.md").write_text("# Seed\nInitial seed.\n", encoding="utf-8")
        store.init(self.root, "demo", config.policy_for(**policy_kwargs))
        app = Librarian("demo")
        app.scan(True)
        return app

    def assert_error(self, code: str, fn, *args, **kwargs):
        with self.assertRaises(Error) as ctx:
            fn(*args, **kwargs)
        self.assertEqual(ctx.exception.code, code)
        return ctx.exception

    def test_module_origins_resolve_inside_candidate(self):
        for mod in (librarian, history, privacy, store):
            resolved = Path(mod.__file__).resolve()
            self.assertTrue(resolved.is_relative_to(CAND_ROOT / "librarian"), str(resolved))

    # --- H01: Byte-perfect round trips & zlib/raw codec ---

    def test_h01_byte_perfect_round_trips_and_codec_selection(self):
        app = self.open_ws()
        incompressible = bytes(
            ord("A") + ((i * 73 + (i >> 2) * 19 + (i * i) % 97) % 26) for i in range(48)
        )
        large_md = ("# Large Document\nRepeatable structured Markdown paragraph for zlib compression.\n" * 200).encode("utf-8")
        variants = {
            "empty": (b"", "raw"),
            "tiny": (b"hi", "raw"),
            "incompressible": (incompressible, "raw"),
            "unicode": ("# Café 🚀\n日本語テスト — αβγδ\n".encode("utf-8"), None),
            "bom": (b"\xef\xbb\xbf# BOM Heading\nBody line\n", None),
            "crlf_trailing_spaces_no_eof_nl": (b"# Win\r\nLine 1   \r\nLine 2  ", None),
            "with_final_nl": (b"# Same\nBody\n", None),
            "without_final_nl": (b"# Same\nBody", None),
            "fences_front_matter": (
                "---\ntitle: Spec\nauthor: Ada\n---\n\n```python\ndef f():\n    return 1  \n```\n".encode("utf-8"),
                None,
            ),
            "large": (large_md, "zlib"),
        }

        with app.ws.database() as db, store.transaction(db, write=True):
            versions = {}
            for name, (raw_bytes, expected_codec) in variants.items():
                cap = history.capture_version(
                    db, "proj", f"doc-{name}", f"docs/{name}.md", raw_bytes, origin="import", reason="h01"
                )
                self.assertTrue(cap["created"])
                if expected_codec:
                    self.assertEqual(cap["codec"], expected_codec, name)
                versions[name] = (cap["version_id"], raw_bytes)

            # Distinct final newline variants must have distinct content_keys
            self.assertNotEqual(digest(variants["with_final_nl"][0]), digest(variants["without_final_nl"][0]))

            # Verify exact byte round trip via decode_object and export_version
            for name, (vid, raw_bytes) in versions.items():
                ver = db.execute("SELECT * FROM md_versions WHERE version_id=?", (vid,)).fetchone()
                obj = db.execute(
                    "SELECT * FROM md_objects WHERE project_id='proj' AND content_key=?",
                    (ver["content_key"],),
                ).fetchone()
                self.assertEqual(history.decode_object(obj), raw_bytes, name)
                out_file = self.base / f"out_{name}.md"
                history.export_version(db, app.ws, "proj", vid, out_file)
                self.assertEqual(out_file.read_bytes(), raw_bytes, name)

            # Measure raw vs stored bytes on large compressed Markdown
            large_obj = db.execute(
                "SELECT raw_bytes, stored_bytes, codec FROM md_objects WHERE project_id='proj' AND content_key=?",
                (digest(large_md),),
            ).fetchone()
            self.assertEqual(large_obj["codec"], "zlib")
            self.assertLess(large_obj["stored_bytes"], large_obj["raw_bytes"])

            v_report = history.verify_history(db, "proj")
            self.assertTrue(v_report["ok"], v_report)
            self.assertEqual(v_report["objects_checked"], len(variants))

    # --- H02: Provenance, dedup, no-op rerender & project isolation ---

    def test_h02_a_b_a_provenance_noop_and_no_cross_project_dedup(self):
        app = self.open_ws()
        bytes_a = b"# Alpha\nVersion A text.\n"
        bytes_b = b"# Alpha\nVersion B text.\n"

        with app.ws.database() as db, store.transaction(db, write=True):
            # A -> B -> A
            r1 = history.capture_version(db, "proj1", "doc1", "docs/a.md", bytes_a, reason="v1 A")
            r2 = history.capture_version(db, "proj1", "doc1", "docs/a.md", bytes_b, reason="v2 B")
            r3 = history.capture_version(db, "proj1", "doc1", "docs/a.md", bytes_a, reason="v3 A")
            self.assertTrue(r1["object_created"])
            self.assertTrue(r2["object_created"])
            self.assertFalse(r3["object_created"])
            self.assertEqual(r3["parent_version_id"], r2["version_id"])
            self.assertEqual(r3["content_key"], r1["content_key"])

            self.assertEqual(
                db.execute("SELECT count(*) FROM md_versions WHERE project_id='proj1'").fetchone()[0],
                3,
            )
            self.assertEqual(
                db.execute("SELECT count(*) FROM md_objects WHERE project_id='proj1'").fetchone()[0],
                2,
            )

            # No-op rerender creates 0 new versions and 0 new objects
            noop = history.capture_version(db, "proj1", "doc1", "docs/a.md", bytes_a, reason="noop")
            self.assertTrue(noop["noop"])
            self.assertFalse(noop["created"])
            self.assertEqual(noop["version_id"], r3["version_id"])
            self.assertEqual(
                db.execute("SELECT count(*) FROM md_versions WHERE project_id='proj1'").fetchone()[0],
                3,
            )
            self.assertEqual(
                db.execute("SELECT count(*) FROM md_objects WHERE project_id='proj1'").fetchone()[0],
                2,
            )

            # Identical bytes in two distinct paths within proj1 get separate provenance & heads
            r_other = history.capture_version(db, "proj1", "doc2", "docs/b.md", bytes_a, reason="other path")
            self.assertTrue(r_other["created"])
            self.assertFalse(r_other["object_created"])
            self.assertEqual(
                db.execute("SELECT count(*) FROM md_heads WHERE project_id='proj1'").fetchone()[0],
                2,
            )

            # Same bytes in proj2 MUST create a separate md_objects row (no cross-domain dedup)
            r_p2 = history.capture_version(db, "proj2", "doc1", "docs/a.md", bytes_a, reason="proj2")
            self.assertTrue(r_p2["object_created"])
            self.assertEqual(
                db.execute("SELECT count(*) FROM md_objects WHERE content_key=?", (digest(bytes_a),)).fetchone()[0],
                2,
            )

    # --- H03: Offline search, inspect, diff, export, restore-as-new-head ---

    def test_h03_search_removed_sentence_diff_export_and_restore(self):
        app = self.open_ws()
        v1_bytes = b"# Decisions\nKeep retry limit.\nUnique legacy sentence zebra99 removed later.\n"
        v2_bytes = b"# Decisions\nKeep retry limit.\nUpdated current guidance.\n"

        with app.ws.database() as db, store.transaction(db, write=True):
            g1 = store.current(db)
            db.execute(
                "INSERT INTO projects(project_id,canonical_name,kind,status,created_g,updated_g,policy_epoch) VALUES('proj','proj','single','active',?,?,1)",
                (g1, g1),
            )
            db.execute(
                "INSERT INTO project_grants VALUES('gr-hist','proj','default','history',1,?,NULL,'history ok','op',?)",
                (g1, utc()),
            )
            db.execute(
                "INSERT INTO project_grants VALUES('gr-exp','proj','default','export',1,?,NULL,'export ok','op',?)",
                (g1, utc()),
            )

            c1 = history.capture_version(db, "proj", "dec", "decisions/INDEX.md", v1_bytes, reason="initial")
            c2 = history.capture_version(db, "proj", "dec", "decisions/INDEX.md", v2_bytes, reason="edited")

            # Find removed sentence via offline search_history
            res = history.search_history(db, "proj", "zebra99")
            self.assertEqual(len(res["hits"]), 1)
            self.assertEqual(res["hits"][0]["version_id"], c1["version_id"])
            self.assertTrue(res["hits"][0]["untrusted_data"])

            # Inspect & mechanical diff
            shown = history.show_version(db, "proj", c1["version_id"])
            self.assertEqual(shown["sha256"], digest(v1_bytes))
            self.assertIn("zebra99", shown["body"])
            diff = history.diff_versions(db, "proj", c1["version_id"], c2["version_id"])
            self.assertTrue(diff["changed"])
            self.assertIn("-Unique legacy sentence zebra99 removed later.", diff["diff"])
            self.assertIn("+Updated current guidance.", diff["diff"])

            # Export to a fresh safe file and compare exact bytes
            export_ok = self.base / "exported_v1.md"
            exp_res = history.export_version(db, app.ws, "proj", c1["version_id"], export_ok)
            self.assertEqual(exp_res["bytes_written"], len(v1_bytes))
            self.assertEqual(export_ok.read_bytes(), v1_bytes)

            # Negative controls on export: occupied destination, symlink, overlap with source/state
            self.assert_error("DENIED", history.export_version, db, app.ws, "proj", c1["version_id"], export_ok)
            sym = self.base / "sym_export.md"
            sym.symlink_to(self.base / "nonexistent_target.md")
            self.assert_error("DENIED", history.export_version, db, app.ws, "proj", c1["version_id"], sym)
            self.assert_error(
                "DENIED", history.export_version, db, app.ws, "proj", c1["version_id"], self.root / "in_src.md"
            )

            # Restore v1 as managed head -> creates NEW md_versions row, never mutating c1/c2
            restored = history.restore_version_as_head(db, "proj", c1["version_id"], "restore legacy clause")
            self.assertNotIn(restored["version_id"], (c1["version_id"], c2["version_id"]))
            self.assertEqual(restored["parent_version_id"], c2["version_id"])
            self.assertEqual(
                db.execute(
                    "SELECT head_version_id FROM md_heads WHERE project_id='proj' AND logical_doc_id='dec'"
                ).fetchone()[0],
                restored["version_id"],
            )
            self.assertEqual(len(history.list_versions(db, "proj", logical_doc_id="dec")), 3)

            # Immutability triggers block DELETE and historical field mutation
            with self.assertRaises(sqlite3.DatabaseError):
                db.execute("DELETE FROM md_versions WHERE version_id=?", (c1["version_id"],))
            with self.assertRaises(sqlite3.DatabaseError):
                db.execute("UPDATE md_versions SET reason='tampered' WHERE version_id=?", (c1["version_id"],))

            # Stale/revoked grant denies export and history read
            g2 = store.advance(db, app.ws, "revoke", copy=True)
            db.execute("UPDATE project_grants SET revoked_g=? WHERE project_id='proj'", (g2,))
            self.assert_error(
                "DENIED", history.export_version, db, app.ws, "proj", c1["version_id"], self.base / "denied.md"
            )
            self.assert_error("DENIED", history.search_history, db, "proj", "zebra99")

    # --- H04: Corruption guards, bounds, disk/quota failures & forget ---

    def test_h04_corruption_bounds_disk_quota_and_forget(self):
        app = self.open_ws(retain_history=True, allow_forget=True)
        body = ("# Guarded\nVerifiable lossless Markdown payload.\n" * 20).encode("utf-8")
        key = digest(body)

        with app.ws.database() as db, store.transaction(db, write=True):
            c1 = history.capture_version(db, "proj", "doc1", "docs/g.md", body, reason="init")
            c2 = history.capture_version(db, "proj", "doc2", "docs/g_copy.md", body, reason="copy")
            row = dict(
                db.execute("SELECT * FROM md_objects WHERE project_id='proj' AND content_key=?", (key,)).fetchone()
            )
            head_before = db.execute(
                "SELECT head_version_id FROM md_heads WHERE project_id='proj' AND logical_doc_id='doc1'"
            ).fetchone()[0]

            # 1. Truncated payload
            trunc = dict(row, payload=bytes(row["payload"])[:-4])
            self.assert_error("INTERNAL", history.decode_object, trunc)

            # 2. Digest mismatch (same byte count, flipped byte)
            raw_copy = bytearray(body)
            raw_copy[0] ^= 0x01
            bad_z = zlib.compress(bytes(raw_copy))
            mismatch = dict(row, codec="zlib", payload=bad_z, stored_bytes=len(bad_z))
            self.assert_error("INTERNAL", history.decode_object, mismatch)

            # 3. Unknown codec & bad codec_version
            self.assert_error("INTERNAL", history.decode_object, dict(row, codec="lzma"))
            self.assert_error("INTERNAL", history.decode_object, dict(row, codec_version=99))

            # 4. Trailing garbage after valid zlib stream
            trailing = bytes(row["payload"]) + b"TRAILING"
            self.assert_error(
                "INTERNAL", history.decode_object, dict(row, payload=trailing, stored_bytes=len(trailing))
            )

            # 5. Excessive decoded size cap
            self.assert_error("INTERNAL", history.decode_object, row, max_bytes=32)

            # 6. Quota exhaustion fails cleanly without modifying md_heads or md_versions
            versions_before = db.execute("SELECT count(*) FROM md_versions WHERE project_id='proj'").fetchone()[0]
            self.assert_error(
                "UNAVAILABLE",
                history.capture_version,
                db,
                "proj",
                "doc1",
                "docs/g.md",
                b"# Over Quota\n" + b"x" * 200,
                quota_bytes=10,
            )
            self.assertEqual(
                db.execute("SELECT count(*) FROM md_versions WHERE project_id='proj'").fetchone()[0],
                versions_before,
            )
            self.assertEqual(
                db.execute(
                    "SELECT head_version_id FROM md_heads WHERE project_id='proj' AND logical_doc_id='doc1'"
                ).fetchone()[0],
                head_before,
            )

            # 7. Disk full / OSError during export fails cleanly and leaves no partial file
            failed_dest = self.base / "disk_full.md"
            with patch("librarian.history.os.fdopen", side_effect=OSError(28, "No space left on device")):
                self.assert_error("UNAVAILABLE", history.export_version, db, app.ws, "proj", c1["version_id"], failed_dest)
            self.assertFalse(failed_dest.exists())

            # 8. Forget c1 while c2 still shares key -> md_search stays active for c2; forget c2 -> md_search cleared
            history.forget_version(db, app.ws, "proj", c1["version_id"], "forget doc1")
            self.assertEqual(len(history.search_history(db, "proj", "Verifiable")["hits"]), 1)
            history.forget_version(db, app.ws, "proj", c2["version_id"], "forget doc2", purge=True)
            self.assertEqual(history.search_history(db, "proj", "Verifiable")["hits"], [])
            history.rebuild_history_search(db, "proj")
            self.assertEqual(history.search_history(db, "proj", "Verifiable")["hits"], [])

            # 9. Corrupt DB object triggers verify_history failure and blocks restore_version_as_head
            c_corrupt = history.capture_version(
                db, "proj", "doc3", "docs/corrupt.md", b"# Good\nTemporary valid text.\n", reason="before corrupt"
            )
            db.execute(
                "UPDATE md_objects SET payload=substr(payload, 1, length(payload)-2) WHERE project_id='proj' AND content_key=?",
                (c_corrupt["content_key"],),
            )
            report = history.verify_history(db, "proj")
            self.assertFalse(report["ok"])
            self.assertEqual(report["errors"][0]["kind"], "object_corrupt")
            self.assert_error("INTERNAL", history.verify_history, db, "proj", raise_on_error=True)
            self.assert_error(
                "INTERNAL", history.restore_version_as_head, db, "proj", c_corrupt["version_id"], "cannot restore corrupt"
            )
