"""Write copy inventory pages and check whether their files have changed."""
from __future__ import annotations

import json
import posixpath
import re
import stat
import time
from collections import Counter, defaultdict
from pathlib import Path
from urllib.parse import quote

from . import plan


_PLAIN_MARKDOWN = str.maketrans({"&": "&amp;", "<": "&lt;", "[": "&#91;", "]": "&#93;", "`": "&#96;"})
_VERSION = re.compile(r'(?:^|; )version of "')


def link(target: Path, parent: Path, label: str) -> str:
    return f"[{label}]({quote(posixpath.relpath(target, parent))})"


def literal(text: str) -> str:
    """Quote file excerpts as plain Markdown text on one line."""
    return " ".join(text.splitlines()).translate(_PLAIN_MARKDOWN)


def code(path: str) -> str:
    ticks = "`" * (1 + max((len(run) for run in re.findall(r"`+", path)), default=0))
    if path.startswith((" ", "`")) or path.endswith((" ", "`")):
        path = f" {path} "
    return f"{ticks}{path}{ticks}"


def capped(items: list[str], limit: int, more: str) -> list[str]:
    if len(items) <= limit:
        return items
    return items[:limit] + [f"- and {len(items) - limit} more, see {more}"]


def _with_top_folders(folders) -> set:
    """Each top folder gets a page too, even when all its files are in subfolders."""
    return set(folders) | {folder.split("/", 1)[0] for folder in folders if folder}


def _folder_pages(folders) -> dict[str, Path]:
    stems = {folder: Path("folders") / (folder or "_top") for folder in folders}
    directories = {str(parent).casefold() for stem in stems.values() for parent in stem.parents}
    reserved = directories | {f"{stem}.md".casefold() for stem in stems.values()}
    used = set()
    paths = {}
    for folder, stem in sorted(stems.items()):
        page = f"{stem}.md"
        if page.casefold() in directories or page.casefold() in used:
            number = 2
            page = f"{stem}-{number}.md"
            while page.casefold() in reserved:
                number += 1
                page = f"{stem}-{number}.md"
        paths[folder] = Path(page)
        used.add(page.casefold())
        reserved.add(page.casefold())
    return paths


def _folder_note(folder: str, entries: list) -> str:
    """One line on what a top folder holds: its README's first words, else the most common file types."""
    guide = f"{folder}/readme.md" if folder else "readme.md"
    for path, row in entries:
        if path.lower() == guide and row["description"]:
            note = literal(row["description"])
            break
    else:
        kinds = Counter(posixpath.splitext(path)[1].lower() or "no extension" for path, _ in entries)
        note = ", ".join(f"{n} {kind}" for kind, n in kinds.most_common(3))
    return note if note.endswith((".", "!", "?")) else note + "."


def _write_page(target: Path, lines: list[str]) -> None:
    # Excerpts and paths may also refer to files in the archive.
    lines = [line + " (archived)" if "_archive/" in line and not re.search(r"\barchived\b", line, re.I) else line
             for line in lines]
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("x", encoding="utf-8") as page:
        page.write("\n".join(lines).rstrip() + "\n")


