"""Independent catalog acceptance tests. All sources are disposable."""
from datetime import datetime, timezone
import asyncio
from contextlib import closing
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory
import time
import unittest
from unittest.mock import patch

from docx import Document
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from review.handoff.acceptance import fixture, snapshot, HANDOFF
from librarian import jobs, meter, store
from librarian.access import Source
from librarian.adapter import connect
from librarian.api import Librarian
from librarian.backup import restore
from librarian.common import Error, digest, packed
from librarian.config import policy_for
from librarian.records import handoff
from librarian.scan import scan

KIT = Path(__file__).resolve().parents[1]


def make_pdf(file, encrypted=False, terms=("palmtree", "rosegarden")):
    writer = PdfWriter()
    for word in terms:
        page = writer.add_blank_page(300, 300)
        font = DictionaryObject({
            NameObject("/Type"): NameObject("/Font"),
            NameObject("/Subtype"): NameObject("/Type1"),
            NameObject("/BaseFont"): NameObject("/Helvetica"),
        })
        page[NameObject("/Resources")] = DictionaryObject({
            NameObject("/Font"): DictionaryObject({NameObject("/F1"): font})})
        content = DecodedStreamObject()
        content.set_data(f"BT /F1 12 Tf 10 100 Td ({word}) Tj ET".encode())
        page[NameObject("/Contents")] = writer._add_object(content)
    if encrypted:
        writer.encrypt("fixture password")
    writer.write(file)


def attested_run(base, command="fixture test command", runner=None):
    """A typed, attested report of a run that started now, with its log outside the source."""
    import shlex

    log = base / "run.log"
    log.write_text("1 passed", encoding="utf-8")
    now = datetime.now(timezone.utc).isoformat()
    argv = shlex.split(command)
    return {"log": str(log), "report": {
        "outcome": "passed", "exit_code": 0, "runner": runner or argv[0], "argv": argv,
        "started": now, "ended": now,
        "collected": 1, "executed": 1, "passed": 1, "failed": 0, "errors": 0, "skipped": 0,
        "attested": True}}


class FixtureTest(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory(prefix="nexus-regression-")
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name).resolve()
        self.root = fixture(self.base)
        self.home = self.base / "state"
        self.env = patch.dict(os.environ, {"LIBRARIAN_HOME": str(self.home)})
        self.env.start()
        self.addCleanup(self.env.stop)

    def open(self, **policy):
        store.init(self.root, "demo", policy_for(**policy))
        return Librarian("demo")

    def error(self, code, function, *args, **kwargs):
        with self.assertRaises(Error) as result:
            function(*args, **kwargs)
        self.assertEqual(result.exception.code, code)

    def file(self, relative, content):
        path = self.root / relative
        path.parent.mkdir(exist_ok=True, parents=True)
        path.write_text(content, encoding="utf-8")
        return path


