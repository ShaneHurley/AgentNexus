"""Pure, zero-dependency request/response validation and byte-budget helpers
for the owner-started broker protocol.
"""

from __future__ import annotations

import json
import re
from typing import Any

MAX_INPUT_LINE_BYTES = 1024
MAX_REQUESTS = 12
DEFAULT_TTL_SECONDS = 300
MAX_TTL_SECONDS = 900
DEFAULT_BRIEF_BYTES = 4096
DEFAULT_ASSIGNMENT_BYTES = 8192

_MAX_REF_LENGTH = 16
_SAFE_REF_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,15}$")


def _no_duplicate_pairs_hook(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    obj: dict[str, Any] = {}
    for key, value in pairs:
        if key in obj:
            raise ValueError(f"Duplicate JSON key: {key!r}")
        obj[key] = value
    return obj


def _reject_constant(token: str) -> Any:
    raise ValueError(f"Disallowed JSON constant: {token}")


def _reject_float(token: str) -> Any:
    raise ValueError(f"Disallowed JSON float: {token}")


def _validate_ref(ref: Any) -> str:
    if not isinstance(ref, str):
        raise ValueError("Field 'ref' must be a string")
    if not ref or len(ref) > _MAX_REF_LENGTH:
        raise ValueError(f"Field 'ref' must be 1..{_MAX_REF_LENGTH} characters")
    if ".." in ref or not _SAFE_REF_RE.fullmatch(ref):
        raise ValueError(f"Invalid or unsafe 'ref' value: {ref!r}")
    return ref


def parse_broker_request(raw_line: bytes) -> dict[str, str]:
    """Validate and parse a single newline-terminated broker request line.

    Accepted schemas (zero extra fields):
      - {"op": "brief"}
      - {"op": "read", "ref": "<nonempty safe str, max 16 chars>"}

    Raises ValueError on any violation.
    """
    if not isinstance(raw_line, (bytes, bytearray)):
        raise ValueError("raw_line must be bytes")
    raw = bytes(raw_line)

    if len(raw) == 0:
        raise ValueError("Empty input line")
    if len(raw) > MAX_INPUT_LINE_BYTES:
        raise ValueError(
            f"Input line exceeds MAX_INPUT_LINE_BYTES ({MAX_INPUT_LINE_BYTES})"
        )
    if not raw.endswith(b"\n"):
        raise ValueError("Input line must end with b'\\n'")

    body = raw[:-1]
    if b"\n" in body or b"\r" in body:
        raise ValueError("Input line must not contain embedded newlines")

    try:
        text = body.decode("utf-8", errors="strict")
    except UnicodeDecodeError as exc:
        raise ValueError("Input line is not valid strict UTF-8") from exc

    try:
        data = json.loads(
            text,
            object_pairs_hook=_no_duplicate_pairs_hook,
            parse_constant=_reject_constant,
            parse_float=_reject_float,
        )
    except json.JSONDecodeError as exc:
        raise ValueError(f"Invalid JSON: {exc.msg}") from exc

    if not isinstance(data, dict):
        raise ValueError("Request must be a JSON object")

    op = data.get("op")
    if not isinstance(op, str):
        raise ValueError("Field 'op' must be a string")

    if op == "brief":
        if set(data.keys()) != {"op"}:
            raise ValueError("Operation 'brief' accepts no extra fields")
        return {"op": "brief"}

    if op == "read":
        if set(data.keys()) != {"op", "ref"}:
            raise ValueError("Operation 'read' requires exactly {'op', 'ref'}")
        ref = _validate_ref(data["ref"])
        return {"op": "read", "ref": ref}

    raise ValueError(f"Unsupported operation: {op!r}")


class AssignmentBudget:
    """Tracks call count, byte budget, and monotonic deadline for an assignment."""

    def __init__(
        self,
        *,
        remaining_calls: int = MAX_REQUESTS,
        remaining_bytes: int = DEFAULT_ASSIGNMENT_BYTES,
        deadline_monotonic: float,
        max_brief_bytes: int = DEFAULT_BRIEF_BYTES,
    ) -> None:
        if isinstance(remaining_calls, bool) or not isinstance(remaining_calls, int) or remaining_calls < 0:
            raise ValueError("remaining_calls must be a non-negative int")
        if isinstance(remaining_bytes, bool) or not isinstance(remaining_bytes, int) or remaining_bytes < 0:
            raise ValueError("remaining_bytes must be a non-negative int")
        if isinstance(max_brief_bytes, bool) or not isinstance(max_brief_bytes, int) or max_brief_bytes < 0:
            raise ValueError("max_brief_bytes must be a non-negative int")
        if isinstance(deadline_monotonic, bool) or not isinstance(deadline_monotonic, (int, float)):
            raise ValueError("deadline_monotonic must be a number")

        self.remaining_calls = remaining_calls
        self.remaining_bytes = remaining_bytes
        self.deadline_monotonic = float(deadline_monotonic)
        self.max_brief_bytes = max_brief_bytes

    def consume_call(self) -> None:
        """Consume one request call or raise ValueError if exhausted."""
        if self.remaining_calls <= 0:
            raise ValueError("Request call budget exhausted")
        self.remaining_calls -= 1

    def charge_response(self, payload_bytes: bytes) -> None:
        """Charge payload_bytes against remaining_bytes and max_brief_bytes."""
        if not isinstance(payload_bytes, (bytes, bytearray)):
            raise ValueError("payload_bytes must be bytes")
        size = len(payload_bytes)
        if size > self.max_brief_bytes:
            raise ValueError(
                f"Response size {size} exceeds per-brief cap ({self.max_brief_bytes})"
            )
        if size > self.remaining_bytes:
            raise ValueError(
                f"Response size {size} exceeds remaining_bytes ({self.remaining_bytes})"
            )
        self.remaining_bytes -= size

    def is_expired(self, now_monotonic: float) -> bool:
        """Return True if now_monotonic has reached or passed deadline_monotonic."""
        return now_monotonic >= self.deadline_monotonic


class BrokerSession:
    """Owner-started assignment broker rechecking RestrictionLedger and snapshot live."""

    def __init__(
        self,
        ws,
        project: str,
        *,
        ttl: int = DEFAULT_TTL_SECONDS,
        ledger_store=None,
        max_calls: int = MAX_REQUESTS,
        max_bytes: int = DEFAULT_ASSIGNMENT_BYTES,
        clock=None,
        **selection,
    ) -> None:
        import time
        from . import briefs, ledger, store
        from .common import Error, fingerprint, require

        require(1 <= ttl <= MAX_TTL_SECONDS, "INVALID", f"Choose a lifetime of 1 to {MAX_TTL_SECONDS} seconds")
        self.ws = ws
        self.project = project
        self.selection = selection
        self._clock = time.monotonic if clock is None else clock
        # Avoid creating restrictions.sqlite on disk during read-only worker/broker sessions.
        self.ledger = ledger_store
        self.budget = AssignmentBudget(
            remaining_calls=max_calls,
            remaining_bytes=max_bytes,
            deadline_monotonic=self._clock() + ttl,
            max_brief_bytes=DEFAULT_BRIEF_BYTES,
        )
        self.closed = False
        self._origin = self._snapshot()
        self._briefs = briefs
        self._store = store
        self._Error = Error
        self._fingerprint = fingerprint
        self._require = require

    def _snapshot(self) -> tuple[str, dict]:
        from . import briefs, ledger, store
        from .common import fingerprint
        if self.ledger is not None:
            lhead = self.ledger.head()
        else:
            lhead = ledger.workspace_ledger_head_readonly(self.ws)
        with self.ws.database() as db, store.transaction(db):
            store.assert_reconciled(db)
            grant = briefs._permission(db, self.project)
            packet = briefs._task(db, self.ws, self.project, **self.selection)
            del packet["created"]
            packet["status"] = "selected"
            binding = fingerprint([
                grant,
                store.current_policy_epoch(db),
                lhead["policy_epoch"],
                lhead["restriction_seq"],
                lhead["ledger_sha256"],
                packet,
            ])
            return binding, packet

    def handle_request(self, request: dict[str, str]) -> dict[str, Any]:
        from .common import Error, packed, require

        require(not self.closed, "DENIED", "Assignment closed")
        if self.budget.is_expired(self._clock()):
            self.closed = True
            raise Error("DENIED", "Assignment expired")
        try:
            self.budget.consume_call()
            binding, packet = self._snapshot()
            require(binding == self._origin[0] and not self.budget.is_expired(self._clock()),
                    "DENIED", "Assignment changed")
            if request == {"op": "brief"}:
                response: dict[str, Any] = packet
            elif (isinstance(request, dict) and set(request) == {"op", "ref"}
                  and request["op"] == "read"):
                found = None
                for item in packet["evidence"]:
                    if item["ref"] == request["ref"]:
                        found = item
                        break
                if found is None:
                    raise Error("DENIED", "Unavailable")
                response = found
            else:
                raise Error("DENIED", "Unavailable")
            payload = packed(response).encode("utf-8")
            self.budget.charge_response(payload)
            return response
        except Exception:
            self.closed = True
            raise


def serve_broker(ws, project: str, *, ttl: int = DEFAULT_TTL_SECONDS, ledger_store=None,
                 stdin=None, stdout=None, parser=None, **selection) -> None:
    """Run the newline-delimited broker protocol loop on stdin/stdout."""
    import sys
    from .common import packed

    parse_line = parse_broker_request if parser is None else parser
    in_stream = sys.stdin.buffer if stdin is None else stdin
    out_stream = sys.stdout if stdout is None else stdout
    broker_session = BrokerSession(ws, project, ttl=ttl, ledger_store=ledger_store, **selection)
    for _ in range(MAX_REQUESTS):
        line = in_stream.readline(MAX_INPUT_LINE_BYTES + 1)
        if not line:
            break
        try:
            req = parse_line(line)
            result = broker_session.handle_request(req)
        except Exception:
            out_stream.write('{"error":"unavailable"}\n')
            out_stream.flush()
            break
        out_stream.write(packed(result) + "\n")
        out_stream.flush()
