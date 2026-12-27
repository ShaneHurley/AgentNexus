"""Unit tests for broker_protocol."""

from __future__ import annotations

import unittest

from librarian.broker import (
    DEFAULT_ASSIGNMENT_BYTES,
    DEFAULT_BRIEF_BYTES,
    DEFAULT_TTL_SECONDS,
    MAX_INPUT_LINE_BYTES,
    MAX_REQUESTS,
    MAX_TTL_SECONDS,
    AssignmentBudget,
    parse_broker_request,
)


class TestConstants(unittest.TestCase):
    def test_constants(self) -> None:
        self.assertEqual(MAX_INPUT_LINE_BYTES, 1024)
        self.assertEqual(MAX_REQUESTS, 12)
        self.assertEqual(DEFAULT_TTL_SECONDS, 300)
        self.assertEqual(MAX_TTL_SECONDS, 900)
        self.assertEqual(DEFAULT_BRIEF_BYTES, 4096)
        self.assertEqual(DEFAULT_ASSIGNMENT_BYTES, 8192)


class TestParseBrokerRequest(unittest.TestCase):
    def test_valid_brief(self) -> None:
        self.assertEqual(parse_broker_request(b'{"op": "brief"}\n'), {"op": "brief"})

    def test_valid_read(self) -> None:
        self.assertEqual(
            parse_broker_request(b'{"op": "read", "ref": "doc-01"}\n'),
            {"op": "read", "ref": "doc-01"},
        )
        self.assertEqual(
            parse_broker_request(b'{"op":"read","ref":"A123456789012345"}\n'),
            {"op": "read", "ref": "A123456789012345"},
        )

    def test_overlong_line(self) -> None:
        padding = b" " * (MAX_INPUT_LINE_BYTES - len(b'{"op":"brief"}\n') + 1)
        raw = b'{"op":"brief"}' + padding + b"\n"
        self.assertGreater(len(raw), MAX_INPUT_LINE_BYTES)
        with self.assertRaises(ValueError):
            parse_broker_request(raw)

    def test_exact_max_line_allowed(self) -> None:
        padding = b" " * (MAX_INPUT_LINE_BYTES - len(b'{"op":"brief"}\n'))
        raw = b'{"op":"brief"}' + padding + b"\n"
        self.assertEqual(len(raw), MAX_INPUT_LINE_BYTES)
        self.assertEqual(parse_broker_request(raw), {"op": "brief"})

    def test_missing_newline(self) -> None:
        with self.assertRaises(ValueError):
            parse_broker_request(b'{"op": "brief"}')

    def test_empty_line(self) -> None:
        with self.assertRaises(ValueError):
            parse_broker_request(b"")

    def test_embedded_newline(self) -> None:
        with self.assertRaises(ValueError):
            parse_broker_request(b'{"op": "brief"}\n{"op": "brief"}\n')

    def test_invalid_utf8(self) -> None:
        with self.assertRaises(ValueError):
            parse_broker_request(b'{"op": "brief"}\xff\n')

    def test_duplicate_keys(self) -> None:
        with self.assertRaises(ValueError):
            parse_broker_request(b'{"op": "brief", "op": "brief"}\n')
        with self.assertRaises(ValueError):
            parse_broker_request(b'{"op": "read", "ref": "a", "ref": "b"}\n')

    def test_extra_fields(self) -> None:
        with self.assertRaises(ValueError):
            parse_broker_request(b'{"op": "brief", "extra": 1}\n')
        with self.assertRaises(ValueError):
            parse_broker_request(b'{"op": "read", "ref": "a", "extra": true}\n')

    def test_floats_nan_infinity(self) -> None:
        for bad in (
            b'{"op": "brief", "x": 1.5}\n',
            b'{"op": "brief", "x": NaN}\n',
            b'{"op": "brief", "x": Infinity}\n',
            b'{"op": "brief", "x": -Infinity}\n',
        ):
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    parse_broker_request(bad)

    def test_path_traversal_and_bad_refs(self) -> None:
        for ref in (
            "",
            "../etc/passwd",
            "a/../b",
            "a/b",
            r"a\b",
            "..",
            ".hidden",
            "bad ref",
            "12345678901234567",  # 17 chars
        ):
            raw = f'{{"op": "read", "ref": "{ref}"}}\n'.encode("utf-8")
            with self.subTest(ref=ref):
                with self.assertRaises(ValueError):
                    parse_broker_request(raw)

    def test_unknown_op_and_non_object(self) -> None:
        for raw in (b'{"op": "write"}\n', b'["brief"]\n', b'"brief"\n', b"123\n"):
            with self.subTest(raw=raw):
                with self.assertRaises(ValueError):
                    parse_broker_request(raw)


class TestAssignmentBudget(unittest.TestCase):
    def test_consume_call_exhaustion(self) -> None:
        budget = AssignmentBudget(remaining_calls=2, deadline_monotonic=100.0)
        budget.consume_call()
        self.assertEqual(budget.remaining_calls, 1)
        budget.consume_call()
        self.assertEqual(budget.remaining_calls, 0)
        with self.assertRaises(ValueError):
            budget.consume_call()

    def test_charge_response_budget_and_cap(self) -> None:
        budget = AssignmentBudget(
            remaining_bytes=5000,
            max_brief_bytes=4096,
            deadline_monotonic=100.0,
        )
        # Exceeds per-brief cap even though remaining_bytes is 5000.
        with self.assertRaises(ValueError):
            budget.charge_response(b"x" * 4097)
        self.assertEqual(budget.remaining_bytes, 5000)

        # Valid charge.
        budget.charge_response(b"x" * 3000)
        self.assertEqual(budget.remaining_bytes, 2000)

        # Exceeds remaining_bytes.
        with self.assertRaises(ValueError):
            budget.charge_response(b"x" * 2001)
        self.assertEqual(budget.remaining_bytes, 2000)

        # Exact remaining bytes allowed.
        budget.charge_response(b"x" * 2000)
        self.assertEqual(budget.remaining_bytes, 0)

    def test_is_expired_monotonic(self) -> None:
        budget = AssignmentBudget(deadline_monotonic=100.0)
        self.assertFalse(budget.is_expired(99.999))
        self.assertTrue(budget.is_expired(100.0))
        self.assertTrue(budget.is_expired(100.5))


if __name__ == "__main__":
    unittest.main()
