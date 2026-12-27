import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from daily_coder.live_benchmark import (
    ALL_ARMS,
    ARM_DC_NO_CONTEXT,
    ARM_DC_PATCH12,
    ARM_DIRECT_CLI,
    run_live_benchmark,
)
from daily_coder.orchestrator import Orchestrator
from daily_coder.providers.command import CommandProvider
from daily_coder.providers.mock import MockProvider
from daily_coder.state_store import StateStore

DC_ROOT = Path(__file__).resolve().parent.parent


def _init_fixture_repo(repo_dir: Path) -> str:
    repo_dir.mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "init"], cwd=repo_dir, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=repo_dir, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.name", "Test User"], cwd=repo_dir, check=True, capture_output=True)
    (repo_dir / "app.py").write_text("def add(a, b):\n    return a - b\n", encoding="utf-8")
    (repo_dir / "test_visible.py").write_text(
        "from app import add\nassert add(2, 2) in (0, 4)\n", encoding="utf-8"
    )
    subprocess.run(["git", "add", "."], cwd=repo_dir, check=True, capture_output=True)
    subprocess.run(["git", "commit", "-m", "baseline"], cwd=repo_dir, check=True, capture_output=True)
    cp = subprocess.run(["git", "rev-parse", "HEAD"], cwd=repo_dir, check=True, capture_output=True, text=True)
    return cp.stdout.strip()


