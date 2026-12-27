"""mark3 witness: the only thing that accepts work. Verdict is PASS, FAIL or BROKEN with one line of reason."""
from . import gitcopy

PROTECTED_NAMES = ("conftest.py", "pytest.ini", "pyproject.toml", "setup.cfg", "tox.ini")


def verdict(repo, task_id, frozen_commit, candidate, commands, worktree=None, timeout=300, heldout=None):
    if worktree and gitcopy.git(worktree, "status", "--porcelain"):
        return "BROKEN", "dirty tree: candidate must be fully committed"
    changed = gitcopy.git(repo, "diff", "--name-only", f"{frozen_commit}..{candidate}").splitlines() if frozen_commit != candidate else []
    for f in changed:
        if f.startswith(f"acceptance/{task_id}/") or f.split("/")[-1] in PROTECTED_NAMES:
            return "FAIL", f"verifier changed: {f}"
    with gitcopy.check_copy(repo, candidate) as copy:
        for cmd in list(commands) + ([heldout] if heldout else []):
            v, code, out = gitcopy.run_check(copy, cmd, timeout)
            if v != "PASS": return v, f"{cmd} -> exit {code}: {out.strip()[-300:]}"
        return "PASS", f"{len(commands)} frozen check(s) passed on {candidate[:9]}"


def exit_code(v):
    return {"PASS": 0, "FAIL": 1, "BROKEN": 2}[v]
