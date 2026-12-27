"""End to end through the real `mark3` script in a throwaway repo, with a fake `claude` that edits a file."""
import json, os, subprocess, sys, tempfile, unittest
from pathlib import Path

MARK3 = Path(__file__).resolve().parents[1] / "scripts" / "mark3"
FAKE = '''#!{py}
import json, os, sys
open("src/api/export.py", "a").write("def stream():\\n    pass\\n") if os.path.isdir("src/api") else None
print(json.dumps({{"result": "{{}}", "session_id": "S1", "usage": {{"input_tokens": 10, "output_tokens": 5}}, "modelUsage": {{"claude-sonnet-5-5": {{}}}}}}))
'''


class EndToEnd(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp(prefix="m3e2e-")); self.home = Path(tempfile.mkdtemp(prefix="m3home-"))
        self.bin = Path(tempfile.mkdtemp(prefix="m3bin-"))
        (self.bin / "claude").write_text(FAKE.format(py=Path(sys.executable).resolve())); (self.bin / "claude").chmod(0o755)
        self.git("init", "-q")
        (self.d / "src/api").mkdir(parents=True); (self.d / "src/api/export.py").write_text("def export_csv():\n    return 1\n")
        self.git("add", "."); self.git("commit", "-q", "-m", "base")
        self.env = {**os.environ, "MARK3_HOME": str(self.home), "PATH": f"{self.bin}:{os.environ['PATH']}"}

    def git(self, *a):
        return subprocess.run(["git", "-C", str(self.d), "-c", "user.name=t", "-c", "user.email=t@t", *a], check=True, capture_output=True, text=True).stdout.strip()

    def m3(self, *a, stdin=None):
        return subprocess.run([sys.executable, str(MARK3), *a], cwd=self.d, env=self.env, input=stdin, capture_output=True, text=True)

    def test_full_flow(self):
        r = self.m3("start", "make export stream rows")
        self.assertEqual(r.returncode, 0, r.stderr); tid = r.stdout.split()[1]
        self.assertIn("size MEDIUM", r.stdout)
        base = self.git("rev-parse", "--short", "HEAD")
        scoutmap = json.loads((Path(__file__).parent / "fixtures/mark3/scoutmap-valid.json").read_text())
        scoutmap.update(task_id=tid, base_commit=base)
        scoutmap["callers"][0].update(command="rg -n --no-heading export_csv src", count=1); scoutmap["entry_points"][0]["line"] = 1
        scoutmap["tests"] = []
        self.assertEqual(self.m3("map", "save", tid, stdin=json.dumps(scoutmap)).returncode, 0)
        v = self.m3("map", "verify", tid); self.assertEqual(v.returncode, 0, v.stdout + v.stderr); self.assertIn("size=SMALL", v.stdout)
        check = {"id": "C1-stream", "command": "PYTHONPATH=. python3 acceptance/%s/t.py" % tid, "expect_fail": "NEEDS_STREAM", "kind": "new-behaviour",
                 "files": [{"path": f"acceptance/{tid}/t.py", "content": "import sys\nfrom src.api import export\nsys.exit(0 if hasattr(export, 'stream') else (print('NEEDS_STREAM') or 1))\n"}]}
        b = json.loads((Path(__file__).parent / "fixtures/mark3/brief-valid.json").read_text())
        b.update(task_id=tid, brief_id=f"{tid}.w1", base_commit=base, DONE_WHEN=["check:C1-stream"], needs=[], map_ref=None)
        b["FILES"] = {"read": ["src/api/export.py"], "write": ["src/api/export.py"]}
        plan = {"schema": "mark3.plan/1", "task_id": tid, "route": "scouted", "question": "", "checks": [check], "briefs": [b]}
        (self.d / ".mark3/tasks" / tid / "plan.json").write_text(json.dumps(plan))
        p = self.m3("plan", "check", tid); self.assertEqual(p.returncode, 0, p.stdout + p.stderr); self.assertIn("frozen", p.stdout)
        bf = self.d / ".mark3/tasks" / tid / "briefs" / "w1.json"
        self.assertEqual(self.m3("witness", tid).returncode, 2)
        r = self.m3("dispatch", str(bf), "--host", "claude"); self.assertEqual(r.returncode, 0, r.stdout + r.stderr); self.assertIn("claude exit=0", r.stdout)
        res = json.loads((self.d / ".mark3/tasks" / tid / "results" / f"{tid}.w1.json").read_text())
        self.assertIsNotNone(res["commit"]); self.assertEqual(res["receipt"]["session_id"], "S1"); self.assertIsNone(res["receipt"]["cache_read"])

        witnessed = self.m3("witness", tid)
        self.assertEqual(witnessed.returncode, 0, witnessed.stdout + witnessed.stderr)
        self.assertIn("PASS", witnessed.stdout)
        self.assertNotIn("def stream", (self.d/"src/api/export.py").read_text())

    def test_refused_brief_exits_1_and_hosts_check_exit_codes(self):
        bad = json.loads((Path(__file__).parent / "fixtures/mark3/brief-invalid-rule1.json").read_text())
        (self.d / "bad.json").write_text(json.dumps(bad))
        self.assertEqual(self.m3("dispatch", "bad.json", "--host", "claude").returncode, 1)
        self.assertEqual(self.m3("brief", "validate", "bad.json").returncode, 1)


if __name__ == "__main__":
    unittest.main()
