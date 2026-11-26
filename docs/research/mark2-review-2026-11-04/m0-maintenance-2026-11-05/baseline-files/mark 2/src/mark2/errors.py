"""Stable failures shared by the CLI and adapters."""
from __future__ import annotations


class Mark2Error(Exception):
    def __init__(self, code, message, *, retryable=False, required_action="inspect evidence", evidence_refs=()):
        super().__init__(message)
        self.code = code
        self.retryable = retryable
        self.required_action = required_action
        self.evidence_refs = list(evidence_refs)

    def as_dict(self):
        return {"code": self.code, "message": str(self), "retryable": self.retryable,
                "required_action": self.required_action, "evidence_refs": self.evidence_refs}


def require(condition, code, message, **details):
    if not condition:
        raise Mark2Error(code, message, **details)
