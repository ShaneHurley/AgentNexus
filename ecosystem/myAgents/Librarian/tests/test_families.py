"""Unit tests for families_logic.py."""

from __future__ import annotations

import unittest

from librarian.families import project_revision_digest, score_family_candidates


class TestProjectRevisionDigest(unittest.TestCase):
    def _entry(
        self,
        path: str,
        kind: str = "file",
        mode: str = "0644",
        sha256: str = "a" * 64,
        boundary_version: str = "1",
    ) -> dict:
        return {
            "path": path,
            "kind": kind,
            "mode": mode,
            "sha256": sha256,
            "boundary_version": boundary_version,
        }

    def test_deterministic_regardless_of_input_order(self) -> None:
        e1 = self._entry("src/app.py", sha256="1" * 64)
        e2 = self._entry("README.md", sha256="2" * 64)
        e3 = self._entry("src/util.py", sha256="3" * 64)

        d1 = project_revision_digest([e1, e2, e3])
        d2 = project_revision_digest([e3, e1, e2])
        d3 = project_revision_digest([e2, e3, e1])

        self.assertEqual(d1, d2)
        self.assertEqual(d2, d3)
        self.assertEqual(len(d1), 64)

    def test_empty_entries_digest(self) -> None:
        digest = project_revision_digest([])
        self.assertEqual(len(digest), 64)
        self.assertEqual(digest, project_revision_digest([]))

    def test_rejects_duplicate_paths(self) -> None:
        with self.assertRaises(ValueError):
            project_revision_digest([self._entry("src/a.py"), self._entry("src/a.py")])

    def test_rejects_missing_keys(self) -> None:
        bad = {"path": "src/a.py", "kind": "file"}
        with self.assertRaises(ValueError):
            project_revision_digest([bad])

    def test_rejects_absolute_path(self) -> None:
        with self.assertRaises(ValueError):
            project_revision_digest([self._entry("/etc/passwd")])
        with self.assertRaises(ValueError):
            project_revision_digest([self._entry("\\windows\\system32")])

    def test_rejects_parent_traversal(self) -> None:
        with self.assertRaises(ValueError):
            project_revision_digest([self._entry("../secret.txt")])
        with self.assertRaises(ValueError):
            project_revision_digest([self._entry("src/../secret.txt")])
        with self.assertRaises(ValueError):
            project_revision_digest([self._entry("src/..")])


class TestScoreFamilyCandidates(unittest.TestCase):
    def _candidate(
        self,
        member_id: str,
        *,
        root_ref: str | None = None,
        manifest_id: str = "m1",
        build_receipt_match: bool = False,
        ancestry_match: bool = False,
        launch_path_match: bool = False,
        shared_structure_ratio: int = 0,
        filename_version: str = "1.0.0",
    ) -> dict:
        return {
            "member_id": member_id,
            "root_ref": root_ref or f"ref/{member_id}",
            "manifest_id": manifest_id,
            "build_receipt_match": build_receipt_match,
            "ancestry_match": ancestry_match,
            "launch_path_match": launch_path_match,
            "shared_structure_ratio": shared_structure_ratio,
            "filename_version": filename_version,
        }

    def test_empty_candidates(self) -> None:
        self.assertEqual(score_family_candidates([]), [])

    def test_single_candidate(self) -> None:
        result = score_family_candidates(
            [
                self._candidate(
                    "v1",
                    build_receipt_match=True,
                    shared_structure_ratio=50,
                )
            ]
        )
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["member_id"], "v1")
        self.assertEqual(result[0]["score"], 50)
        self.assertFalse(result[0]["ambiguous"])
        self.assertFalse(result[0]["is_active"])

    def test_v2_approved_build_beats_v3_unbuilt_proposal(self) -> None:
        v2 = self._candidate(
            "v2",
            build_receipt_match=True,
            ancestry_match=True,
            launch_path_match=False,
            shared_structure_ratio=80,
            filename_version="2.0.0",
        )
        v3 = self._candidate(
            "v3",
            build_receipt_match=False,
            ancestry_match=True,
            launch_path_match=False,
            shared_structure_ratio=100,
            filename_version="3.0.0",
        )
        result = score_family_candidates([v3, v2])
        self.assertEqual(result[0]["member_id"], "v2")
        self.assertEqual(result[0]["score"], 40 + 25 + 16)
        self.assertEqual(result[1]["member_id"], "v3")
        self.assertEqual(result[1]["score"], 25 + 20)
        self.assertFalse(result[0]["ambiguous"])

    def test_tie_produces_ambiguous_true_without_active(self) -> None:
        c1 = self._candidate("a", ancestry_match=True, launch_path_match=True, shared_structure_ratio=50)
        c2 = self._candidate("b", ancestry_match=True, launch_path_match=True, shared_structure_ratio=50)
        c3 = self._candidate("c", ancestry_match=True, shared_structure_ratio=0)

        result = score_family_candidates([c2, c3, c1])
        self.assertEqual([r["member_id"] for r in result], ["a", "b", "c"])
        self.assertTrue(result[0]["ambiguous"])
        self.assertTrue(result[1]["ambiguous"])
        self.assertFalse(result[2]["ambiguous"])

    def test_active_selection_clears_ambiguity(self) -> None:
        c1 = self._candidate("a", ancestry_match=True, shared_structure_ratio=50)
        c2 = self._candidate("b", ancestry_match=True, shared_structure_ratio=50)

        result = score_family_candidates([c1, c2], active_id="b")
        self.assertEqual(result[0]["member_id"], "b")
        self.assertTrue(result[0]["is_active"])
        self.assertFalse(result[0]["ambiguous"])
        self.assertFalse(result[1]["ambiguous"])

    def test_multiple_candidates_max_weights(self) -> None:
        c = self._candidate(
            "full",
            build_receipt_match=True,
            ancestry_match=True,
            launch_path_match=True,
            shared_structure_ratio=100,
        )
        result = score_family_candidates([c])
        self.assertEqual(result[0]["score"], 105)

    def test_invalid_structure_ratio_rejected(self) -> None:
        with self.assertRaises(ValueError):
            score_family_candidates([self._candidate("bad", shared_structure_ratio=101)])
        with self.assertRaises(ValueError):
            score_family_candidates([self._candidate("bad", shared_structure_ratio=-1)])


if __name__ == "__main__":
    unittest.main()
