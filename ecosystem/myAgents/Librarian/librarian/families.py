"""Pure, zero-dependency helpers for version family scoring and project revision digesting."""

from __future__ import annotations

import hashlib
from typing import Any

_ENTRY_KEYS = ("path", "kind", "mode", "sha256", "boundary_version")

_WEIGHT_BUILD_RECEIPT = 40
_WEIGHT_ANCESTRY = 25
_WEIGHT_LAUNCH_PATH = 20
_MAX_STRUCTURE_BONUS = 20


def _validate_entry_path(path: Any) -> str:
    if not isinstance(path, str) or not path:
        raise ValueError("Entry 'path' must be a non-empty string.")
    if path.startswith("/") or path.startswith("\\"):
        raise ValueError(f"Absolute path is not allowed: {path!r}")
    parts = path.replace("\\", "/").split("/")
    if ".." in parts:
        raise ValueError(f"Parent directory traversal ('..') is not allowed: {path!r}")
    return path


def _length_delimited(value: str) -> bytes:
    encoded = value.encode("utf-8")
    return f"{len(encoded)}:".encode("ascii") + encoded


def project_revision_digest(entries: list[dict[str, Any]]) -> str:
    """Compute a deterministic SHA-256 hex digest over project revision entries.

    Each entry must contain the keys: path, kind, mode, sha256, boundary_version.
    Rejects duplicate paths, missing keys, absolute paths, and '..' segments.
    """
    seen_paths: set[str] = set()
    normalized: list[tuple[str, str, str, str, str]] = []

    for index, entry in enumerate(entries):
        if not isinstance(entry, dict):
            raise ValueError(f"Entry at index {index} must be a dict.")
        missing = [k for k in _ENTRY_KEYS if k not in entry]
        if missing:
            raise ValueError(f"Entry at index {index} is missing required keys: {missing}")

        path = _validate_entry_path(entry["path"])
        if path in seen_paths:
            raise ValueError(f"Duplicate entry path: {path!r}")
        seen_paths.add(path)

        normalized.append(
            (
                path,
                str(entry["kind"]),
                str(entry["mode"]),
                str(entry["sha256"]),
                str(entry["boundary_version"]),
            )
        )

    normalized.sort(key=lambda item: item[0])

    hasher = hashlib.sha256()
    hasher.update(_length_delimited(str(len(normalized))))
    for record in normalized:
        for field in record:
            hasher.update(_length_delimited(field))
    return hasher.hexdigest()


