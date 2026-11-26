#!/usr/bin/env python3
"""Canonical aggregate hash of src/, scripts/, and tests/.

Formula (byte-stable):
  mapping = {posix_relative_path: "sha256:" + SHA256(file_bytes).hexdigest()}
  for every regular non-symlink file under src/, scripts/, and tests/,
  excluding any path containing __pycache__, .pytest_cache, or a .egg-info
  component, and excluding *.pyc.
  Paths are relative to the Mark 2 root (the parent of this scripts/ directory),
  sorted by JSON object key order.
  source_tree_hash = "sha256:" + SHA256(json.dumps(mapping, sort_keys=True,
      separators=(",", ":")).encode("utf-8")).hexdigest()

This is the encoding that independently reproduced the Q5 report value
sha256:0a31b9ad999aefa4c4d3fc15a358404d28a15fefa5932b867921ae1f07973183 from
shadow commit 391240a. That Q5 value was left unchanged through Q6 source edits
and is therefore not the current tree.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
SKIP_PARTS = {"__pycache__", ".pytest_cache"}


def file_map(root=ROOT):
    mapping = {}
    for directory in ("src", "scripts", "tests"):
        base = Path(root) / directory
        if not base.exists():
            continue
        for path in sorted(base.rglob("*")):
            relative = path.relative_to(root).as_posix()
            if not path.is_file() or path.is_symlink():
                continue
            parts = set(path.parts)
            if parts & SKIP_PARTS or any(part.endswith(".egg-info") for part in path.parts):
                continue
            if relative.endswith(".pyc"):
                continue
            mapping[relative] = "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest()
    return mapping


def source_tree_hash(root=ROOT):
    payload = json.dumps(file_map(root), sort_keys=True, separators=(",", ":")).encode("utf-8")
    return "sha256:" + hashlib.sha256(payload).hexdigest()


if __name__ == "__main__":
    target = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else ROOT
    mapping = file_map(target)
    print(json.dumps({"status": "OK", "root": str(target), "files": len(mapping),
                      "source_tree_hash": source_tree_hash(target)}, sort_keys=True))
