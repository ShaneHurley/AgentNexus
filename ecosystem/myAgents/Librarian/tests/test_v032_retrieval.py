"""0.3.2 retrieval requirements, exercised through the Librarian API and CLI (synthetic data)."""
import contextlib
import io
import json
import os
from pathlib import Path
import shutil
import tempfile
import unittest

from librarian import cli, store
from librarian.api import Librarian
from librarian.common import Error
from librarian.config import policy_for

WORKSPACE = "v032r"
CODE_Q = ("How does the upload retry backoff work?", "kiwi/src/retry.py")
DECISION_Q = ("Where is the upload queue stored?", "kiwi/docs/storage_decision.md")
BLOCKER_Q = ("What is blocking the release?", "kiwi/notes/blocker.md")


def wire(value):
    return len(json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))


class RetrievalCase(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(dir="/private/tmp", prefix="nl-v032-ret-"))
        self.root = self.tmp / "repo"
        self.root.mkdir(mode=0o700)
        self.prev_home = os.environ.get("LIBRARIAN_HOME")
        os.environ["LIBRARIAN_HOME"] = str(self.tmp / "home")
        self.put("kiwi/src/retry.py",
                 "def retry_upload(attempts=5):\n"
                 "    '''Retry a failed upload with exponential backoff.'''\n"
                 "    return attempts\n")
        self.put("kiwi/docs/storage_decision.md",
                 "# Storage decision\nDecision: the upload queue is stored in SQLite.\n")
        self.put("kiwi/notes/blocker.md",
                 "# Blocker\nThe release is blocked: the signing certificate expired.\n")
        self.put("kiwi/docs/style.md", "# Style\nUpload screens use blue buttons.\n")

    def tearDown(self):
        if self.prev_home is None:
            os.environ.pop("LIBRARIAN_HOME", None)
        else:
            os.environ["LIBRARIAN_HOME"] = self.prev_home
        shutil.rmtree(self.tmp, ignore_errors=True)

    def put(self, rel, text):
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def open(self):
        store.init(self.root, WORKSPACE, policy_for())
        self.app = Librarian(WORKSPACE)
        self.app.scan(True)
        return self.app

    def cli(self, *argv):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = cli.main([*argv, "--workspace", WORKSPACE, "--json"])
        return code, json.loads(out.getvalue())

    @staticmethod
    def paths(result):
        return [hit["path"] for hit in result["hits"]]


class ProjectQuestionTests(RetrievalCase):
    def test_api_right_file_in_top_three(self):
        app = self.open()
        for question, expected in (CODE_Q, DECISION_Q, BLOCKER_Q):
            with self.subTest(question=question):
                result = app.lookup(question, project="kiwi")
                self.assertEqual(result["project"], "kiwi")
                self.assertIn(expected, self.paths(result)[:3])

    def test_cli_right_file_in_top_three(self):
        self.open()
        for question, expected in (CODE_Q, DECISION_Q, BLOCKER_Q):
            with self.subTest(question=question):
                code, body = self.cli("lookup", question, "--project", "kiwi")
                self.assertEqual(code, 0, body)
                self.assertIn(expected, self.paths(body["data"])[:3])

    def test_context_reports_gap_for_unanswerable_question(self):
        app = self.open()
        packet = app.context("What is the zebra telemetry quota?", "current_state", 16384, project="kiwi")
        self.assertIn("no_matching_evidence", packet["gaps"])
        self.assertEqual(packet["evidence"], [])

    def test_lookup_reports_gap_without_any_shared_words(self):
        app = self.open()
        result = app.lookup("zebra telemetry quota", project="kiwi")
        self.assertEqual(result["hits"], [])
        self.assertIn("no_matching_evidence", result["gaps"])

    def test_api_lookup_natural_question_without_evidence_is_a_gap(self):
        app = self.open()
        result = app.lookup("What is the zebra telemetry quota?", project="kiwi")
        self.assertEqual(self.paths(result), [], "files returned for a question with no evidence")
        self.assertIn("no_matching_evidence", result["gaps"])

    def test_cli_lookup_natural_question_without_evidence_is_a_gap(self):
        self.open()
        _, body = self.cli("lookup", "What is the zebra telemetry quota?", "--project", "kiwi")
        self.assertEqual(self.paths(body["data"]), [], "files returned for a question with no evidence")
        self.assertIn("no_matching_evidence", body["data"]["gaps"])


