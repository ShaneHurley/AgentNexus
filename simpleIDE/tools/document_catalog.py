"""Archive project papers and plans as original bytes and searchable simpleIDE records."""
import argparse
import hashlib
import io
import re
import sqlite3
import sys
from pathlib import Path
from xml.etree import ElementTree as ET
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "core"))
import sx

NS = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
TOPICS = {
    "acceptance": r"accept|closure|close|verdict|judgment|waiver",
    "recovery": r"recover|restore|migrat|upgrad|cutover|replay",
    "delegation": r"delegat|handoff|specialist|worker|governed|bridge",
    "measurement": r"cost|token|usage|measur|pilot|comparison",
    "verification": r"check|test|verif|evidence|qualif",
    "storage": r"ledger|store|schema|sqlite|database|storage",
}


def paragraphs(data, suffix):
    if suffix == ".md":
        fenced = None
        for line in data.decode("utf-8-sig").splitlines():
            marker = re.match(r"^\s{0,3}(`{3,}|~{3,})", line)
            if marker:
                run = marker[1]
                if fenced is None:
                    fenced = run
                elif run.startswith(fenced) and not line.strip().strip(run[0]):
                    fenced = None
            heading = re.match(r"^#{1,3}\s+(.+)", line) if not fenced else None
            step = re.match(r"^\d+\. \*\*(.+?)\*\* (.+)", line) if not fenced else None
            if step:
                yield True, step[1]
                yield False, step[2]
            else:
                yield bool(heading), heading[1] if heading else line
    else:
        with ZipFile(io.BytesIO(data)) as doc:
            root = ET.fromstring(doc.read("word/document.xml"))
        for paragraph in root.iter(NS + "p"):
            style = paragraph.find("./" + NS + "pPr/" + NS + "pStyle")
            heading = style is not None and style.get(NS + "val") in ("Heading1", "Title")
            yield heading, "".join(n.text or "" for n in paragraph.iter(NS + "t"))


def sections(data, suffix):
    title, lines = "Opening", []
    for heading, value in paragraphs(data, suffix):
        if heading:
            if lines or title != "Opening":
                yield title, "\n".join(lines)
            title, lines = value, []
        else:
            lines.append(value)
    yield title, "\n".join(lines)


def archive(con, path, tags):
    suffix = path.suffix.lower()
    if suffix not in (".md", ".docx"):
        raise ValueError("supported sources are .md and .docx")
    data = path.read_bytes()
    digest = hashlib.sha256(data).hexdigest()
    task_key = hashlib.sha256((path.name + "/" + digest).encode()).hexdigest()
    task = "doc-" + task_key[:20]
    with sx.transaction(con):
        con.execute("CREATE TABLE IF NOT EXISTS document_source (task TEXT PRIMARY KEY, name TEXT NOT NULL,"
                    "sha256 TEXT NOT NULL, original BLOB NOT NULL, UNIQUE(name,sha256))")
        old = con.execute("SELECT 1 FROM document_source WHERE task=?", (task,)).fetchone()
        if old:
            print(task, path.name, "already archived")
            return
        con.execute("INSERT INTO document_source VALUES(?,?,?,?)", (task, path.name, digest, data))
        for i, (heading, body) in enumerate(sections(data, suffix), 1):
            topics = [tag for tag, pattern in TOPICS.items() if re.search(pattern, heading, re.I)]
            labels = " ".join(dict.fromkeys([suffix[1:], *tags, *topics]))
            sx.insert(con, "note", f"{i:03} {heading}", body, task, labels,
                      f"{path.name} | sha256={digest} | section={i}")
    print(task, path.name, "archived")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, required=True)
    sub = parser.add_subparsers(dest="command", required=True)
    add = sub.add_parser("import")
    add.add_argument("paths", type=Path, nargs="+")
    add.add_argument("--tag", action="append", default=[])
    sub.add_parser("sources")
    find = sub.add_parser("search")
    find.add_argument("words")
    find.add_argument("--limit", type=int, default=5)
    tag = sub.add_parser("tag")
    tag.add_argument("id")
    tag.add_argument("labels", nargs="+")
    cat = sub.add_parser("catalog")
    cat.add_argument("--tag", action="append", default=[])
    cat.add_argument("--task")
    cat.add_argument("--after", type=int, default=0)
    cat.add_argument("--limit", type=int, default=5)
    cat.set_defaults(kind=None)
    sub.add_parser("show").add_argument("id")
    restore = sub.add_parser("restore")
    restore.add_argument("task")
    restore.add_argument("destination", type=Path)
    args = parser.parse_args()
    if args.command == "import":
        if any(not re.fullmatch(r"[\w-]+", t) for t in args.tag):
            parser.error("each tag must be a word, optionally containing hyphens")
        con = sx.connect(args.db, role="catalog")
        with con:
            for path in args.paths:
                archive(con, path, args.tag)
        con.close()
        return
    mode = "rw" if args.command == "tag" else "ro"
    con = sqlite3.connect(args.db.resolve().as_uri() + "?mode=" + mode, uri=True)
    con.row_factory = sqlite3.Row
    if args.command == "sources":
        for row in con.execute("SELECT task,name,sha256,length(original) FROM document_source ORDER BY name,task"):
            print(*row, sep=" | ")
    elif args.command == "catalog":
        sx.catalog(con, args)
    elif args.command == "search":
        if not 1 <= args.limit <= 100:
            raise ValueError("limit must be 1..100")
        rows = sx.search(con, args.words, limit=args.limit)
        for row in rows:
            print(f"P{row['id']} {row['kind']} | " + " ".join(row["title"].split())[:96])
        if not rows:
            print("no matches")
    elif args.command == "tag":
        if any(not re.fullmatch(r"[\w-]+", label) for label in args.labels):
            raise ValueError("use one word or hyphenated word per tag")
        ident = sx.record_number(args.id, "P")
        with sx.transaction(con):
            row = con.execute("SELECT tags FROM rec JOIN document_source USING(task) WHERE id=?", (ident,)).fetchone()
            if not row:
                raise ValueError("archived document record not found")
            existing = {tag.casefold() for tag in re.split(r"[,\s]+", row["tags"]) if tag}
            extra = sorted({label.casefold() for label in args.labels} - existing)
            if extra:
                con.execute("UPDATE rec SET tags=trim(tags || ' ' || ?) WHERE id=?", (" ".join(extra), ident))
        print(args.id, "tags saved")
    elif args.command == "show":
        row = con.execute("SELECT title,body,refs,tags,task FROM rec WHERE id=?",
                          (sx.record_number(args.id, "P"),)).fetchone()
        if not row:
            raise ValueError("record not found")
        print(row["title"], row["body"], row["refs"], row["tags"], row["task"], sep="\n")
    else:
        row = con.execute("SELECT sha256,original FROM document_source WHERE task=?", (args.task,)).fetchone()
        if not row or hashlib.sha256(row["original"]).hexdigest() != row["sha256"]:
            raise ValueError("missing source or digest mismatch")
        with args.destination.open("xb") as output:
            output.write(row["original"])
    con.close()


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, sqlite3.Error) as error:
        sys.exit(str(error))
