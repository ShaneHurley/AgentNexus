"""Editable file plans for the tidy command."""
from __future__ import annotations

import csv
import hashlib
import io
import posixpath
import stat
from pathlib import Path

HEADER = ("path", "action", "destination", "label", "reason", "size", "sha256")
SECRET = "may hold passwords or keys"
NO_CONTENT = {"could not be read", "shortcut (symbolic link)", "special file",
              "only in the cloud, not downloaded"}


def file_hash(path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def cloud_only(info) -> bool:
    return bool(getattr(info, "st_flags", 0) & 0x40000000)


def inventory(root, kept, left, destinations, returned, prior=None):
    prior = prior or {}
    rows = {}
    for path in kept.keys() | left.keys():
        if any(char in path for char in "\t\r\n"):
            raise SystemExit(f"Plan row {path!r} has a name containing a tab or newline.")
        action = "keep" if path in kept else "leave"
        reason = left.get(path, "")
        if path in returned:
            reason = f"brought back: named in {returned[path][0]}"
        row = dict(path=path, action=action, destination=destinations.get(path, ""),
                   label="", reason=reason, size=None, mtime_ns=None, sha256="")
        source = root / path
        try:
            info = source.lstat()
            if stat.S_ISDIR(info.st_mode):
                row["path"] += "/"
            elif stat.S_ISREG(info.st_mode):
                row.update(size=info.st_size, mtime_ns=info.st_mtime_ns)
                if reason not in NO_CONTENT and not cloud_only(info):
                    old = prior.get(path)
                    if old and (old.get("size"), old.get("mtime_ns")) == (info.st_size, info.st_mtime_ns):
                        row["sha256"] = old.get("sha256", "")
                    else:
                        row["sha256"] = file_hash(source)
        except OSError:
            pass  # A survey entry can exist without any readable file bytes.
        rows[row["path"]] = row
    return dict(sorted(rows.items()))


def write(path, rows):
    data = io.StringIO(newline="")
    quoted = csv.writer(data, delimiter="\t", lineterminator="\n", quoting=csv.QUOTE_ALL)
    data.write("\t".join(HEADER) + "\n")
    for row in rows:
        # Paths containing tabs or newlines are rejected by inventory; quote characters
        # in labels are ordinary text and should remain visible in the TSV.
        values = ["" if row[key] is None else str(row[key]) for key in HEADER]
        if row["path"].startswith("#"):
            quoted.writerow(values)
        else:
            data.write("\t".join(values) + "\n")
    try:
        encoded = data.getvalue().encode("utf-8")
        with path.open("xb") as output:
            output.write(encoded)
    except (OSError, UnicodeError) as exc:
        raise SystemExit(f"Cannot write plan {path}: {exc}") from exc


def read(path):
    try:
        with path.open(encoding="utf-8", newline="") as source:
            lines = [line for line in source if line.strip() and not line.startswith("#")]
    except (OSError, UnicodeError) as exc:
        raise SystemExit(f"Cannot read plan {path}: {exc}") from exc
    reader = csv.reader(lines, delimiter="\t", strict=True)
    try:
        header = next(reader, [])
        if len(header) != len(set(header)) or not set(HEADER).issubset(header):
            raise SystemExit("Plan header must include each column once: " + "\t".join(HEADER))
        rows = []
        for number, values in enumerate(reader, 2):
            if len(values) != len(header):
                raise SystemExit(f"Plan row {number} has the wrong number of columns.")
            rows.append(dict(zip(header, values)))
        return rows
    except csv.Error as exc:
        raise SystemExit(f"Cannot read plan row {reader.line_num}: {exc}") from exc


def validate(rows, expected):
    found, destinations = {}, {}
    for number, row in enumerate(rows, 2):
        path, action = row["path"], row["action"]
        name = f"Plan row {number} ({path})"
        if path in found:
            raise SystemExit(f"{name} duplicates a source path.")
        if path not in expected:
            raise SystemExit(f"{name} is not a current survey entry.")
        if action not in {"keep", "archive", "leave"}:
            raise SystemExit(f"{name} has unknown action {action!r}.")
        current = expected[path]
        size = current["size"]
        if row["size"] != ("" if size is None else str(size)) or row["sha256"] != current["sha256"]:
            raise SystemExit(f"{name} changed since the plan was written.")
        if path.endswith("/") and action != "leave":
            raise SystemExit(f"{name} cannot keep or archive a folder.")
        dest = "_archive/" + path if action == "archive" else row["destination"]
        if current["reason"] == SECRET:
            action, dest, row["reason"] = "leave", "", SECRET
        if action == "keep" and not dest:
            raise SystemExit(f"{name} has an empty destination.")
        if dest:
            if (Path(dest).is_absolute() or any(char in dest for char in "\0\t\r\n")
                    or any(part in {".", ".."} for part in dest.split("/"))):
                raise SystemExit(f"{name} has an unsafe destination {dest!r}.")
            dest = posixpath.normpath(dest)
            key = dest.casefold()
            reserved_front = key.split("/", 1)[0] == "start_here.md" and dest != path
            if key.startswith("librarian") or reserved_front:
                raise SystemExit(f"{name} targets a reserved path {dest!r}.")
        if action != "leave":
            if not current["sha256"]:
                raise SystemExit(f"{name} has no readable regular file to copy.")
            if key in destinations:
                raise SystemExit(f"{name} shares a destination with row {destinations[key]}.")
            destinations[key] = path
        found[path] = dict(row, action=action, destination=dest if action != "leave" else "",
                           size=size, mtime_ns=current["mtime_ns"])
    missing = expected.keys() - found.keys()
    if missing:
        raise SystemExit(f"Plan row missing for {min(missing)}.")
    copied_hashes = {}
    for path, row in found.items():
        if row["action"] != "leave" and row["size"] is not None and row["size"] > 0 and row["sha256"]:
            copied_hashes.setdefault((row["size"], row["sha256"]), []).append(path)
    for path, row in found.items():
        if row["action"] != "leave" or expected[path]["action"] == "leave":
            continue
        key = (row["size"], row["sha256"])
        if row["size"] is None or row["size"] <= 0 or len(copied_hashes.get(key, ())) == 0:
            raise SystemExit(f"Plan row ({path}) cannot be left out unless it is an exact duplicate of a copied file.")
    for dest, path in destinations.items():
        parent = posixpath.dirname(dest)
        while parent:
            if parent in destinations:
                raise SystemExit(f"Plan row ({path}) needs a folder at the destination of row {destinations[parent]}.")
            parent = posixpath.dirname(parent)
    return found