class ProjectChoiceTests(RetrievalCase):
    def setUp(self):
        super().setUp()
        self.put("mango/docs/storage_decision.md",
                 "# Storage decision\nDecision: the upload queue is stored in Postgres.\n")
        self.put("vault/docs/storage_decision.md",
                 "# Storage decision\nDecision: the upload queue is stored in a locked store.\n")
        app = self.open()
        self.assertTrue(app.search("locked", project="vault")["hits"], "fixture: vault must be indexed")
        for project in ("kiwi", "mango"):
            app.grant_project(project, "alice")

    def test_ambiguous_question_offers_only_authorized_projects(self):
        result = self.app.lookup("resume the deployment work", mode="resume", grantee="alice")
        self.assertIn("choose_project", result["gaps"])
        self.assertEqual(sorted(result["projects"]), ["kiwi", "mango"])
        self.assertEqual(result["hits"], [])

    def test_unnamed_question_never_returns_unauthorized_files(self):
        result = self.app.lookup("Where is the upload queue stored?", grantee="alice")
        self.assertFalse([p for p in self.paths(result) if p.startswith("vault/")])
        self.assertNotIn("vault", result.get("projects", []))

    def test_cli_ambiguous_question_offers_only_authorized_projects(self):
        code, body = self.cli("lookup", "resume the deployment work", "--mode", "resume", "--grantee", "alice")
        self.assertIn(code, (0, 7), body)
        self.assertEqual(sorted(body["data"]["projects"]), ["kiwi", "mango"])

    def test_named_project_answers_directly(self):
        result = self.app.lookup("Where is the kiwi upload queue stored?", grantee="alice")
        self.assertEqual(result["project"], "kiwi")
        self.assertNotIn("projects", result)
        self.assertEqual(self.paths(result)[0], "kiwi/docs/storage_decision.md")
        self.assertTrue(all(p.startswith("kiwi/") for p in self.paths(result)))

    def test_named_unauthorized_project_is_denied(self):
        with self.assertRaises(Error) as caught:
            self.app.lookup("upload queue", project="vault", grantee="alice")
        self.assertEqual(caught.exception.code, "DENIED")


class BudgetTests(RetrievalCase):
    def setUp(self):
        super().setUp()
        app = self.open()
        task = self.tmp / "task.json"
        task.write_text(json.dumps({
            "project": "kiwi", "task_id": "up-1", "goal": "upload queue",
            "done": "checkpoint " * 150, "next": "following " * 150, "decision": "chosen " * 150,
            "refs": ["kiwi/docs/storage_decision.md"],
        }), encoding="utf-8")
        app.handoff(str(task), "key-up-1")
        hits = {h["path"]: h for h in app.search("upload", project="kiwi", limit=50)["hits"]}
        self.base = hits["kiwi/docs/storage_decision.md"]
        for path in ("kiwi/src/retry.py", "kiwi/docs/style.md"):
            app.relate(hits[path]["revision_id"], self.base["revision_id"], "references", "synthetic")

    def lookups(self):
        return {
            "compare": ("upload queue vs upload retry", {"mode": "compare"}),
            "resume": ("resume up-1", {"mode": "resume"}),
            "related": ("related upload queue", {"mode": "related", "document_id": self.base["document_id"]}),
        }

    def assert_trimmed(self, mode):
        query, kwargs = self.lookups()[mode]
        full = self.app.lookup(query, project="kiwi", **kwargs)
        budget = wire(full) * 3 // 4
        try:
            result = self.app.lookup(query, project="kiwi", budget=budget, **kwargs)
        except Error as error:
            self.fail(f"{mode}: full result {wire(full)} bytes, budget {budget} refused "
                      f"({error.code}) instead of trimming and listing omissions")
        self.assertLessEqual(wire(result), budget)
        self.assertTrue([k for k in result if "omit" in k], f"{mode}: no omission list in {sorted(result)}")

    def test_compare_trims_and_lists_omissions(self):
        self.assert_trimmed("compare")

    def test_resume_trims_and_lists_omissions(self):
        self.assert_trimmed("resume")

    def test_related_trims_and_lists_omissions(self):
        self.assert_trimmed("related")

    def test_lookup_never_exceeds_budget(self):
        for mode, (query, kwargs) in self.lookups().items():
            for budget in (200, 1200, 5000, 65536):
                for meter in ("bytes", "tokens"):
                    with self.subTest(mode=mode, budget=budget, meter=meter):
                        try:
                            result = self.app.lookup(query, project="kiwi", budget=budget, meter=meter, **kwargs)
                        except Error as error:
                            self.assertEqual(error.code, "INVALID")
                            continue
                        if meter == "bytes":
                            self.assertLessEqual(wire(result), budget)

    def test_cli_lookup_budget_covers_the_printed_envelope(self):
        for mode, (query, kwargs) in self.lookups().items():
            with self.subTest(mode=mode):
                argv = ["lookup", query, "--mode", mode, "--project", "kiwi", "--budget", "65536"]
                if "document_id" in kwargs:
                    argv += ["--document-id", kwargs["document_id"]]
                code, body = self.cli(*argv)
                self.assertEqual(code, 0, body)
                self.assertLessEqual(wire(body), 65536)

    def test_context_resume_stays_within_budget_and_reports_omissions(self):
        packet = self.app.context("resume up-1", "continuation", 3000, project="kiwi")
        self.assertLessEqual(wire(packet), 3000)
        self.assertGreater(packet["omissions"]["total"], 0)
        self.assertIn("budget_exceeded", packet["omissions"]["reasons"])


