"""One evaluator for a saved next step. Every route that could hand a step to a worker asks it."""
import json
import re

from .authority import (effective_role, is_superseded, is_unreviewed_obsolete_twin, possible_lineage,
                        reviewed_role, supersession)
from .common import Error, fingerprint, require, utc
from .freshness import check_governing_claims, handoff_freshness, inventory
from .graph import active_edge_sql
from .obligations import assess_obligations
from .scope import project_key
from .tasks import CLOSED, find, heads, present

VALIDATED = ("catalog_validated",)
DELIVERED = ("catalog_validated", "candidate")

_REPAIR_EXPLICIT_RE = re.compile(r"\b(?:repair|remediate|remediation)\b", re.IGNORECASE)
_REPAIR_FIX_RE = re.compile(
    r"\b(?:fix|debug|investigate)\b.*\b(?:fail(?:ure|ing|ed)?|test|error|bug|regression|suite|obligation)\b",
    re.IGNORECASE,
)
_RELEASE_ACTION_RE = re.compile(r"\b(?:ship|deploy|publish|release|tag|upload)\b", re.IGNORECASE)


def infer_task_kind(row, data) -> str:
    """Derive task kind ('repair' or 'release') from handoff payload/metadata, defaulting safely to 'release'."""
    if isinstance(data, dict):
        explicit = data.get("task_kind") or data.get("kind")
        if explicit in ("repair", "release"):
            return explicit
        task_id = str((row["task_id"] if row is not None and "task_id" in row.keys()
                       else data.get("task_id")) or "")
        goal = str(data.get("goal") or "")
        next_step = str(data.get("next") or "")
        combined = f"{task_id} {goal} {next_step}"
        if _REPAIR_EXPLICIT_RE.search(combined):
            return "repair"
        if _RELEASE_ACTION_RE.search(combined):
            return "release"
        if _REPAIR_FIX_RE.search(combined):
            return "repair"
    return "release"


def is_validated(eligibility_value: str) -> bool:
    """Return True only when the eligibility verdict represents full catalog validation."""
    return eligibility_value in VALIDATED


def next_slot_state(eligibility_value: str, freshness: dict | None = None, gaps=()) -> str:
    """Return the coverage slot state for a handoff next step.

    A candidate step may be visible with uncertainty ('candidate'), never 'satisfied'.
    Only 'catalog_validated' with verified freshness marks the slot 'satisfied'.
    """
    gap_set = set(gaps or ())
    if (
        (freshness and freshness.get("status") != "verified")
        or "handoff_references_changed" in gap_set
        or "unverified_intent" in gap_set
    ):
        return "partial"
    if is_validated(eligibility_value):
        return "satisfied"
    if eligibility_value == "candidate":
        return "candidate"
    return "partial"


def decision_summary(db, ws, row, data, generation, latest, *, inventory_state=None) -> dict:
    """Canonical shared decision helper for task eligibility and presentation surfaces."""
    task_kind = infer_task_kind(row, data)
    assessment = assess_obligations(db, data["project"], task_kind=task_kind)
    value, reasons, freshness = evaluate(
        db, ws, row, data, generation, latest,
        test_assessment=assessment, inventory_state=inventory_state,
    )
    shown = present(row, data)
    summary = {
        "eligibility": value,
        "reasons": reasons,
        "freshness": freshness,
        "deliver": value in DELIVERED and generation == latest,
        "validated": is_validated(value) and generation == latest,
        "next_slot_state": next_slot_state(value, freshness) if generation == latest else "partial",
        "blocker": shown["blocker"],
        "next_withheld": shown["next_withheld"] or value not in DELIVERED or generation != latest,
        "task_kind": task_kind,
        "repair_label": assessment["repair_label"],
        "test_assessment": assessment,
        "authorization": "not_evaluated",
    }
    if "review" in shown:
        summary["review"] = shown["review"]
    return summary


def _contradicted(db, generation, member):
    """A reviewed, unrevoked contradiction between this file and another indexed one."""
    rev = member["rev"]
    return bool(db.execute(f"""SELECT 1 FROM edges e JOIN visible_members m
      ON m.rev=CASE WHEN e.subject=? THEN e.target ELSE e.subject END AND m.g=? AND m.status='indexed'
      WHERE (e.subject=? OR e.target=?) AND e.relation='contradicts'
      AND {active_edge_sql('e', '?')} LIMIT 1""",
                           (rev, generation, rev, rev, generation, generation)).fetchone())


