"""Tests for Nexus Librarian 1.0.0.dev1 verification, gate inventory, and checkpoint rules."""
import copy
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
sys.path.insert(0, str(SCRIPTS))
import release_kit  # noqa: E402
import bundle_change  # noqa: E402

ENV = {k: v for k, v in os.environ.items() if k != "NEXUS_WHEELHOUSE" and not k.startswith("GIT_")}


def _git(repo, *args, env=None):
    return subprocess.run(
        ["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@example.invalid",
         "-c", "commit.gpgsign=false", "-c", "core.hooksPath=/dev/null", *args],
        check=True, env=env or ENV, capture_output=True, text=True,
    )


def _valid_check(name="unit"):
    return {"name": name, "exit": 0, "passed": True, "skipped": False, "stopped": False}


class VerificationControls(unittest.TestCase):
    def setUp(self):
        self.gate_map = json.loads((SCRIPTS / "gate-map.json").read_text(encoding="utf-8"))

    def test_empty_run_rejected(self):
        self.assertEqual(release_kit.status_of([], []), "FAIL")
        self.assertNotEqual(release_kit.status_of([], []), "PASS")

    def test_empty_run_with_blocker_is_blocked(self):
        self.assertEqual(release_kit.status_of([], ["no wheelhouse"]), "BLOCKED")

    def test_positive_control_passes(self):
        self.assertEqual(release_kit.status_of([_valid_check("install"), _valid_check("doctor")], []), "PASS")

    def test_duplicate_suite_rejected(self):
        self.assertEqual(release_kit.status_of([_valid_check("unit"), _valid_check("unit")], []), "FAIL")

    def test_only_skips_rejected(self):
        skipped = {"name": "unit", "exit": 0, "passed": True, "skipped": True}
        self.assertEqual(release_kit.status_of([skipped], []), "FAIL")

    def test_stopped_process_rejected(self):
        stopped = {"name": "unit", "exit": 0, "passed": True, "stopped": True}
        self.assertEqual(release_kit.status_of([stopped], []), "FAIL")

    def test_nonzero_exit_rejected(self):
        bad = {"name": "unit", "exit": 1, "passed": False}
        self.assertEqual(release_kit.status_of([bad], []), "FAIL")
        lying = {"name": "unit", "exit": 1, "passed": True}
        self.assertEqual(release_kit.status_of([lying], []), "FAIL")

    def test_missing_gate_rejected(self):
        malformed = copy.deepcopy(self.gate_map)
        del malformed["gates"]["B01"]
        with self.assertRaises(ValueError):
            release_kit.ledger(json.dumps(malformed).encode(), "a" * 40, "b" * 64)

    def test_unknown_gate_rejected(self):
        malformed = copy.deepcopy(self.gate_map)
        malformed["gates"]["Z99"] = {
            "checkpoint": "F", "stage": "package", "owner": "x", "expected": "x",
        }
        with self.assertRaises(ValueError):
            release_kit.ledger(json.dumps(malformed).encode(), "a" * 40, "b" * 64)

    def test_duplicate_json_key_rejected(self):
        raw = b'{"gates": {"B01": {}, "B01": {}}}'
        with self.assertRaises(ValueError):
            release_kit.ledger(raw, "a" * 40, "b" * 64)

    def test_valid_ledger_has_pinned_53_gates(self):
        inv = json.loads((SCRIPTS / "gate-inventory-0.3.2.json").read_text(encoding="utf-8"))
        out = release_kit.ledger(json.dumps(self.gate_map).encode(), "a" * 40, "b" * 64)
        self.assertEqual(sorted(out["technical"]), sorted(inv["technical"]))
        self.assertEqual(sorted(out["external"]), sorted(inv["external"]))
        self.assertEqual(len(out["technical"]) + len(out["external"]), 53)

    def test_review_only_docs_excluded_from_runtime(self):
        self.assertFalse(release_kit.in_runtime("docs/project/BUILD_STATUS.md", set()))
        self.assertFalse(release_kit.in_runtime("docs/project/NEXT_STEPS.md", set()))
        self.assertTrue(release_kit.in_runtime("docs/project/DECISIONS.md", set()))
        self.assertTrue(release_kit.in_runtime("docs/project/KNOWN_ISSUES.md", set()))

    def test_stale_receipt_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            t = Path(tmp)
            bundle = t / "bundle.zip"
            bundle.write_bytes(b"real-bytes")
            receipt = {
                "commit": "a" * 40,
                "bundle": str(bundle),
                "bundle_sha256": hashlib.sha256(b"other-bytes").hexdigest(),
                "checks": [_valid_check("install")],
                "blocked": [],
                "status": "PASS",
            }
            rpath = t / "receipt.json"
            rpath.write_text(json.dumps(receipt))
            with self.assertRaises(ValueError):
                release_kit.validate_receipt(rpath, expected_commit="a" * 40)

    def test_versions_match_release_one(self):
        import tomllib
        proj = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
        self.assertEqual(proj["version"], "1.1.0.dev1")
        init_text = (ROOT / "librarian/__init__.py").read_text(encoding="utf-8")
        self.assertIn('__version__ = "1.1.0.dev1"', init_text)
        store_text = (ROOT / "librarian/store.py").read_text(encoding="utf-8")
        self.assertIn("SCHEMA = 19", store_text)


