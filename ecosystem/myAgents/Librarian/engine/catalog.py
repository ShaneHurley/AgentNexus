"""Local single-owner catalog. Rebuildable search data is separate from durable decisions."""
import json
import fcntl
from contextlib import nullcontext
from pathlib import Path
import re
import sqlite3
import unicodedata
from .runtime import HOME, canonical, digest, size
from .source import inventory, checked, root_for

SCHEMA = """
CREATE TABLE IF NOT EXISTS project(id INTEGER PRIMARY KEY CHECK(id=1), root TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS versions(
 seq INTEGER PRIMARY KEY, path TEXT, sha TEXT, seen TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE INDEX IF NOT EXISTS by_path ON versions(path,seq);
CREATE TABLE IF NOT EXISTS files(path TEXT PRIMARY KEY, sha TEXT, extractor TEXT);
CREATE TABLE IF NOT EXISTS spans(id INTEGER PRIMARY KEY, path TEXT, sha TEXT, title TEXT, symbol TEXT,
 start INTEGER, end INTEGER, body TEXT, UNIQUE(path,start,end));
CREATE VIRTUAL TABLE IF NOT EXISTS search USING fts5(title, symbol, body, path);
CREATE TABLE IF NOT EXISTS notes(id TEXT PRIMARY KEY, topic TEXT, path TEXT, sha TEXT, start INTEGER,
 end INTEGER, plugin TEXT, payload TEXT, state TEXT, decided TEXT, created TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE INDEX IF NOT EXISTS by_topic ON notes(topic,state);
CREATE TABLE IF NOT EXISTS names(name TEXT, note TEXT, PRIMARY KEY(name,note));
CREATE TABLE IF NOT EXISTS outputs(run TEXT PRIMARY KEY, path TEXT, sha TEXT, selection TEXT);
"""
STOP = set("a an do how the is what when my to for in of and can i which are with on this".split())


def ref(section):
    return f"{section['path']}:{section['start']}-{section['end']}"


def tokens(query):
    words = re.findall(r"[^\W_]+", query.casefold())[:24]
    return list(dict.fromkeys(w for w in words if w not in STOP)) or words


def validate(section, lines):
    lo, hi = section["start"], section["end"]
    if not (1 <= lo <= hi <= len(lines)) or section["body"] != "\n".join(lines[lo-1:hi]):
        raise ValueError("Extractor returned a span that does not match the source")


