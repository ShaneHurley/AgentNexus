"""Unified project SQLite database path and caller location recognition.

Unifies database resolution between CLI and IDE entry points so that both recognize
caller location and point to the exact same project SQLite database (.mark2/state.sqlite3).
"""
from __future__ import annotations

import os
from pathlib import Path

# Shared agent roles across Mark 2, Daily Coder, and IDE entry points
SHARED_ROLES = (
    "implementer",
    "test_author",
    "test_executor",
    "documenter",
    "code_reviewer",
    "researcher",
    "planner",
    "sizer",
    "alignment_checker",
    "brainstormer",
)

ROLE_ALIASES = {
    "test-author": "test_author",
    "test-executor": "test_executor",
    "code-reviewer": "code_reviewer",
    "alignment-checker": "alignment_checker",
}


def normalize_role(role: str) -> str:
    """Normalize role names between hyphenated IDE filenames and underscored identifiers."""
    cleaned = role.strip().lower()
    return ROLE_ALIASES.get(cleaned, cleaned.replace("-", "_"))


def find_project_root(start: str | Path | None = None) -> Path:
    """Recognize caller location by traversing upwards to find the project root.

    Searches starting from `start` (or Path.cwd()) for:
    1. A directory containing a `.mark2` directory (e.g. `.mark2/state.sqlite3` or `.mark2/local.json`).
    2. A directory containing `.git` that has or can host `.mark2`.
    3. Falls back to the resolved `start` directory.
    """
    current = Path(start or Path.cwd()).resolve()
    if current.is_file():
        current = current.parent

    # Traverse upwards looking for .mark2
    for directory in (current, *current.parents):
        if (directory / ".mark2").is_dir():
            return directory

    # Traverse upwards looking for .git boundary
    for directory in (current, *current.parents):
        if (directory / ".git").is_dir() or (directory / ".git").is_file():
            return directory

    return current


def resolve_project_db(location: str | Path | None = None, *, create: bool = False) -> Path:
    """Point to the exact same project SQLite database (e.g. .mark2/state.sqlite3).

    Both CLI and IDE entry points use this resolver to recognize caller location
    and ensure operations bind to the same private project database.
    """
    root = find_project_root(location)
    mark2_dir = root / ".mark2"
    if create and not mark2_dir.is_dir() and (root / ".git").exists():
        # Project root with git exists, ensure .mark2 directory path is established
        mark2_dir.mkdir(parents=True, exist_ok=True)
    return (mark2_dir / "state.sqlite3").resolve()
