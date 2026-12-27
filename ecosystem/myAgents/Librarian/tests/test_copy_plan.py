"""Unit tests for path_safety.py."""

from __future__ import annotations

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from librarian.copy_plan import (
    APFS_SF_DATALESS,
    comparison_key,
    detect_collisions,
    detect_prefix_conflicts,
    plan_two_step_renames,
)


class TestPathSafety(unittest.TestCase):
    def test_dataless_constant(self) -> None:
        self.assertEqual(APFS_SF_DATALESS, 0x40000000)

    def test_comparison_key_nfc_nfd_and_casefold(self) -> None:
        nfd = "cafe\u0301.txt"
        nfc = "caf\u00e9.txt"
        self.assertEqual(comparison_key(nfd), comparison_key(nfc))
        self.assertEqual(comparison_key("Docs\\README.MD"), comparison_key("docs/readme.md"))
        self.assertEqual(comparison_key("a/./b//c.txt"), "a/b/c.txt")

    def test_comparison_key_rejects_invalid_paths(self) -> None:
        invalid_paths = [
            "",
            ".",
            "/etc/passwd",
            "\\windows\\system32",
            "../secret",
            "a/../../b",
            "a/../b",
            "foo\x00bar.txt",
        ]
        for bad in invalid_paths:
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    comparison_key(bad)

    def test_detect_collisions_nfc_nfd_and_case(self) -> None:
        paths = [
            "cafe\u0301.txt",
            "caf\u00e9.txt",
            "Readme.md",
            "README.MD",
            "unique.txt",
        ]
        collisions = detect_collisions(paths)
        self.assertEqual(len(collisions), 2)
        self.assertEqual(collisions["caf\u00e9.txt"], ["cafe\u0301.txt", "caf\u00e9.txt"])
        self.assertEqual(collisions["readme.md"], ["Readme.md", "README.MD"])

    def test_detect_prefix_conflicts(self) -> None:
        paths = ["docs", "Docs/guide.md", "notes/a", "notes/a/b/c.txt", "clean.txt"]
        conflicts = detect_prefix_conflicts(paths)
        self.assertEqual(
            conflicts,
            [("docs", "Docs/guide.md"), ("notes/a", "notes/a/b/c.txt")],
        )

    def test_plan_two_step_renames_case_only(self) -> None:
        plan = plan_two_step_renames([("a.txt", "A.txt")])
        self.assertEqual(len(plan), 1)
        item = plan[0]
        self.assertTrue(item["two_step"])
        self.assertEqual(item["reason"], "case_or_normalization_self_rename")
        self.assertTrue(item["temp"].startswith(".nexus-tmp-0-"))
        self.assertEqual(len(item["steps"]), 2)
        self.assertEqual(item["steps"][0], {"src": "a.txt", "dst": item["temp"], "phase": 1})
        self.assertEqual(item["steps"][1], {"src": item["temp"], "dst": "A.txt", "phase": 2})

    def test_plan_two_step_renames_nfc_nfd(self) -> None:
        plan = plan_two_step_renames([("cafe\u0301.txt", "caf\u00e9.txt")])
        self.assertTrue(plan[0]["two_step"])
        self.assertEqual(plan[0]["reason"], "case_or_normalization_self_rename")

    def test_plan_two_step_renames_swap_and_direct(self) -> None:
        moves = [
            ("a.txt", "b.txt"),
            ("b.txt", "a.txt"),
            ("sub/c.txt", "sub/d.txt"),
        ]
        plan = plan_two_step_renames(moves)
        self.assertEqual(len(plan), 3)
        self.assertTrue(plan[0]["two_step"])
        self.assertEqual(plan[0]["reason"], "collision_or_cycle")
        self.assertTrue(plan[1]["two_step"])
        self.assertEqual(plan[1]["reason"], "collision_or_cycle")
        self.assertFalse(plan[2]["two_step"])
        self.assertEqual(plan[2]["reason"], "direct")
        self.assertIsNone(plan[2]["temp"])
        self.assertEqual(plan[2]["steps"], [{"src": "sub/c.txt", "dst": "sub/d.txt", "phase": 1}])

        # Determinism check
        self.assertEqual(plan, plan_two_step_renames(moves))


if __name__ == "__main__":
    unittest.main()
