"""Stable failures shared by the CLI and adapters."""
from __future__ import annotations


class Mark2Error(Exception):
    def __init__(self, code, message, *, retryable=False, required_action="inspect evidence", evidence_refs=(), **details):
        super().__init__(message)
        self.code = code
        self.retryable = retryable
        self.required_action = required_action
        self.evidence_refs = list(evidence_refs)
        self.details = details
        for k, v in details.items():
            setattr(self, k, v)

    def as_dict(self):
        res = {"code": self.code, "message": str(self), "retryable": self.retryable,
               "required_action": self.required_action, "evidence_refs": self.evidence_refs}
        if hasattr(self, "quota_window"):
            res["quota_window"] = self.quota_window
        return res


def require(condition, code, message, **details):
    if not condition:
        raise Mark2Error(code, message, **details)