def write(notes: Path, front: Path, name: str, files: list[dict], texts: dict,
          recent: list[str], overview: str) -> None:
    """Write the front page, index, and pages for folders holding copied files."""
    by_folder = defaultdict(list)
    copied = dict(sorted((row["destination"], row) for row in files if row["destination"]))
    archived_sources = {row["path"] for path, row in copied.items() if path.startswith("_archive/")}
    for path, row in copied.items():
        by_folder[posixpath.dirname(path)].append((path, row))

    index_path = notes / "INDEX.md"
    index = ["# Every copied file", ""]
    folders = []
    pages = _folder_pages(_with_top_folders(by_folder))
    for folder, page in pages.items():
        entries = by_folder.get(folder, [])
        display = code(folder + "/") if folder else "top level"
        archived = folder == "_archive" or folder.startswith("_archive/")
        title = ("Archived files in " if archived else "Files in ") + display
        target = notes / page
        inside = sorted(f for f in pages if f != folder and folder and f.startswith(folder + "/"))
        if "/" not in folder:  # The front page names every top folder once, with everything inside it.
            every = entries + [item for f in inside for item in by_folder.get(f, [])]
            folders.append(f"- {'archived ' if archived else ''}{display} ({len(every)} files): "
                           f"{_folder_note(folder, every)} {link(target, front.parent, 'Folder page')}")
        subfolders = [f"- {code(f + '/')}: {link(notes / pages[f], target.parent, 'folder page')}" for f in inside]
        details = []
        for path, row in entries:
            detail = code(path)
            if row["description"]:
                detail += f": {literal(row['description'])}"
            label = row["label"]
            if label:
                detail += f"; {literal(label)}"
                if label.startswith("duplicate of "):
                    original = label.removeprefix("duplicate of ").partition('; version of "')[0]
                    if original in archived_sources:
                        detail += " (archived original)"
            details.append(f"- {detail}")
        index += [f"## {title}", "", link(target, notes, "Folder page"), "", *details, ""]
        _write_page(target, [f"# {title}", "", link(index_path, target.parent, "Back to the index"), "", *subfolders, *details])
    _write_page(index_path, index)

    index_link = link(index_path, front.parent, "the index")
    start = [f"# {literal(name)}: start here", "",
             f"Made by Librarian on {time.strftime('%B %d, %Y')}. "
             f"See {index_link} for every copied file.", ""]
    readme = next((p for p in copied if "/" not in p and p.lower().startswith("readme")
                   and copied[p]["description"]), "")
    if readme:
        start += ["## What it is", "", f"{literal(copied[readme]['description'])} (from {code(readme)})", ""]
    if overview:
        start += ["## Overview written by AI (check before relying on it)", "",
                  literal(overview), ""]
    start += ["## The folders", "", *capped(folders, 15, index_link), ""]

    commands = []
    for path, row in copied.items():
        if path == "package.json":
            scripts = re.search(r'"scripts"\s*:\s*\{([^}]*)\}', texts.get(row["path"], ""))
            if scripts:
                for script, command in re.findall(r'"([^"]+)"\s*:\s*"([^"]*)"', scripts[1]):
                    commands.append(f"- {code('npm run ' + script)}: {code(command)}")
        # A script that was loose at the top of the source is still how to run it after moving to scripts/.
        elif path.endswith((".command", ".sh")) and ("/" not in path or (
                "/" not in row["path"] and path == f"scripts/{row['path']}")):
            desc = f": {literal(row['description'])}" if row["description"] else ""
            commands.append(f"- {code(path)}{desc}")
    if commands:
        start += ["## How to run it", "", *capped(commands, 7, index_link), ""]

    archived = []
    old = []
    for path, row in copied.items():
        label = row["label"]
        possibly_old = _VERSION.search(label) and not label.endswith("; likely newest (suggestion)")
        if path.startswith("_archive/"):
            marker = " (possibly old)" if possibly_old else ""
            archived.append(f"- archived {code(path)}{marker}")
        elif possibly_old:
            old.append(f"- {code(path)} (possibly old)")
    start += ["## Archived or possibly old", ""]
    if archived:
        start += [*capped(archived, 5, index_link), ""]
    if old:
        start += [*capped(old, 5, index_link), ""]
    if not archived and not old:
        start += ["No archived or possibly old files were identified.", ""]
    start += ["## Where you left off", "", *recent]
    _write_page(front, start)


def stale(copy: Path) -> list[str]:
    record_path = copy / "LIBRARIAN" / "record.json"
    try:
        record = json.loads(record_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise SystemExit(f"Cannot read copy record {record_path}: {exc}") from exc
    source = Path(record["source"])
    rows = [row for row in record["files"] if row["destination"]]
    pages = _folder_pages(_with_top_folders({posixpath.dirname(row["destination"]) for row in rows}))
    stale_pages = set()
    for row in rows:
        dest = row["destination"]
        source_file, copy_file = source / row["path"], copy / dest
        try:
            info = source_file.stat()
            metadata_changed = (info.st_size, info.st_mtime_ns) != (row["size"], row["mtime_ns"])
            changed = not stat.S_ISREG(info.st_mode) or (
                metadata_changed and plan.file_hash(source_file) != row["sha256"])
            changed = changed or not copy_file.is_file() or plan.file_hash(copy_file) != row["copy_sha256"]
        except OSError:
            changed = True
        if changed:
            stale_pages.add((Path("LIBRARIAN") / pages[posixpath.dirname(dest)]).as_posix())
    return sorted(stale_pages)