def _governing_claim_state(db, generation, members, governing):
    """Evaluate authority disputes and governing claim checks (bounded at 50 chunks)."""
    for member in members:
        rev = member["rev"]
        # A replacement that has a live rival for the same target is not settled.
        for row in db.execute(f"""SELECT e.target FROM edges e WHERE e.subject=? AND e.relation='supersedes'
          AND {active_edge_sql('e', '?')}""",
                              (rev, generation, generation)):
            link = supersession(db, row["target"], generation)
            if link and link.get("competing"):
                return "conflicted"
        link = supersession(db, rev, generation)
        if link and not is_superseded(db, rev, generation) and link["status"] != "replacement_missing":
            return "conflicted"
    for member in governing:
        if _contradicted(db, generation, member):
            return "conflicted"
    gc = check_governing_claims(db, [member["rev"] for member in governing], max_chunks=50)
    if gc["status"] == "conflicted":
        return "conflicted"
    if gc.get("truncated"):
        return "truncated"
    return "clear"


def _disputed(db, generation, members, governing):
    """True when authority over a referenced file is contested, or the governing files disagree."""
    return _governing_claim_state(db, generation, members, governing) == "conflicted"


def _examine(db, generation, project, refs):
    """Return (value, reasons) for current, readable references."""
    members, governing, reasons, unowned = [], [], [], False
    governing_approved = []
    for ref in refs:
        member = db.execute("""SELECT path,rev,doc FROM visible_members
          WHERE g=? AND doc=? AND status='indexed'""", (generation, ref["document_id"])).fetchone()
        if member is None:
            return "stale", ["reference_changed_missing_or_unreadable"]
        if member["rev"] != ref["revision_id"] or member["path"] != ref["path"]:
            return "stale", ["reference_changed_missing_or_unreadable"]
        members.append(member)
        is_gov = bool(ref.get("governed"))
        if is_gov:
            governing.append(member)
        owner = project_key(db, member["path"], generation)
        if owner not in ("", project):
            reasons.append("reference_in_another_project")
        unowned = unowned or owner == ""
        role = effective_role(db, member["rev"], member["path"], generation)
        reviewed = reviewed_role(db, member["rev"], generation)
        if role in ("superseded", "requires_review"):
            reasons.append("reference_" + role)
        elif is_unreviewed_obsolete_twin(db, member["rev"], member["path"], generation):
            reasons.append("content_matches_superseded_revision")
        elif not reviewed and possible_lineage(db, member["path"], member["doc"], generation):
            reasons.append("possible_lineage")
        elif role != "approved" and db.execute("""SELECT 1 FROM assertions a JOIN revisions r ON r.rev=a.rev
          WHERE r.doc=? AND a.role='approved' AND a.valid_from<=?""", (member["doc"], generation)).fetchone():
            reasons.append("approval_withdrawn")
        if is_gov:
            governing_approved.append(role == "approved" and owner == project)
    if reasons:
        return "requires_review", sorted(set(reasons))
    claim_state = _governing_claim_state(db, generation, members, governing)
    if claim_state == "conflicted":
        return "conflicted", ["governing_evidence_disagrees"]
    # Outside governed_by a contradiction is reported with the step, not used to withhold it.
    noted = (["referenced_file_contradicted"]
             if any(_contradicted(db, generation, member) for member in members) else [])
    if claim_state == "truncated":
        return "requires_review", ["governing_claim_check_truncated", *noted]
    all_governed = bool(governing) and all(governing_approved)
    if unowned or not all_governed:
        extra = []
        if unowned:
            extra.append("reference_owned_by_no_project")
        if not governing:
            extra.append("no_approved_governing_reference")
        elif not all_governed:
            extra.append(
                "governing_reference_not_approved"
                if any(governing_approved)
                else "no_approved_governing_reference"
            )
        return "candidate", extra + noted
    return "catalog_validated", noted