class Catalog:
    def __init__(self, folder, run, *, memory=False, db_path=None, readonly=False):
        self.root, self.run = root_for(folder), run
        self.db_path = (Path(db_path) if db_path is not None else
                        HOME / "catalogs" / (digest(str(self.root).encode()) + ".sqlite"))
        if not memory:
            if self.db_path.resolve().is_relative_to(self.root):
                raise ValueError("Keep the catalog outside the source project")
            if not readonly:
                self.db_path.parent.mkdir(parents=True, exist_ok=True)
        if memory and readonly:
            raise ValueError("Read-only lookups need a saved index")
        self.memory = memory
        target = self.db_path.resolve().as_uri() + "?mode=ro" if readonly else self.db_path
        self.db = sqlite3.connect(":memory:" if memory else target, timeout=20, uri=readonly)
        try:
            self.db.row_factory = sqlite3.Row
            if readonly:
                if self.db.execute("SELECT root FROM project").fetchone()[0] != str(self.root):
                    raise ValueError("Catalog belongs to another project")
                self.db.execute("BEGIN")
                return
            if not memory:
                self.db.execute("PRAGMA journal_mode=WAL")
            self.db.executescript(SCHEMA)
            with self.db:
                self.db.execute("INSERT OR IGNORE INTO project VALUES(1,?)", (str(self.root),))
                if self.db.execute("SELECT root FROM project").fetchone()[0] != str(self.root):
                    raise ValueError("Catalog belongs to another project")
            # Reuse indexed spans, but rescan the inventory on every open. A Nexus
            # worktree can change or be replaced between two helper questions.
            self.refresh()
        except BaseException:
            self.db.close()
            raise

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.db.close()

    def refresh(self):
        # Serialize inventory writers while permitting independent WAL readers.
        manager = nullcontext() if self.memory else open(str(self.db_path) + ".lock", "a")
        with manager as lock:
            if lock is not None:
                fcntl.flock(lock, fcntl.LOCK_EX)
            return self._refresh()

    def _refresh(self):
        db = self.db
        plugin = self.run.identity("extract")
        changes = 0
        old = {r["path"]:(r["sha"], r["extractor"]) for r in db.execute("SELECT * FROM files")}
        known_shas = {path: sha for path, (sha, _) in old.items()}
        files, self.excluded = inventory(self.root, known_shas=known_shas)
        with db:
            db.execute("BEGIN IMMEDIATE")
            for path in sorted(set(old) | set(files)):
                sha = files.get(path, {}).get("sha256")
                if old.get(path) == (sha, plugin):
                    continue
                changes += 1
                db.execute("DELETE FROM search WHERE rowid IN (SELECT id FROM spans WHERE path=?)",(path,))
                db.execute("DELETE FROM spans WHERE path=?", (path,))
                db.execute("DELETE FROM files WHERE path=?", (path,))
                if old.get(path, (None,))[0] != sha:
                    db.execute("INSERT INTO versions(path,sha) VALUES(?,?)", (path,sha))
                db.execute("UPDATE notes SET state='stale' WHERE path=? AND state IN ('accepted','draft')", (path,))
                if not sha:
                    continue
                text = checked(self.root, files[path]).decode()
                lines = re.split(r"\r\n|\n|\r",text)
                db.execute("INSERT INTO files VALUES(?,?,?)", (path,sha,plugin))
                for s in self.run["extract"](path, text):
                    validate(s, lines)
                    args = s["title"], s["symbol"], s["body"], path
                    row = db.execute("INSERT INTO spans(title,symbol,body,path,sha,start,end) VALUES(?,?,?,?,?,?,?)",
                                     (*args,sha,s["start"],s["end"]))
                    db.execute("INSERT INTO search(rowid,title,symbol,body,path) VALUES (?,?,?,?,?)", (row.lastrowid,*args))
        self.stats = dict(files=len(files),changed=changes,excluded=len(self.excluded),
                          sections=db.execute("SELECT count(*) FROM spans").fetchone()[0])
        return self.stats

    def history(self):
        return [dict(r) for r in self.db.execute("SELECT * FROM versions ORDER BY seq DESC")]

    def _section(self, row):
        s = dict(row)
        s["sha256"] = s.pop("sha")
        checked(self.root,s)
        return s

    def search(self, query, limit=5, *, distinct_text=True):
        match = re.fullmatch(r"(.+):([0-9]+)-([0-9]+)", query)
        if match:
            rows = self.db.execute("SELECT * FROM spans WHERE path=? AND start=? AND end=?",match.groups())
            return [self._section(r) for r in rows]
        terms = tokens(query)
        if not terms:
            return []
        expr = " OR ".join('"'+term+'"' for term in terms)
        rows = self.db.execute("""SELECT s.*, -bm25(search,5,7,1,2) AS relevance
            FROM search JOIN spans s ON search.rowid=s.id WHERE search MATCH ?
            ORDER BY relevance DESC, s.path, s.start LIMIT 800""", (expr,)).fetchall()
        rows.sort(key=lambda r:(-self.run["rank"](query,dict(r),r["relevance"]), r["path"], r["start"]))
        result, seen = [], set()
        for row in rows:
            identity = unicodedata.normalize("NFC",row["body"].strip())
            if distinct_text and identity in seen:
                continue
            seen.add(identity)
            result.append(self._section(row))
            if len(result) >= limit:
                break
        return result

    def select(self, query):
        if query.strip() and not re.fullmatch(r".+:[0-9]+-[0-9]+", query):
            # Search deliberately deduplicates results. Authoring must distinguish
            # identical definitions in different files before picking a citation.
            exact = self.db.execute("""SELECT * FROM spans WHERE
                symbol = ? COLLATE NOCASE OR title = ? COLLATE NOCASE LIMIT 2""",
                (query, query)).fetchall()
            if len(exact) > 1:
                raise ValueError("Ambiguous source. Specify path:start-end.")
            if exact:
                return self._section(exact[0])
        hits = self.search(query,2)
        if not hits:
            raise ValueError("No matching source. Use find to list available sections.")
        if len(hits)>1 and all(query.casefold() in {s['symbol'].casefold(),s['title'].casefold()} for s in hits):
            raise ValueError("Ambiguous source. Specify path:start-end.")
        return hits[0]

    def verify_section(self, section):
        """Only pass actual indexed source to a writer, including when called from Python."""
        current = self.select(ref(section))
        if any(current[k] != section.get(k) for k in
               ("path", "sha256", "start", "end", "title", "symbol", "body")):
            raise ValueError("Section does not match indexed source")
        return current

    def proposal(self, s):
        note = self.run["ai"](dict(s))
        answer = self.run["compress"](dict(note),dict(s))
        if not all(isinstance(note[k],list) and all(isinstance(v,str) for v in note[k])
                   for k in ("aliases","conditions","references")) or not note["key"] or not answer.strip():
            raise ValueError("Invalid AI document")
        note.update(answer=answer,source=ref(s),sha256=s["sha256"])
        note["aliases"] = sorted(set(note["aliases"] + [s["symbol"],s["title"]]) - {""})
        return note

    def draft(self, s):
        s = self.verify_section(s)
        note = self.proposal(s)
        plugin = self.run.identity("extract","ai","compress")
        payload = canonical(note)
        rid = digest((payload + plugin).encode())
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            self.verify_section(s)
            self.db.execute("""INSERT INTO notes(id,topic,path,sha,start,end,plugin,payload,state)
                VALUES(?,?,?,?,?,?,?,?,'draft') ON CONFLICT(id) DO UPDATE SET state='draft', decided=NULL
                WHERE notes.state='stale'""",
                (rid,note["key"],s["path"],s["sha256"],s["start"],s["end"],plugin,payload))
            self.db.executemany("INSERT OR IGNORE INTO names VALUES(?,?)",
                                [(alias.casefold(),rid) for alias in [note["key"],*note["aliases"]]])
        status = self.db.execute("SELECT state FROM notes WHERE id=?", (rid,)).fetchone()[0]
        return {"id":rid,"state":status,"note":note}

    def decide(self, rid, accept):
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            row = self.db.execute("SELECT * FROM notes WHERE id=? AND state='draft'",(rid,)).fetchone()
            if not row or row["plugin"] != self.run.identity("extract","ai","compress"):
                raise ValueError("Missing, outdated or already reviewed draft")
            s = self.select(ref(row))
            if s["sha256"] != row["sha"]:
                raise ValueError("Source changed during review")
            status = "accepted" if accept else "rejected"
            if accept:
                self.db.execute("""UPDATE notes SET state='superseded' WHERE state='accepted'
                    AND path=? AND start=? AND end=? AND plugin=?""", (row["path"],row["start"],row["end"],row["plugin"]))
            self.db.execute("UPDATE notes SET state=?,decided=CURRENT_TIMESTAMP WHERE id=?",(status,rid))
        return status

    def lookup(self, query, budget=500, limit=5):
        if budget < 1 or limit < 1:
            raise ValueError("Budget and result count must be positive")
        plugin = self.run.identity("extract", "ai", "compress")
        q = query.casefold()
        notes = self.db.execute("""SELECT n.* FROM notes n
            JOIN files f ON n.path=f.path AND f.sha=n.sha WHERE lower(n.topic)=?
            AND n.state='accepted' AND n.plugin=? ORDER BY n.path,n.start""",
            (q, plugin)).fetchall()
        if not notes:
            notes = self.db.execute("""SELECT DISTINCT n.* FROM names a JOIN notes n ON a.note=n.id
                JOIN files f ON n.path=f.path AND f.sha=n.sha WHERE a.name=? AND n.state='accepted'
                AND n.plugin=? ORDER BY n.path,n.start""",
                (q, plugin)).fetchall()
        items = []
        if notes:
            for n in notes[:limit]:
                self.select(ref(n))
                note = json.loads(n["payload"])
                items.append({k: note[k] for k in ("key", "answer", "source")})
        else:
            for s in self.search(query, limit):
                row = self.db.execute("""SELECT payload FROM notes
                    WHERE path=? AND sha=? AND start=? AND end=? AND plugin=? AND state='accepted'
                    LIMIT 1""", (s["path"], s["sha256"], s["start"], s["end"], plugin)).fetchone()
                if row:
                    note = json.loads(row["payload"])
                    items.append({k: note[k] for k in ("key", "answer", "source")})
                else:
                    items.append({"source": ref(s), "excerpt": s["body"]})
        packet = []
        for item in items:
            if size(packet+[item]) <= budget:
                packet.append(item)
            elif size(packet+[{"source":item["source"],"omitted":True}]) <= budget:
                packet.append({"source":item["source"],"omitted":True})
        return packet if packet else None
