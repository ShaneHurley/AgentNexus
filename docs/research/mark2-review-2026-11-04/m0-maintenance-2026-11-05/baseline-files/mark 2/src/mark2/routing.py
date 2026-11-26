"""Deterministic proportional workflows; route eligibility precedes economics."""
from __future__ import annotations

from datetime import datetime, timezone
import re

from .contracts import validate
from .errors import require

SIZES = ("XS", "S", "M", "L", "XL")
RISK_PATTERN = re.compile(r"auth(?:orization|entication)?|security|secret|delet|migrat|concurren|payment|financial|public.api|permission|trust.boundary", re.I)


def select_task_route(store, body, routes, **intent):
    if body.get("candidate_evaluation_ref"):
        from .candidates import select
        return select(store, body, routes, **intent)
    with store.connect() as db:
        candidate = db.execute("SELECT 1 FROM metadata WHERE key='candidate_project'").fetchone()
    require(not candidate, "CANDIDATE_BINDING", "A candidate project needs frozen evaluation authority before provider dispatch")
    return select_route(routes, **intent)


def assess(brief, *, paths=(), size=None, risk="low", uncertainty="low", evidence=()):
    validate(brief, "task-brief/v1")
    require(size is None or size in SIZES, "SIZE_UNKNOWN", "Unsupported task class")
    require(risk in {"low", "medium", "high"} and uncertainty in {"low", "medium", "high"}, "ROUTE_INVALID", "Unknown risk or uncertainty")
    if RISK_PATTERN.search(brief["interpretation"] + " " + " ".join(paths)):
        risk = "high"
    if brief["critical_unknowns"]:
        uncertainty = "high"
    if size is None:
        mechanical = bool(re.search(r"typo|spelling|whitespace|fixed rename", brief["interpretation"], re.I))
        size = "XS" if mechanical and len(paths) <= 2 else "S" if len(paths) <= 2 else "M" if len(paths) <= 8 else "L"
    workflow = "direct" if brief["request_type"] == "question" else "investigation" if uncertainty == "high" else "compact" if size in {"XS", "S"} and risk != "high" else "decomposed"
    value = {"schema": "route-assessment/v1", "size": size, "risk": risk, "uncertainty": uncertainty,
             "request_type": brief["request_type"], "repository_evidence": list(evidence), "blast_radius": list(paths),
             "selected_workflow": workflow, "effort_intent": "high" if risk == "high" or size in {"L", "XL"} or uncertainty == "high" else "medium" if size == "M" else "low",
             "critical_unknowns": brief["critical_unknowns"], "reassessment_triggers": ["scope_change", "failed_assumption", "new_security_boundary", "steering"],
             "estimate_status": "uncalibrated", "eligible_routes": [], "excluded_routes": []}
    return validate(value)


def select_route(routes, *, role, size, risk, effort, context_tokens, allowance_usd=0, observed_at=None):
    require(size in SIZES and effort in {"low", "medium", "high"}, "ROUTE_INVALID", "Unknown route intent")
    timestamp = observed_at or datetime.now(timezone.utc)
    eligible, excluded = [], []
    for route in routes:
        reason = None
        qualification = route.get("qualification", {})
        if not route.get("authorized") or not route.get("available"):
            reason = "unavailable_or_unauthorized"
        elif route.get("billing") != "subscription" and (route.get("billing") != "api" or allowance_usd <= 0 or route.get("maximum_cash_usd", float("inf")) > allowance_usd):
            reason = "billing_allowance"
        elif effort not in route.get("efforts", []) or context_tokens > route.get("context_tokens", 0):
            reason = "capability"
        elif role not in qualification.get("roles", []) or size not in qualification.get("sizes", []) or risk not in qualification.get("risks", []):
            reason = "unqualified_slice"
        else:
            try:
                expiry = datetime.fromisoformat(qualification["expires_at"])
                require(expiry.tzinfo is not None, "ROUTE_INVALID", "Qualification expiry must include timezone")
                if expiry <= timestamp or qualification.get("critical_failures", 1) != 0:
                    reason = "expired_or_failed_qualification"
            except (KeyError, ValueError, TypeError):
                reason = "invalid_qualification"
        if reason:
            excluded.append({"id": route.get("id"), "reason": reason})
        else:
            eligible.append(route)
    require(eligible, "NO_QUALIFIED_ROUTE", "No eligible route; checkpoint or use manual handoff", required_action="qualify an available route within existing billing authority")
    # Unknown burden cannot masquerade as cheapest. No cross-provider quota math.
    eligible.sort(key=lambda r: (r["billing"] != "subscription", r.get("observed_seconds_per_accepted") is None,
                                 r.get("observed_seconds_per_accepted") or float("inf"), r["id"]))
    return {"chosen": eligible[0], "excluded": excluded, "identity_status": "requested_only"}
