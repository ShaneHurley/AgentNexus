"""Labels for duplicate files and version families in a plan."""
from __future__ import annotations

import posixpath
import re
from collections import defaultdict


_SEPARATORS = re.compile(r"[\s_\-.()]+")
_REMOVED = re.compile(r"v?\d+|final|draft|copy")
_NUMBER = re.compile(r"v?(\d+)")


def label_rows(rows):
    """Set and return labels for rows, using only their recorded metadata."""
    labels = defaultdict(list)
    duplicates = defaultdict(list)
    families = defaultdict(list)

    for row in rows:
        path = row["path"]
        size = row.get("size")
        digest = row.get("sha256", "")
        if path.endswith("/") or size in (None, ""):
            continue
        size = int(size)
        if row.get("action") != "leave":
            if size > 0 and digest:
                duplicates[(size, digest)].append(path)
            folder, filename = posixpath.split(path)
            stem, extension = posixpath.splitext(filename)
            tokens = [token for token in _SEPARATORS.split(stem.lower()) if token]
            family = " ".join(token for token in tokens if not _REMOVED.fullmatch(token))
            if family:
                families[(folder, extension.lower(), family)].append((path, row, tokens))

    for members in duplicates.values():
        if len(members) > 1:
            original = min(members)
            for path in members:
                if path != original:
                    labels[path].append(f"duplicate of {original}")

    for (_, _, family), members in families.items():
        if len(members) < 2:
            continue
        for path, _, _ in members:
            labels[path].append(f'version of "{family}"')

        def newest_key(member):
            path, row, tokens = member
            numbers = [int(match.group(1)) for token in tokens
                       if (match := _NUMBER.fullmatch(token))]
            mtime = row.get("mtime_ns")
            return (-(int(mtime) if mtime not in (None, "") else 0),
                    -max(numbers, default=0), -int("final" in tokens), path)

        newest = min(members, key=newest_key)[0]
        labels[newest][-1] += "; likely newest (suggestion)"

    for row in rows:
        row["label"] = "; ".join(labels[row["path"]])
    return rows
