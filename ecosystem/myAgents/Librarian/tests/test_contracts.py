"""Unit tests for pure contract records and strict JSON helpers."""

from __future__ import annotations

from dataclasses import FrozenInstanceError
import importlib.util
from pathlib import Path
import sys
import unittest

from librarian import contracts


def _sample_records() -> list[object]:
    span = contracts.SpanV1(
        project_key="proj-1",
        doc_id="doc-1",
        revision_id="rev-1",
        file_sha256="a" * 64,
        start_byte=0,
        end_byte=42,
        span_sha256="b" * 64,
        anchor="heading-1",
        evidence_type="quote",
        observed_at="2026-12-23T00:00:00Z",
    )
    return [
        contracts.ScopeV1(
            subject_id="sub-1",
            issuer="iss-1",
            installation="inst-1",
            project_key="proj-1",
            purpose="audit",
            actions=["read"],
            allowed_paths=["/docs"],
            collections=["main"],
            grant_ids=["g-1"],
            policy_epoch=1,
            restriction_seq=2,
            task_id="task-1",
            head="h-1",
            expires_at="2027-01-01T00:00:00Z",
            max_bytes=1024,
            max_calls=10,
        ),
        span,
        contracts.BriefV1(
            project_key="proj-1",
            member="contracts",
            project_revision="rev-1",
            policy_epoch=1,
            task_id="task-1",
            head="h-1",
            decision="approve",
            rationale="looks good",
            changes=["c1"],
            attempts=["a1"],
            blockers=[],
            disputes=[],
            next_or_gap="none",
            citations=["doc-1#0-42"],
            coverage={"checked": 1, "total": 1},
            omitted=[],
        ),
        contracts.MethodV1(
            id="m-1",
            version="1.0",
            problem="p",
            approach="a",
            requires=["r1"],
            counterexample="none",
            cost={"tokens": 100},
            test="unit",
            aliases=["method1"],
            status="active",
        ),
        contracts.ClaimV1(
            id="cl-1",
            document_span=span.to_dict(),
            support={"kind": "direct"},
            predicate="equals",
            expected="42",
            unit="count",
            conditions={"env": "prod"},
            measured_at="2026-12-23T00:00:00Z",
            historical_revision="rev-0",
            locked=True,
            state="verified",
            reason="matched",
            base_digest="c" * 64,
        ),
        contracts.CopyPlanV1(
            id="cp-1",
            project_key="proj-1",
            revision="rev-1",
            inventory_digest="d" * 64,
            profile="strict",
            destination="out/",
            rows=[{"src": "a", "dst": "b"}],
            patches=[],
            checks=["sha256"],
            unresolved=[],
            output_manifest_digest="e" * 64,
        ),
        contracts.ApprovalV1(
            id="ap-1",
            subject="sub-1",
            action="copy",
            purpose="release",
            audience="internal",
            destination="out/",
            input_revisions=["rev-1"],
            selection_digest="f" * 64,
            output_digest="0" * 64,
            policy_epoch=1,
            grant_ids=["g-1"],
            head="h-1",
            restriction_seq=2,
            expires_at="2027-01-01T00:00:00Z",
            state="approved",
        ),
        contracts.RestrictionHeadV1(
            authority_id="auth-1",
            installation="inst-1",
            restriction_seq=3,
            ledger_sha256="1" * 64,
            updated_utc="2026-12-23T00:00:00Z",
            open_session=False,
        ),
        contracts.VoiceSnapshotV1(
            as_of="2026-12-23T00:00:00Z",
            audience="internal",
            draft_id="dr-1",
            project_id="proj-1",
            revision="rev-1",
            policy_epoch=1,
            facts=["fact-1"],
            gaps=[],
            claim_digests=["2" * 64],
            status="ready",
        ),
    ]


class TestContracts(unittest.TestCase):
    def test_round_trip_all_records(self) -> None:
        for record in _sample_records():
            with self.subTest(record=type(record).__name__):
                encoded = record.to_json()  # type: ignore[attr-defined]
                self.assertEqual(encoded, contracts.canonical_json(record))
                decoded = type(record).from_json(encoded)
                self.assertEqual(decoded, record)
                # Also verify bytes input works.
                decoded_bytes = type(record).from_json(encoded.encode("utf-8"))
                self.assertEqual(decoded_bytes, record)

    def test_canonical_json_sorted_and_compact_unicode(self) -> None:
        text = contracts.canonical_json({"b": 2, "a": "café"})
        self.assertEqual(text, '{"a":"café","b":2}')

    def test_duplicate_key_rejected(self) -> None:
        with self.assertRaisesRegex(ValueError, "duplicate JSON key"):
            contracts.parse_json_strict('{"a": 1, "a": 2}')

    def test_nan_and_infinity_rejected(self) -> None:
        for payload in ('{"x": NaN}', '{"x": Infinity}', '{"x": -Infinity}'):
            with self.subTest(payload=payload):
                with self.assertRaisesRegex(ValueError, "invalid JSON constant"):
                    contracts.parse_json_strict(payload)

    def test_invalid_utf8_rejected(self) -> None:
        with self.assertRaises(UnicodeDecodeError):
            contracts.parse_json_strict(b"\xff\xfe")

    def test_float_rejected_recursively(self) -> None:
        cases = [
            1.5,
            {"nested": [1, {"bad": 0.1}]},
            (1, 2.0),
        ]
        for obj in cases:
            with self.subTest(obj=obj):
                with self.assertRaisesRegex(ValueError, "float value not allowed"):
                    contracts.validate_no_floats(obj, context="test_ctx")
                with self.assertRaisesRegex(ValueError, "float value not allowed"):
                    contracts.canonical_json(obj)

    def test_missing_and_extra_fields_rejected(self) -> None:
        head = contracts.RestrictionHeadV1(
            authority_id="auth-1",
            installation="inst-1",
            restriction_seq=3,
            ledger_sha256="1" * 64,
            updated_utc="2026-12-23T00:00:00Z",
            open_session=False,
        )
        missing_dict = head.to_dict()
        del missing_dict["open_session"]
        with self.assertRaisesRegex(ValueError, "missing"):
            contracts.RestrictionHeadV1.from_dict(missing_dict)

        extra_dict = head.to_dict()
        extra_dict["unexpected"] = True
        with self.assertRaisesRegex(ValueError, "extra"):
            contracts.RestrictionHeadV1.from_dict(extra_dict)

    def test_dataclasses_are_immutable(self) -> None:
        for record in _sample_records():
            first_field = next(iter(record.to_dict().keys()))  # type: ignore[attr-defined]
            with self.subTest(record=type(record).__name__):
                with self.assertRaises(FrozenInstanceError):
                    setattr(record, first_field, "mutated")


if __name__ == "__main__":
    unittest.main()
