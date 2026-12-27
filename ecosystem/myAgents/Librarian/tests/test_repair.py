"""Cross-surface checks added for 0.2.0."""
import asyncio
import json
from pathlib import Path
from unittest.mock import patch

from librarian.adapter import connect
from librarian.common import packed
from librarian.records import handoff
from librarian.store import SCHEMA, connect as database, migrate
from fixture_schema import TO_SCHEMA_5, project_into_legacy_schema
from test_catalog import FixtureTest, attested_run


class RepairTests(FixtureTest):
    def test_repair_exact_scoped_lineage_through_mcp(self):
        app = self.open()
        self.file("cormorant/passes.md", "Ibis heading.\n\nIbis second.\n\nIbis third.")
        self.file("plover/other.md", "Ibis different project.")
        app.scan(True)
        app.grant_project("cormorant", "default", reason="test")
        app.grant_project("plover", "default", reason="test")
        app.project_alias("coastal bird", "cormorant")

        async def verify():
            async with connect("demo") as client:
                data = await client.call("build_context", task="Ibis for coastal bird",
                                         recipe="reuse", budget=8192)
                actual = []
                for _ in range(3):
                    files = [row for row in data["evidence"] if row["source_type"] == "file"]
                    self.assertEqual([row["path"] for row in files], ["cormorant/passes.md"])
                    opened = await client.call("get_document", document_id=files[0]["document_id"],
                                               revision_id=files[0]["revision_id"], chunk_id=files[0]["chunk_id"])
                    self.assertEqual(opened["locator"], files[0]["locator"])
                    actual.append(files[0]["quote"])
                    data = await client.call("expand_context", packet_id=data["packet_id"],
                                             focus="Ibis", additional_budget=8192)
                self.assertEqual(actual, ["Ibis heading.", "Ibis second.", "Ibis third."])
                self.assertIn("evidence_exhausted", data["gaps"])
        asyncio.run(verify())

    def test_repair_conflict_survives_two_meters_and_two_directions(self):
        app = self.open()
        self.file("specs/offline.md", "Offline alder is mandatory.")
        self.file("specs/remote.md", "Remote birch is mandatory.")
        app.scan(True)
        left, right = (app.search(term)["hits"][0]["revision_id"] for term in ("alder", "birch"))
        app.relate(left, right, "contradicts", "Reviewed requirements cannot both hold")
        for term in ("alder", "birch"):
            for meter in ("bytes", "tokens"):
                for budget in (1024, 4096, 8192):
                    data = app.context(term, "research", budget, meter)
                    self.assertEqual(data["coverage"]["disagreements"], "conflicting")
                    self.assertIn("conflicting_claims", data["gaps"])
                    if meter == "bytes":
                        self.assertLessEqual(len(packed(data).encode()), budget)

    def test_repair_observation_detects_undiscovered_dependency(self):
        app = self.open()
        self.file("src/watchbird.py", "# flightmode")
        self.file("tests/test_watchbird.py", "# flightmode")
        app.scan(True)
        test = next(hit for hit in app.search("flightmode")["hits"] if hit["authority"] == "test_source")
        args = (test["document_id"], test["revision_id"], "recorded command", "fixture", "pass")
        app.observe(*args, **attested_run(self.base, command="recorded command"))
        self.assertEqual(app.context("flightmode", "current_state", 8192)["coverage"]["tests"], "partial")
        (self.root / "src/unseen.py").write_text("# unnamed dependency")
        self.assertIn("stale_test_result", app.context("flightmode", "current_state", 8192)["gaps"])
        app.scan(True)
        app.observe(*args, **attested_run(self.base, command="recorded command"))
        self.assertEqual(app.context("flightmode", "current_state", 8192)["coverage"]["tests"], "partial")

    def test_repair_schema_upgrade_and_interrupted_backfill(self):
        app = self.open(retain_mib=1)
        app.scan(True)
        original = app.search("amberowl")["hits"]
        hit = original[0]
        handoff(app.ws, {"project": "relay", "goal": "retry", "next": "measure",
                        "refs": [hit["path"]]}, "migration")
        app.review(hit["document_id"], hit["revision_id"], "approved", "migration fixture")
        path = app.ws.catalog
        # Reconstitute the shipped v1 layout with its copied membership rows.
        with app.ws.database() as db:
            project_into_legacy_schema(db, 1)
            before = [tuple(row) for row in db.execute("SELECT * FROM members ORDER BY g,path")]
            with patch("librarian.store.backfill_manifests", side_effect=RuntimeError("interrupted")):
                with self.assertRaisesRegex(RuntimeError, "interrupted"):
                    migrate(db, path)
            self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0], 1)
            attempt, = (path.parent / "upgrade-backups").iterdir()
            backup = database(attempt / "catalog.sqlite")
            try:
                self.assertEqual([tuple(row) for row in backup.execute("SELECT * FROM members ORDER BY g,path")],
                                 before)
            finally:
                backup.close()
            migrate(db, path)
            migrate(db, path)
            columns = "g,path,doc,rev,device,inode,mtime_ns,status,reason,parser"
            self.assertEqual([tuple(row) for row in db.execute(
                f"SELECT {columns} FROM visible_members ORDER BY g,path")], before)
            self.assertLess(db.execute("SELECT count(*) FROM members").fetchone()[0], len(before))
        self.assertEqual(app.search("amberowl", generation=hit["generation"])["hits"], original)
        self.assertEqual(app.search("amberowl", authority="approved")["hits"][0]["revision_id"],
                         hit["revision_id"])

    def test_repair_checked_registration_receipt_survives_restore(self):
        import os
        from librarian.api import Librarian
        from librarian.backup import restore
        app = self.open()
        app.scan(True)
        args = ("notes/relay.md", {"project": "relay", "refs": ["specs/retry.md"]}, "completed")
        receipt = app.register(*args)
        outcome = app.run_job(receipt["job_id"])
        self.assertEqual(outcome["revision_id"], receipt["revision_id"])
        archive = self.base / "backup"
        app.backup(archive)
        with patch.dict(os.environ, LIBRARIAN_HOME=str(self.base / "restored")):
            restore(archive, "demo", self.root)
            restored = Librarian("demo")
            self.assertEqual(restored.register(*args), receipt)
            self.assertEqual(restored.job_status(receipt["job_id"])["state"], "complete")


    def test_repair_v2_to_v3_migration_invalidates_packets_and_restores_backup(self):
        import os
        from librarian.api import Librarian
        from librarian.backup import file_digest, restore
        app = self.open(retain_mib=1)
        app.scan(True)
        pkt = app.context("amberowl", "current_state", 8192)
        plan = app.organize("docs/inbox")
        path = app.ws.catalog
        with app.ws.database() as db:
            project_into_legacy_schema(db, 2)
            with patch("librarian.store.files", side_effect=RuntimeError("interrupted")):
                with self.assertRaisesRegex(RuntimeError, "interrupted"):
                    migrate(db, path)
            self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0], 2)
            migrate(db, path)
            self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0], SCHEMA)
            self.assertEqual(
                db.execute("SELECT expiry FROM packets WHERE id=?", (pkt["packet_id"],)).fetchone()[0], 0
            )
            self.assertEqual(
                db.execute("SELECT state FROM plans WHERE id=?", (plan["plan_id"],)).fetchone()[0], "invalidated"
            )
        archive = self.base / "backup-v2"
        app.backup(archive)
        from contextlib import closing
        with closing(database(archive / "catalog.sqlite")) as bdb:
            project_into_legacy_schema(bdb, 2)
            bdb.execute("PRAGMA journal_mode=DELETE")
            bdb.commit()
        manifest = json.loads((archive / "manifest.json").read_text())
        manifest["schema"] = 2
        manifest["files"]["catalog.sqlite"] = file_digest(archive / "catalog.sqlite")
        (archive / "manifest.json").write_text(json.dumps(manifest))
        with patch.dict(os.environ, LIBRARIAN_HOME=str(self.base / "restored-v2")):
            restore(archive, "demo", self.root)
            restored = Librarian("demo")
            self.assertTrue(restored.search("amberowl")["hits"])
