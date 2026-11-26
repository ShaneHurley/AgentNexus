"""Preflight and broken-check tests on disposable temporary projects."""
import json
import os
from pathlib import Path
import shlex
import subprocess
import sys
import tempfile
import unittest

KIT = Path(os.environ.get("SIMPLEIDE_TEST_KIT", Path(__file__).resolve().parents[1]))
CSV_CHECK = (
    "import csv,sys\n"
    "rows=list(csv.reader(open('out.csv',encoding='utf-8')))\n"
    "if len(rows)<3: sys.exit('missing row')\n"
    "if any(len(r)!=3 for r in rows): sys.exit('unquoted comma')\n"
    "if 'é' not in rows[1][0] or '日本' not in rows[1][1]: sys.exit('lost unicode')\n"
)
GOOD_CSV = 'name,note,extra\n"é","日本, ""q""",""\n"a\nb",ok,1\n'


class PreflightTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="sx-pre-")
        self.base = Path(self.tmp.name).resolve()
        self.root = self.base / "project with spaces"
        self.root.mkdir()
        self.env = dict(os.environ, HOME=str(self.base / "home"), SIMPLEIDE_PROJECT=str(self.root),
                        SIMPLEIDE_HOME=str(self.base / "shared"), GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull)
        self.env.pop("SIMPLEIDE_STORE", None)
        self.env.pop("SIMPLEIDE_TASK", None)
        r = subprocess.run([sys.executable, str(KIT / "install.py"), "--target", str(self.root), "--tools", "codex"],
                           cwd=self.root, env=self.env, text=True, capture_output=True, timeout=30)
        self.assertEqual(r.returncode, 0, r.stderr)

    def tearDown(self):
        self.tmp.cleanup()

    def sx(self, *args):
        return subprocess.run([sys.executable, str(self.root / ".simpleide/sx.py"), *args],
                              cwd=self.root, env=self.env, text=True, capture_output=True, timeout=30)

    def cfg(self, checks, confirmed=True, controls=None):
        d = self.root / ".simpleide"
        d.mkdir(parents=True, exist_ok=True)
        data = {"confirmed": confirmed, "checks": checks}
        if controls is not None:
            data["controls"] = controls
        (d / "config.json").write_text(json.dumps(data))

    def test_01_python_c_newline_syntax_error(self):
        self.cfg({"py": "python3 -c 'print(\"a\nb\")'"})
        r = self.sx("check", "--preflight")
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("python -c syntax error line", r.stdout)

    def test_02_missing_program(self):
        self.cfg({"bad": "nonexistent-tool-xyz --version"})
        r = self.sx("check", "--preflight")
        self.assertEqual(r.returncode, 1)
        self.assertIn("BROKEN not found", r.stdout)

    def test_03_unterminated_quote(self):
        self.cfg({"q": 'echo "unterminated'})
        r = self.sx("check", "--preflight")
        self.assertEqual(r.returncode, 1)
        self.assertIn("BROKEN", r.stdout)

    def test_04_subshell_cd_not_false_positive(self):
        self.cfg({"sub": '(cd sub && python3 -c "print(1)")'})
        r = self.sx("check", "--preflight")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertNotIn("not found", r.stdout)

    def _setup_csv(self):
        (self.root / "check_csv.py").write_text(CSV_CHECK, encoding="utf-8")
        fx = self.root / "fixtures/csv"
        for name, body in {
            "good": GOOD_CSV,
            "missing-row": "name,note,extra\né,日本,1\n",
            "lost-Unicode": 'name,note,extra\ne,"JP, ""q""",""\n"a\nb",ok,1\n',
            "unquoted-comma": 'name,note,extra\né,日本,a,b\n1,2,3\n',
        }.items():
            (fx / name).mkdir(parents=True, exist_ok=True)
            (fx / name / "out.csv").write_text(body, encoding="utf-8")
        return f"{shlex.quote(sys.executable)} {shlex.quote(str(self.root / 'check_csv.py'))}"

    def test_05_csv_controls_pass_and_json_report(self):
        cmd = self._setup_csv()
        ctrls = {"server-csv": {"pass": ["fixtures/csv/good"], "fail": [
            {"dir": "fixtures/csv/missing-row", "expect": "missing row"},
            {"dir": "fixtures/csv/lost-Unicode", "expect": "lost unicode"},
            {"dir": "fixtures/csv/unquoted-comma", "expect": "unquoted comma"},
        ]}}
        self.cfg({"server-csv": cmd}, controls=ctrls)
        r = self.sx("check", "--preflight")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        reports = list((self.root / ".simpleide/artifacts/preflight").glob("*.json"))
        self.assertEqual(len(reports), 1)
        data = json.loads(reports[0].read_text())
        self.assertEqual(len(data["server-csv"]["controls"][0]["files"]["out.csv"]), 64)

    def test_06_wrong_pass_fixture(self):
        cmd = self._setup_csv()
        self.cfg({"c": cmd}, controls={"c": {"pass": ["fixtures/csv/missing-row"], "fail": []}})
        r = self.sx("check", "--preflight")
        self.assertEqual(r.returncode, 1)
        self.assertIn("CONTROL-FAIL", r.stdout)

    def test_07_non_discriminating_fail_control(self):
        (self.root / "fx").mkdir()
        self.cfg({"c": "true"}, controls={"c": {"pass": [], "fail": [{"dir": "fx", "expect": "nope"}]}})
        r = self.sx("check", "--preflight")
        self.assertEqual(r.returncode, 1)
        self.assertIn("NON-DISCRIMINATING", r.stdout)

    def test_08_control_path_escape(self):
        self.cfg({"c": "true"}, controls={"c": {"pass": ["../outside"], "fail": []}})
        self.assertEqual(self.sx("check", "--preflight").returncode, 2)

    def test_09_unconfirmed_skips_controls_runs_parse(self):
        self.cfg({"bad": "nonexistent-tool-xyz --v"}, confirmed=False, controls={"bad": {"pass": ["x"], "fail": []}})
        r = self.sx("check", "--preflight")
        self.assertEqual(r.returncode, 1)
        self.assertIn("controls skipped: configuration unconfirmed", r.stdout)
        self.assertIn("BROKEN not found", r.stdout)

    def test_10_plain_check_exit_127(self):
        self.cfg({"missing": "nonexistent-tool-xyz"})
        r = self.sx("check")
        self.assertEqual(r.returncode, 1)
        self.assertIn("broken: exit 127", r.stdout)

    def test_11_install_doctor_uninstall(self):
        self.assertTrue((self.root / ".simpleide/preflight.py").is_file())
        self.assertEqual(self.sx("doctor").returncode, 0)
        un = subprocess.run(
            [sys.executable, str(KIT / "install.py"), "--target", str(self.root), "--tools", "codex", "--uninstall"],
            cwd=self.root, env=self.env, text=True, capture_output=True, timeout=30)
        self.assertEqual(un.returncode, 0, un.stderr)
        self.assertFalse((self.root / ".codex/agents/sx-worker.toml").exists())

    def test_12_missing_csv_gives_broken_control(self):
        cmd = self._setup_csv()
        (self.root / "fixtures/csv/empty").mkdir()
        ctrls = {"c": {"pass": [], "fail": [{"dir": "fixtures/csv/empty", "expect": "missing row"}]}}
        self.cfg({"c": cmd}, controls=ctrls)
        r = self.sx("check", "--preflight")
        self.assertEqual(r.returncode, 1)
        self.assertIn("BROKEN-CONTROL", r.stdout)

    def test_13_wrong_reason_fail_control(self):
        cmd = self._setup_csv()
        ctrls = {"c": {"pass": [], "fail": [{"dir": "fixtures/csv/missing-row", "expect": "different error"}]}}
        self.cfg({"c": cmd}, controls=ctrls)
        r = self.sx("check", "--preflight")
        self.assertEqual(r.returncode, 1)
        self.assertIn("WRONG-REASON", r.stdout)

    def test_14_fail_control_requires_expect(self):
        self.cfg({"c": "true"}, controls={"c": {"pass": [], "fail": ["fx"]}})
        r = self.sx("check", "--preflight")
        self.assertEqual(r.returncode, 2)
        self.assertIn("fail control needs dir and expect", r.stdout)

    def test_15_control_receives_sx_project_root(self):
        self._setup_csv()
        cmd = f'{shlex.quote(sys.executable)} "$SX_PROJECT_ROOT/check_csv.py"'
        self.cfg({"c": cmd}, controls={"c": {"pass": ["fixtures/csv/good"], "fail": []}})
        self.assertEqual(self.sx("check", "--preflight").returncode, 0)

    def test_16_shell_keyword_if_not_broken(self):
        self.cfg({"kw": "if true; then echo ok; fi"})
        self.assertEqual(self.sx("check", "--preflight").returncode, 0)


if __name__ == "__main__":
    unittest.main()
