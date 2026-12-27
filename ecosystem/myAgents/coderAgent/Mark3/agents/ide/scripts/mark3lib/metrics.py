"""mark3 metrics: cost per kept job, cache ratio, scout precision/recall, repair rounds. Unknown stays unknown."""
from . import receipts


def scout_scores(scoutmap, changed_files):
    cands = {c["file"] for c in scoutmap["touch_candidates"] if c["confidence"] >= 0.7}
    changed = {f for f in changed_files if not f.startswith("acceptance/")}
    named = {c["file"] for c in scoutmap["touch_candidates"]}
    precision = len(cands & changed) / len(cands) if cands else None
    recall = len(named & changed) / len(changed) if changed else None
    return {"precision": precision, "recall": recall}


def cache_flags(recs):
    """Roles whose repeated calls share a prefix hash yet show cache_read of 0 (a cache that is not working)."""
    seen = {}
    for r in recs: seen.setdefault(r["prefix_sha256"], []).append(r["cache_read"])
    return [h for h, v in seen.items() if len(v) > 1 and all(x == 0 for x in v[1:])]


def report(recs, kept_jobs, repair_rounds):
    tot = receipts.total(recs)
    return {"totals": {k: receipts.describe(v) for k, v in tot.items()}, "kept_jobs": kept_jobs,
            "repair_rounds": repair_rounds, "cache_flags": cache_flags(recs)}