def evaluate(db, ws, row, data, generation, latest, *, test_assessment=None, inventory_state=None):
    """What may be done with the next step saved by this task event, and why."""
    freshness = handoff_freshness(db, ws, row, generation, latest)
    refs = json.loads(row["refs"])
    raw_refs = data.get("refs") or []
    raw_governing = data.get("governed_by") or []
    bound_paths = {ref["path"] for ref in refs}
    if row["status"] == "blocked":
        value, reasons = "blocked", ["task_is_blocked"]
    elif row["status"] in CLOSED:
        value, reasons = "closed", ["task_is_" + row["status"]]
    elif not refs or not raw_refs:
        value, reasons = "unverified", ["no_references"]
    elif any(path not in bound_paths for path in raw_governing):
        value, reasons = "requires_review", ["missing_governing_reference"]
    elif freshness["status"] == "changed":
        value, reasons = "stale", ["reference_changed_missing_or_unreadable"]
    elif row["review"]:
        value, reasons = "requires_review", [row["review"]]
    else:
        value, reasons = _examine(db, generation, data["project"], refs)

    # R07 & R06: incomplete/stale inventory or relevant test failures prevent complete validation
    # and block release recommendations (while permitting clearly labeled repair tasks).
    if generation == latest and row["status"] not in CLOSED:
        inv = inventory_state if inventory_state is not None else inventory(
            db, ws, generation, project=data["project"],
        )
        if inv["level"] == "changed_since_scan":
            if "inventory_stale" not in reasons:
                reasons = [*reasons, "inventory_stale"]
            if value in DELIVERED:
                value = "stale"
        elif inv["level"] == "unknown" or inv.get("incomplete"):
            inv_reason = inv.get("reason")
            for tag in ("inventory_incomplete", inv_reason):
                if tag and tag not in reasons:
                    reasons = [*reasons, tag]
            if value in DELIVERED:
                value = "requires_review"

        task_kind = infer_task_kind(row, data)
        assessment = (test_assessment if test_assessment is not None
                      else assess_obligations(db, data["project"], task_kind=task_kind))
        if assessment["partial_runs"] and "partial_test_run" not in reasons:
            reasons = [*reasons, "partial_test_run"]
        if assessment["release_blocked"]:
            if task_kind == "release":
                for tag, active in (
                    ("relevant_test_failure", bool(assessment["relevant_failures"])),
                    ("unknown_applicability", bool(assessment["unknown_applicability"])),
                ):
                    if active and tag not in reasons:
                        reasons = [*reasons, tag]
                if value in DELIVERED:
                    value = "blocked"
            else:
                if value == "catalog_validated":
                    value = "candidate"
                if "repair_task_permitted_release_blocked" not in reasons:
                    reasons = [*reasons, "repair_task_permitted_release_blocked"]

    if row["review"] and row["review"] not in reasons:
        reasons = [*reasons, row["review"]]
    return value, reasons, freshness


def _head(db, generation, project, task_id):
    entry = heads(db, generation).get((project, task_id))
    require(entry, "NOT_FOUND", "Unknown task")
    return entry


def check_task(db, ws, project, task_id, event_id):
    """Revalidate a task just before acting. It cannot stop a change between this and the action."""
    from .store import current

    generation = current(db)
    row, data = _head(db, generation, project, task_id)
    require(row["event_id"] == event_id, "CONFLICT",
            "The task has changed since that event. Read it again.")
    summary = decision_summary(db, ws, row, data, generation, generation)
    value, reasons = summary["eligibility"], summary["reasons"]
    refs = json.loads(row["refs"])
    authority = []
    for ref in refs:
        member = db.execute("SELECT path,rev FROM visible_members WHERE g=? AND doc=?",
                            (generation, ref["document_id"])).fetchone()
        authority.append([ref["document_id"], member["rev"] if member else None,
                          effective_role(db, member["rev"], member["path"], generation)
                          if member and member["rev"] else None,
                          bool(is_unreviewed_obsolete_twin(db, member["rev"], member["path"], generation))
                          if member and member["rev"] else False])
    result = {"task_id": task_id, "event_id": event_id, "status": row["status"], "generation": generation,
              "blocker": summary["blocker"],
              "next_withheld": summary["next_withheld"],
              "authority_digest": fingerprint(authority),
              "dependency_digest": fingerprint([[ref["path"], ref["sha256"]] for ref in refs]),
              "eligibility": value, "reasons": reasons, "validated": summary["validated"],
              "task_kind": summary["task_kind"], "repair_label": summary["repair_label"],
              "test_assessment": summary["test_assessment"],
              "checked": utc(), "authorization": summary["authorization"]}
    if "review" in summary:
        result["review"] = summary["review"]
    return result


def task_show(db, ws, project, task_id):
    """Operator view of a task, including withheld text. Not offered to agents."""
    from .store import current
    from .tasks import events

    generation = current(db)
    require(find(db, project, task_id), "NOT_FOUND", "Unknown task")
    row, data = _head(db, generation, project, task_id)
    summary = decision_summary(db, ws, row, data, generation, generation)
    history = [{"event_id": item["event_id"], "kind": item["kind"], "status": item["status"],
                "time": item["created"], "next": payload["next"], "goal": payload["goal"],
                "reason": item["event_reason"], "refs": payload["refs"]}
               for item, payload in reversed(events(db, generation, notes=True))
               if payload["project"] == project and item["task_id"] == task_id]
    result = {"project": project, "task_id": task_id, "head_event": row["event_id"], "status": row["status"],
              "blocker": summary["blocker"],
              "next_withheld": summary["next_withheld"],
              "eligibility": summary["eligibility"], "reasons": summary["reasons"],
              "validated": summary["validated"],
              "task_kind": summary["task_kind"], "repair_label": summary["repair_label"],
              "test_assessment": summary["test_assessment"],
              "freshness": summary["freshness"], "authorization": summary["authorization"],
              "events": history}
    if "review" in summary:
        result["review"] = summary["review"]
    return result
