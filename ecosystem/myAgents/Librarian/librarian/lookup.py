"""Section lookup: one entry per Markdown heading, ranked with SQLite FTS5 (BM25).

Where FTS5 is missing, a small Python scorer ranks the same rows.
"""
from __future__ import annotations

import json
import math
import re
import sqlite3
from collections import Counter
from pathlib import Path

from . import docsite, privacy, upkeep

STOP = frozenset("a an and are be by do does for from how i in is it me my of on or that the this to was what "
                 "when where which who why with".split())


VERSION = 2


def sections(text: str):
    """(slug, heading, level, first line, last line, body) for each heading, fences ignored."""
    lines = text.splitlines()
    heads, fenced = [], False
    for number, line in enumerate(lines, 1):
        if line.lstrip().startswith(("```", "~~~")):
            fenced = not fenced
            continue
        match = None if fenced else re.match(r"(#{1,6})\s+(.*?)\s*#*$", line)
        if match:
            heads.append((number, len(match[1]), match[2]))
    if not heads or any(line.strip() and not line.startswith("<!--") for line in lines[:heads[0][0] - 1]):
        heads.insert(0, (1, 0, ""))
    used = {}
    for i, (start, level, heading) in enumerate(heads):
        end = heads[i + 1][0] - 1 if i + 1 < len(heads) else len(lines)
        while end > start and (not lines[end - 1].strip() or lines[end - 1].startswith("<!--")):
            end -= 1
        name = docsite.slug(heading, used) if level else ""
        yield name, heading, level, start, max(end, start), "\n".join(lines[start - 1:end])


def has_fts5() -> bool:
    try:
        sqlite3.connect(":memory:").execute("CREATE VIRTUAL TABLE t USING fts5(x)")
        return True
    except sqlite3.OperationalError:
        return False


def connect(root: Path) -> sqlite3.Connection:
    folder = root / upkeep.HOME_DIR
    folder.mkdir(exist_ok=True)
    db = sqlite3.connect(folder / "lookup.sqlite")
    if db.execute("PRAGMA user_version").fetchone()[0] != VERSION:
        # The index is only a cache of the documents, so a new layout starts it again.
        for table in ("files", "sections", "words"):
            db.execute(f"DROP TABLE IF EXISTS {table}")
        db.execute(f"PRAGMA user_version={VERSION}")
    db.execute("CREATE TABLE IF NOT EXISTS files(path TEXT PRIMARY KEY, size INT, mtime INT, sha TEXT, old INT)")
    db.execute("CREATE TABLE IF NOT EXISTS sections(id INTEGER PRIMARY KEY, path TEXT, slug TEXT, heading TEXT,"
               " level INT, start INT, stop INT, body TEXT)")
    db.execute("CREATE INDEX IF NOT EXISTS sections_path ON sections(path)")
    if has_fts5():
        db.execute("CREATE VIRTUAL TABLE IF NOT EXISTS words USING fts5(heading, body, path)")
    return db


def update(root: Path) -> int:
    """Index new and changed documents, drop vanished ones. Returns how many were read."""
    db = connect(root)
    fts = has_fts5()
    known = {row[0]: row[1:] for row in db.execute("SELECT path, size, mtime, sha, old FROM files")}
    wanted = dict(docsite.documents(root, archived=True))
    changed = 0

    def drop(path):
        if fts:
            db.execute("DELETE FROM words WHERE rowid IN (SELECT id FROM sections WHERE path=?)", (path,))
        db.execute("DELETE FROM sections WHERE path=?", (path,))

    for path in set(known) - set(wanted):
        drop(path)
        db.execute("DELETE FROM files WHERE path=?", (path,))
    for path, old in wanted.items():
        try:
            info = (root / path).stat()
        except OSError:
            continue
        row = known.get(path)
        if row and (row[0], row[1], row[3]) == (info.st_size, info.st_mtime_ns, int(old)):
            continue
        sha = upkeep.file_hash(root / path)
        if not row or row[2] != sha or row[3] != int(old):
            drop(path)
            text = upkeep.read_text(root / path)
            # A document that looks as if it holds a password or key is not indexed at all.
            if text is not None and not privacy.find_secrets(text, Path(path).suffix):
                above = []
                for name, heading, level, start, stop, body in sections(text):
                    above = [item for item in above if item[0] < level] + [(level, heading)]
                    cursor = db.execute("INSERT INTO sections(path, slug, heading, level, start, stop, body)"
                                        " VALUES(?,?,?,?,?,?,?)", (path, name, heading, level, start, stop, body))
                    if fts:
                        db.execute("INSERT INTO words(rowid, heading, body, path) VALUES(?,?,?,?)",
                                   (cursor.lastrowid, " ".join(h for _, h in above), body, path))
            changed += 1
        db.execute("INSERT OR REPLACE INTO files VALUES(?,?,?,?,?)",
                   (path, info.st_size, info.st_mtime_ns, sha, int(old)))
    db.commit()
    db.close()
    return changed


_ROW = "s.path, s.slug, s.heading, s.level, s.start, s.stop, s.body, f.old"


