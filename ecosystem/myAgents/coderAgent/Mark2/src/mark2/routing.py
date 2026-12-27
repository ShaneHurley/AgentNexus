"""Deterministic proportional workflows; route eligibility precedes economics."""
from __future__ import annotations

from datetime import datetime, timezone
import re
import json
import unicodedata

from .contracts import validate
from .errors import Mark2Error, require
from .util import digest

SIZES = ("XS", "S", "M", "L", "XL")
# Whole normalized lexical tokens, including filename stems and path segments.
RISK_RULES = {
 "security": frozenset("auth authenticate authenticates authenticated authenticating authentication authentications authorize authorizes authorized authorizing authorization authorizations security credential credentials secret secrets permission permissions".split()),
 "payment": frozenset("payment payments financial".split()),
 "migration": frozenset("migrate migrates migrated migrating migration migrations".split()),
 "deletion": frozenset("delete deletes deleted deleting deletion deletions".split()),
 "concurrency": frozenset("concurrent concurrently concurrency".split()),
}
RISK_PATTERN = re.compile(r"[^\W_]+", re.UNICODE)

def risk_evidence(interpretation, paths):
    reasons=[]
    for source,text in [("intent",interpretation),*(("path",path) for path in paths)]:
        normalized=unicodedata.normalize("NFKC",text).casefold()
        tokens=list(RISK_PATTERN.finditer(normalized))
        for index,token in enumerate(tokens):
            word=token.group();rule=next((name for name,words in RISK_RULES.items() if word in words),None)
            end=token.end()
            if index+1<len(tokens) and (word,tokens[index+1].group()) in {("public","api"),("trust","boundary"),("trust","boundaries")}:
                rule="public_api" if word=="public" else "trust_boundary";end=tokens[index+1].end()
            if rule:
                excerpt_start=max(0,token.start()-80)
                reason=json.dumps({"kind":"risk_rule","rule":rule,"source":source,"source_sha256":digest(text.encode('utf-8')),"source_text":normalized[excerpt_start:excerpt_start+256],"source_excerpt_start":excerpt_start,"matched":normalized[token.start():end][:128],"start":token.start(),"end":end,"span_encoding":"NFKC_casefold"},ensure_ascii=False,sort_keys=True,separators=(",",":"))
                require(len(reason)<=4000,"ROUTE_EVIDENCE_BOUND","Risk explanation exceeds v1 evidence bound")
                reasons.append(reason)
    return list(dict.fromkeys(reasons))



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
    reasons = risk_evidence(brief["interpretation"], paths)
    if reasons:
        risk = "high"
    evidence = list(dict.fromkeys(evidence))
    require(len(evidence) <= 128, "ROUTE_EVIDENCE_BOUND", "Too much supplied repository evidence")
    require(not reasons or len(evidence)<128,"ROUTE_EVIDENCE_BOUND","Reserve evidence capacity for risk explanations")
    evidence = (evidence + [reason for reason in reasons if reason not in evidence])[:128]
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
        elif qualification.get("schema") == "qualification-evidence/v1":
            try:
                validate(qualification, "qualification-evidence/v1")
            except (Mark2Error, Exception):
                reason = "invalid_qualification"
            if not reason:
                if qualification.get("revoked") is not False or qualification.get("critical_failures", 1) != 0:
                    reason = "expired_or_failed_qualification"
                else:
                    try:
                        exp = datetime.fromisoformat(qualification["evidence_expires_at"])
                        require(exp.tzinfo is not None, "ROUTE_INVALID", "Evidence expiry must include timezone")
                        if exp <= timestamp:
                            reason = "expired_or_failed_qualification"
                    except (KeyError, ValueError, TypeError, Mark2Error):
                        reason = "invalid_qualification"
            if not reason:
                from .resources import resource_hash
                if qualification.get("resource_hash") != resource_hash():
                    reason = "qualification_pin"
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
    if not eligible:
        err = Mark2Error("NO_QUALIFIED_ROUTE", "No eligible route; checkpoint or use manual handoff", required_action="qualify an available route within existing billing authority")
        err.excluded = excluded
        raise err
    # Unknown burden cannot masquerade as cheapest. No cross-provider quota math.
    eligible.sort(key=lambda r: (r["billing"] != "subscription", r.get("observed_seconds_per_accepted") is None,
                                 r.get("observed_seconds_per_accepted") or float("inf"), r["id"]))
    return {"chosen": eligible[0], "excluded": excluded, "identity_status": "requested_only"}