def _write_task(
    task_dir: Path,
    *,
    task_id: str,
    starting_commit: str,
    verifier_code: str,
    visible_cmd=None,
) -> Path:
    task_dir.mkdir(parents=True, exist_ok=True)
    (task_dir / "request.txt").write_text("Fix add(a, b) in app.py so it returns a + b.\n", encoding="utf-8")
    (task_dir / "acceptance_criteria.txt").write_text("add(2, 3) == 5\n", encoding="utf-8")
    (task_dir / "verifier.py").write_text(verifier_code, encoding="utf-8")
    manifest = {
        "id": task_id,
        "starting_commit": starting_commit,
        "request_file": "request.txt",
        "acceptance_criteria_file": "acceptance_criteria.txt",
        "verifier_command": [sys.executable, "verifier.py"],
    }
    if visible_cmd is not None:
        manifest["visible_test_command"] = visible_cmd
    (task_dir / "task.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return task_dir


class TestLivePairedBenchmarkOffline(unittest.TestCase):
    def test_native_agy_role_response_and_usage(self):
        from unittest.mock import patch
        from daily_coder.live_benchmark import HostCLIRoleProvider
        from daily_coder.models import Invocation

        envelope = {
            "status": "SUCCESS",
            "response": '{"ok": true}',
            "usage": {"input_tokens": 90, "output_tokens": 10, "cache_read_tokens": 0, "thinking_tokens": 7},
        }
        result = subprocess.CompletedProcess(["agy"], 0, json.dumps(envelope), "")
        with patch("daily_coder.live_benchmark._find_host_executable", return_value="agy"):
            provider = HostCLIRoleProvider("agy", "gemini-4-hydrogen-medium")
        with patch("daily_coder.live_benchmark.subprocess.run", return_value=result):
            response = provider.invoke(Invocation("r", "researcher", "p", {}, "mid", 100, "key"))
        self.assertEqual(provider.response_formats["key"], "valid_json")
        self.assertEqual(response.output, {"ok": True})
        self.assertEqual(response.usage.cached_tokens, 0)
        self.assertEqual(response.usage.reasoning_tokens, 7)

    def test_native_agy_quota_command_enforces_each_gemini_window(self):
        from daily_coder.live_benchmark import _check_budget_and_quota

        estimate = {"estimated_min_tokens": 100, "estimated_max_tokens": 200}
        for five_hour, weekly, blocked in ((0.19, 0.70, "5h"), (0.26, 0.19, "weekly"), (0.26, 0.70, None)):
            with self.subTest(five_hour=five_hour, weekly=weekly):
                groups = [
                    {"name": "Other Models", "buckets": [{"window": "5h", "remaining_fraction": 0.01}]},
                    {"name": "Gemini Models", "buckets": [
                        {"window": "weekly", "remaining_fraction": weekly},
                        {"window": "5h", "remaining_fraction": five_hour},
                    ]},
                ]
                quota = {"status": "ok", "data": {"command": {"name": "usage", "data": {"groups": groups}}}}
                if blocked:
                    with self.assertRaisesRegex(ValueError, f"Gemini Models/{blocked}"):
                        _check_budget_and_quota(estimate, max_tokens=None, quota_before=quota)
                else:
                    _check_budget_and_quota(estimate, max_tokens=None, quota_before=quota)

    def test_orchestrator_disables_researcher_context_lookup(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            state = StateStore(root / "state.sqlite")
            orch = Orchestrator(
                DC_ROOT,
                state,
                MockProvider(),
                live=False,
                disabled_tools={"researcher": ["context.find", "context.open"]},
                model_override="gpt-5.4",
            )
            self.assertNotIn("context.find", orch.tools_config["role_allowlists"]["researcher"])
            self.assertNotIn("context.open", orch.tools_config["role_allowlists"]["researcher"])
            self.assertEqual(orch._model_for("mid"), "gpt-5.4")

    def test_command_provider_preserves_null_usage(self):
        with tempfile.TemporaryDirectory() as tmp:
            script = Path(tmp) / "adapter.py"
            script.write_text(
                "import json, sys\n"
                "sys.stdin.read()\n"
                "print(json.dumps({'output': {'ok': True}, 'model': 'sub-cli'}))\n",
                encoding="utf-8",
            )
            prov = CommandProvider(f"{sys.executable} {script}")
            from daily_coder.models import Invocation

            res = prov.invoke(Invocation("r", "researcher", "p", {}, "mid", 100, "k"))
            self.assertIsNone(res.input_tokens)
            self.assertIsNone(res.output_tokens)
            self.assertIsNone(res.usage.cached_tokens)
            self.assertEqual(res.usage.evidence_status, "unknown")

    def test_rejects_baseline_passing_and_runs_paired_mock_with_missing_usage(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            repo = base / "repo"
            sha = _init_fixture_repo(repo)

            # Task 1: fails at baseline (must run all 3 arms)
            t1 = _write_task(
                base / "tasks" / "t1_bug",
                task_id="t1_bug",
                starting_commit=sha,
                verifier_code=(
                    "from pathlib import Path\n"
                    "import sys\n"
                    "ns = {}\n"
                    "exec(Path('app.py').read_text(), ns)\n"
                    "sys.exit(0 if ns['add'](2, 3) == 5 else 1)\n"
                ),
                visible_cmd=[sys.executable, "test_visible.py"],
            )
            # Task 2: already passes at baseline (must be rejected)
            t2 = _write_task(
                base / "tasks" / "t2_already_passing",
                task_id="t2_already_passing",
                starting_commit=sha,
                verifier_code="import sys; sys.exit(0)\n",
            )
            # Task 3: fails at baseline (checks alternating arm order)
            t3 = _write_task(
                base / "tasks" / "t3_bug2",
                task_id="t3_bug2",
                starting_commit=sha,
                verifier_code=(
                    "from pathlib import Path\n"
                    "import sys\n"
                    "ns = {}\n"
                    "exec(Path('app.py').read_text(), ns)\n"
                    "sys.exit(0 if ns['add'](1, 4) == 5 else 1)\n"
                ),
            )

            # Direct CLI mock script that fixes app.py on t1_bug, omits usage (missing usage!)
            direct_script = base / "direct_mock.py"
            direct_script.write_text(
                "import json, sys\n"
                "from pathlib import Path\n"
                "payload = json.loads(sys.stdin.read())\n"
                "if payload['task_id'] == 't1_bug':\n"
                "    Path('app.py').write_text('def add(a, b):\\n    return a + b\\n', encoding='utf-8')\n"
                "print(json.dumps({'status': 'COMPLETE', 'provider': 'mock-direct', 'model': payload['model']}))\n",
                encoding="utf-8",
            )
            quota_script = base / "quota_mock.py"
            quota_script.write_text(
                "import json\nprint(json.dumps({'window': '5h', 'used_pct': 12}))\n",
                encoding="utf-8",
            )

            out_dir = base / "out"
            report = run_live_benchmark(
                DC_ROOT,
                [t1, t2, t3],
                repo=repo,
                host="codex",
                model="gpt-5.4",
                effort="medium",
                provider_name="mock",
                direct_cli_command=f"{sys.executable} {direct_script}",
                quota_command=f"{sys.executable} {quota_script}",
                output_dir=out_dir,
                live=False,
            )

            self.assertEqual(report["evidence_kind"], "mock-paired")
            self.assertEqual(report["summary"]["tasks_submitted"], 3)
            self.assertEqual(report["summary"]["tasks_rejected"], 1)
            self.assertEqual(report["rejected_tasks"][0]["task_id"], "t2_already_passing")
            self.assertEqual(report["rejected_tasks"][0]["status"], "rejected_baseline_pass")

            # 2 accepted tasks * 3 arms = 6 runs
            records = report["records"]
            self.assertEqual(len(records), 6)

            # Arm order alternates across tasks
            t1_orders = [r["arm_order"] for r in records if r["task_id"] == "t1_bug"]
            t3_orders = [r["arm_order"] for r in records if r["task_id"] == "t3_bug2"]
            self.assertNotEqual(t1_orders[0], t3_orders[0])

            # Direct CLI on t1_bug fixed app.py and has missing usage (null, not 0)
            d1 = next(r for r in records if r["task_id"] == "t1_bug" and r["arm"] == ARM_DIRECT_CLI)
            self.assertTrue(d1["held_out"]["passed"])
            self.assertTrue(d1["visible_tests"]["passed"])
            self.assertGreater(d1["diff_size"]["total_changed_lines"], 0)
            self.assertIsNone(d1["usage"]["input_tokens"])
            self.assertIsNone(d1["usage"]["total_tokens"])
            self.assertIsNone(d1["usage"]["cached_tokens"])
            self.assertEqual(d1["usage"]["evidence_status"], "unknown")
            self.assertEqual(d1["quota_before"]["data"]["used_pct"], 12)
            self.assertEqual(d1["quota_after"]["data"]["used_pct"], 12)

            # Per-arm summary checks
            arms = report["summary"]["arms"]
            self.assertEqual(arms[ARM_DIRECT_CLI]["accepted_fixes"], 1)
            self.assertEqual(arms[ARM_DIRECT_CLI]["attempts"], 2)
            self.assertEqual(arms[ARM_DIRECT_CLI]["missing_usage_runs"], 2)
            self.assertIsNone(arms[ARM_DIRECT_CLI]["total_observed_tokens"])
            self.assertIsNone(arms[ARM_DIRECT_CLI]["tokens_per_accepted_fix"])

            # Outputs written: results.jsonl, report.md, summary.json, frozen_tasks
            jsonl_lines = (out_dir / "results.jsonl").read_text(encoding="utf-8").splitlines()
            self.assertEqual(len(jsonl_lines), 6)
            md = (out_dir / "report.md").read_text(encoding="utf-8")
            self.assertIn(ARM_DIRECT_CLI, md)
            self.assertIn(ARM_DC_NO_CONTEXT, md)
            self.assertIn(ARM_DC_PATCH12, md)
            self.assertTrue((out_dir / "frozen_tasks" / "t1_bug.frozen.json").is_file())

    def test_rejects_task_inside_repo(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "repo"
            sha = _init_fixture_repo(repo)
            inside_task = _write_task(
                repo / "heldout_inside",
                task_id="inside",
                starting_commit=sha,
                verifier_code="import sys; sys.exit(1)\n",
            )
            with self.assertRaisesRegex(ValueError, "outside repository"):
                run_live_benchmark(DC_ROOT, [inside_task], repo=repo, provider_name="mock", live=False)

    def test_billing_safety_env_and_flags_for_agy_and_codex(self):
        import os
        from unittest.mock import patch
        from daily_coder.live_benchmark import HostCLIRoleProvider, _run_direct_cli_arm
        from daily_coder.models import Invocation

        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            wt = base / "wt"
            wt.mkdir()
            log_file = base / "calls.jsonl"
            fake_bin = base / "bin"
            fake_bin.mkdir()
            for name, out_json in (
                ("agy", json.dumps({"result": json.dumps({"ok": True}), "usage": {"input_tokens": 10, "output_tokens": 5}})),
                ("codex", json.dumps({"type": "item.completed", "item": {"text": json.dumps({"ok": True})}, "usage": {"input_tokens": 10, "output_tokens": 5}})),
            ):
                exe = fake_bin / name
                exe.write_text(
                    f"#!{sys.executable}\n"
                    "import json, os, sys\n"
                    f"with open({str(log_file)!r}, 'a') as f:\n"
                    "    f.write(json.dumps({'bin': os.path.basename(sys.argv[0]), 'argv': sys.argv[1:], 'env': dict(os.environ)}) + '\\n')\n"
                    f"print({out_json!r})\n",
                    encoding="utf-8",
                )
                exe.chmod(0o755)

            repo = base / "repo"
            sha = _init_fixture_repo(repo)
            t1 = _write_task(base / "t1", task_id="t1", starting_commit=sha, verifier_code="import sys; sys.exit(1)\n")
            from daily_coder.live_benchmark import load_and_freeze_task
            task = load_and_freeze_task(t1, repo_override=repo)

            dirty_env = {
                "PATH": f"{fake_bin}:{os.environ.get('PATH', '')}",
                "GOOGLE_API_KEY": "secret-g",
                "GEMINI_API_KEY": "secret-gem",
                "GOOGLE_APPLICATION_CREDENTIALS": "/tmp/creds.json",
                "GOOGLE_GENAI_USE_VERTEXAI": "1",
                "GOOGLE_CLOUD_PROJECT": "proj",
                "OPENAI_API_KEY": "secret-oai",
                "CODEX_API_KEY": "secret-codex",
                "OPENAI_BASE_URL": "https://evil.example",
            }
            with patch.dict(os.environ, dirty_env, clear=False):
                _run_direct_cli_arm(task, wt, host="agy", model="gemini-4-hydrogen-medium", effort="medium", provider_name="host")
                _run_direct_cli_arm(task, wt, host="codex", model="gpt-6.2-sol", effort="medium", provider_name="host")
                HostCLIRoleProvider("agy", "gemini-4-hydrogen-medium", worktree=wt).invoke(
                    Invocation("r", "researcher", "p", {}, "mid", 100, "k1")
                )
                HostCLIRoleProvider("codex", "gpt-6.2-sol", worktree=wt).invoke(
                    Invocation("r", "researcher", "p", {}, "mid", 100, "k2")
                )

            calls = [json.loads(line) for line in log_file.read_text(encoding="utf-8").splitlines()]
            self.assertEqual(len(calls), 4)
            for c in calls:
                if c["bin"] == "agy":
                    self.assertIn("--settings", c["argv"])
                    idx = c["argv"].index("--settings")
                    self.assertEqual(json.loads(c["argv"][idx + 1]), {"useG1Credits": False})
                    for k in ("GOOGLE_API_KEY", "GEMINI_API_KEY", "GOOGLE_APPLICATION_CREDENTIALS", "GOOGLE_GENAI_USE_VERTEXAI", "GOOGLE_CLOUD_PROJECT"):
                        self.assertNotIn(k, c["env"])
                else:
                    self.assertIn('forced_login_method="chatgpt"', c["argv"])
                    for k in ("OPENAI_API_KEY", "CODEX_API_KEY", "OPENAI_BASE_URL"):
                        self.assertNotIn(k, c["env"])

    def test_host_role_provider_runs_inside_arm_worktree(self):
        import os
        from unittest.mock import patch
        from daily_coder.live_benchmark import HostCLIRoleProvider
        from daily_coder.models import Invocation

        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            wt = (base / "arm_worktree").resolve()
            wt.mkdir()
            cwd_log = base / "cwd.txt"
            fake_bin = base / "bin"
            fake_bin.mkdir()
            exe = fake_bin / "codex"
            exe.write_text(
                f"#!{sys.executable}\n"
                "import json, os, sys\n"
                f"with open({str(cwd_log)!r}, 'w') as f:\n"
                "    f.write(json.dumps({'cwd': os.getcwd(), 'argv': sys.argv[1:]}))\n"
                "print(json.dumps({'type': 'item.completed', 'item': {'text': '{\"ok\": true}'}, 'usage': {'input_tokens': 1, 'output_tokens': 1}}))\n",
                encoding="utf-8",
            )
            exe.chmod(0o755)
            with patch.dict(os.environ, {"PATH": f"{fake_bin}:{os.environ.get('PATH', '')}"}):
                prov = HostCLIRoleProvider("codex", "gpt-6.2-sol", worktree=wt)
                prov.invoke(Invocation("r", "researcher", "p", {}, "mid", 100, "k1"))
            recorded = json.loads(cwd_log.read_text(encoding="utf-8"))
            self.assertEqual(Path(recorded["cwd"]).resolve(), wt)
            self.assertIn("-C", recorded["argv"])
            self.assertEqual(Path(recorded["argv"][recorded["argv"].index("-C") + 1]).resolve(), wt)

    def test_records_unparseable_role_responses_separately(self):
        import os
        from unittest.mock import patch
        from daily_coder.live_benchmark import HostCLIRoleProvider, _summarize_arms, render_markdown_table
        from daily_coder.models import Invocation

        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            wt = base / "wt"
            wt.mkdir()
            fake_bin = base / "bin"
            fake_bin.mkdir()
            exe = fake_bin / "agy"
            exe.write_text(
                f"#!{sys.executable}\n"
                "import json\n"
                "print(json.dumps({'result': 'Sorry, here is plain prose instead of JSON.', 'usage': {'input_tokens': 100, 'output_tokens': 20}}))\n",
                encoding="utf-8",
            )
            exe.chmod(0o755)
            with patch.dict(os.environ, {"PATH": f"{fake_bin}:{os.environ.get('PATH', '')}"}):
                prov = HostCLIRoleProvider("agy", "gemini-4-hydrogen-medium", worktree=wt)
                prov.invoke(Invocation("r", "researcher", "p", {}, "mid", 100, "k-unparseable"))
            self.assertEqual(prov.response_formats["k-unparseable"], "unparseable")
            summary = _summarize_arms([
                {
                    "arm": ARM_DC_PATCH12,
                    "provider": "agy_cli",
                    "held_out": {"passed": False},
                    "usage": {"total_tokens": 120, "cached_tokens": None, "evidence_status": "reported"},
                    "roles": [{"role": "researcher", "total_tokens": 120, "response_format_status": "unparseable"}],
                    "unparseable_responses": 1,
                    "wall_time_s": 1.0,
                }
            ])
            self.assertEqual(summary[ARM_DC_PATCH12]["unparseable_responses"], 1)
            md = render_markdown_table(summary)
            self.assertIn("Unparseable", md)

    def test_calibrate_and_dry_run_estimate_aborts_over_max_tokens_and_quota(self):
        import os
        from unittest.mock import patch
        from daily_coder.live_benchmark import calibrate_host, estimate_live_run

        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            repo = base / "repo"
            sha = _init_fixture_repo(repo)
            t1 = _write_task(base / "t1", task_id="t1", starting_commit=sha, verifier_code="import sys; sys.exit(1)\n")
            fake_bin = base / "bin"
            fake_bin.mkdir()
            exe = fake_bin / "agy"
            exe.write_text(
                f"#!{sys.executable}\n"
                "import json, sys\n"
                "if sys.argv[1:] == ['models']:\n"
                "    print('gemini-4-hydrogen-medium\\tGemini 4 Hydrogen (Medium)')\n"
                "    sys.exit(0)\n"
                "print(json.dumps({'result': '{\"ok\": true}', 'usage': {'input_tokens': 26000, 'output_tokens': 500, 'total_tokens': 26500}}))\n",
                encoding="utf-8",
            )
            exe.chmod(0o755)
            cal_path = base / "calibration.json"
            with patch.dict(os.environ, {"PATH": f"{fake_bin}:{os.environ.get('PATH', '')}"}):
                cal = calibrate_host("agy", "gemini-4-hydrogen-medium", output_path=cal_path)
            self.assertEqual(cal["agy"]["fixed_cost_tokens"], 26500)

            est = estimate_live_run(
                DC_ROOT,
                [t1],
                repo=repo,
                host="agy",
                model="gemini-4-hydrogen-medium",
                fixed_cost_tokens=26500,
            )
            self.assertGreaterEqual(est["mock_model_calls"], 7)
            self.assertGreaterEqual(est["estimated_min_tokens"], 26500 * est["mock_model_calls"])

            with self.assertRaisesRegex(ValueError, "max[-_]tokens"):
                run_live_benchmark(
                    DC_ROOT,
                    [t1],
                    repo=repo,
                    host="agy",
                    model="gemini-4-hydrogen-medium",
                    provider_name="host",
                    max_tokens=1000,
                    calibration_file=cal_path,
                    live=True,
                )

            low_quota = base / "low_quota.py"
            low_quota.write_text("import json\nprint(json.dumps({'remaining_tokens': 5000}))\n", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "quota"):
                run_live_benchmark(
                    DC_ROOT,
                    [t1],
                    repo=repo,
                    host="agy",
                    model="gemini-4-hydrogen-medium",
                    provider_name="host",
                    quota_command=f"{sys.executable} {low_quota}",
                    calibration_file=cal_path,
                    live=True,
                )

    def test_fails_fast_when_model_not_in_host_model_list(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            repo = base / "repo"
            sha = _init_fixture_repo(repo)
            t1 = _write_task(base / "t1", task_id="t1", starting_commit=sha, verifier_code="import sys; sys.exit(1)\n")
            with self.assertRaisesRegex(ValueError, "model list"):
                run_live_benchmark(
                    DC_ROOT,
                    [t1],
                    repo=repo,
                    host="codex",
                    model="gpt-5.4",
                    provider_name="host",
                    live=True,
                )

    def test_default_calibration_path_used_when_calibration_file_omitted(self):
        from daily_coder.live_benchmark import default_calibration_path, estimate_live_run

        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            fake_dc = base / "dc"
            (fake_dc / "config").mkdir(parents=True)
            for cfg in ("default.json", "budgets.json", "models.json", "tools.json", "policies.json"):
                (fake_dc / "config" / cfg).write_text((DC_ROOT / "config" / cfg).read_text(encoding="utf-8"), encoding="utf-8")
            for d in ("agents", "schemas"):
                (fake_dc / d).symlink_to(DC_ROOT / d)

            cal_path = default_calibration_path(fake_dc)
            cal_path.parent.mkdir(parents=True, exist_ok=True)
            cal_path.write_text(
                json.dumps({"agy": {"fixed_cost_tokens": 12345}}),
                encoding="utf-8",
            )
            repo = base / "repo"
            sha = _init_fixture_repo(repo)
            t1 = _write_task(base / "t1", task_id="t1", starting_commit=sha, verifier_code="import sys; sys.exit(1)\n")
            est = estimate_live_run(fake_dc, [t1], repo=repo, host="agy", model="gemini-4-hydrogen-medium")
            self.assertTrue(est["calibrated"])
            self.assertEqual(est["fixed_cost_tokens"], 12345)

    def test_quota_parses_agy_buckets_and_codex_windows_and_enforces_reserve_pct(self):
        from daily_coder.live_benchmark import _check_budget_and_quota

        est = {"estimated_min_tokens": 100000, "estimated_max_tokens": 200000}
        # agy usage --json Gemini Models buckets (5h below 20% reserve)
        agy_quota = {
            "status": "ok",
            "data": {
                "buckets": {
                    "Gemini Models": {
                        "5h": {"remaining_fraction": 0.15},
                        "weekly": {"remaining_fraction": 0.85},
                    }
                }
            },
        }
        with self.assertRaisesRegex(ValueError, "reserve"):
            _check_budget_and_quota(est, max_tokens=None, quota_before=agy_quota, reserve_pct=20.0)

        # Codex rateLimitsByLimitId (weekly window pushed below 20% reserve)
        codex_quota = {
            "status": "ok",
            "data": {
                "rateLimitsByLimitId": {
                    "codex": {
                        "primary": {"usedPercent": 20, "windowDurationMins": 300},
                        "secondary": {"usedPercent": 85, "windowDurationMins": 10080},
                    }
                }
            },
        }
        with self.assertRaisesRegex(ValueError, "reserve"):
            _check_budget_and_quota(est, max_tokens=None, quota_before=codex_quota, reserve_pct=20.0)

        # Sufficient headroom above 20% reserve passes
        ok_quota = {
            "status": "ok",
            "data": {
                "buckets": {
                    "Gemini Models": {
                        "5h": {"remaining_fraction": 0.75},
                        "weekly": {"remaining_fraction": 0.90},
                    }
                }
            },
        }
        _check_budget_and_quota(est, max_tokens=None, quota_before=ok_quota, reserve_pct=20.0)

    def test_validate_host_model_uses_live_catalog_and_falls_back_on_error(self):
        import os
        from unittest.mock import patch
        from daily_coder.live_benchmark import discover_host_models, validate_host_model

        with tempfile.TemporaryDirectory() as tmp:
            fake_bin = Path(tmp) / "bin"
            fake_bin.mkdir()
            agy = fake_bin / "agy"
            agy.write_text(
                f"#!{sys.executable}\n"
                "import sys\n"
                "if sys.argv[1:] == ['models']:\n"
                "    print('custom-live-model\\tCustom Live Model')\n"
                "    sys.exit(0)\n"
                "sys.exit(1)\n",
                encoding="utf-8",
            )
            agy.chmod(0o755)
            codex = fake_bin / "codex"
            codex.write_text(
                f"#!{sys.executable}\n"
                "import sys\n"
                "sys.exit(1)\n",
                encoding="utf-8",
            )
            codex.chmod(0o755)

            with patch.dict(os.environ, {"PATH": f"{fake_bin}:{os.environ.get('PATH', '')}"}):
                models, used_fallback = discover_host_models("agy")
                self.assertFalse(used_fallback)
                self.assertIn("custom-live-model", models)
                validate_host_model("agy", "custom-live-model")

                # Failing catalog falls back to HOST_MODELS and reports fallback
                c_models, c_fallback = discover_host_models("codex")
                self.assertTrue(c_fallback)
                self.assertIn("gpt-6.2-sol", c_models)


if __name__ == "__main__":
    unittest.main()
