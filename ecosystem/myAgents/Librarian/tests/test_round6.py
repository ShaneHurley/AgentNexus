"""Cases added for 0.2.3. Written by the builder, so they are not independent evidence.

The reviewer's own probes are in repair_checks/round6/ and print observations only.
"""
import os
import time
from datetime import datetime, timezone

from librarian.common import Error
from librarian.records import handoff
from librarian.store import SCHEMA, migrate
from fixture_schema import project_into_legacy_schema
from test_catalog import FixtureTest, attested_run


class Base(FixtureTest):
    def setUp(self):
        super().setUp()
        import shutil
        shutil.rmtree(self.root)
        self.root.mkdir()

    def make(self, files):
        for path, text in files.items():
            self.file(path, text)
        app = self.open()
        app.scan(True)
        return app

    def hit(self, app, term, path=None):
        return next(h for h in app.search(term)["hits"] if path in (None, h["path"]))

    def packet(self, app, task, recipe="current_state", **kwargs):
        return app.context(task, recipe, 8192, **kwargs)

    def paths(self, packet):
        return [e.get("path") for e in packet["evidence"] if e["source_type"] == "file"]


class Observations(Base):
    def setup_test(self, **extra):
        app = self.make({"p/tests/test_a.py": "harrier test", **extra})
        return app, self.hit(app, "harrier", "p/tests/test_a.py")

    def observe(self, app, hit, text="pytest run", changes=None, log=True, **kwargs):
        run = attested_run(self.base, command="pytest")
        run["report"].update(changes or {})
        if not log:
            run.pop("log")
        return app.observe(hit["document_id"], hit["revision_id"], "pytest", "fixture", text, **run, **kwargs)

    def state_of(self, app):
        packet = self.packet(app, "harrier", project="p")
        return packet["coverage"]["tests"], packet["gaps"], packet

    def test_free_text_never_satisfies_tests(self):
        for text in ("PASS", "0 tests collected", "all passed (not executed)"):
            app, hit = self.setup_test()
            app.observe(hit["document_id"], hit["revision_id"], "pytest", "fixture", text)
            state, gaps, packet = self.state_of(app)
            self.assertEqual(state, "partial", text)
            self.assertIn("unverified_test_execution", gaps)

    def test_report_numbers_decide_the_outcome(self):
        app, hit = self.setup_test()
        cases = [
            ({}, "passed"),
            ({"collected": 0, "executed": 0, "passed": 0}, "not_run"),
            ({"collected": 3, "executed": 0, "passed": 0, "skipped": 3}, "skipped"),
            ({"collected": 6, "executed": 1, "skipped": 5}, "passed"),
            ({"collected": 6, "executed": 6, "passed": 1, "failed": 5}, "failed"),
            ({"exit_code": 2}, "failed"),
            ({"errors": 1, "executed": 2, "collected": 2}, "error"),
            ({"passed": 0}, "unknown"),
            ({"outcome": "unknown"}, "unknown"),
        ]
        for changes, expected in cases:
            self.assertEqual(self.observe(app, hit, changes=changes)["outcome"], expected, changes)

    def test_no_reported_pass_satisfies(self):
        app, hit = self.setup_test()
        self.assertEqual(self.observe(app, hit, changes={"attested": False})["assurance"], "artifact_verified")
        self.assertEqual(self.state_of(app)[0], "partial")
        self.assertEqual(self.observe(app, hit, log=False)["assurance"], "operator_asserted")
        self.assertEqual(self.state_of(app)[0], "partial")
        self.assertEqual(self.observe(app, hit)["assurance"], "local_operator_asserted")
        self.assertEqual(self.state_of(app)[0], "partial")

    def test_log_mismatch_and_bad_reports_are_refused(self):
        app, hit = self.setup_test()
        for changes in ({"log_sha256": "0" * 64}, {"exit_code": "0"}, {"passed": -1},
                        {"started": "2026-01-01T00:00:00"}, {"attested": "yes"}):
            self.error("INVALID", self.observe, app, hit, changes=changes)

    def test_a_run_older_than_its_inputs_does_not_count(self):
        app, hit = self.setup_test()
        old = datetime.fromtimestamp(time.time() - 3600, timezone.utc).isoformat()
        self.observe(app, hit, changes={"started": old, "ended": old})
        self.assertEqual(self.state_of(app)[0], "partial")

    def test_a_failure_stands_whatever_is_reported_later(self):
        app, hit = self.setup_test()
        self.observe(app, hit, changes={"passed": 0, "failed": 1})
        app.observe(hit["document_id"], hit["revision_id"], "pytest", "fixture", "PASS")
        state, gaps, _ = self.state_of(app)
        self.assertEqual(state, "partial")
        self.assertIn("failing_test_result", gaps)
        self.observe(app, hit)
        self.assertIn("failing_test_result", self.state_of(app)[1])

    def stale_after(self, extra, change, **observe):
        app, hit = self.setup_test(**extra)
        self.observe(app, hit, **observe)
        self.assertNotIn("stale_test_result", self.state_of(app)[1])
        change()
        state, gaps, _ = self.state_of(app)
        self.assertEqual(state, "partial")
        self.assertIn("stale_test_result", gaps)

    def test_hidden_configuration_change_is_stale_and_never_exposed(self):
        app, hit = self.setup_test(**{"p/.env": "FEATURE=zebrasecret"})
        self.observe(app, hit)
        self.assertNotIn("zebrasecret", str(self.state_of(app)[2]))
        with app.ws.database() as db:
            self.assertNotIn("zebrasecret", "".join(db.iterdump()))
        self.file("p/.env", "FEATURE=other")
        self.assertIn("stale_test_result", self.state_of(app)[1])

    def test_new_hidden_configuration_is_stale(self):
        self.stale_after({}, lambda: self.file("p/.env.local", "X=1"))

    def test_an_env_folder_is_not_a_configuration_file(self):
        app, hit = self.setup_test(**{"p/.env/pyvenv.cfg": "home = x"})
        self.assertEqual(self.observe(app, hit)["verification"], "verified")
        self.assertNotIn("stale_test_result", self.state_of(app)[1])

    def test_declared_dependencies_still_cover_lockfiles_and_manifests(self):
        for name in ("p/requirements.txt", "p/pyproject.toml", "requirements.lock"):
            self.stale_after({name: "one", "p/src/a.py": "v = 1"}, lambda: self.file(name, "two"),
                             dependencies=["p/src/a.py"])

    def test_outcomes_from_schema_4_become_assertions(self):
        app, hit = self.setup_test()
        app.observe(hit["document_id"], hit["revision_id"], "pytest", "fixture", "PASS")
        with app.ws.database() as db:
            project_into_legacy_schema(db, 4)
            migrate(db, app.ws.catalog)
            self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0], SCHEMA)
        state, gaps, packet = self.state_of(app)
        self.assertEqual(state, "partial")
        self.assertEqual([e["assurance"] for e in packet["evidence"] if e["source_type"] == "outcome"],
                         ["operator_asserted"])