def search(root: Path, question: str, archived: bool = False, limit: int = 20, fts: bool | None = None) -> list[tuple]:
    terms = re.findall(r"\w+", question.lower())
    terms = [t for t in terms if t not in STOP] or terms
    if not terms:
        return []
    db = connect(root)
    # A heading with nothing under it is no use as a result; its words are searched with its subsections.
    where = " AND (s.level=0 OR instr(s.body, char(10)) > 0)" + ("" if archived else " AND f.old=0")
    if has_fts5() if fts is None else fts:
        query = " OR ".join('"' + t.replace('"', '""') + '"' for t in dict.fromkeys(terms))
        rows = db.execute(f"SELECT {_ROW} FROM words JOIN sections s ON s.id=words.rowid JOIN files f ON f.path=s.path"
                          f" WHERE words MATCH ?{where} ORDER BY bm25(words, 5.0, 1.0, 2.0), s.path, s.start LIMIT ?",
                          (query, limit)).fetchall()
    else:
        everything = db.execute(f"SELECT {_ROW} FROM sections s JOIN files f ON f.path=s.path WHERE 1{where}").fetchall()
        counts = [Counter(re.findall(r"\w+", f"{r[0]} {(r[2] + ' ') * 5}{r[6]}".lower())) for r in everything]
        found = Counter(t for c in counts for t in set(terms) if c[t])
        scored = []
        for row, count in zip(everything, counts):
            size = sum(count.values())
            score = sum(math.log(1 + len(counts) / found[t]) * count[t] / (count[t] + 1 + size / 200)
                        for t in set(terms) if count[t])
            if score:
                scored.append((-score, row[0], row[4], row))
        rows = [item[3] for item in sorted(scored)[:limit]]
    db.close()
    return rows


def label(row) -> str:
    path, name, _, _, start, stop, _, old = row
    return f"{path}:{start}-{stop}" + (f" #{name}" if name else "") + (" [historical]" if old else "")


def toc(root: Path, only: str | None, archived: bool) -> list[str]:
    db = connect(root)
    rows = db.execute(f"SELECT {_ROW} FROM sections s JOIN files f ON f.path=s.path WHERE (f.old=0 OR ?)"
                      " ORDER BY s.path, s.start", (archived,)).fetchall()
    db.close()
    return [f"{label(r)}  {'  ' * max(r[3] - 1, 0)}{r[2] or '(top)'}" for r in rows
            if not only or r[0] == only or r[0].startswith(only.rstrip("/") + "/")]


def get(root: Path, target: str, archived: bool = False) -> str:
    """A whole file, or one section with its subsections, read from the file as it is now."""
    path, _, wanted = target.partition("#")
    db = connect(root)
    row = db.execute("SELECT old FROM files WHERE path=?", (path,)).fetchone()
    rows = db.execute("SELECT slug, heading, level, start, stop FROM sections WHERE path=? ORDER BY start",
                      (path,)).fetchall()
    db.close()
    if not row or not rows:
        raise upkeep.Refused(f"Not an indexed document: {path}. See `toc`.")
    if row[0] and not archived:
        raise upkeep.Refused(f"{path} is historical. Add --archived to read it.")
    lines = (upkeep.read_text(root / path) or "").splitlines()
    start, stop = 1, len(lines)
    if wanted:
        hit = next((i for i, r in enumerate(rows) if r[0] == wanted.lower()), None)
        if hit is None:
            hit = next((i for i, r in enumerate(rows) if r[1].lower() == wanted.lower()), None)
        if hit is None:
            raise upkeep.Refused(f"No section {wanted!r} in {path}. See `toc {path}`.")
        level, start, stop = rows[hit][2], rows[hit][3], rows[hit][4]
        for after in rows[hit + 1:]:
            if not level or after[2] <= level:
                break
            stop = after[4]
    mark = " [historical]" if row[0] else ""
    return f"{path}:{start}-{stop}{mark}\n" + "\n".join(lines[start - 1:stop])


def context(root: Path, question: str, budget: int, archived: bool = False) -> str:
    """The best sections that fit in about `budget` tokens (4 characters each)."""
    room = max(budget, 1) * 4
    parts = []
    for row in search(root, question, archived, limit=40):
        part = f"{label(row)}\n{row[6]}\n"
        if len(part) + 1 <= room:
            parts.append(part)
            room -= len(part) + 1
        elif not parts:
            kept = row[6][:max(room - len(label(row)) - 20, 0)].rsplit("\n", 1)[0]
            stop = row[4] + kept.count("\n")
            parts.append(f"{label((*row[:5], stop, kept, row[7]))}\n{kept}\n[cut to fit the budget]\n")
            break
    return "\n".join(parts)


def run(root: Path, args) -> int:
    update(root)
    if args.command == "toc":
        print("\n".join(toc(root, args.path, args.archived)) or "No documents.")
    elif args.command == "find":
        rows = search(root, " ".join(args.words), args.archived, limit=10)
        for row in rows:
            first = next((l.strip() for l in row[6].splitlines()[1:] if l.strip() and not l.startswith("<!--")), "")
            print(f"{label(row)}  {row[2]}\n    {first[:160]}")
        if not rows:
            print("No matches.")
    elif args.command == "get":
        print(get(root, args.target, args.archived))
    else:
        print(context(root, " ".join(args.question), args.budget, args.archived) or "No matches.")
    return 0
