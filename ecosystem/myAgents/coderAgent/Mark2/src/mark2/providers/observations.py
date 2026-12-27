"""Sanitized metadata observations; absent identity/quota fields remain unknown."""
from __future__ import annotations

from ..contracts import validate
from ..util import now


def auth_observation(provider):
    diagnostics = provider.diagnostics()
    logged_in = diagnostics.version_matches and diagnostics.chatgpt_login
    return validate({"schema": "auth-observation/v1", "provider": provider.name, "adapter_version": str(diagnostics.adapter_version),
                     "authentication_method": "chatgpt" if logged_in else "unknown", "billing_route": "subscription" if logged_in else "unknown",
                     "opaque_account_id": None, "opaque_workspace_id": None, "observed_at": now(), "confidence": "confirmed_method" if logged_in else "unverified",
                     "expires_at": None, "refresh_status": "valid" if logged_in else "unknown"})
