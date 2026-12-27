"""Record reuse and change reporting for tidy reruns."""
from __future__ import annotations

import json
from pathlib import Path

from . import plan


def read_record(copy: Path) -> dict:
    path = copy / "LIBRARIAN" / "record.json"
    try:
        record = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(record, dict) or not isinstance(record.get("files"), list):
            raise ValueError("record must contain a files list")
        return record
    except (OSError, UnicodeError, json.JSONDecodeError, ValueError) as exc:
        raise SystemExit(f"Cannot read copy record {path}: {exc}") from exc


def old_files(record: dict) -> dict:
    return {row["path"]: row for row in record["files"] if isinstance(row, dict) and "path" in row}


def carried_rows(rows: dict, previous: dict) -> dict:
    """Apply the recorded owner choices to current plan rows."""
    for path, row in rows.items():
        old = previous.get(path)
        if old is None:
            continue
        if row["reason"] == plan.SECRET:
            row.update(action="leave", destination="", reason=plan.SECRET)
            continue
        action = old.get("action", row["action"])
        if action in {"keep", "archive", "leave"}:
            row["action"] = action
            row["destination"] = old.get("destination", row["destination"]) or ""
    return rows


def changes(source_rows: dict, previous: dict, old_copy: Path) -> dict:
    current_paths = {path for path, row in source_rows.items() if row["size"] is not None}
    previous = {path: row for path, row in previous.items() if row.get("size") is not None}
    old_paths = set(previous)
    added = sorted(current_paths - old_paths)
    removed = sorted(old_paths - current_paths)
    changed = sorted(path for path in current_paths & old_paths
                     if (source_rows[path]["size"], source_rows[path]["mtime_ns"])
                     != (previous[path].get("size"), previous[path].get("mtime_ns")))
    edited = []
    for path, row in previous.items():
        dest = row.get("destination", "")
        expected = row.get("copy_sha256", "")
        if not dest or not expected:
            continue
        copied = old_copy / dest
        try:
            if copied.is_file() and plan.file_hash(copied) != expected:
                edited.append(dest)
        except OSError:
            edited.append(dest)
    return {"added": added, "changed": changed, "removed": removed,
            "edited_in_old_copy": sorted(edited)}


def report(changeset: dict) -> str:
    headings = (("Added", "added"), ("Changed", "changed"), ("Removed", "removed"),
                ("Edited in old copy", "edited_in_old_copy"))
    lines = ["# Changes since the previous copy", ""]
    for title, key in headings:
        items = changeset[key]
        lines.extend([f"## {title} ({len(items)})", ""])
        lines.extend(f"- `{path}`" for path in items)
        if not items:
            lines.append("- None")
        lines.append("")
    return "\n".join(lines)
