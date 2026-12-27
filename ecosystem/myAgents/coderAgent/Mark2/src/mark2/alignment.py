"""Intent alignment packet assembly, template generation, and substantive validation."""
from __future__ import annotations

import json
from .authority import Authority
from .contracts import canonical, digest, validate
from .errors import Mark2Error, require
from .evidence import criterion_evidence
from .review import review_packet


def alignment_packet(store, task_id: str, *, allow_expired: bool = False) -> dict:
    """Build bounded alignment packet from actual diff, decisive sources, and criterion evidence."""
    task, body, plan, _ = Authority(store, task_id).records(allow_expired=allow_expired)
    try:
        rev_packet = review_packet(store, task_id, max_bytes=192000, allow_expired=allow_expired)
    except Mark2Error as exc:
        if exc.code == "REVIEW_CONTEXT_OVERFLOW":
            raise Mark2Error("ALIGNMENT_CONTEXT_OVERFLOW", "Split task; decisive evidence exceeds alignment context limit") from None
        raise

    crit_evidence = criterion_evidence(store, task_id, body, plan)

    packet = {
        "purpose": "intent_alignment",
        "project_id": store.project_id,
        "task_id": task_id,
        "original_request": body.get("original_request", ""),
        "original_request_hash": body.get("original_request_hash"),
        "interpretation": body.get("interpretation", ""),
        "steering_version": body.get("steering_version", 0),
        "cancellation_epoch": task["epoch"],
        "plan_hash": body["plan_hash"],
        "snapshot": rev_packet["snapshot"],
        "original_baseline": rev_packet["original_baseline"],
        "changed_paths": rev_packet["changed_paths"],
        "diff_ref": rev_packet["diff_ref"],
        "actual_diff": rev_packet["actual_diff"],
        "source_refs": rev_packet["source_refs"],
        "decisive_sources": rev_packet["decisive_sources"],
        "input_scope": rev_packet["input_scope"],
        "criteria": plan["criteria"],
        "methods": plan["methods"],
        "checks": rev_packet["checks"],
        "eligible_criterion_evidence": crit_evidence,
    }

    encoded = canonical(packet).encode("utf-8")
    require(len(encoded) <= 192000, "ALIGNMENT_CONTEXT_OVERFLOW", "Split task; decisive evidence exceeds alignment context limit")
    packet_ref = store.artifact(packet)
    return {"packet": packet, "packet_ref": packet_ref}


def alignment_template(store, task_id: str, *, allow_expired: bool = False) -> dict:
    """Build BLOCKED alignment draft carrying candidate evidence but no approval."""
    info = alignment_packet(store, task_id, allow_expired=allow_expired)
    packet = info["packet"]
    packet_ref = info["packet_ref"]
    criterion_results = [
        {
            "id": c["id"],
            "status": "blocked",
            "evidence": [],
            "rationale": None,
            "source_refs": [],
            "limitations": [],
        }
        for c in packet.get("criteria", [])
    ]
    template = {
        "schema": "alignment/v2",
        "packet_ref": packet_ref,
        "original_request_hash": packet["original_request_hash"],
        "steering_version": packet["steering_version"],
        "verdict": "BLOCKED",
        "unresolved_issues": ["A separate intent assessment is required."],
        "criterion_results": criterion_results,
    }
    validate(template, "alignment/v2")
    return template