def score_family_candidates(
    candidates: list[dict[str, Any]],
    *,
    active_id: str | None = None,
) -> list[dict[str, Any]]:
    """Score and rank version family candidates deterministically.

    Integer weights:
      - build_receipt_match: 40
      - ancestry_match: 25
      - launch_path_match: 20
      - shared_structure_ratio // 5 (clamped to 0..20)
      - filename_version / dates: 0 priority bonus
    """
    if not candidates:
        return []

    scored: list[dict[str, Any]] = []
    for candidate in candidates:
        member_id = str(candidate["member_id"])
        root_ref = str(candidate["root_ref"])
        score = 0
        reasons: list[str] = []

        if bool(candidate.get("build_receipt_match", False)):
            score += _WEIGHT_BUILD_RECEIPT
            reasons.append("build_receipt_match:+40")

        if bool(candidate.get("ancestry_match", False)):
            score += _WEIGHT_ANCESTRY
            reasons.append("ancestry_match:+25")

        if bool(candidate.get("launch_path_match", False)):
            score += _WEIGHT_LAUNCH_PATH
            reasons.append("launch_path_match:+20")

        ratio = int(candidate.get("shared_structure_ratio", 0))
        if ratio < 0 or ratio > 100:
            raise ValueError(
                f"shared_structure_ratio must be in 0..100 for {member_id!r}, got {ratio}"
            )
        structure_bonus = min(_MAX_STRUCTURE_BONUS, ratio // 5)
        if structure_bonus > 0:
            score += structure_bonus
            reasons.append(f"shared_structure_ratio:+{structure_bonus}")

        # filename_version intentionally contributes 0 points so newer proposals
        # never outrank approved builds.

        is_active = active_id is not None and member_id == active_id
        scored.append(
            {
                "member_id": member_id,
                "root_ref": root_ref,
                "score": score,
                "reasons": reasons,
                "is_active": is_active,
                "ambiguous": False,
            }
        )

    scored.sort(key=lambda item: (-item["score"], not item["is_active"], item["member_id"]))

    has_active_selection = any(item["is_active"] for item in scored)
    if not has_active_selection:
        top_score = scored[0]["score"]
        top_non_active = [item for item in scored if item["score"] == top_score and not item["is_active"]]
        if len(top_non_active) >= 2:
            for item in top_non_active:
                item["ambiguous"] = True

    return scored


def register_member(
    db,
    *,
    family_id: str,
    project_id: str,
    member_id: str,
    root_ref: str,
    revision: str,
    state: str = "candidate",
) -> dict[str, Any]:
    """Register a version family member in schema 016 family_members.

    Rejects directly inserting a second 'active' member; callers must use
    select_active() so demotion and selection_events remain atomic.
    """
    from .common import require
    require(bool(family_id and project_id and member_id and root_ref and revision),
            "INVALID", "family_id, project_id, member_id, root_ref, and revision are required")
    require(state in ("candidate", "active", "superseded", "archived"),
            "INVALID", f"Invalid family member state: {state}")
    if state == "active":
        existing = db.execute(
            "SELECT member_id FROM family_members WHERE family_id=? AND state='active'",
            (family_id,),
        ).fetchone()
        require(existing is None or existing["member_id"] == member_id,
                "CONFLICT", "Another member is already active; use select_active()")
    db.execute(
        """INSERT INTO family_members(family_id, project_id, member_id, root_ref, revision, state)
           VALUES(?,?,?,?,?,?)
           ON CONFLICT(family_id, member_id) DO UPDATE SET
             project_id=excluded.project_id,
             root_ref=excluded.root_ref,
             revision=excluded.revision,
             state=excluded.state""",
        (family_id, project_id, member_id, root_ref, revision, state),
    )
    return {
        "family_id": family_id,
        "project_id": project_id,
        "member_id": member_id,
        "root_ref": root_ref,
        "revision": revision,
        "state": state,
    }


def select_active(
    db,
    *,
    family_id: str,
    member_id: str,
    actor: str,
    reason: str,
    g: int,
) -> dict[str, Any]:
    """Atomically select the single active member for a family and log a selection event."""
    from .common import require, uid
    require(bool(family_id and member_id and actor and reason.strip()),
            "INVALID", "family_id, member_id, actor, and non-empty reason are required")
    target = db.execute(
        "SELECT * FROM family_members WHERE family_id=? AND member_id=?",
        (family_id, member_id),
    ).fetchone()
    require(target is not None, "NOT_FOUND", f"Unknown member {member_id!r} in family {family_id!r}")
    prior_row = db.execute(
        "SELECT member_id FROM family_members WHERE family_id=? AND state='active'",
        (family_id,),
    ).fetchone()
    prior_id = prior_row["member_id"] if prior_row else None
    if prior_id and prior_id != member_id:
        db.execute(
            "UPDATE family_members SET state='superseded' WHERE family_id=? AND member_id=?",
            (family_id, prior_id),
        )
    db.execute(
        "UPDATE family_members SET state='active' WHERE family_id=? AND member_id=?",
        (family_id, member_id),
    )
    event_id = uid()
    db.execute(
        """INSERT INTO selection_events(id, family_id, member_id, revision, prior, actor, reason, g)
           VALUES(?,?,?,?,?,?,?,?)""",
        (event_id, family_id, member_id, target["revision"], prior_id, actor, reason.strip(), int(g)),
    )
    return {
        "event_id": event_id,
        "family_id": family_id,
        "active_member": member_id,
        "prior_member": prior_id,
        "revision": target["revision"],
        "g": int(g),
    }


def list_family(db, family_id: str) -> dict[str, Any]:
    """Return members, active selection, and audit events for a version family."""
    members = [
        dict(r)
        for r in db.execute(
            """SELECT family_id, project_id, member_id, root_ref, revision, state
               FROM family_members WHERE family_id=?
               ORDER BY CASE state WHEN 'active' THEN 0 WHEN 'candidate' THEN 1 ELSE 2 END, member_id""",
            (family_id,),
        ).fetchall()
    ]
    events = [
        dict(r)
        for r in db.execute(
            """SELECT id, family_id, member_id, revision, prior, actor, reason, g
               FROM selection_events WHERE family_id=?
               ORDER BY g ASC, id ASC""",
            (family_id,),
        ).fetchall()
    ]
    active = next((m["member_id"] for m in members if m["state"] == "active"), None)
    return {"family_id": family_id, "active_member": active, "members": members, "events": events}


def rank_family(db, family_id: str, signals: dict[str, dict[str, Any]] | None = None) -> list[dict[str, Any]]:
    """Rank registered family members using deterministic integer weights."""
    info = list_family(db, family_id)
    signals = signals or {}
    candidates = []
    for m in info["members"]:
        sig = signals.get(m["member_id"], {})
        candidates.append({
            "member_id": m["member_id"],
            "root_ref": m["root_ref"],
            "build_receipt_match": sig.get("build_receipt_match", False),
            "ancestry_match": sig.get("ancestry_match", False),
            "launch_path_match": sig.get("launch_path_match", False),
            "shared_structure_ratio": sig.get("shared_structure_ratio", 0),
        })
    return score_family_candidates(candidates, active_id=info["active_member"])
