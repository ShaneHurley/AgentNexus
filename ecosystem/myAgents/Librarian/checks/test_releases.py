"""Disposable fixtures for the local release lookup."""
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from registry.releases import resolve


class Releases(unittest.TestCase):
    def setUp(self):
        work = TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)
        self.cfg = dict(releases=work.name, package="demo", files={"guide": "guide.md"})
        self.setup_release("1.9.1")

    def setup_release(self, version, text="Hello", metadata=None):
        folder = self.root / ("v" + version)
        folder.mkdir(exist_ok=True)
        payloads = {"pyproject.toml": f'[project]\nname="demo"\nversion="{metadata or version}"\n'}
        if text is not None:
            payloads["guide.md"] = text
        lines = []
        for path, body in payloads.items():
            (folder / path).write_bytes(body.encode())
            lines.append(f"{sha256(body.encode()).hexdigest()}  {path}\n")
        (folder / "RELEASE_MANIFEST.sha256").write_text("".join(lines))
        return folder

    def test_numeric_stable_only(self):
        for v in ("1.10.0", "2.0.0-rc.1", "3.0.0-dev.2", "4.0.0.rollback-old", "1.9.2"):
            self.setup_release(v)
        self.assertEqual(resolve("Demo", self.cfg)[0]["release"], "v1.10.0")

    def test_same_job_uses_same_content(self):
        old = resolve("Demo", self.cfg)[0]
        self.setup_release("1.10.0", "Updated")
        self.assertEqual(resolve("Demo", self.cfg)[1]["guide"], b"Updated")
        self.assertEqual(resolve("Demo", self.cfg, old)[1]["guide"], b"Hello")

    def test_replaced_under_same_version(self):
        old = resolve("Demo", self.cfg)[0]
        self.setup_release("1.9.1", "Republished")
        with self.assertRaisesRegex(ValueError, "changed since lock"):
            resolve("Demo", self.cfg, old)

    def test_missing_version_does_not_upgrade(self):
        old = resolve("Demo", self.cfg)[0]
        self.setup_release("2.0.0")
        with self.assertRaisesRegex(ValueError, "release missing"):
            resolve("Demo", self.cfg, dict(old, release="v1.8.0"))

    def test_damaged_newest_does_not_silently_downgrade(self):
        (self.setup_release("2.0.0") / "guide.md").write_bytes(b"Edited")
        with self.assertRaisesRegex(ValueError, "Changed file"):
            resolve("Demo", self.cfg)

    def test_missing_skill(self):
        self.setup_release("2.0.0", None)
        with self.assertRaisesRegex(ValueError, "Required files missing"):
            resolve("Demo", self.cfg)

    def test_approved_release_is_checked_even_with_a_self_consistent_manifest(self):
        pin, _ = resolve("Demo", self.cfg)
        self.setup_release("1.10.0", "New")
        latest, _ = resolve("Demo", self.cfg)
        policy = self.cfg["approved"] = {pin["release"]: pin["manifest_sha256"]}
        self.assertEqual(resolve("Demo", self.cfg)[0], pin)
        with self.assertRaisesRegex(ValueError, "missing"):
            resolve("Demo", self.cfg, latest)
        policy[latest["release"]] = latest["manifest_sha256"]
        self.assertEqual(resolve("Demo", self.cfg)[0], latest)
        self.setup_release("1.10.0", "Different")
        with self.assertRaisesRegex(ValueError, "differs from approved"):
            resolve("Demo", self.cfg)
        self.assertEqual(resolve("Demo", self.cfg, pin)[0], pin)

    def test_mismatched_metadata(self):
        self.setup_release("2.0.0", metadata="1.9.1")
        with self.assertRaisesRegex(ValueError, "metadata disagrees"):
            resolve("Demo", self.cfg)


if __name__ == "__main__":
    unittest.main()


class AgentRepository(unittest.TestCase):
    def test_checkout_is_independent_of_latest_tag(self):
        import subprocess
        from registry.releases import repository
        with TemporaryDirectory() as temp:
            root = Path(temp)
            def git(*args):
                subprocess.run(["git", "-C", temp, "-c", "user.name=Test",
                                "-c", "user.email=test@localhost", *args], check=True)
            git("init", "-q")
            git("commit", "--allow-empty", "-qm", "Test fixture")
            self.assertIsNone(repository("agent", root)["release"])
            for tag in ["v1.9.0", "v1.10.0", "v2.0.0-rc", "tool-v2.0.0"]:
                git("tag", tag)
            self.assertEqual(repository("agent", root)["release"], "v1.10.0")
            self.assertEqual(repository("agent", root, "tool-")["release"], "tool-v2.0.0")
            self.assertTrue(repository("agent", root)["matches_release"])
            (root / "edit").write_text("keep")
            self.assertFalse(repository("agent", root)["matches_release"])
            self.assertEqual((root / "edit").read_text(), "keep")
            (root / "child").mkdir()
            with self.assertRaises(ValueError):
                repository("agent", root / "child")
