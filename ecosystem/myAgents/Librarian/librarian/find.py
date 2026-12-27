"""Search Librarian copy records without opening copied files."""
from __future__ import annotations

import json
from pathlib import Path


def search(words: str, copies) -> int:
    terms = words.casefold().split()
    matches = []
    for copy in copies:
        folder = Path(copy)
        record_path = folder / "LIBRARIAN" / "record.json"
        if not record_path.is_file():
            raise SystemExit(f"No LIBRARIAN/record.json in {folder}")
        try:
            record = json.loads(record_path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise SystemExit(f"Could not read {record_path}: {exc}") from exc
        for entry in record.get("files", []):
            if entry.get("action") == "leave":
                continue
            label = entry.get("label") or ""
            searchable = " ".join((entry.get("path") or "", entry.get("destination") or "",
                                   entry.get("description") or "", label)).casefold()
            if all(term in searchable for term in terms):
                matches.append((entry.get("destination") or "", str(folder.resolve()), label))
    if matches:
        for match in matches:
            print("\t".join(match))
    else:
        print("No matches.")
    return 0
