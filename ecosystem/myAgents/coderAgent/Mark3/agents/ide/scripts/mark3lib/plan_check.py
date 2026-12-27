"""mark3 plan check: validate, prove each check fails now for its stated reason, freeze acceptance/<id>/ in its own commit."""
import json
from pathlib import Path
from . import gitcopy, schemas


def prove(repo, base, check, timeout=300):
    """Return (ok, reason). Runs in a fresh copy at base with only the check's files added."""
    with gitcopy.check_copy(repo, base) as copy:
        for f in check["files"]:
            p = copy / f["path"]; p.parent.mkdir(parents=True, exist_ok=True); p.write_text(f["content"])
        verdict, code, out = gitcopy.run_check(copy, check["command"], timeout)
        if verdict == "BROKEN": return False, f"BROKEN: {check['id']} cannot run (exit {code})"
        if check["kind"] == "new-behaviour":
            if verdict == "PASS": return False, f"NON-DISCRIMINATING: {check['id']} passes on the base commit"
            if check["expect_fail"] not in out: return False, f"WRONG-REASON: {check['id']} fails without printing {check['expect_fail']!r}"
        elif verdict != "PASS": return False, f"refactor check {check['id']} fails on the base commit"
        return True, "ok"


def run(repo, plan, task_id, base, timeout=300, freeze=True):
    """Return (code, messages, frozen_commit). 0 ok, 1 plan refused, 2 a check is BROKEN."""
    problems = schemas.validate("plan", plan)
    if problems: return 1, problems, None
    ids = {c["id"] for c in plan["checks"]}
    for b in plan["briefs"]:
        for d in b["DONE_WHEN"]:
            if d.split(":", 1)[1] not in ids: problems.append(f"rule 2: {b['brief_id']} names unknown {d}")
    if problems: return 1, problems, None
    broken = []
    for c in plan["checks"]:
        ok, why = prove(repo, base, c, timeout)
        if not ok: (broken if why.startswith("BROKEN") else problems).append(why)
    if broken: return 2, broken + problems, None
    if problems: return 1, problems, None
    if not freeze: return 0, ["ok"], None
    for c in plan["checks"]:
        for f in c["files"]:
            p = Path(repo) / f["path"]; p.parent.mkdir(parents=True, exist_ok=True); p.write_text(f["content"])
    folder = f"acceptance/{task_id}"
    gitcopy.git(repo, "add", "--", folder)
    ident = [] if gitcopy.git(repo, "config", "user.email", check=False) else ["-c", "user.name=mark3", "-c", "user.email=mark3@local"]
    gitcopy.git(repo, *ident, "commit", "-q", "-m", f"mark3: freeze checks for {task_id}", "--only", "--", folder)
    return 0, ["ok"], gitcopy.git(repo, "rev-parse", "HEAD")