class Supersession(Base):
    OLD, NEW = "merlin plan obsolete", "merlin plan replacement"

    def replaced(self, **extra):
        app = self.make({"alpha/old.md": self.OLD, "alpha/new.md": self.NEW, **extra})
        app.relate(self.hit(app, "replacement", "alpha/new.md")["revision_id"],
                   self.hit(app, "obsolete", "alpha/old.md")["revision_id"], "supersedes", "reviewed")
        return app

    def state(self, app, path="alpha/old.md"):
        hit = self.hit(app, "merlin", path)
        return hit["authority"], (hit.get("supersession") or {}).get("status")

    def test_healthy(self):
        app = self.replaced()
        self.assertEqual(self.state(app), ("superseded", "intact"))
        packet = self.packet(app, "merlin plan", project="alpha")
        self.assertEqual(self.paths(packet), ["alpha/new.md"])

    def test_identical_bytes_in_another_project_do_not_stand_in(self):
        app = self.replaced(**{"beta/template.md": self.NEW})
        (self.root / "alpha/new.md").unlink()
        app.scan(True)
        self.assertEqual(self.state(app), ("superseded", "replacement_missing"))
        packet = self.packet(app, "merlin plan", project="alpha")
        self.assertIn("supersession_link_broken", packet["gaps"])
        self.assertNotEqual(packet["coverage"]["goals"], "satisfied")

    def test_edit_delete_recreate_and_rollback(self):
        app = self.replaced()
        self.file("alpha/new.md", "unrelated shopping list")
        app.scan(True)
        self.assertEqual(self.state(app), ("superseded", "replacement_changed"))
        packet = self.packet(app, "merlin plan", project="alpha")
        self.assertIn("supersession_requires_review", packet["gaps"])
        self.assertNotIn("alpha/old.md", self.paths(packet))
        self.assertEqual(packet["supersession"][0]["replacements"][0]["path"], "alpha/new.md")
        self.file("alpha/new.md", self.NEW)
        app.scan(True)
        self.assertEqual(self.state(app), ("superseded", "intact"))
        (self.root / "alpha/new.md").unlink()
        app.scan(True)
        self.file("alpha/new.md", "another unrelated note")
        app.scan(True)
        self.assertEqual(self.state(app), ("superseded", "replacement_missing"))

    def test_a_move_is_a_candidate_until_reviewed(self):
        app = self.replaced()
        (self.root / "alpha/archive").mkdir()
        (self.root / "alpha/new.md").rename(self.root / "alpha/archive/new.md")
        app.scan(True)
        self.assertEqual(self.state(app), ("superseded", "relocation_candidate"))

    def test_no_review_restores_and_reactivation_needs_a_missing_replacement(self):
        app = self.replaced()
        hit = self.hit(app, "obsolete", "alpha/old.md")
        app.review(hit["document_id"], hit["revision_id"], "approved", "still wanted")
        self.assertEqual(self.state(app)[0], "superseded")
        self.error("CONFLICT", app.reactivate, hit["document_id"], hit["revision_id"], "too early")
        (self.root / "alpha/new.md").unlink()
        app.scan(True)
        self.assertEqual(self.state(app)[0], "superseded")
        app.reactivate(hit["document_id"], hit["revision_id"], "replacement was dropped")
        self.assertEqual(self.state(app)[0], "approved")

    def test_copies_of_obsolete_bytes(self):
        app = self.replaced()
        self.file("alpha/copy.md", self.OLD)
        self.file("beta/copy.md", self.OLD)
        app.scan(True)
        packet = self.packet(app, "merlin plan", project="alpha")
        self.assertEqual(self.paths(packet), ["alpha/new.md"])
        self.assertEqual(packet["superseded_duplicates"],
                         [{"path": "alpha/copy.md", "matches": "alpha/old.md"}])
        self.assertIn("beta/copy.md", self.paths(self.packet(app, "merlin plan", project="beta")))
        copy = self.hit(app, "obsolete", "alpha/copy.md")
        app.review(copy["document_id"], copy["revision_id"], "approved", "reinstated on purpose")
        self.assertIn("alpha/copy.md", self.paths(self.packet(app, "merlin plan", project="alpha")))

    def test_old_generation_applies_the_rules_it_had(self):
        app = self.replaced()
        pinned = app.status()["generation"]
        app.project_alias("bird", "alpha")
        packet = self.packet(app, "merlin plan", generation=pinned, project="alpha")
        self.assertEqual(self.paths(packet), ["alpha/new.md"])
        self.assertIn("noncurrent_generation", packet["gaps"])
        history = self.packet(app, "merlin plan", "historical", generation=pinned, project="alpha")
        self.assertIn("alpha/old.md", self.paths(history))


