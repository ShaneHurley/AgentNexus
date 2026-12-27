"""Deterministic identities for approved commands and repository state."""
from __future__ import annotations
import hashlib
import json
import subprocess
from pathlib import Path

GATE_VERSION = 2

def command_spec(entry):
    return entry if isinstance(entry, dict) else {"argv": entry}

def repository_inventory(repo):
    """Include tracked and untracked files, including changes hidden from git diff."""
    root = Path(repo).resolve()
    result = subprocess.run(["git", "-c", "core.fsmonitor=false", "-c", "core.hooksPath=/dev/null",
                             "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
                            cwd=root, capture_output=True, check=True)
    inventory = {}
    for raw in result.stdout.split(b"\0"):
        if not raw: continue
        name = raw.decode("utf-8", errors="surrogateescape")
        path = root / name
        if path.is_symlink():
            inventory[name] = {"symlink": str(path.readlink())}
        elif path.is_file():
            inventory[name] = {"sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                               "executable": bool(path.stat().st_mode & 0o111)}
        else:
            inventory[name] = None
    return inventory

def changed_paths(before, after):
    return sorted(name for name in before.keys() | after.keys() if before.get(name) != after.get(name))

def inventory_hash(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
