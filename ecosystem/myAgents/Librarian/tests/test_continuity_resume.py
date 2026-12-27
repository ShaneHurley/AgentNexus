"""Public continuity behavior for projects with no registered handoff."""
from librarian.records import handoff
from tests.test_wave3_lookup import Wave3LookupTests


class ContinuityResumeTests(Wave3LookupTests):
    def test_unstructured_handoff_and_missing_identifier(self):
        app = self.make_app({
            "p/docs/handoff.md": "Maple blocker calibration data unavailable. Unknown delivery date.",
            "p/src/score.py": "# Maple scoring implementation",
        })
        result = app.lookup("resume Maple blocker unknown", mode="resume", project="p")
        self.assertIn("no_open_task", result["gaps"])
        self.assertIn("p/docs/handoff.md", [hit["path"] for hit in result["hits"]])
        self.assertNotIn("task", result)
        handoff(app.ws, {"project": "p", "goal": "Maple calibration",
                         "next": "check calibration", "task_id": "maple-1",
                         "refs": ["p/docs/handoff.md"]}, "maple-session")
        absent = app.lookup("resume submarine-999", mode="resume", project="p")
        self.assertEqual(absent["hits"], [])
        self.assertNotIn("task", absent)

    def test_ambiguous_scope_asks_for_project(self):
        app = self.make_app({"p/handoff.md": "Shared blocker", "q/handoff.md": "Shared blocker"})
        result = app.lookup("resume shared blocker", mode="resume")
        self.assertIn("choose_project", result["gaps"])
        self.assertEqual(result["hits"], [])