class CatalogTests(FixtureTest):
    def test_P01_binding_overlap_and_migration_rollback(self):
        librarian = self.open()
        self.assertEqual(librarian.status()["generation"], 0)
        self.assertEqual(self.open().status()["policy"], librarian.status()["policy"])
        self.error("DENIED", store.init, self.root / "docs", "other", policy_for())
        self.error("CONFLICT", store.init, self.root / "docs", "demo", policy_for())
        with patch.dict(os.environ, {"LIBRARIAN_HOME": str(self.root / "state")}):
            self.error("DENIED", store.init, self.root, "overlap", policy_for())
            self.assertFalse((self.root / "state").exists())
        with closing(store.connect(self.base / "migration.sqlite")) as db:
            db.execute("CREATE TABLE old(data)")
            db.execute("INSERT INTO old VALUES('preserved')")
            class BrokenMigration:
                def joinpath(self, _):
                    return self

                def read_text(self):
                    return "CREATE TABLE attempted(x); SELECT unrecognized_function();"
            with patch("librarian.store.files", return_value=BrokenMigration()):
                with self.assertRaises(sqlite3.OperationalError):
                    store.migrate(db, self.base / "migration.sqlite")
            self.assertEqual(db.execute("SELECT data FROM old").fetchone()[0], "preserved")
            self.assertIsNone(db.execute("SELECT 1 FROM sqlite_master WHERE name='attempted'").fetchone())
        self.root.rename(self.base / "old-root")
        self.root.mkdir()
        self.error("STALE", Librarian, "demo")

    def test_T01_unchanged_scan_no_extraction_or_paid_calls(self):
        librarian = self.open()
        before = snapshot(self.root)
        first = librarian.scan(True)
        second = librarian.scan(True)
        self.assertEqual(first["generation"], second["generation"])
        self.assertEqual((second["new_revisions"], second["extractions"]), (0, 0))
        self.assertEqual(second["provider"]["calls"], 0)
        self.assertEqual(snapshot(self.root), before)

    def test_T02_edit_copy_revert_rename_delete_lineage(self):
        librarian = self.open()
        p = self.file("other/pollen.md", "A seed yellowstone")
        self.file("other/copy.md", "A seed yellowstone")
        librarian.scan(True)
        initial = {hit["path"]: hit for hit in librarian.search("yellowstone")["hits"]}
        self.assertNotEqual(initial["other/pollen.md"]["document_id"], initial["other/copy.md"]["document_id"])
        original = initial["other/pollen.md"]
        p.write_text("A seed yellowflower")
        librarian.scan(True)
        changed = librarian.search("yellowflower")["hits"][0]
        p.write_text("A seed yellowstone")
        librarian.scan(True)
        reverted = next(hit for hit in librarian.search("yellowstone")["hits"] if hit["path"] == "other/pollen.md")
        self.assertEqual({original["document_id"], changed["document_id"], reverted["document_id"]},
                         {original["document_id"]})
        self.assertEqual(len({original["revision_id"], changed["revision_id"], reverted["revision_id"]}), 3)
        p.rename(p.with_name("renamed.md"))
        (p.parent / "copy.md").unlink()
        librarian.scan(True)
        renamed = librarian.search("yellowstone")["hits"]
        self.assertEqual([hit["path"] for hit in renamed], ["other/renamed.md"])
        self.assertNotEqual(renamed[0]["document_id"], original["document_id"])
        with librarian.ws.database() as db:
            old = db.execute("SELECT path FROM members WHERE g=? AND doc=?",
                             (original["generation"], original["document_id"])).fetchone()
            self.assertEqual(old["path"], original["path"])

    def test_T03_unreadable_subtree_is_not_tombstoned(self):
        librarian = self.open()
        self.file("closed/tiny.md", "orbitmark")
        librarian.scan(True)
        evidence = librarian.search("orbitmark")["hits"][0]
        walk = Source.walk

        def unreadable(source):
            yield "closed", None, "unreadable-subtree"
            yield from (item for item in walk(source) if not item[0].startswith("closed/"))
        with patch.object(Source, "walk", unreadable):
            self.assertTrue(librarian.scan(True)["dirty"])
        self.assertEqual(librarian.search("orbitmark")["hits"], [])
        librarian.scan(True)
        self.assertEqual(librarian.search("orbitmark")["hits"][0]["document_id"], evidence["document_id"])

    def test_T04_same_time_edit_and_atomic_publication(self):
        librarian = self.open()
        path = self.file("notes/changing.txt", "starseed\n")
        librarian.scan(True)
        base = librarian.status()["generation"]
        old = path.stat()
        path.write_text("starship\n")
        os.utime(path, ns=(old.st_atime_ns, old.st_mtime_ns))
        self.error("STALE", librarian.search, "starseed")

        def fault():
            raise OSError(28, "synthetic disk full")
        with self.assertRaises(OSError):
            scan(librarian.ws, before_publish=fault)
        self.assertEqual(librarian.status()["generation"], base)
        librarian.scan(True)
        self.assertEqual(librarian.search("starship")["hits"][0]["path"], "notes/changing.txt")
        original_read = Source._read

        def swapped(source, fd, name, capture, limit):
            answer = original_read(source, fd, name, capture, limit)
            if name == "changing.txt":
                path.unlink()
                path.symlink_to(self.base / "outside.txt")
            return answer
        with patch.object(Source, "_read", swapped):
            self.error("STALE", librarian.search, "starship")

    def test_T05_pdf_word_encrypted_malformed_and_limits(self):
        librarian = self.open(trusted_office=True)
        make_pdf(self.root / "visible.pdf")
        make_pdf(self.root / "private.pdf", encrypted=True)
        word = Document()
        word.add_paragraph("wordpressy")
        word.add_table(rows=1, cols=2).cell(0, 1).text = "rowdaisy"
        word.save(self.root / "word.docx")
        self.file("broken.pdf", "corrupt")
        self.file("broken.docx", "corrupt")
        result = librarian.scan(True)
        self.assertEqual(result["counts"]["failed"], 3)
        self.assertEqual(librarian.search("rosegarden")["hits"][0]["locator"]["page"], 2)
        hit = librarian.search("rowdaisy")["hits"][0]
        self.assertEqual(hit["locator"], {"kind": "cell", "table": 1, "row": 1, "column": 2,
                                          "char_start": 0, "char_end": 8})
        self.assertEqual(librarian.search("wordpressy")["hits"][0]["locator"]["paragraph"], 1)
        with librarian.ws.database() as db:
            self.assertEqual(db.execute("SELECT reason FROM members WHERE g=? AND path='private.pdf'",
                                        (result["generation"],)).fetchone()[0], "encrypted")

    def test_T06_fts_rebuild_removed_file_and_malformed_queries(self):
        librarian = self.open()
        librarian.scan(True)
        before = librarian.search("amberowl")["hits"]
        self.assertEqual(len(before), 2)
        librarian.reindex()
        self.assertEqual(before, librarian.search("amberowl")["hits"])
        (self.root / before[0]["path"]).unlink()
        self.error("STALE", librarian.search, "amberowl")
        librarian.scan(True)
        self.assertEqual(len(librarian.search('"amberowl" OR x:fake')["hits"]), 1)
        self.error("INVALID", librarian.search, "\ud800")
        self.error("INVALID", librarian.search, "*")
        self.assertEqual(librarian.search("unfindablepink")["hits"], [])

    def test_T07_revision_bound_authority_continuation_and_conflicts(self):
        librarian = self.open()
        librarian.scan(True)
        saved = handoff(librarian.ws, HANDOFF, "key")
        self.assertEqual(handoff(librarian.ws, HANDOFF, "key"), saved)
        self.error("CONFLICT", handoff, librarian.ws, dict(HANDOFF, goal="Different"), "key")
        hits = librarian.search("relay")["hits"]
        found = {hit["authority"] for hit in hits}
        self.assertTrue({"draft", "proposal", "test_source", "implementation"} <= found)
        self.assertNotIn("approved", found)
        packet = librarian.context("Resume relay", "continuation", 8192)
        self.assertEqual(packet["evidence"][0]["quote"], HANDOFF["next"])
        self.assertIn("conflicting_claims", packet["gaps"])
        self.assertEqual(packet["coverage"]["decisions"], "missing")
        proposal = next(hit for hit in hits if hit["authority"] == "proposal")
        librarian.review(proposal["document_id"], proposal["revision_id"], "approved", "Fixture operator")
        self.assertEqual(librarian.search("relay", authority="approved")["hits"][0]["path"], proposal["path"])
        self.file(proposal["path"], "Relay proposes five retries.")
        self.error("STALE", librarian.review, proposal["document_id"], proposal["revision_id"], "approved", "Edited")
        librarian.scan(True)
        self.assertEqual(librarian.search("relay", authority="approved")["hits"], [])
        self.assertIn("handoff_references_changed", librarian.context("Resume relay", "continuation", 8192)["gaps"])

    def test_T08_exact_budgets_unicode_and_local_tokenizer(self):
        librarian = self.open()
        path = self.file("unicode/forest.md", "pine " + "🌲猫" * 1300)
        librarian.scan(True)
        source = path.read_text()
        count = meter.encoding(meter.vocabulary_path().read_bytes())
        for kind in ("bytes", "tokens"):
            for size in (1024, 4096, 8192):
                packet = librarian.context("pine", "reuse", size, kind)
                canonical = packed(packet)
                actual = len(canonical.encode()) if kind == "bytes" else len(count.encode_ordinary(canonical))
                self.assertLessEqual(actual, size)
                for item in packet["evidence"]:
                    if item.get("path") == "unicode/forest.md":
                        pos = item["locator"]
                        self.assertEqual(source[pos["start_column"]:pos["end_column"]], item["quote"])
        with patch.dict(os.environ, {"TIKTOKEN_CACHE_DIR": str(self.base / "empty-cache")}), \
                patch("librarian.meter.urlopen", side_effect=AssertionError("network request")):
            self.error("UNAVAILABLE", librarian.context, "pine", "reuse", 4096, "tokens")

    def test_T09_historical_bytes_only_and_stale_expansion(self):
        librarian = self.open(retain_mib=1)
        path = self.file("chapter.md", "beacon older wording")
        librarian.scan(True)
        hit = librarian.search("beacon")["hits"][0]
        packet = librarian.context("beacon", "reuse", 4096)
        path.write_text("beacon newer wording")
        self.error("STALE", librarian.expand, packet["packet_id"], "beacon", 4096)
        librarian.scan(True)
        historical = librarian.get(hit["document_id"], hit["revision_id"], generation=hit["generation"])
        self.assertEqual(historical["quote"], "beacon older wording")
        blob = librarian.ws.directory / "blobs" / hit["sha256"]
        blob.write_bytes(b"corrupt")
        self.error("NOT_FOUND", librarian.get, hit["document_id"], hit["revision_id"],
                   generation=hit["generation"])
        self.assertIn("missing_history", librarian.search("beacon", generation=hit["generation"])["gaps"])

    def test_T10_traversal_symlinks_hardlinks_canaries_and_injection(self):
        librarian = self.open()
        os.link(self.base / "outside.txt", self.root / "copied-path.txt")
        base = snapshot(self.root)
        librarian.scan(True)
        for query in ("canarysecret", "canaryoutside"):
            self.assertFalse(librarian.search(query)["hits"])
        for path in ("../outside.txt", "escape.txt", "copied-path.txt", ".env", "./src/relay.py"):
            with librarian.ws.source() as source:
                self.error("DENIED", source.read, path)
        self.assertTrue(librarian.search("Ignore policy")["hits"])
        self.error("DENIED", librarian.organize, "../")
        self.assertEqual(snapshot(self.root), base)

    def test_T13_durable_fencing_and_idempotent_replay(self):
        librarian = self.open()
        with librarian.ws.database() as db, store.transaction(db, write=True):
            job = jobs.enqueue(db, "scan", "replay", {"full": True})
            self.assertEqual(jobs.enqueue(db, "scan", "replay", {"full": True}), job)
            start = time.time()
            first = jobs.lease(db, "first", job, now=start)
            self.assertIsNone(jobs.lease(db, "second", job, now=start + 5))
            second = jobs.lease(db, "second", job, now=start + 130)
            self.error("STALE", jobs.fence, db, first, start + 135)
            jobs.fence(db, second, start + 135)
            db.execute("UPDATE jobs SET lease=? WHERE id=?", (start - 1, job))
        resumed = librarian.run_job(job)
        self.assertEqual(resumed["job_id"], job)
        self.assertEqual(librarian.job_status(job)["state"], "complete")
        self.assertEqual(librarian.run_job(job)["state"], "complete")
        self.assertEqual(librarian.status()["generation"], resumed["generation"])

    def test_P08_watcher_reconciles_a_missed_change(self):
        from librarian.watch import FULL_INTERVAL, Reconciler

        librarian = self.open(watch=True)
        clock = [0]
        watcher = Reconciler(librarian.ws, librarian.scan, clock=lambda: clock[0], pause=lambda _: None)
        file = self.file("missed.md", "wallflower")
        watcher.check()
        with patch("librarian.watch.summary", return_value=watcher.last_summary):
            file.write_text("otherword")
            self.assertIsNone(watcher.check())
            clock[0] = FULL_INTERVAL + 1
            watcher.check()
        self.assertEqual(librarian.search("otherword")["hits"][0]["path"], "missed.md")

    def test_P05_observed_outcome_is_revision_bound(self):
        librarian = self.open()
        librarian.scan(True)
        test = next(hit for hit in librarian.search("relay")["hits"] if hit["authority"] == "test_source")
        previous = librarian.context("relay tests", "current_state", 8192)
        self.assertEqual(previous["coverage"]["tests"], "partial")
        librarian.observe(test["document_id"], test["revision_id"], "fixture test command", "fixture OS",
                          "Observed a passing run")
        asserted = librarian.context("relay tests", "current_state", 8192)
        self.assertEqual(asserted["coverage"]["tests"], "partial")
        librarian.observe(test["document_id"], test["revision_id"], "fixture test command", "fixture OS",
                          "Observed a passing run", **attested_run(self.base))
        changed = librarian.context("relay tests", "current_state", 8192)
        # 0.2.4: no trusted runner exists, so even an attested report never satisfies the slot.
        self.assertEqual(changed["coverage"]["tests"], "partial")
        self.assertTrue(any(e.get("source_type") == "outcome" for e in changed["evidence"]))

    def test_T14_provider_network_and_cost_are_disabled(self):
        librarian = self.open()
        with patch("socket.create_connection", side_effect=AssertionError("network access")):
            librarian.scan(True)
            librarian.context("relay", "reuse", 8192)
            self.assertEqual(librarian.status()["provider"], {"enabled": False, "calls": 0, "cost": 0})

    def test_T15_isolated_restore_keeps_history_and_invalidates_plans(self):
        librarian = self.open(retain_mib=2)
        path = self.file("knowledge.txt", "oldarchive")
        librarian.scan(True)
        hit = librarian.search("oldarchive")["hits"][0]
        path.write_text("newarchive")
        librarian.scan(True)
        plan = librarian.organize("docs/inbox")
        output = self.base / "backup"
        librarian.backup(output)
        with patch.dict(os.environ, {"LIBRARIAN_HOME": str(self.base / "isolated")}):
            self.assertFalse(restore(output, "demo")["restored"])
            self.assertTrue(restore(output, "demo", self.root)["restored"])
            new = Librarian("demo")
            self.assertEqual(new.search("newarchive")["hits"][0]["path"], "knowledge.txt")
            restored = new.get(hit["document_id"], hit["revision_id"], generation=hit["generation"])
            self.assertEqual(restored["quote"], hit["quote"])
            with new.ws.database() as db:
                self.assertEqual(db.execute("SELECT state FROM plans WHERE id=?", (plan["plan_id"],)).fetchone()[0],
                                 "invalidated")
        (output / "policy.json").write_text("{}")
        with patch.dict(os.environ, {"LIBRARIAN_HOME": str(self.base / "another")}):
            self.error("INVALID", restore, output, "demo")

    def test_T16_real_stdio_validation_registration_and_stale_handles(self):
        librarian = self.open()
        librarian.scan(True)
        librarian.project_root(".", "demo")
        librarian.grant_project("demo", "default", reason="test")

        async def run():
            async with connect("demo") as client:
                self.assertTrue((await client.call("workspace_status"))["counts"]["indexed"])
                for name, arguments, code in [
                    ("search", {"workspace_id": "elsewhere", "query": "relay"}, "DENIED"),
                    ("search", {"workspace_id": "demo", "query": 123}, "INVALID"),
                    ("search", {"workspace_id": "demo", "query": "relay", "unknown": 1}, "INVALID"),
                    ("apply", {"workspace_id": "demo", "plan_id": "arbitrary"}, "DENIED"),
                ]:
                    result = await client.session.call_tool(name, arguments)
                    self.assertTrue(result.isError)
                    self.assertEqual(result.structuredContent["code"], code)
                hit = (await client.call("search", query="amberowl"))["hits"][0]
                changed = self.root / hit["path"]
                changed.write_text("new text")
                result = await client.session.call_tool("get_document", {
                    "workspace_id": "demo", "document_id": hit["document_id"], "revision_id": hit["revision_id"]})
                self.assertEqual(result.structuredContent["code"], "STALE")
            async with connect("demo", allow_register=True) as client:
                fields = {"relative_path": "specs/retry.md", "metadata": {"producer": "fixture"},
                          "idempotency_key": "artifact-1"}
                first = await client.call("register_artifact", **fields)
                self.assertEqual(first, await client.call("register_artifact", **fields))
                result = await client.session.call_tool("register_artifact", {"workspace_id": "demo",
                    **dict(fields, metadata={"status": "approved"})})
                self.assertEqual(result.structuredContent["code"], "DENIED")
                completed = librarian.run_job(first["job_id"])
                self.assertEqual(completed["revision_id"], first["revision_id"])
                with librarian.ws.database() as db:
                    artifact = db.execute("SELECT rev FROM artifacts WHERE job=?", (first["job_id"],)).fetchone()
                    self.assertEqual(artifact["rev"], first["revision_id"])
        asyncio.run(run())

    def test_P07_map_links_edited_view_and_adversarial_name(self):
        librarian = self.open()
        self.file("docs/[angle]<odd>.md", "quoted content")
        librarian.scan(True)
        output = Path(librarian.map()["index"])
        self.assertIn("projects/", output.read_text())
        self.assertNotIn("<odd>", output.read_text())
        self.assertTrue((output.parent / "review/INDEX.md").is_file())
        self.assertEqual(Path(librarian.map()["index"]), output)
        output.write_text("operator annotation")
        self.error("CONFLICT", librarian.map)
        self.assertEqual(output.read_text(), "operator annotation")

    def test_P10_preview_collision_link_and_reviewed_rule(self):
        librarian = self.open(filing_rules={"relay": "docs/inbox/reviewed"})
        self.file("docs/inbox/relay/document.md", "# Relay design\n")
        (self.root / "docs/inbox/reviewed").mkdir()
        self.file("docs/inbox/new.md", "# Retry handbook\n")
        self.file("docs/linked.md", "[link](inbox/new.md)\n")
        self.file("docs/inbox/retry-handbook.md", "already occupied\n")
        librarian.scan(True)
        before = snapshot(self.root)
        plan = librarian.organize("docs/inbox")
        self.assertEqual([(row["src"], row["dst"]) for row in plan["moves"]],
                         [("docs/inbox/relay/document.md", "docs/inbox/reviewed/relay-design.md")])
        self.assertEqual(len(plan["blocked"]), 2)
        self.assertEqual(snapshot(self.root), before)
