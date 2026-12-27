"""Pure, zero-dependency myVoice dated snapshot and return verification (nexus.voice.v1)."""

from __future__ import annotations

import hashlib
import json
import re
from typing import Any

CONTRACT = "nexus.voice.v1"
_FACT_KEYS = ("ref", "text", "unit", "conditions", "date", "sources")
_NUMBER_RE = re.compile(r"(?<![A-Za-z0-9_])[-+]?\d+(?:,\d{3})*(?:\.\d+)?%?(?![A-Za-z0-9_])")


def _canonical_json(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def _sha256_hex(payload: str) -> str:
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _normalize_fact(fact: dict[str, Any]) -> dict[str, Any]:
    return {
        "ref": str(fact["ref"]),
        "text": str(fact["text"]),
        "unit": fact.get("unit"),
        "conditions": list(fact.get("conditions") or []),
        "date": str(fact.get("date", "")),
        "sources": list(fact.get("sources") or []),
    }


def _extract_numbers(text: str) -> set[str]:
    return {match.group(0).replace(",", "") for match in _NUMBER_RE.finditer(text)}


def _fact_numbers(fact: dict[str, Any]) -> set[str]:
    parts: list[str] = [str(fact.get("text", "")), str(fact.get("date", ""))]
    if fact.get("unit") is not None:
        parts.append(str(fact["unit"]))
    for cond in fact.get("conditions") or []:
        parts.append(str(cond))
    return _extract_numbers(" ".join(parts))


def build_snapshot(
    draft_id: str,
    project_id: str,
    revision: int | str,
    policy_epoch: int | str,
    audience: str,
    as_of: str,
    facts: list[dict[str, Any]],
    gaps: list[str] | None = None,
) -> dict[str, Any]:
    """Build a deterministic nexus.voice.v1 dated snapshot."""
    normalized_facts = [_normalize_fact(fact) for fact in facts]
    claim_digests = {
        fact["ref"]: _sha256_hex(_canonical_json({k: fact[k] for k in _FACT_KEYS}))
        for fact in normalized_facts
    }
    body: dict[str, Any] = {
        "contract": CONTRACT,
        "status": "snapshot-only",
        "draft_id": str(draft_id),
        "project_id": str(project_id),
        "revision": revision,
        "policy_epoch": policy_epoch,
        "audience": str(audience),
        "as_of": str(as_of),
        "facts": normalized_facts,
        "gaps": list(gaps or []),
        "claim_digests": claim_digests,
    }
    snapshot_digest = _sha256_hex(_canonical_json(body))
    return {**body, "snapshot_digest": snapshot_digest}


def verify_return(snapshot: dict[str, Any], draft_return: dict[str, Any]) -> dict[str, Any]:
    """Verify a returned myVoice draft against its dated snapshot."""
    issues: list[dict[str, Any]] = []

    if not isinstance(snapshot, dict):
        return {
            "accepted": False,
            "issues": [{"code": "malformed_snapshot", "detail": "snapshot must be an object"}],
            "draft_id": "",
            "snapshot_digest": "",
        }
    if not isinstance(draft_return, dict):
        return {
            "accepted": False,
            "issues": [{"code": "malformed_return", "detail": "draft_return must be an object"}],
            "draft_id": str(snapshot.get("draft_id", "")),
            "snapshot_digest": str(snapshot.get("snapshot_digest", "")),
        }

    expected_draft_id = str(snapshot.get("draft_id", ""))
    actual_draft_id = str(draft_return.get("draft_id", ""))
    if actual_draft_id != expected_draft_id:
        issues.append(
            {
                "code": "draft_id_mismatch",
                "expected": expected_draft_id,
                "actual": actual_draft_id,
            }
        )

    expected_digest = str(snapshot.get("snapshot_digest", ""))
    actual_digest = str(draft_return.get("snapshot_digest", ""))
    if actual_digest != expected_digest:
        issues.append(
            {
                "code": "snapshot_digest_mismatch",
                "expected": expected_digest,
                "actual": actual_digest,
            }
        )

    raw_facts = snapshot.get("facts")
    if raw_facts is None:
        raw_facts = []
    if not isinstance(raw_facts, list) or not all(isinstance(f, dict) and "ref" in f for f in raw_facts):
        issues.append({"code": "malformed_snapshot", "detail": "facts must be a list of objects with ref"})
        return {
            "accepted": False,
            "issues": issues,
            "draft_id": expected_draft_id,
            "snapshot_digest": expected_digest,
        }

    facts_by_ref = {str(fact["ref"]): fact for fact in raw_facts}

    raw_claims = draft_return.get("claims")
    if raw_claims is None:
        raw_claims = []
    if not isinstance(raw_claims, list) or not all(isinstance(c, dict) for c in raw_claims):
        issues.append({"code": "malformed_return", "detail": "claims must be a list of objects"})
        return {
            "accepted": False,
            "issues": issues,
            "draft_id": expected_draft_id,
            "snapshot_digest": expected_digest,
        }

    for idx, claim in enumerate(raw_claims):
        span = str(claim.get("span", ""))
        refs = [str(ref) for ref in (claim.get("refs") or [])]
        if not refs:
            issues.append(
                {
                    "code": "missing_ref",
                    "claim_index": idx,
                    "span": span,
                }
            )
            continue

        valid_facts: list[dict[str, Any]] = []
        for ref in refs:
            fact = facts_by_ref.get(ref)
            if fact is None:
                issues.append(
                    {
                        "code": "unknown_ref",
                        "claim_index": idx,
                        "ref": ref,
                        "span": span,
                    }
                )
            else:
                valid_facts.append(fact)

        span_numbers = _extract_numbers(span)
        if span_numbers and valid_facts:
            allowed_numbers: set[str] = set()
            for fact in valid_facts:
                allowed_numbers.update(_fact_numbers(fact))
            for token in sorted(span_numbers - allowed_numbers):
                issues.append(
                    {
                        "code": "numeric_mismatch",
                        "claim_index": idx,
                        "token": token,
                        "refs": refs,
                        "span": span,
                    }
                )

    return {
        "accepted": len(issues) == 0,
        "issues": issues,
        "draft_id": actual_draft_id,
        "snapshot_digest": actual_digest,
    }


def export_voice_snapshot(
    db,
    ws,
    *,
    project: str,
    draft_id: str,
    audience: str,
    output_path: str,
    as_of: str | None = None,
) -> dict[str, Any]:
    """Export a dated, privacy-checked nexus.voice.v1 snapshot for manual myVoice use."""
    import os
    from pathlib import Path
    from . import briefs, claim_links, ledger, scope, store
    from .common import Error, require, utc

    resolved_pid = scope._resolve_project_id(db, project)
    require(bool(draft_id and draft_id.strip()), "INVALID", "draft_id is required")
    require(bool(audience and audience.strip()), "INVALID", "audience is required")
    dest = Path(output_path).expanduser().resolve(strict=False)
    require(not store.overlap(ws.path.resolve(), dest), "DENIED",
            "Voice snapshot destination overlaps original project root")
    require(not os.path.lexists(dest), "CONFLICT", "Voice snapshot output already exists")

    g = store.current(db)
    epoch = store.current_policy_epoch(db)
    lhead = ledger.workspace_ledger_head_readonly(ws)
    combined_epoch = f"{epoch}:{lhead['policy_epoch']}:{lhead['restriction_seq']}"
    rev = briefs._project_revision_digest(db, resolved_pid, g)
    reviewed = briefs._review(db, ws, project, drift=False)

    facts: list[dict[str, Any]] = []
    for entry in reviewed["current"]:
        facts.append({
            "ref": entry["id"],
            "text": entry["text"],
            "unit": None,
            "conditions": [entry["kind"]],
            "date": entry["recorded"],
            "sources": [entry["id"]],
        })
    gaps = [f"review_required:{p['id']}" for p in reviewed["review_required"]]
    for q in claim_links.list_claim_queue(db, project=resolved_pid, state="pending"):
        gaps.append(f"claim_drift:{q['claim_id']}:{q['reason']}")

    stamp = as_of or utc()
    snapshot = build_snapshot(
        draft_id=draft_id.strip(),
        project_id=resolved_pid,
        revision=rev,
        policy_epoch=combined_epoch,
        audience=audience.strip(),
        as_of=stamp,
        facts=facts,
        gaps=gaps,
    )
    payload = _canonical_json(snapshot).encode("utf-8")
    dest.parent.mkdir(parents=True, exist_ok=True)
    with os.fdopen(os.open(dest, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as fh:
        fh.write(payload)
        fh.flush()
        os.fsync(fh.fileno())
    return {
        "exported": True,
        "output": str(dest),
        "draft_id": snapshot["draft_id"],
        "project_id": resolved_pid,
        "revision": rev,
        "policy_epoch": combined_epoch,
        "facts_count": len(facts),
        "gaps_count": len(gaps),
        "snapshot_digest": snapshot["snapshot_digest"],
    }


def verify_voice_return(
    db,
    ws,
    *,
    snapshot_path: str,
    return_path: str,
) -> dict[str, Any]:
    """Verify a returned myVoice draft against both its snapshot and LIVE workspace state.

    Enforces (project_id, revision, policy_epoch, claim_digests[]) per Draft 2 D10,
    including RestrictionLedger epoch and restriction_seq.
    """
    from pathlib import Path
    from . import briefs, contracts, ledger, scope, store
    from .common import Error

    try:
        snapshot = contracts.parse_json_strict(Path(snapshot_path).read_bytes())
    except (OSError, TypeError, ValueError) as exc:
        return {"accepted": False, "issues": [{"code": "malformed_snapshot", "detail": str(exc)}],
                "draft_id": "", "project_id": "", "live_revision": "", "live_policy_epoch": "",
                "snapshot_digest": ""}
    try:
        draft_return = contracts.parse_json_strict(Path(return_path).read_bytes())
    except (OSError, TypeError, ValueError) as exc:
        return {"accepted": False, "issues": [{"code": "malformed_return", "detail": str(exc)}],
                "draft_id": str(snapshot.get("draft_id", "")) if isinstance(snapshot, dict) else "",
                "project_id": "", "live_revision": "", "live_policy_epoch": "",
                "snapshot_digest": str(snapshot.get("snapshot_digest", "")) if isinstance(snapshot, dict) else ""}

    result = verify_return(snapshot, draft_return)
    issues = list(result["issues"])
    if not isinstance(snapshot, dict) or any(i["code"] == "malformed_snapshot" for i in issues):
        return {
            "accepted": False,
            "issues": issues,
            "draft_id": result["draft_id"],
            "project_id": "",
            "live_revision": "",
            "live_policy_epoch": "",
            "snapshot_digest": result["snapshot_digest"],
        }

    project_id = str(snapshot.get("project_id", ""))
    try:
        resolved_pid = scope._resolve_project_id(db, project_id)
    except Error as exc:
        issues.append({"code": "unknown_project", "detail": str(exc)})
        return {
            "accepted": False,
            "issues": issues,
            "draft_id": result["draft_id"],
            "project_id": project_id,
            "live_revision": "",
            "live_policy_epoch": "",
            "snapshot_digest": result["snapshot_digest"],
        }

    live_g = store.current(db)
    live_epoch = store.current_policy_epoch(db)
    lhead = ledger.workspace_ledger_head_readonly(ws)
    live_combined_epoch = f"{live_epoch}:{lhead['policy_epoch']}:{lhead['restriction_seq']}"
    live_rev = briefs._project_revision_digest(db, resolved_pid, live_g)

    if str(snapshot.get("revision", "")) != live_rev:
        issues.append({
            "code": "stale_project_revision",
            "expected": live_rev,
            "actual": str(snapshot.get("revision", "")),
        })
    snap_epoch = snapshot.get("policy_epoch")
    if isinstance(snap_epoch, str) and ":" in snap_epoch:
        if snap_epoch != live_combined_epoch:
            issues.append({
                "code": "stale_policy_epoch",
                "expected": live_combined_epoch,
                "actual": snap_epoch,
            })
    else:
        if snap_epoch != live_epoch or lhead["restriction_seq"] != 0:
            issues.append({
                "code": "stale_policy_epoch",
                "expected": live_combined_epoch,
                "actual": snap_epoch,
            })

    # Recompute claim_digests[] from snapshot facts to detect any tampered fact body.
    try:
        rebuilt = build_snapshot(
            draft_id=str(snapshot.get("draft_id", "")),
            project_id=project_id,
            revision=snapshot.get("revision", ""),
            policy_epoch=snapshot.get("policy_epoch", 0),
            audience=str(snapshot.get("audience", "")),
            as_of=str(snapshot.get("as_of", "")),
            facts=list(snapshot.get("facts") or []),
            gaps=list(snapshot.get("gaps") or []),
        )
        if snapshot.get("claim_digests") != rebuilt["claim_digests"]:
            issues.append({"code": "claim_digests_tampered"})
        if snapshot.get("snapshot_digest") != rebuilt["snapshot_digest"]:
            issues.append({"code": "snapshot_body_tampered"})
    except (TypeError, ValueError, KeyError) as exc:
        issues.append({"code": "malformed_snapshot", "detail": str(exc)})

    return {
        "accepted": len(issues) == 0,
        "issues": issues,
        "draft_id": result["draft_id"],
        "project_id": resolved_pid,
        "live_revision": live_rev,
        "live_policy_epoch": live_combined_epoch,
        "snapshot_digest": result["snapshot_digest"],
    }
