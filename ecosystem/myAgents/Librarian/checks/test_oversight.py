"""Offline checks for the Agent Nexus Helium orchestration harness."""
import json
from pathlib import Path
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]


class OversightTests(unittest.TestCase):
    def run_helium(self, *args):
        return subprocess.run(
            [sys.executable, "-IB", str(ROOT / "oversight/helium.py"), *args],
            cwd=ROOT,
            capture_output=True,
            text=True,
        )

    def test_describe_lists_roster_and_jobs(self):
        proc = self.run_helium("--describe")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        data = json.loads(proc.stdout)
        orch = data["orchestration"]
        self.assertEqual(orch["builders"], ["helium", "helium-cursor"])
        self.assertEqual(orch["reviewers"], ["sonnet", "carbon", "luna"])
        job_ids = [j["id"] for j in data["jobs"]]
        self.assertEqual(job_ids, ["extract", "filing", "ai", "human", "compact"])
        for job in data["jobs"]:
            self.assertNotIn("orchestration", job["id"])
            self.assertTrue(job["writes"])
            self.assertTrue(job["check"])

    def test_verify_only_passes_for_all_components(self):
        proc = self.run_helium("--verify-only")
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        data = json.loads(proc.stdout)
        self.assertTrue(data["passed"])
        self.assertEqual(data["verified"], ["extract", "filing", "ai", "human", "compact"])
        for row in data["results"]:
            self.assertTrue(row["passed"], row)

    def test_review_requires_structured_evidence(self):
        from oversight.helium import _review_problem
        for reply in ("", "Looks fine", "{}", '{"problems":{}}', '{"problems":[{}]}',
                      '{"problems":[{"serious":"false","where":"A","problem":"B"}]}'):
            self.assertTrue(_review_problem(reply))
        self.assertEqual(_review_problem('{"problems":[]}'), "")
        self.assertIn("A: B", _review_problem('{"problems":[{"serious":true,"where":"A","problem":"B"}]}'))

    def test_passing_job_is_skipped_before_contacting_a_provider(self):
        import io
        from unittest.mock import patch
        from oversight import helium
        output = io.StringIO()
        with patch("sys.stdout", output), patch.object(helium, "_verify", return_value={
            "passed": True, "results": [{"id":"extract", "passed": True}]
        }):
            self.assertEqual(helium.main(["--from-current", "--helium-only", "extract"]), 0)
        self.assertEqual(json.loads(output.getvalue()), {"already_passed": ["extract"], "model_calls": 0})


if __name__ == "__main__":
    unittest.main()
