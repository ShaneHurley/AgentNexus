"""Verify a scout map without a model: argv only, rg/grep only, 10-second timeout per search."""
import json, re, shlex, subprocess
from pathlib import Path

ALLOWED = {"rg", "grep"}
BAD_FLAGS = {"--pre", "--pre-glob", "-r", "--replace", "--files-with-matches-and-delete", "--no-config"}


def argv_for(command):
    argv = shlex.split(command)
    if not argv or argv[0] not in ALLOWED: raise ValueError(f"only rg or grep may run, got {argv[:1]}")
    if any(a in BAD_FLAGS or a.startswith("--pre") for a in argv[1:]): raise ValueError("flag not allowed in a map search")
    for a in argv[1:]:
        if a.startswith(("/", "~")) or ".." in Path(a).parts: raise ValueError(f"path outside the repo not allowed: {a}")
    return argv


def count_hits(command, cwd, timeout=10):
    """Return (hit_count, first_five_lines). rg/grep exit 1 means zero hits."""
    argv = argv_for(command)
    proc = subprocess.run(argv, cwd=cwd, capture_output=True, text=True, timeout=timeout, shell=False)
    if proc.returncode not in (0, 1): raise RuntimeError(proc.stderr.strip()[:200] or f"exit {proc.returncode}")
    lines = [l for l in proc.stdout.splitlines() if l.strip()]
    return len(lines), lines[:5]


def sweep(symbol, cwd):
    """Independent files mentioning the symbol by word and as a quoted string."""
    files = set()
    for argv in (["rg", "-l", "-w", "--", symbol], ["rg", "-l", "-F", "--", f'"{symbol}"'], ["rg", "-l", "-F", "--", f"'{symbol}'"]):
        p = subprocess.run(argv, cwd=cwd, capture_output=True, text=True, timeout=10)
        files.update(l for l in p.stdout.splitlines() if l)
    return files


def verify(scoutmap, repo, head=None, changed_since=()):
    """Return the map-verify report: ok, drift, missed, stale, unknown, broken_tests."""
    repo, rep = Path(repo), {"ok": [], "drift": [], "missed": [], "stale": False, "unknown": [], "broken_tests": []}
    mapped = {e["file"] for e in scoutmap["entry_points"]} | {c["file"] for c in scoutmap["touch_candidates"]}
    if head and head != scoutmap["base_commit"] and mapped & set(changed_since):
        rep["stale"] = True
    for e in scoutmap["entry_points"]:
        path = repo / e["file"]
        try:
            lines = path.read_text(errors="replace").splitlines()
            window = lines[max(0, e["line"] - 4): e["line"] + 3]
            good = 1 <= e["line"] <= len(lines) and any(e["symbol"] in l for l in window)
        except OSError:
            good = False
        (rep["ok"] if good else rep["drift"]).append(e["id"])
    for c in scoutmap["callers"]:
        try:
            n, first = count_hits(c["command"], repo)
        except (ValueError, RuntimeError, subprocess.TimeoutExpired) as err:
            rep["drift"].append({"symbol": c["symbol"], "error": str(err)}); continue
        if n == c["count"]: rep["ok"].append(c["symbol"])
        else: rep["drift"].append({"symbol": c["symbol"], "claimed": c["count"], "actual": n, "first": first})
    for s in {e["symbol"] for e in scoutmap["entry_points"]}:
        try: extra = sorted(sweep(s, repo) - mapped - {t["file"] for t in scoutmap["tests"]})
        except (OSError, subprocess.TimeoutExpired): extra = []
        rep["missed"] += [f for f in extra if f not in rep["missed"]]
    rep["unknown"] = [c["file"] for c in scoutmap["touch_candidates"] if c["confidence"] < 0.7]
    for t in scoutmap["tests"]:
        if not (repo / t["file"]).exists(): rep["broken_tests"].append(t["file"])
    return rep


def exit_code(rep):
    return 2 if rep["broken_tests"] else 1 if rep["drift"] or rep["missed"] or rep["stale"] else 0
