"""Native move and crash recovery checks. Production transports are never used."""
from dataclasses import replace
import errno
import hashlib
import os
from pathlib import Path
import platform
import subprocess
import sys
from tempfile import TemporaryDirectory
import time
import unittest
from unittest.mock import patch

from librarian.api import Librarian
from librarian.moves import ExclusiveRename, execute
from librarian.recovery import recover
from tests.fixture_operator import authorize
from tests.test_catalog import FixtureTest, KIT


class MoveTests(FixtureTest):
    @classmethod
    def setUpClass(cls):
        if platform.system() != "Darwin":
            raise unittest.SkipTest("Native exclusive rename is verified with the macOS SDK")
        cls.build = TemporaryDirectory(prefix="nexus-native-")
        cls.addClassCleanup(cls.build.cleanup)
        cls.native = Path(cls.build.name).resolve() / "exclusive.dylib"
        subprocess.run(["cc", "-dynamiclib", "-Wall", "-Wextra", "-o", cls.native,
                        KIT / "native/exclusive_rename.c"], capture_output=True, check=True)

    def setUp(self):
        super().setUp()
        # These tests exercise the dormant move engine directly; the release gate that keeps it
        # disabled is asserted separately in test_v031_jobs_moves_plans.
        from unittest.mock import patch
        for target in ("librarian.moves.assert_filing_disabled", "librarian.recovery.assert_filing_disabled"):
            patcher = patch(target, lambda ws: None)
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_T11_collision_expired_approval_changed_bytes_and_parents(self):
        librarian = self.open()
        librarian.scan(True)
        plan = librarian.organize("docs/inbox")
        native = ExclusiveRename(self.native)
        pid = plan["plan_id"]
        self.error("DENIED", execute, librarian.ws, pid, native, None)
        self.error("DENIED", execute, librarian.ws, pid, native,
                   lambda report: replace(authorize(report), expiry=time.time() - 1))
        target = self.file("docs/inbox/retry-handbook.md", "occupied")
        self.error("CONFLICT", execute, librarian.ws, pid, native, authorize)
        self.assertEqual(target.read_text(), "occupied")
        target.unlink()
        source = self.root / "docs/inbox/untitled.md"
        original = source.read_bytes()
        source.write_text("changed")
        self.error("CONFLICT", execute, librarian.ws, pid, native, authorize)
        source.write_bytes(original)
        inbox = source.parent
        inbox.rename(inbox.with_name("displaced"))
        inbox.mkdir()
        source.write_bytes(original)
        self.error("CONFLICT", execute, librarian.ws, pid, native, authorize)
        with patch.object(native, "probe", return_value=-1):
            self.error("UNAVAILABLE", execute, librarian.ws, pid, native, authorize)
        result = subprocess.run([sys.executable, "-m", "librarian", "apply", pid,
                                 "--workspace", "demo", "--json"], capture_output=True, cwd=KIT)
        self.assertEqual(result.returncode, 3)

    def test_T12_crash_and_rollback_matrix(self):
        original_home, original_root = self.home, self.root
        boundaries = ("before-intent", "after-intent", "after-rename", "after-verification",
                      "after-journal-commit", "before-catalog-publication")
        for direction in ("apply", "rollback"):
            for boundary in boundaries:
                with self.subTest(direction=direction, boundary=boundary):
                    case = self.base / f"{direction}-{boundary}"
                    self.root, self.home = case / "source", case / "state"
                    self.root.mkdir(parents=True)
                    with patch.dict(os.environ, {"LIBRARIAN_HOME": str(self.home)}):
                        expected = {}
                        for index, name in enumerate(("untitled", "new", "document")):
                            path = self.file(f"docs/inbox/{name}.md", f"# Aurora {index}\nunique{index}\n")
                            expected[hashlib.sha256(path.read_bytes()).hexdigest()] = 1
                        side = self.file("docs/inbox/sentinel.md", "untouched")
                        librarian = self.open()
                        librarian.scan(True)
                        source_ids = {item["sha256"]: item["document_id"]
                                      for item in librarian.search("aurora")["hits"]}
                        plan = librarian.organize("docs/inbox")
                        pid = plan["plan_id"]
                        self.assertEqual(len(plan["moves"]), 3)
                        native = ExclusiveRename(self.native)
                        if direction == "rollback":
                            self.assertEqual(execute(librarian.ws, pid, native, authorize)["state"], "committed")
                        process = subprocess.run([sys.executable, "-m", "tests.fixture_operator",
                                                  pid, self.native, direction, boundary], cwd=KIT,
                                                 capture_output=True, timeout=25)
                        self.assertEqual(process.returncode, 91, process.stderr.decode())
                        self.error("STALE", librarian.search, "aurora")
                        result = recover(librarian.ws, pid)
                        self.assertIn(result["state"], {"reconciled_partial", "committed",
                                                        "rolled_back", "rollback_pending"})
                        self.assertEqual(recover(librarian.ws, pid)["state"], result["state"])
                        if result["state"] in ("reconciled_partial", "committed", "rollback_pending"):
                            self.assertEqual(execute(librarian.ws, pid, native, authorize, "rollback")["state"],
                                             "rolled_back")
                        actual = {}
                        for file in side.parent.glob("*.md"):
                            if file != side:
                                sha = hashlib.sha256(file.read_bytes()).hexdigest()
                                actual[sha] = actual.get(sha, 0) + 1
                        self.assertEqual(actual, expected)
                        self.assertEqual(side.read_text(), "untouched")
                        self.assertEqual(source_ids, {item["sha256"]: item["document_id"]
                                                      for item in librarian.search("aurora")["hits"]})
        self.root, self.home = original_root, original_home

    def test_P11_competing_destination_after_intent_never_overwritten(self):
        librarian = self.open()
        librarian.scan(True)
        plan = librarian.organize("docs/inbox")
        move = plan["moves"][0]

        def competing_writer(point, sequence):
            if point == "after-intent":
                self.file(move["dst"], "competing file")
        with self.assertRaises(OSError) as error:
            execute(librarian.ws, plan["plan_id"], ExclusiveRename(self.native), authorize,
                    crash=competing_writer)
        self.assertEqual(error.exception.errno, errno.EEXIST)
        self.assertTrue((self.root / move["src"]).exists())
        self.assertEqual((self.root / move["dst"]).read_text(), "competing file")
        self.assertEqual(recover(librarian.ws, plan["plan_id"])["state"], "needs_recovery")
