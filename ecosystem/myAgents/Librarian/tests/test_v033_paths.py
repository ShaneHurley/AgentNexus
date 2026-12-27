"""Path layout and partition checks for Nexus Librarian 0.3.3."""
import os
from pathlib import Path
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import bundle_change  # noqa: E402
import release_kit  # noqa: E402


EXPECTED_ROOT_FILES = {".gitignore", "README.md", "agents", "check-agents.sh", "librarian.sh", "pyproject.toml", "requirements.lock", "run-agentnexus-audit.sh", "run-nexus-system-review.sh"}
EXPECTED_ROOT_DIRS = {"checks", "components", "docs", "engine", "examples", "librarian", "native", "oversight", "registry", "review", "scripts", "tests"}


class PathLayout033(unittest.TestCase):
    def test_exact_five_root_files_and_six_folders(self):
        # Compare shipped paths. Local installations create build, egg-info and venv files.
        if (ROOT/".git").exists():
            paths = subprocess.check_output(["git", "ls-files", "-z"], cwd=ROOT).decode().split("\0")
            files = {p for p in paths if p and "/" not in p}
            dirs = {p.split("/")[0] for p in paths if "/" in p}
        else:
            files = {p.name for p in ROOT.iterdir() if p.is_file() or p.is_symlink()}
            dirs = {p.name for p in ROOT.iterdir() if p.is_dir()}
        self.assertEqual(files, EXPECTED_ROOT_FILES)
        self.assertEqual(dirs, EXPECTED_ROOT_DIRS)

    def test_docs_and_review_subfolders_present(self):
        for rel in (
            "docs/README.md",
            "docs/guides/ORGANIZATION.md",
            "docs/project/BUILD_STATUS.md",
            "docs/project/DECISIONS.md",
            "docs/project/KNOWN_ISSUES.md",
            "docs/project/NEXT_STEPS.md",
            "docs/releases",
            "docs/migrations",
            "review/handoff/acceptance.py",
            "review/reports",
            "review/baseline/SHA256SUMS",
            "tests/regression/heldout.json",
        ):
            self.assertTrue((ROOT / rel).exists(), rel)

    def test_launcher_executable_and_lock_present(self):
        launcher = ROOT / "librarian.sh"
        self.assertTrue(launcher.is_file())
        self.assertTrue(os.access(launcher, os.X_OK))
        self.assertTrue((ROOT / "requirements.lock").is_file())

    def test_runtime_excludes_review_and_review_only_docs(self):
        self.assertFalse(release_kit.in_runtime("docs/project/BUILD_STATUS.md", set()))
        self.assertFalse(release_kit.in_runtime("docs/project/NEXT_STEPS.md", set()))
        self.assertFalse(release_kit.in_runtime("review/handoff/acceptance.py", set()))
        self.assertFalse(release_kit.in_runtime("review/baseline/SHA256SUMS", set()))
        self.assertFalse(release_kit.in_runtime("tests/regression/heldout.json", set()))
        self.assertTrue(release_kit.in_runtime("docs/project/DECISIONS.md", set()))
        self.assertTrue(release_kit.in_runtime("docs/project/KNOWN_ISSUES.md", set()))
        self.assertTrue(release_kit.in_runtime("docs/README.md", set()))

    def test_unknown_root_or_folder_rejected(self):
        with self.assertRaises(ValueError):
            release_kit.in_runtime("BUILD_STATUS.md", set())
        with self.assertRaises(ValueError):
            release_kit.in_runtime("extra/file.md", set())
        with self.assertRaises(ValueError):
            bundle_change.check_name("extra/file.md", set())

    def test_regression_inner_sha256sums_intact(self):
        import hashlib
        for folder in (ROOT / "tests/regression", ROOT / "tests/regression/round8"):
            sums = (folder / "SHA256SUMS").read_text(encoding="utf-8").splitlines()
            for line in sums:
                if not line.strip():
                    continue
                exp, name = line.split(maxsplit=1)
                got = hashlib.sha256((folder / name).read_bytes()).hexdigest()
                self.assertEqual(got, exp, f"Mismatch {folder / name}")

    def test_verify_release_uses_new_paths_only(self):
        txt = (ROOT / "scripts/verify_release.py").read_text(encoding="utf-8")
        self.assertIn("review/handoff/acceptance.py", txt)
        self.assertIn("tests/regression/", txt)
        for line in txt.splitlines():
            stripped = line.strip()
            if stripped.startswith("#"):
                continue
            self.assertNotIn('"handoff/', stripped)
            self.assertNotIn('"repair_checks/', stripped)

    def test_old_top_dirs_removed(self):
        for old in ("handoff", "repair_checks", "reports"):
            self.assertFalse((ROOT / old).exists(), old)


if __name__ == "__main__":
    unittest.main()
