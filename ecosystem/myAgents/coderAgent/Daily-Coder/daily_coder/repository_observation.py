"""A bounded view of the same worktree and index for planning and first write."""
from __future__ import annotations

import hashlib
import subprocess

from .execution_evidence import inventory_hash, repository_inventory
from .tool_broker import ToolDenied


def observe(broker):
    def git(*args, allow_unborn=False):
        result = subprocess.run(["git", "-c", "core.fsmonitor=false", "-c", "core.hooksPath=/dev/null",
                                 *args], cwd=broker.repo, capture_output=True, timeout=30)
        if allow_unborn and result.returncode == 1:
            return b""
        result.check_returncode()
        return result.stdout

    files = repository_inventory(broker.repo)
    status = git("status", "--porcelain=v1", "--no-renames", "--untracked-files=all", "-z")
    index = git("ls-files", "--stage", "-z")
    revision = git("rev-parse", "--verify", "--quiet", "HEAD", allow_unborn=True).strip().decode("ascii")
    entries = []
    for record in status.split(b"\0"):
        if not record or len(entries) >= 12:
            continue
        try:
            name = record[3:].decode("utf-8")
            broker.safe_path(name)
        except (UnicodeError, ToolDenied, OSError):
            continue
        entries.append({"xy": record[:2].decode("ascii"), "path": name})
    return {"staged_count": sum(r[:1] not in {b" ", b"?"} for r in status.split(b"\0") if r),
            "unstaged_count": sum(r[1:2] not in {b" ", b"?"} for r in status.split(b"\0") if r),
            "untracked_count": sum(r.startswith(b"??") for r in status.split(b"\0")),
            "revision": revision or None, "index_sha256": hashlib.sha256(index).hexdigest(),
            "inventory_sha256": inventory_hash(files), "status_sha256": hashlib.sha256(status).hexdigest(),
            "file_count":len(files), "status_count":status.count(b"\0"), "status_preview":entries,
            "coverage":"Git index, tracked files and nonignored untracked files. Ignored occupants are checked at the write target."}

def plan_targets(broker, plan):
    from pathlib import Path
    from .tool_broker import file_sha
    targets = {}
    for unit in plan.get("change_units", []):
        name = unit["file"]
        target = broker.safe_path(name, write=True, plan_allowlist=plan["file_allowlist"])
        lexical = broker.repo / Path(name)
        if lexical != target or lexical.is_symlink():
            raise ToolDenied("plan target traverses an alias; review the resolved path")
        if target.is_file():
            targets[name] = {"state": "file", "sha256": file_sha(target)}
        else:
            targets[name] = {"state": "occupied" if target.exists() else "absent"}
        if unit.get("operation") == "create" and targets[name]["state"] != "absent":
            raise ToolDenied("planned create target already exists: " + name)
    return targets