def validate_alignment(
    store,
    task_id: str,
    judgment: dict,
    evidence: dict[str, list[str]],
    *,
    allow_expired: bool = False,
) -> dict:
    """Validate substantive alignment/v2 judgment against current runtime packet and evidence."""
    require(isinstance(judgment, dict), "ALIGNMENT_VERSION_REQUIRED", "Alignment judgment must be an object")
    require(judgment.get("schema") == "alignment/v2", "ALIGNMENT_VERSION_REQUIRED", "alignment/v2 is required for new acceptance; v1 is unsupported")
    validate(judgment, "alignment/v2")

    packet_info = alignment_packet(store, task_id, allow_expired=allow_expired)
    rebuilt_packet = packet_info["packet"]
    expected_packet_ref = packet_info["packet_ref"]

    require(
        judgment.get("packet_ref") == expected_packet_ref,
        "ALIGNMENT_STALE",
        "Alignment packet reference does not match current state or another task was cited",
    )
    require(
        judgment.get("original_request_hash") == rebuilt_packet["original_request_hash"],
        "ALIGNMENT_STALE",
        "Original request hash does not match current task brief",
    )
    require(
        judgment.get("steering_version") == rebuilt_packet["steering_version"],
        "ALIGNMENT_STALE",
        "Steering version does not match current task",
    )

    if judgment["verdict"] in {"BLOCKED", "PARTIAL"}:
        raise Mark2Error("ALIGNMENT_FAILED", f"Alignment verdict is {judgment['verdict']}; acceptance requires PASS")
    require(judgment["verdict"] == "PASS", "ALIGNMENT_FAILED", "Alignment verdict must be PASS")
    require(not judgment.get("unresolved_issues"), "ALIGNMENT_FAILED", "PASS judgment cannot contain unresolved issues")

    expected_crit_ids = [c["id"] for c in rebuilt_packet.get("criteria", [])]
    results = judgment.get("criterion_results", [])
    result_ids = [r["id"] for r in results]
    require(len(result_ids) == len(set(result_ids)), "ALIGNMENT_FAILED", "Duplicate criterion result IDs in alignment judgment")
    require(
        set(result_ids) == set(expected_crit_ids) and len(result_ids) == len(expected_crit_ids),
        "ALIGNMENT_FAILED",
        "Alignment criterion results must cover all and only current criteria",
    )

    allowed_sources = {rebuilt_packet["diff_ref"], *rebuilt_packet["source_refs"]}
    eligible_criterion_evidence = rebuilt_packet["eligible_criterion_evidence"]

    for row in results:
        crit_id = row["id"]
        require(row["status"] == "satisfied", "ALIGNMENT_FAILED", f"Criterion {crit_id} status must be satisfied for PASS")
        rationale = row.get("rationale")
        require(
            isinstance(rationale, str) and rationale.strip() != "",
            "ALIGNMENT_FAILED",
            f"Criterion {crit_id} requires nonblank rationale",
        )
        source_refs = row.get("source_refs", [])
        require(bool(source_refs), "ALIGNMENT_FAILED", f"Criterion {crit_id} requires at least one source or diff reference citation")
        require(set(source_refs) <= allowed_sources, "ALIGNMENT_EVIDENCE", f"Criterion {crit_id} cites invalid or unapproved source references")

        ev_entries = row.get("evidence", [])
        require(bool(ev_entries), "ALIGNMENT_FAILED", f"Criterion {crit_id} requires at least one evidence entry")

        seen_receipts = set()
        eligible_for_crit = {e["receipt_ref"]: e for e in eligible_criterion_evidence.get(crit_id, [])}
        for ev in ev_entries:
            rec_ref = ev["receipt_ref"]
            require(rec_ref not in seen_receipts, "ALIGNMENT_EVIDENCE", f"Duplicate receipt reference in criterion {crit_id}")
            seen_receipts.add(rec_ref)
            require(rec_ref in eligible_for_crit, "ALIGNMENT_EVIDENCE", f"Receipt {rec_ref} is not eligible evidence for criterion {crit_id}")
            eligible_entry = eligible_for_crit[rec_ref]
            obs_indexes = ev.get("observation_indexes", [])
            require(bool(obs_indexes), "ALIGNMENT_EVIDENCE", f"Observation indexes must be nonempty for receipt {rec_ref}")
            require(
                set(obs_indexes) <= set(eligible_entry["observation_indexes"]),
                "ALIGNMENT_EVIDENCE",
                f"Observation index in receipt {rec_ref} does not qualify or did not pass for criterion {crit_id}",
            )

    judgment_ref = store.artifact(judgment)
    return {"judgment": judgment, "judgment_ref": judgment_ref, "packet_ref": expected_packet_ref}
