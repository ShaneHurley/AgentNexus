"""Tests (a)-(q) for daily_coder.verification_preflight and _worker_plan_issue."""
import copy
import json
from pathlib import Path
import shutil
import subprocess
import unittest
from unittest import mock

from daily_coder.orchestrator import Orchestrator
from daily_coder.verification_preflight import python_syntax_issue

FIXTURE = Path(__file__).resolve().parent / "fixtures" / "plan-c130b42f-bad-verification.json"


class _StubRunner:
    def __init__(self, rc=0, stderr=""):
        self.rc = rc
        self.stderr = stderr
        self.calls = []

    def run(self, argv, timeout=20):
        self.calls.append((list(argv), timeout))
        return {"returncode": self.rc, "stderr": self.stderr, "timeout": False, "cancelled": False}


class VerificationPreflightTests(unittest.TestCase):
    def setUp(self):
        self.plan = json.loads(FIXTURE.read_text(encoding="utf-8"))["payload"]

    def test_a_historical_plan_rejected(self):
        msg = Orchestrator._worker_plan_issue(self.plan, "/tmp/repo")
        self.assertIsNotNone(msg)
        self.assertIn("verification command 1", msg)
        self.assertIn("invalid inline Python", msg)

    def test_b_valid_plan_accepted(self):
        plan = copy.deepcopy(self.plan)
        plan["verification_commands"] = [["python3", "-c", "print('ok')"]]
        self.assertIsNone(Orchestrator._worker_plan_issue(plan, "/tmp/repo"))

    def test_c_bash_unterminated_rejected(self):
        msg = python_syntax_issue(["bash", "-c", 'echo "unterminated'])
        self.assertIsNotNone(msg)
        self.assertIn("shell syntax", msg)

    def test_d_sh_true_accepted(self):
        self.assertIsNone(python_syntax_issue(["sh", "-c", "true"]))

    def test_e_pytest_accepted(self):
        self.assertIsNone(python_syntax_issue(["pytest", "-q"]))

    def test_f_git_and_host_path_messages_win(self):
        p1 = {"verification_commands": [["git", "status"]]}
        self.assertIn("omits .git", Orchestrator._worker_plan_issue(p1, "/tmp/repo"))
        p2 = {"verification_commands": [["python3", "-c", "open('/tmp/repo/a')"]]}
        self.assertIn("host repository path", Orchestrator._worker_plan_issue(p2, "/tmp/repo"))

    def test_g_python312_rejected(self):
        self.assertIsNotNone(python_syntax_issue(["python3.12", "-c", "def bad(:\n"]))

    def test_h_usr_bin_python3_rejected(self):
        self.assertIsNotNone(python_syntax_issue(["/usr/bin/python3", "-c", "def bad(:\n"]))

    def test_i_env_python3_rejected_and_probe_uses_resolved_interpreter(self):
        runner = _StubRunner(rc=1, stderr="SyntaxError: invalid syntax")
        msg = python_syntax_issue(["/usr/bin/env", "python3", "-c", "def bad(:\n"], runner=runner)
        self.assertIsNotNone(msg)
        self.assertEqual(runner.calls[0][0][0], "python3")

    def test_j_python3_isolated_flag_rejected(self):
        self.assertIsNotNone(python_syntax_issue(["python3", "-I", "-c", "def bad(:\n"]))

    def test_k_bash_c_rejected_as_shell_syntax(self):
        msg = python_syntax_issue(["bash", "-c", 'echo "unterminated'])
        self.assertIsNotNone(msg)
        self.assertIn("shell syntax", msg)

    def test_l_sh_c_true_accepted(self):
        self.assertIsNone(python_syntax_issue(["sh", "-c", "true"]))

    def test_m_bin_bash_lc_rejected(self):
        msg = python_syntax_issue(["/bin/bash", "-lc", 'echo "unterminated'])
        self.assertIsNotNone(msg)
        self.assertIn("shell syntax", msg)

    def test_n_env_bash_euo_pipefail_c_rejected(self):
        msg = python_syntax_issue(["/usr/bin/env", "bash", "-euo", "pipefail", "-c", 'echo "unterminated'])
        self.assertIsNotNone(msg)
        self.assertIn("shell syntax", msg)

    def test_o_missing_shell_in_worker_returns_none_and_logs_warning(self):
        runner = _StubRunner(rc=127, stderr="zsh: not found")
        with self.assertLogs("daily_coder.verification_preflight", level="WARNING") as cm:
            res = python_syntax_issue(["zsh", "-c", "true"], runner=runner)
        self.assertIsNone(res)
        self.assertTrue(any("shell zsh unavailable in worker: syntax not checked" in line for line in cm.output))

    def test_p_host_shell_uses_trusted_system_lookup_not_candidate_path(self):
        fake = "/nonexistent/evil/sh"
        with mock.patch("daily_coder.verification_preflight.subprocess.run", wraps=subprocess.run) as mrun:
            self.assertIsNone(python_syntax_issue([fake, "-c", "true"]))
        self.assertEqual(mrun.call_args[0][0], [shutil.which("sh"), "-n", "-c", "true"])
        bad = python_syntax_issue([fake, "-c", 'echo "unterminated'])
        self.assertIsNotNone(bad)
        self.assertIn("shell syntax", bad)

    def test_q_host_shell_timeout_returns_diagnostic(self):
        exc = subprocess.TimeoutExpired(["sh", "-n", "-c", "true"], 10)
        with mock.patch("daily_coder.verification_preflight.subprocess.run", side_effect=exc):
            res = python_syntax_issue(["sh", "-c", "true"])
        self.assertEqual(res, "shell syntax check timed out")
        with mock.patch("daily_coder.verification_preflight.shutil.which", return_value=None):
            with self.assertLogs("daily_coder.verification_preflight", level="WARNING") as cm:
                self.assertIsNone(python_syntax_issue(["zsh", "-c", "true"]))
        self.assertTrue(any("shell zsh unavailable on host: syntax not checked" in line for line in cm.output))


if __name__ == "__main__":
    unittest.main()