class CheckpointBehavior(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="nexus ckpt test ")
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name).resolve()
        self.repo = self.tmp / "repo"
        self.out = self.tmp / "bundles"
        shutil.copytree(ROOT, self.repo, ignore=shutil.ignore_patterns(".git", ".venv", "__pycache__"))
        _git(self.repo, "init", "-q")
        _git(self.repo, "add", "-A")
        _git(self.repo, "commit", "-qm", "base")

    def _run_bundle(self, *args):
        return subprocess.run(
            [sys.executable, "-IB", str(self.repo / "scripts/bundle_change.py"),
             "--repo", str(self.repo), "--out", str(self.out), *args],
            env=ENV, capture_output=True, text=True,
        )

    def _run_finish(self, *args):
        return subprocess.run(
            [sys.executable, "-IB", str(self.repo / "scripts/finish_change.py"),
             "--out", str(self.out), *args],
            env=ENV, capture_output=True, text=True,
        )

    def test_docs_only_commit_and_idempotent_rerun(self):
        (self.repo / "README.md").write_text((self.repo / "README.md").read_text() + "\n<!-- note -->\n")
        _git(self.repo, "add", "README.md")
        _git(self.repo, "commit", "-qm", "docs")
        r1 = self._run_bundle()
        self.assertEqual(r1.returncode, 0, r1.stderr)
        r2 = self._run_bundle()
        self.assertEqual(r2.returncode, 0, r2.stderr)
        self.assertEqual(json.loads(r1.stdout)["sha256"], json.loads(r2.stdout)["sha256"])
        self.assertEqual(self._run_bundle("--check").returncode, 0)

    def test_no_wheelhouse_is_blocked_exit_3(self):
        done = self._run_finish()
        self.assertEqual(done.returncode, 3, done.stdout + done.stderr)
        data = json.loads(done.stdout)
        self.assertEqual(data["status"], "BLOCKED")
        receipt = json.loads(Path(data["receipt"]).read_text(encoding="utf-8"))
        self.assertIn("restore_recipe", receipt)
        self.assertEqual(release_kit.validate_receipt(Path(data["receipt"]), data["commit"])["status"], "BLOCKED")

    def test_changed_payload_detected(self):
        r1 = self._run_bundle()
        self.assertEqual(r1.returncode, 0, r1.stderr)
        bundle_path = Path(json.loads(r1.stdout)["bundle"])
        raw = bytearray(bundle_path.read_bytes())
        raw[len(raw) // 2] ^= 1
        bundle_path.write_bytes(raw)
        r2 = self._run_bundle("--check")
        self.assertNotEqual(r2.returncode, 0)

    def test_revert_and_merge_commits_bundle(self):
        (self.repo / "README.md").write_text((self.repo / "README.md").read_text() + "\nchange\n")
        _git(self.repo, "add", "README.md")
        _git(self.repo, "commit", "-qm", "change")
        _git(self.repo, "revert", "--no-edit", "HEAD")
        self.assertEqual(self._run_bundle().returncode, 0)

        _git(self.repo, "checkout", "-qb", "side", "HEAD~1")
        (self.repo / "docs/project/KNOWN_ISSUES.md").write_text(
            (self.repo / "docs/project/KNOWN_ISSUES.md").read_text() + "\nmerge note\n")
        _git(self.repo, "add", "docs/project/KNOWN_ISSUES.md")
        _git(self.repo, "commit", "-qm", "side")
        _git(self.repo, "checkout", "-q", "main" if _git(self.repo, "branch", "--show-current").stdout.strip() == "" else "-")
        _git(self.repo, "merge", "--no-ff", "--no-edit", "side")
        self.assertEqual(self._run_bundle().returncode, 0)

    def test_failed_check_exits_1(self):
        (self.repo / "tests/test_fail_probe.py").write_text(
            "import unittest\nclass F(unittest.TestCase):\n    def test_boom(self): self.fail('boom')\n"
        )
        _git(self.repo, "add", "tests/test_fail_probe.py")
        _git(self.repo, "commit", "-qm", "failing test")
        done = self._run_finish("--check", "tests.test_fail_probe")
        self.assertEqual(done.returncode, 1, done.stdout + done.stderr)
        data = json.loads(done.stdout)
        self.assertEqual(data["status"], "FAIL")

    def test_interrupted_partial_dir_does_not_corrupt_bundle(self):
        partial = self.out / ".partial-stale"
        partial.mkdir(parents=True)
        (partial / "incomplete.zip").write_bytes(b"corrupt")
        r = self._run_bundle()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self._run_bundle("--check").returncode, 0)

    def test_missing_launcher_rejected(self):
        (self.repo / "librarian.sh").unlink()
        _git(self.repo, "add", "-A")
        _git(self.repo, "commit", "-qm", "drop launcher")
        r = self._run_bundle()
        self.assertNotEqual(r.returncode, 0)


if __name__ == "__main__":
    unittest.main()
