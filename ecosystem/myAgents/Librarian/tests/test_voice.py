"""Unit tests for voice_logic (nexus.voice.v1)."""

from __future__ import annotations

import unittest

from librarian.voice import CONTRACT, build_snapshot, verify_return


def _sample_snapshot() -> dict:
    facts = [
        {
            "ref": "F1",
            "text": "Phase 1 budget is 1,200 USD as approved.",
            "unit": "USD",
            "conditions": ["excludes travel"],
            "date": "2026-12-01",
            "sources": ["budget-sheet-v3"],
        },
        {
            "ref": "F2",
            "text": "Target latency is 45 ms at p95.",
            "unit": "ms",
            "conditions": ["single-region only"],
            "date": "2026-12-10",
            "sources": ["bench-run-7"],
        },
    ]
    return build_snapshot(
        draft_id="draft-001",
        project_id="proj-alpha",
        revision=3,
        policy_epoch=2,
        audience="internal-eng",
        as_of="2026-12-23",
        facts=facts,
        gaps=["Q2 staffing not finalized"],
    )


class TestVoiceLogic(unittest.TestCase):
    def test_valid_round_trip(self) -> None:
        snap = _sample_snapshot()
        self.assertEqual(snap["contract"], CONTRACT)
        self.assertEqual(snap["status"], "snapshot-only")
        self.assertIn("F1", snap["claim_digests"])
        self.assertIn("F2", snap["claim_digests"])
        self.assertEqual(len(snap["snapshot_digest"]), 64)

        # Deterministic digest on identical inputs.
        self.assertEqual(snap["snapshot_digest"], _sample_snapshot()["snapshot_digest"])

        draft_return = {
            "draft_id": snap["draft_id"],
            "snapshot_digest": snap["snapshot_digest"],
            "text": "Budget is 1200 USD and latency is 45 ms.",
            "claims": [
                {"span": "Budget is 1200 USD (excludes travel).", "refs": ["F1"]},
                {"span": "Target latency is 45 ms at p95.", "refs": ["F2"]},
            ],
            "unsupported": [],
        }
        result = verify_return(snap, draft_return)
        self.assertTrue(result["accepted"])
        self.assertEqual(result["issues"], [])
        self.assertEqual(result["draft_id"], "draft-001")
        self.assertEqual(result["snapshot_digest"], snap["snapshot_digest"])

    def test_wrong_draft_id(self) -> None:
        snap = _sample_snapshot()
        draft_return = {
            "draft_id": "draft-999",
            "snapshot_digest": snap["snapshot_digest"],
            "text": "Budget is 1,200 USD.",
            "claims": [{"span": "Budget is 1,200 USD.", "refs": ["F1"]}],
            "unsupported": [],
        }
        result = verify_return(snap, draft_return)
        self.assertFalse(result["accepted"])
        self.assertIn("draft_id_mismatch", [i["code"] for i in result["issues"]])

    def test_stale_snapshot_digest(self) -> None:
        snap = _sample_snapshot()
        draft_return = {
            "draft_id": snap["draft_id"],
            "snapshot_digest": "0" * 64,
            "text": "Budget is 1,200 USD.",
            "claims": [{"span": "Budget is 1,200 USD.", "refs": ["F1"]}],
            "unsupported": [],
        }
        result = verify_return(snap, draft_return)
        self.assertFalse(result["accepted"])
        self.assertIn("snapshot_digest_mismatch", [i["code"] for i in result["issues"]])

    def test_unknown_ref(self) -> None:
        snap = _sample_snapshot()
        draft_return = {
            "draft_id": snap["draft_id"],
            "snapshot_digest": snap["snapshot_digest"],
            "text": "Headcount is 12.",
            "claims": [{"span": "Headcount is 12.", "refs": ["F99"]}],
            "unsupported": [],
        }
        result = verify_return(snap, draft_return)
        self.assertFalse(result["accepted"])
        self.assertIn("unknown_ref", [i["code"] for i in result["issues"]])

    def test_invented_number_in_claim_span(self) -> None:
        snap = _sample_snapshot()
        draft_return = {
            "draft_id": snap["draft_id"],
            "snapshot_digest": snap["snapshot_digest"],
            "text": "Budget is 1,500 USD.",
            "claims": [{"span": "Budget is 1,500 USD.", "refs": ["F1"]}],
            "unsupported": [],
        }
        result = verify_return(snap, draft_return)
        self.assertFalse(result["accepted"])
        codes = [i["code"] for i in result["issues"]]
        self.assertIn("numeric_mismatch", codes)
        mismatch = next(i for i in result["issues"] if i["code"] == "numeric_mismatch")
        self.assertEqual(mismatch["token"], "1500")

    def test_dropped_caveat_missing_ref(self) -> None:
        snap = _sample_snapshot()
        draft_return = {
            "draft_id": snap["draft_id"],
            "snapshot_digest": snap["snapshot_digest"],
            "text": "Budget is uncapped.",
            "claims": [{"span": "Budget is uncapped.", "refs": []}],
            "unsupported": [],
        }
        result = verify_return(snap, draft_return)
        self.assertFalse(result["accepted"])
        self.assertIn("missing_ref", [i["code"] for i in result["issues"]])


if __name__ == "__main__":
    unittest.main()
