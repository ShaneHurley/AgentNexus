"""Matched accepted-outcome accounting; missing usage stays unknown."""
from __future__ import annotations

import math
import statistics

from .errors import require


def wilson(successes, total):
    require(0 <= successes <= total and total > 0, "EVALUATION_INVALID", "Invalid completion counts")
    z = 1.959963984540054
    p = successes / total
    denominator = 1 + z * z / total
    center = (p + z * z / (2 * total)) / denominator
    half = z * math.sqrt(p * (1 - p) / total + z * z / (4 * total * total)) / denominator
    return [center - half, center + half]


def compare(records, manifest):
    require(manifest.get("frozen") is True and manifest.get("quality_rubric_hash") and manifest.get("authority_tools_context_hash"), "EVALUATION_UNFROZEN", "Freeze held-out tasks, quality rubric, and matched authority/tools/context before evaluation")
    tasks = manifest["tasks"]
    require(len(tasks) == len({row["id"] for row in tasks}) and all(row["split"] in {"train", "validation", "heldout"} for row in tasks), "EVALUATION_LEAKAGE", "Task splits must be explicit and disjoint")
    heldout = {row["id"] for row in tasks if row["split"] == "heldout"}
    require(heldout, "EVALUATION_EMPTY", "Held-out tasks are required")
    outputs = {}
    for system in ("legacy", "single_agent", "mark2"):
        rows = [r for r in records if r["system"] == system and r["task_id"] in heldout]
        require({r["task_id"] for r in rows} == heldout, "EVALUATION_INCOMPLETE", "All systems must report every held-out task, including failures")
        require(len({(r["task_id"], r["attempt_id"]) for r in rows}) == len(rows), "EVALUATION_DUPLICATE", "Duplicate attempt records")
        require(all(r["authority_tools_context_hash"] == manifest["authority_tools_context_hash"] and r["quality_rubric_hash"] == manifest["quality_rubric_hash"] for r in rows), "EVALUATION_UNFAIR", "Compared systems have unequal conditions or rubric")
        require(all(r["evidence_tier"] in {"simulation", "offline", "live"} for r in rows), "EVALUATION_TIER", "Explicit evidence tiers are required")
        require(len({r["evidence_tier"] for r in rows}) == 1, "EVALUATION_TIER", "Do not blend live, offline and simulated results")
        require(all(isinstance(r["seconds"], (int, float)) and math.isfinite(r["seconds"]) and r["seconds"] > 0 for r in rows), "EVALUATION_INVALID", "Elapsed times must be positive finite observations")
        accepted = sum(any(r["accepted"] for r in rows if r["task_id"] == task) for task in heldout)
        seconds = sum(r["seconds"] for r in rows)
        tokens_known = all(r.get("tokens") is not None for r in rows)
        cost_known = all(r.get("cash_usd") is not None for r in rows)
        outputs[system] = {"tasks": len(heldout), "attempts_including_failures": len(rows), "accepted": accepted,
                           "completion_interval_95": wilson(accepted, len(heldout)), "verified_outcomes_per_hour": accepted * 3600 / seconds,
                           "seconds_total": seconds, "seconds_median": statistics.median(r["seconds"] for r in rows),
                           "tokens_total": sum(r["tokens"] for r in rows) if tokens_known else None,
                           "cash_total_usd": sum(r["cash_usd"] for r in rows) if cost_known else None,
                           "critical_violations": sum(r["critical_violations"] for r in rows), "evidence_tier": rows[0]["evidence_tier"]}
    require(len({r["evidence_tier"] for r in outputs.values()}) == 1, "EVALUATION_TIER", "Systems must share evidence tier")
    return {"systems": outputs, "promotion": "NOT_AUTOMATIC", "reason": "Predeclared quality margin, sample/power and reviewed sign-off are required; pilot arithmetic cannot qualify a route"}