class Continuation(Base):
    def note(self, app, goal, next_step, key, **extra):
        return handoff(app.ws, {"project": "alpha", "goal": goal, "next": next_step,
                                "refs": ["alpha/plan.md"], **extra}, key)

    def nexts(self, packet):
        return [e["quote"] for e in packet["evidence"] if e.get("field") == "next"]

    def test_plain_language_and_alias_find_the_one_open_task(self):
        app = self.make({"alpha/plan.md": "merlin retry plan"})
        self.note(app, "merlin retry plan", "run regression", "1")
        app.project_alias("bird", "alpha")
        for task in ("where did I leave off", "resume bird", "resume alpha", "what should I do next"):
            self.assertEqual(self.nexts(self.packet(app, task, "continuation")), ["run regression"], task)

    def test_several_open_tasks_ask_and_closed_tasks_are_not_resumed(self):
        app = self.make({"alpha/plan.md": "plan"})
        first = self.note(app, "retry logic", "add backoff", "1")
        second = self.note(app, "export button", "fix safari", "2")
        self.assertIn("choose_task", self.packet(app, "where did I leave off", "continuation")["gaps"])
        self.assertEqual(self.nexts(self.packet(app, "resume retry", "continuation")), ["add backoff"])
        self.note(app, "retry finished", "nothing", "3", task_id=first["task_id"], status="done",
                  expected_event=first["event_id"])
        self.assertEqual(self.nexts(self.packet(app, "where did I leave off", "continuation")), ["fix safari"])
        self.note(app, "export button", "none", "4", status="abandoned", task_id=second["task_id"],
                  expected_event=second["event_id"])
        packet = self.packet(app, "where did I leave off", "continuation", project="alpha")
        self.assertEqual(self.nexts(packet), [])
        self.assertIn("no_open_task", packet["gaps"])

    def test_a_follow_up_replaces_the_earlier_step(self):
        app = self.make({"alpha/plan.md": "plan"})
        first = self.note(app, "retry logic", "add backoff", "1")
        self.note(app, "retry logic, second pass", "measure it", "2", task_id=first["task_id"],
                  expected_event=first["event_id"])
        packet = self.packet(app, "resume alpha", "continuation")
        self.assertEqual(self.nexts(packet), ["measure it"])
        self.assertEqual(len(packet["timeline"]), 2)

    def test_bad_status_is_refused(self):
        app = self.make({"alpha/plan.md": "plan"})
        self.error("INVALID", self.note, app, "g", "n", "1", status="finished")


