"""Cases added for 0.2.4 beside the gates. Written by the builder, so they are not independent evidence."""
import asyncio
import contextlib
import io
import json

from librarian import cli
from librarian.adapter import connect
from librarian.common import Error
from librarian.records import handoff
from librarian.server import tools_for
from test_round6 import Base

OPERATOR_ONLY = ("reactivate", "revoke", "waive", "invalidate", "relate", "review", "handoff", "observe",
                 "export", "backup", "restore", "task_show", "scan")


class Parity(Base):
    def setup_task(self, refs=("p/plan.md",), **files):
        app = self.make({"p/plan.md": "kestrel parser plan", **files})
        saved = handoff(app.ws, {"project": "p", "goal": "kestrel parser", "next": "write the parser",
                                 "task_id": "parser", "status": "open", "refs": list(refs)}, "h1")
        return app, saved

    def command(self, *argv):
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            code = cli.main([*argv, "--workspace", "demo", "--json"])
        return code, json.loads(output.getvalue())

    def test_check_task_gives_the_same_answer_on_the_command_line(self):
        app, saved = self.setup_task()
        direct = app.check_task("p", "parser", saved["event_id"])
        code, envelope = self.command("check-task", "p", "parser", saved["event_id"])
        self.assertEqual(code, 0, envelope)
        for key in ("eligibility", "reasons", "authority_digest", "dependency_digest", "authorization"):
            self.assertEqual(envelope["data"][key], direct[key], key)
        self.assertEqual(direct["authorization"], "not_evaluated")

    def test_check_task_gives_the_same_answer_over_mcp(self):
        app, saved = self.setup_task()
        app.grant_project("p", "default", reason="test")
        direct = app.check_task("p", "parser", saved["event_id"])

        async def run():
            async with connect("demo") as client:
                ok = await client.call("check_task", project="p", task_id="parser", event_id=saved["event_id"])
                stale = await client.session.call_tool("check_task", {
                    "workspace_id": "demo", "project": "p", "task_id": "parser", "event_id": "0" * 32})
                return ok, stale

        ok, stale = asyncio.run(run())
        for key in ("eligibility", "reasons", "authority_digest", "dependency_digest", "authorization"):
            self.assertEqual(ok[key], direct[key], key)
        self.assertEqual(stale.structuredContent["code"], "CONFLICT")

    def test_a_handoff_reference_cannot_move_a_failure_into_another_project(self):
        app = self.make({"p/plan.md": "kestrel parser plan", "beta/test_b.py": "merlin beta test"})
        handoff(app.ws, {"project": "p", "goal": "kestrel parser", "next": "write it",
                         "refs": ["beta/test_b.py"]}, "h1")
        hit = self.hit(app, "merlin")
        app.observe(hit["document_id"], hit["revision_id"], "pytest", "fixture", "1 failed")
        self.assertEqual([entry["project"] for entry in app.obligations()["obligations"]], ["beta"])
        self.assertEqual(self.packet(app, "kestrel parser", project="p").get("risks", []), [])

    def test_check_task_refuses_a_superseded_event(self):
        app, saved = self.setup_task()
        handoff(app.ws, {"project": "p", "goal": "kestrel parser", "next": "test it", "task_id": "parser",
                         "event": "update", "expected_event": saved["event_id"], "refs": ["p/plan.md"]}, "h2")
        with self.assertRaises(Error) as caught:
            app.check_task("p", "parser", saved["event_id"])
        self.assertEqual(caught.exception.code, "CONFLICT")

    def test_agents_get_no_authority_changing_tool(self):
        for allow_register in (False, True):
            names = set(tools_for(allow_register))
            self.assertIn("check_task", names)
            allowed = {"get_related", "register_artifact", "propose_reorganization"}
            self.assertFalse([n for n in names - allowed if any(word in n for word in OPERATOR_ONLY)], names)
        self.assertNotIn("propose_reorganization", tools_for(False))

    def contradiction(self, **extra):
        app = self.make({"p/plan.md": "kestrel parser plan", "p/other.md": "osprey parser notes"})
        link = app.relate(self.hit(app, "kestrel")["revision_id"], self.hit(app, "osprey")["revision_id"],
                          "contradicts", "they disagree")
        saved = handoff(app.ws, {"project": "p", "goal": "kestrel parser", "next": "write the parser",
                                 "task_id": "parser", "status": "open", "refs": ["p/plan.md"], **extra}, "h1")
        return app, link, saved

    def test_a_contradicted_governing_file_withholds_until_the_link_is_revoked(self):
        app, link, saved = self.contradiction(governed_by=["p/plan.md"])
        self.assertEqual(app.check_task("p", "parser", saved["event_id"])["eligibility"], "conflicted")
        code, envelope = self.command("revoke-link", link["relationship_id"], "--reason", "settled")
        self.assertEqual(code, 0, envelope)
        self.assertNotEqual(app.check_task("p", "parser", saved["event_id"])["eligibility"], "conflicted")

    def test_a_contradiction_outside_governed_by_is_reported_not_withheld(self):
        app, _, saved = self.contradiction()
        result = app.check_task("p", "parser", saved["event_id"])
        self.assertEqual(result["eligibility"], "candidate")
        self.assertIn("referenced_file_contradicted", result["reasons"])

    def test_export_refuses_the_source_folder(self):
        app, _ = self.setup_task()
        with self.assertRaises(Error) as caught:
            app.export_since_upgrade(self.root / "out.json")
        self.assertEqual(caught.exception.code, "DENIED")
        result = app.export_since_upgrade(self.base / "out.json")
        self.assertEqual(result["records"]["handoffs"], 1)

    def test_a_failure_can_be_waived_on_the_command_line_and_stays_visible(self):
        app, _ = self.setup_task(**{"p/tests/test_a.py": "merlin test"})
        hit = self.hit(app, "merlin")
        app.observe(hit["document_id"], hit["revision_id"], "pytest", "fixture", "1 failed")
        entry = app.obligations("p")["obligations"][0]
        code, envelope = self.command("waive", entry["id"], "--reason", "known flaky",
                                    "--expected-state", entry["state"],
                                    "--expected-version", str(entry["version"]))
        self.assertEqual(code, 0, envelope)
        entry = app.obligations("p")["obligations"][0]
        self.assertEqual(entry["state"], "waived")
        self.assertEqual(entry["events"][-1]["reason"], "known flaky")
