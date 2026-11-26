"""Versioned ingress/egress validation and stable plan hashing."""
from __future__ import annotations

import json
import math

from .errors import Mark2Error, require
from .resources import load
from .util import canonical, digest, relative


def validate(value, expected=None):
    from jsonschema import Draft202012Validator
    require(isinstance(value, dict), "CONTRACT_INVALID", "Contract must be an object")
    version = value.get("schema")
    require(isinstance(version, str) and version.count("/") == 1, "CONTRACT_VERSION", "Missing or invalid contract version")
    if expected:
        require(version == expected, "CONTRACT_VERSION", "Unexpected contract version")
    name, version_id = version.split("/")
    try:
        schema = load("schemas/" + name + "." + version_id + ".json")
    except (FileNotFoundError, Mark2Error):
        raise Mark2Error("CONTRACT_VERSION", "Unsupported contract: " + version) from None
    # JSON Schema permits Python's NaN; the authoritative JSON serializer does not.
    try:
        encoded = canonical(value)
    except (ValueError, TypeError):
        raise Mark2Error("CONTRACT_INVALID", "Non-JSON or nonfinite contract value") from None
    require(len(encoded.encode()) <= 512_000, "CONTRACT_SIZE", "Contract exceeds byte limit")
    errors = sorted(Draft202012Validator(schema).iter_errors(value), key=lambda e: str(list(e.path)))
    if errors:
        raise Mark2Error("CONTRACT_INVALID", str(list(errors[0].path)) + ": " + errors[0].message[:400])
    if version in {"worker-task/v1", "worker-task/v2", "worker-task/v3", "worker-task/v4", "worker-task/v5"}:
        pin = value["route_pin"]
        if pin["identity_status"] == "requested_only":
            require(all(pin[key] is None for key in ("confirmed_model", "confirmed_effort", "confirmation_source")), "IDENTITY_UNCONFIRMED", "Requested identity cannot claim confirmed metadata")
        else:
            require(all(pin[key] is not None for key in ("confirmed_model", "confirmed_effort", "confirmation_source")), "IDENTITY_UNCONFIRMED", "Confirmed identity requires actual model/effort/source observations")
    return value


def plan_hash(plan):
    validate(plan)
    require(plan["schema"] in {"change-plan/v2","change-plan/v3"},"CONTRACT_VERSION","Unsupported exact plan version")
    # Scope and required writes are sets. Task/dependency order is normalized;
    # ordered command arguments and evidence observations retain their order.
    value = json.loads(canonical(plan))
    for key in ("scope", "required_writes"):
        value[key] = sorted(value[key])
    for task in value["tasks"]:
        for key in ("ownership", "dependencies", "checks"):
            task[key] = sorted(task[key])
    value["tasks"].sort(key=lambda item: item["id"])
    return digest(value)
