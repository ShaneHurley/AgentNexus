"""Essential approved-plan receipt access is established before inference."""
from __future__ import annotations

import json
import re

from agent_core.contracts import ContractDenied
from .util import sha256_text


def essential_receipts(plan):
    """Typed refs are authoritative; explicit legacy expansion refs are retained.

    Arbitrary UUID prose is not interpreted as executable authority. Planner
    contracts now require essential evidence to use the typed list.
    """
    found = {}
    for ref in plan.get("essential_receipts", []):
        found[ref["operation_id"]] = ref["result_sha256"]
    def visit(value):
        if isinstance(value, dict):
            if isinstance(value.get("operation_ref"), str):
                found.setdefault(value["operation_ref"], None)
            for child in value.values():
                visit(child)
        elif isinstance(value, list):
            for child in value:
                visit(child)
        elif isinstance(value, str):
            for match in re.finditer(r"(?:operation_ref\s*[:=]\s*|receipt:)([A-Za-z0-9_.:-]{1,200})", value):
                found.setdefault(match.group(1), None)
    visit(plan)
    if len(found) > 40:
        raise ContractDenied("essential receipt set exceeds bound; split the plan before inference")
    return found


def preflight_receipts(plan, state, gateway, run_id, role):
    refs = essential_receipts(plan)
    for operation_id, expected_hash in refs.items():
        operation = state.tool_operation(operation_id)
        if not operation or operation["run_id"] != run_id or operation["state"] != "completed":
            raise ContractDenied("essential receipt unavailable before inference: " + operation_id)
        actual_hash = sha256_text(operation["result"])
        if expected_hash is not None and expected_hash != actual_hash:
            raise ContractDenied("essential receipt hash changed before inference: " + operation_id)
        state.grant_receipt(run_id, role, operation_id, actual_hash)
        if gateway is None:
            raise ContractDenied("essential receipt has no receiving gateway before inference")
        # This is the real read authorization path; it executes no source tool
        # and does not replay the saved operation or widen execute permission.
        try:
            gateway._expand_receipt(run_id, role, {"operation_ref": operation_id, "offset": 0, "limit": 1})
        except (PermissionError, ValueError, RuntimeError) as exc:
            raise ContractDenied("essential receipt unreadable before inference: " + operation_id) from exc
    return sorted(refs)
