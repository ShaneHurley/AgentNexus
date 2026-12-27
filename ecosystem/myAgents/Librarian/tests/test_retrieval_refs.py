from pathlib import Path
import sys

TESTS_DIR = str(Path(__file__).resolve().parent)
if TESTS_DIR not in sys.path:
    sys.path.insert(0, TESTS_DIR)

from test_round3 import IsolatedWorkspaceTest
from librarian.records import handoff


class ReferencedImplementationTests(IsolatedWorkspaceTest):
    def test_reuse_returns_referenced_implementation_and_respects_scope(self):
        self.file("p/core.py", "def calculate():\n    return 17\n")
        self.file("q/engine.py", "def calculate():\n    return 19\n")
        app = self.open()
        app.scan(True)
        handoff(app.ws, {"project": "p", "goal": "widget engine design",
                         "done": "completed widget module", "next": "check",
                         "refs": ["p/core.py"]}, "widget-session")
        packet = app.context("widget engine design", "reuse", 8192, project="p")
        paths = [item.get("path") for item in packet["evidence"] if item["source_type"] == "file"]
        self.assertIn("p/core.py", paths)
        self.assertNotIn("q/engine.py", paths)
