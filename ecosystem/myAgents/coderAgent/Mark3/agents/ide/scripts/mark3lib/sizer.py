"""Pre-size and final size (zero tokens). Thresholds are starting values; recalibrate after 20 tasks."""
import re

T = {"small_writes": 2, "small_callers": 10, "medium_writes": 8, "large_folders": 3, "confident": 0.7}
FILE_RX = re.compile(r"(?<![\w/.-])[\w./-]+\.(?:py|js|ts|tsx|jsx|go|rs|java|c|h|cpp|md|json|toml|yaml|yml|sh|sql|html|css)\b")


def pre_size(goal, flag=None):
    """Return (size, needs_scout). A flag always wins; two or fewer named files starts SMALL with no scout."""
    if flag in ("SMALL", "MEDIUM", "LARGE"):
        return flag, flag != "SMALL"
    named = set(FILE_RX.findall(goal))
    return ("SMALL", False) if 0 < len(named) <= T["small_writes"] else ("MEDIUM", True)


def final_size(scoutmap, verify=None):
    """Size from the checked map, counting only items the verifier did not mark as drift."""
    bad = {r if isinstance(r, str) else r.get("symbol") for r in (verify or {}).get("drift", [])}
    cands = [c["file"] for c in scoutmap.get("touch_candidates", []) if c.get("confidence", 0) >= T["confident"]
             and c.get("evidence") not in bad]
    cands += [m for m in (verify or {}).get("missed", []) if m not in cands]
    callers = sum(c["count"] for c in scoutmap.get("callers", []))
    folders = {f.split("/")[0] for f in cands}
    if len(cands) > T["medium_writes"] or len(folders) >= T["large_folders"]:
        return "LARGE"
    if len(cands) > T["small_writes"] or scoutmap.get("risk_flags") or callers > T["small_callers"]:
        return "MEDIUM"
    return "SMALL"


def route(size, briefs):
    """Team only when more than one brief and their write lists are disjoint; otherwise scouted (or solo for SMALL)."""
    if size == "SMALL":
        return "solo"
    writes = [set(b["FILES"]["write"]) for b in briefs if b["FILES"]["write"]]
    disjoint = all(not (a & b) for i, a in enumerate(writes) for b in writes[i + 1:])
    return "team" if size == "LARGE" and len(writes) > 1 and disjoint else "scouted"
