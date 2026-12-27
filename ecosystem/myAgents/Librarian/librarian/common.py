"""Shared representation for CLI, catalog and MCP data."""
import hashlib
import json
import time
import uuid
from datetime import datetime, timezone


class Error(Exception):
    exits = dict(INVALID=2, DENIED=3, NOT_FOUND=4, STALE=5, CONFLICT=5,
                 UNAVAILABLE=6, INTERNAL=8)
    retryable_codes = frozenset(("STALE", "UNAVAILABLE"))

    def __init__(self, code: str, message: str, **details):
        self.code = code
        self.exit = self.exits[code]
        self.retryable = code in self.retryable_codes
        self.details = dict(details)
        super().__init__(message)

    def to_dict(self) -> dict:
        payload = {"code": self.code, "message": str(self), "retryable": self.retryable}
        for key, value in self.details.items():
            if key not in payload and value is not None:
                payload[key] = value
        return payload


def packed(value) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True,
                      separators=(",", ":"), allow_nan=False)


def digest(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def fingerprint(value) -> str:
    return digest(packed(value).encode("utf-8"))


def uid() -> str:
    return uuid.uuid4().hex


def utc() -> str:
    return datetime.fromtimestamp(time.time(), timezone.utc).isoformat()


def require(condition, code, message):
    if not condition:
        raise Error(code, message)


def valid_text(value, maximum):
    return (isinstance(value, str) and 0 < len(value) <= maximum
            and not any(ord(ch) < 32 and ch not in "\n\r\t"
                        or 0xd800 <= ord(ch) <= 0xdfff for ch in value))