class Retrieval(Base):
    def test_one_file_can_hold_both_sides_and_three_passages(self):
        app = self.make({"p/plan.md": "# A\np proposes 3 workers.\n\n# B\np proposes 7 workers."})
        for recipe in ("current_state", "reuse"):
            packet = self.packet(app, "workers", recipe, project="p")
            self.assertIn("conflicting_claims", packet["gaps"], recipe)
            self.assertEqual(len(self.paths(packet)), 2, recipe)
        app = self.make({"q/notes.md": "# A\nkestrel one.\n\n# B\nkestrel two.\n\n# C\nkestrel three."})
        self.assertEqual(len(self.paths(self.packet(app, "kestrel", project="q"))), 3)

    def test_folder_convention_is_a_candidate_not_support(self):
        app = self.make({"p/specs/plan.md": "merlin proposal"})
        self.assertEqual(self.packet(app, "merlin", project="p")["coverage"]["goals"], "candidate")
        hit = self.hit(app, "merlin")
        app.review(hit["document_id"], hit["revision_id"], "approved", "yes")
        self.assertEqual(self.packet(app, "merlin", project="p")["coverage"]["decisions"], "satisfied")


class Freshness(Base):
    def test_inventory_states(self):
        app = self.make({"p/specs/plan.md": "merlin initial"})
        def level():
            packet = self.packet(app, "merlin", project="p")
            return packet["inventory"]["level"], "inventory_stale" in packet["gaps"]
        self.assertEqual(level(), ("metadata_checked", False))
        os.utime(self.root / "p/specs/plan.md")
        self.assertEqual(level(), ("metadata_checked", False))
        self.file("p/specs/final.md", "merlin changed decision")
        self.assertEqual(level(), ("changed_since_scan", True))
        app.scan(True)
        self.assertEqual(level(), ("metadata_checked", False))
        (self.root / "p/specs/final.md").unlink()
        self.assertEqual(self.paths_or_stale(app), "STALE")

    def paths_or_stale(self, app):
        try:
            return self.paths(self.packet(app, "merlin", project="p"))
        except Error as error:
            return error.code

    def test_a_reference_that_cannot_be_opened_suppresses_next_only(self):
        for kind in ("symlink", "hardlink", "folder"):
            app = self.make({f"{kind}/a.md": "buzzard", f"{kind}/ref.md": "goshawk"})
            handoff(app.ws, {"project": kind, "goal": "buzzard", "next": "go", "refs": [f"{kind}/ref.md"]}, kind)
            ref = self.root / kind / "ref.md"
            ref.unlink()
            if kind == "symlink":
                ref.symlink_to("a.md")
            elif kind == "hardlink":
                os.link(self.root / kind / "a.md", self.root / kind / "other")
                os.link(self.root / kind / "other", ref)
            else:
                ref.mkdir()
            try:
                packet = self.packet(app, "resume buzzard", "continuation", project=kind)
            except Error as error:
                # A hard link also disqualifies the file it shares, which is a selected source.
                self.assertEqual((kind, error.code), ("hardlink", "STALE"))
                continue
            self.assertIn("handoff_references_changed", packet["gaps"], kind)
            self.assertNotIn("go", [e["quote"] for e in packet["evidence"]], kind)

    def test_metadata_only_generations_keep_a_handoff_verified(self):
        app = self.make({"p/a.md": "merlin"})
        handoff(app.ws, {"project": "p", "goal": "merlin", "next": "go", "refs": ["p/a.md"]}, "h")
        pinned = app.status()["generation"]
        app.project_alias("bird", "p")
        packet = self.packet(app, "merlin", "historical", generation=pinned, project="p")
        self.assertNotIn("handoff_references_changed", packet["gaps"])