class LongFileConflictTests(RetrievalCase):
    def setUp(self):
        super().setUp()
        # Every section competes for the same words; only section 60 disagrees.
        sections = []
        for number in range(80):
            if number == 60:
                body = "Decision: the upload queue is stored in Redis, replacing SQLite."
            else:
                body = f"Routine upload queue storage note {number}. " * 30
            sections.append(f"## Section {number}\n{body}\n")
        self.put("kiwi/docs/long.md", "# Log\n\n" + "\n".join(sections))
        self.open()

    def assert_position(self):
        with self.app.ws.database() as db:
            row = db.execute(
                """SELECT c.sequence FROM chunks c JOIN visible_members m ON m.rev=c.rev
                   WHERE m.path='kiwi/docs/long.md' AND c.body LIKE '%replacing SQLite%'""").fetchone()
        self.assertGreater(row["sequence"], 50)

    def test_context_surfaces_late_conflicting_decision(self):
        self.assert_position()
        packet = self.app.context(DECISION_Q[0], "current_state", 16384, project="kiwi")
        quotes = " ".join(item["quote"] for item in packet["evidence"])
        self.assertIn("stored in SQLite", quotes)
        self.assertIn("replacing SQLite", quotes)

    def test_cli_lookup_surfaces_late_conflicting_decision(self):
        code, body = self.cli("lookup", DECISION_Q[0], "--project", "kiwi")
        self.assertEqual(code, 0, body)
        self.assertIn("replacing SQLite", " ".join(h["quote"] for h in body["data"]["hits"]))


class RenameAndHiddenTests(RetrievalCase):
    def rename(self):
        app = self.open()
        os.rename(self.root / "kiwi", self.root / "plum")
        app.scan(True)
        return app

    def test_old_name_after_rename_returns_nothing_stale(self):
        app = self.rename()
        with self.assertRaises(Error):
            app.lookup("upload queue", project="kiwi")
        unnamed = app.lookup("kiwi upload queue")
        self.assertFalse([p for p in self.paths(unnamed) if p.startswith("kiwi/")])

    def test_alias_resolves_to_new_paths_then_stops_after_removal(self):
        app = self.rename()
        app.project_alias("kiwi", "plum")
        paths = self.paths(app.lookup("upload queue", project="kiwi"))
        self.assertTrue(paths)
        self.assertTrue(all(p.startswith("plum/") for p in paths), paths)
        app.project_unalias("kiwi")
        with self.assertRaises(Error):
            app.lookup("upload queue", project="kiwi")
        code, body = self.cli("lookup", "upload queue", "--project", "kiwi")
        self.assertNotEqual(code, 0)
        self.assertEqual(body["status"], "error")

    def test_hidden_config_files_are_not_returned(self):
        for rel in ("kiwi/.env", "kiwi/.config/settings.yaml", "kiwi/.hidden.md", "kiwi/src/.secrets.toml"):
            self.put(rel, "token = zebrahidden\n")
        app = self.open()
        for query in ("zebrahidden", "settings.yaml", ".env", "kiwi/.hidden.md"):
            with self.subTest(query=query):
                for result in (app.lookup(query, project="kiwi"), app.search(query, project="kiwi")):
                    self.assertFalse([p for p in self.paths(result) if "/." in p], result["hits"])
                    self.assertNotIn("zebrahidden", json.dumps(result["hits"]))


if __name__ == "__main__":
    unittest.main()
