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
ENV = {k: v for k, v in os.environ.items() if k != "NEXUS_WHEELHOUSE" and not k.startswith("GIT_")}


class ReleaseKit(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory(prefix="nexus release test ")
        cls.addClassCleanup(temp.cleanup)
        cls.temp = Path(temp.name).resolve()
        cls.repo = cls.temp / "repo"
        shutil.copytree(ROOT, cls.repo, ignore=shutil.ignore_patterns(".git", ".venv", "__pycache__"))
        cls.git("init", "-q")
        cls.commit()
        cls.builds = [cls.build() for _ in range(2)]

    @classmethod
    def git(cls, *args):
        subprocess.run(["git", "-C", cls.repo, "-c", "user.name=t", "-c", "user.email=t@example.invalid",
                        "-c", "commit.gpgsign=false", "-c", "core.hooksPath=/dev/null", *args],
                       check=True, env=ENV, capture_output=True)

    @classmethod
    def commit(cls):
        cls.git("add", "-A")
        cls.git("commit", "-qm", "test")

    @classmethod
    def release(cls):
        return subprocess.run([sys.executable, "-IB", cls.repo / "scripts/finish_change.py", "--release",
                               "--out", cls.temp / "out"], env=ENV, capture_output=True, text=True)

    @classmethod
    def build(cls):
        done = cls.release()
        assert done.returncode == 3, done.stdout + done.stderr
        return Path(json.loads(done.stdout)["out"])

    def tool(self, *args):
        return subprocess.run([sys.executable, "-IB", self.repo / "scripts/release_kit.py", *args],
                              env=ENV, capture_output=True, text=True)

    def test_deterministic_and_not_overwritten(self):
        first, second = self.builds
        self.assertNotEqual(first, second)
        zips = sorted(p.name for p in first.glob("*.zip"))
        self.assertEqual(len(zips), 2)
        for name in zips:
            self.assertEqual((first / name).read_bytes(), (second / name).read_bytes())
        before = {p.name: p.read_bytes() for p in first.iterdir()}
        self.build()
        self.assertEqual(before, {p.name: p.read_bytes() for p in first.iterdir()})

    def test_blocked_and_unverified(self):
        manifest = json.loads((self.builds[0] / "RELEASE_MANIFEST.json").read_text())
        self.assertEqual((manifest["status"], manifest["verification"]), ("BLOCKED", "UNVERIFIED"))
        self.assertEqual(self.tool("verify", self.builds[0]).returncode, 0)

    def test_one_byte_damage(self):
        for index, pattern in enumerate(("*Runtime*", "*Review*", "RELEASE_MANIFEST.json")):
            copy = self.temp / f"damaged {index}"
            shutil.copytree(self.builds[0], copy)
            target, = copy.glob(pattern)
            raw = bytearray(target.read_bytes())
            raw[len(raw) // 2] ^= 1
            target.write_bytes(raw)
            self.assertNotEqual(self.tool("verify", copy).returncode, 0, pattern)

    def test_runtime_imports_from_path_with_spaces(self):
        runtime, = self.builds[0].glob("*Runtime*")
        where = self.temp / "a path with spaces"
        with zipfile.ZipFile(runtime) as z:
            names = z.namelist()
            z.extractall(where)
        kit = where / "nexus-librarian"
        self.assertFalse([n for n in names if n.split("/")[1] in ("tests", "handoff", "repair_checks")])
        for sql in (ROOT / "librarian/migrations").glob("*.sql"):
            self.assertTrue((kit / "librarian/migrations" / sql.name).is_file())
        code = "import sys; sys.path.insert(0, sys.argv[1]); import librarian; print(librarian.__file__)"
        done = subprocess.run([sys.executable, "-IB", "-c", code, kit], capture_output=True, text=True)
        self.assertEqual(done.stdout.strip(), str(kit / "librarian/__init__.py"), done.stderr)
        done = subprocess.run([sys.executable, "-IB", kit / "scripts/release_kit.py", "verify-runtime", kit],
                              capture_output=True, text=True)
        self.assertEqual(done.returncode, 0, done.stderr)

    def test_review_kit_ledger_and_missing_prerequisite(self):
        review, = self.builds[0].glob("*Review*")
        where = self.temp / "review kit"
        with zipfile.ZipFile(review) as z:
            z.extractall(where)
        kit = where / "nexus-review-kit"
        ledger = json.loads((kit / "GATE_LEDGER.json").read_text())
        self.assertEqual(sorted(ledger["external"]), ["E01", "E02", "E03"])
        rows = [*ledger["technical"].values(), *ledger["external"].values()]
        self.assertEqual({r["state"] for r in rows}, {"TODO"})
        done = subprocess.run(["sh", kit / "run_checks.sh"], env=ENV, capture_output=True, text=True)
        self.assertEqual(done.returncode, 3, done.stdout + done.stderr)
        self.assertIn("NEXUS_WHEELHOUSE", done.stdout)

    def test_unknown_tracked_path_fails(self):
        (self.repo / "mystery").mkdir()
        (self.repo / "mystery/new.md").write_text("x\n")
        self.commit()
        try:
            done = self.release()
            self.assertEqual(done.returncode, 1)
            self.assertIn("Unclassified", done.stderr)
        finally:
            self.git("reset", "-q", "--hard", "HEAD~1")


if __name__ == "__main__":
    unittest.main()
