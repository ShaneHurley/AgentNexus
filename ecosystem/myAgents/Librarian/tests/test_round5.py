"""Cases added for 0.2.2, beyond the reviewer's Round 5 gates."""
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from fixture_schema import TO_SCHEMA_5, project_into_legacy_schema
from librarian.access import Source
from librarian.api import Librarian
from librarian.config import policy_for
from librarian.records import handoff
from librarian.scope import match_projects
from librarian.store import init, migrate


class Round5Tests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="nexus-t5-")
        self.addCleanup(temp.cleanup)
        base = Path(temp.name).resolve()
        self.root = base / "root"
        self.root.mkdir()
        env = patch.dict(os.environ, LIBRARIAN_HOME=str(base / "state"))
        env.start()
        self.addCleanup(env.stop)

    def put(self, path, text):
        file = self.root / path
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(text, encoding="utf-8")
        return file

    def open(self, **policy):
        init(self.root, "demo", policy_for(**policy))
        app = Librarian("demo")
        app.scan(True)
        return app

    def roles(self, app, term):
        return {hit["path"]: hit["authority"] for hit in app.search(term)["hits"]}

    def replaced(self):
        self.put("p/plan_v1.md", "merlin plan old")
        self.put("p/plan_v2.md", "merlin plan new")
        app = self.open()
        app.relate(app.search("new")["hits"][0]["revision_id"],
                   app.search("old")["hits"][0]["revision_id"], "supersedes", "v2")
        return app

    def test_round5_moving_the_obsolete_file_keeps_it_obsolete(self):
        app = self.replaced()
        (self.root / "p/archive").mkdir()
        (self.root / "p/plan_v1.md").rename(self.root / "p/archive/plan_v1.md")
        app.scan(True)
        self.assertEqual(self.roles(app, "merlin")["p/archive/plan_v1.md"], "superseded")

    def test_round5_a_copy_of_the_obsolete_file_is_not_changed_while_the_original_stays(self):
        app = self.replaced()
        self.put("p/copy.md", "merlin plan old")
        app.scan(True)
        roles = self.roles(app, "merlin")
        self.assertEqual(roles["p/plan_v1.md"], "superseded")
        self.assertEqual(roles["p/copy.md"], "unknown")

    def test_round5_deleted_replacement_is_reported(self):
        app = self.replaced()
        (self.root / "p/plan_v2.md").unlink()
        app.scan(True)
        packet = app.context("merlin plan", "current_state", 8192, project="p")
        self.assertIn("p/plan_v1.md", [e["path"] for e in packet["evidence"]])
        self.assertIn("supersession_link_broken", packet["gaps"])

    def test_round5_healthy_supersession_has_no_warning(self):
        app = self.replaced()
        packet = app.context("merlin plan", "current_state", 8192, project="p")
        self.assertNotIn("supersession_link_broken", packet["gaps"])
        self.assertEqual([e["path"] for e in packet["evidence"]], ["p/plan_v2.md"])

    def test_round5_literal_names_win_and_shared_spellings_ask(self):
        canonical = ["alpha-beta", "alpha_beta", "beta"]
        index = {"beta": "beta"}
        shared = {"alpha beta": ["alpha-beta", "alpha_beta"]}
        match = lambda task: match_projects(index, task, canonical, shared)
        self.assertEqual(match("fix alpha-beta."), (["alpha-beta"], []))
        self.assertEqual(match("alpha_beta and beta"), (["alpha_beta", "beta"], []))
        self.assertEqual(match("fix alpha beta"), ([], ["alpha-beta", "alpha_beta"]))
        self.put("alpha-beta/a.md", "eagle")
        self.put("alpha_beta/b.md", "eagle")
        packet = self.open().context("eagle in alpha beta", "reuse", 8192)
        self.assertIn("choose_project", packet["gaps"])
        self.assertEqual(packet["evidence"], [])

    def test_round5_alias_history_survives_upgrade_from_schema_3(self):
        self.put("alpha/a.md", "peregrine")
        app = self.open()
        pinned = app.project_alias("web", "alpha")["generation"]
        with app.ws.database() as db:
            project_into_legacy_schema(db, 3)
            migrate(db, app.ws.catalog)
        app.project_unalias("web")
        hits = app.search("peregrine", project="web", generation=pinned)["hits"]
        self.assertEqual([hit["path"] for hit in hits], ["alpha/a.md"])

    def test_round5_old_generation_does_not_quote_an_edited_file(self):
        self.put("alpha/a.md", "peregrine")
        app = self.open()
        pinned = app.project_alias("web", "alpha")["generation"]
        app.project_unalias("web")
        self.put("alpha/a.md", "peregrine edited")
        result = app.search("peregrine", project="web", generation=pinned)
        self.assertEqual(result["hits"], [])
        self.assertIn("missing_history", result["gaps"])

    def test_round5_full_scan_rehashes_an_unsupported_file_with_unchanged_metadata(self):
        self.put("p/a.md", "kite")
        video = self.put("p/clip.mp4", "aaaa")
        app = self.open()
        before = video.stat()
        video.write_text("bbbb")
        os.utime(video, ns=(before.st_atime_ns, before.st_mtime_ns))
        original, read = Source.read, []

        def spy(source, path, *args, **kwargs):
            read.append(path)
            return original(source, path, *args, **kwargs)

        with patch.object(Source, "read", spy):
            app.scan(True)
            # 0.2.4: restoring the modification time still moves the change time, so it is reread.
            self.assertIn("p/clip.mp4", read)
            read.clear()
            app.scan(True)
            self.assertNotIn("p/clip.mp4", read)
            app.scan(True, True)
            self.assertIn("p/clip.mp4", read)

    def observe(self, app):
        hit = app.search("harrier")["hits"][0]
        return app.observe(hit["document_id"], hit["revision_id"], "pytest", "fixture", "PASS")

    def test_round5_oversized_file_that_is_not_a_lockfile_is_watched_by_metadata(self):
        self.put("tests/test_a.py", "harrier")
        with (self.root / "data.bin").open("wb") as stream:
            stream.truncate(101 * 1024**2)
        app = self.open()
        self.assertEqual(self.observe(app)["verification"], "verified")
        with (self.root / "data.bin").open("r+b") as stream:
            stream.write(b"changed")
        packet = app.context("harrier", "current_state", 8192)
        self.assertIn("stale_test_result", packet["gaps"])

    def test_round5_version_file_under_an_excluded_folder_is_ignored(self):
        self.put("tests/test_a.py", "harrier")
        self.put("toolkit/.python-version", "3.12")
        app = self.open(exclude_prefixes=["toolkit"])
        self.assertEqual(self.observe(app)["verification"], "verified")

    def test_round5_unreadable_reference_marks_the_handoff_changed(self):
        self.put("p/a.md", "buzzard")
        ref = self.put("p/ref.md", "goshawk")
        app = self.open()
        handoff(app.ws, {"project": "p", "goal": "buzzard", "next": "go", "refs": ["p/ref.md"]}, "h")
        ref.chmod(0)
        self.addCleanup(ref.chmod, 0o600)
        packet = app.context("buzzard p", "continuation", 8192)
        self.assertIn("handoff_references_changed", packet["gaps"])
