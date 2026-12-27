"""Start page folder notes, a separate MCP grant name, and Twilio key redaction."""
import tempfile
import unittest
from pathlib import Path

from librarian import pages, privacy, server


class Fixes(unittest.TestCase):
    def test_top_folders_say_what_they_hold(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            rows = [{"path": p, "destination": p, "description": d, "label": ""} for p, d in
                    (("bench/README.md", "Bench dashboard."), ("src/a.ts", ""), ("src/b.ts", ""))]
            pages.write(out / "LIBRARIAN", out / "START_HERE.md", "x", rows, {}, [], "")
            front = (out / "START_HERE.md").read_text()
        self.assertIn("(1 files): Bench dashboard. [", front)
        self.assertIn("(2 files): 2 .ts. [", front)

    def test_host_uses_its_own_grant_name(self):
        self.assertEqual(server.HOST_GRANTEE, "default")
        self.assertIn("principal", server.serve.__code__.co_varnames)

    def test_twilio_key_is_redacted(self):
        key = "SK" + "0a" * 16
        self.assertNotIn(key, privacy.redact_text(f"twilio {key}")[0])


if __name__ == "__main__":
    unittest.main()
