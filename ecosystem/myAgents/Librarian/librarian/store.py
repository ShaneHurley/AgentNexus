"""Private SQLite state, migrations and workspace binding."""
from contextlib import contextmanager, closing
import errno
import fcntl
from importlib.resources import files
import json
import os
from pathlib import Path
import sqlite3
import stat
import time

from .access import Source, identity
from .common import Error, fingerprint, packed, require, utc
from .config import absolute, private_dir, state_path, workspace_name

SCHEMA = 19
EMPTY = dict.fromkeys(("indexed", "excluded", "unsupported", "failed", "unstable"), 0)
_ROLE_FOLDERS = {"specs", "drafts", "src", "tests", "docs", "notes", "reports"}


@contextmanager
def lock(path, timeout=5):
    fd = os.open(path, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
    try:
        opened = os.fstat(fd)
        require(stat.S_ISREG(opened.st_mode) and opened.st_nlink == 1 and
                opened.st_uid == os.geteuid() and not opened.st_mode & 0o077,
                "DENIED", "Unsafe lock file")
        end = time.monotonic() + timeout
        while True:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except OSError as error:
                if error.errno not in (errno.EAGAIN, errno.EACCES):
                    raise
                require(time.monotonic() < end, "UNAVAILABLE", "Writer is busy")
                time.sleep(0.025)
        yield
    finally:
        os.close(fd)


def connect(path):
    fd = os.open(path, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
    try:
        st = os.fstat(fd)
        require(stat.S_ISREG(st.st_mode) and st.st_nlink == 1 and st.st_uid == os.geteuid()
                and not st.st_mode & 0o077, "DENIED", "Unsafe database file")
    finally:
        os.close(fd)
    for suffix in ("-wal", "-shm", "-journal"):
        try:
            side = Path(str(path) + suffix).lstat()
        except FileNotFoundError:
            continue
        require(stat.S_ISREG(side.st_mode) and side.st_nlink == 1 and side.st_uid == os.geteuid()
                and not side.st_mode & 0o077, "DENIED", "Unsafe database auxiliary file")
    db = sqlite3.connect(path, timeout=5, isolation_level=None)
    db.row_factory = sqlite3.Row
    try:
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("PRAGMA busy_timeout=5000")
        db.execute("PRAGMA secure_delete=ON")
        db.execute("PRAGMA journal_mode=WAL")
        db.execute("PRAGMA synchronous=FULL")
    except BaseException:
        db.close()
        raise
    return db


@contextmanager
def transaction(db, write=False):
    db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
    try:
        yield
        db.commit()
    except BaseException:
        db.rollback()
        raise


def _has_table(db, name):
    return db.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)
    ).fetchone() is not None


def _reviewed_roots(db, generation):
    """(path, project) pairs in precedence order: component roots, then project roots."""
    roots = []
    if _has_table(db, "component_roots"):
        roots.extend(db.execute(
            """SELECT path, project_id FROM component_roots
               WHERE from_g<=? AND (to_g IS NULL OR to_g>?)
               ORDER BY length(path) DESC, path""",
            (generation, generation),
        ).fetchall())
    roots.extend(db.execute(
        "SELECT path, project FROM project_roots WHERE g<=? ORDER BY length(path) DESC, path",
        (generation,),
    ).fetchall())
    return roots


def _default_project_id(db, path, generation, roots=None):
    for root_path, project in _reviewed_roots(db, generation) if roots is None else roots:
        if path.startswith(root_path + "/") or path == root_path:
            return project
    if "/" in path:
        top = path.split("/", 1)[0]
        if top not in _ROLE_FOLDERS:
            return top
    return ""


def backfill_manifests(db):
    # Comparing ordered tuples covers NULLs as well as every observation column.
    columns = "path,doc,rev,device,inode,mtime_ns,status,reason,parser"
    def manifest(g):
        return [tuple(row) for row in db.execute(
            f"SELECT {columns} FROM members WHERE g=? ORDER BY path", (g,))]
    for row in db.execute("SELECT g,parent,kind FROM generations ORDER BY g").fetchall():
        g, parent, kind = row
        physical = g
        if parent is not None and kind != "scan":
            inherited = file_generation(db, parent)
            original = manifest(g)
            if original == manifest(inherited):
                physical = inherited
        db.execute("INSERT INTO generation_files VALUES(?,?)", (g, physical))
        if physical != g:
            actual = [tuple(row) for row in db.execute(
                f"SELECT {columns} FROM visible_members WHERE g=? ORDER BY path", (g,))]
            require(actual == original, "INTERNAL", "Migration changed historical membership")
            db.execute("DELETE FROM members WHERE g=?", (g,))
    for row in db.execute("SELECT DISTINCT file_g FROM generation_files").fetchall():
        index_manifest_projects(db, row[0])
    db.execute("UPDATE packets SET expiry=0")
    db.execute("UPDATE plans SET state='invalidated'")
    db.execute("UPDATE jobs SET state='failed',error='migration-invalidated' "
               "WHERE kind='register' AND state IN ('queued','running')")


def index_manifest_projects(db, physical):
    db.execute("""INSERT INTO manifest_projects SELECT ?,substr(path,1,instr(path,'/')-1)
      FROM visible_members WHERE g=? AND instr(path,'/')>0 AND status='indexed' GROUP BY 2""", (physical, physical))


def file_generation(db, generation):
    row = db.execute("SELECT file_g FROM generation_files WHERE g=?", (generation,)).fetchone()
    require(row, "INTERNAL", "Generation lacks a file manifest")
    return row[0]


def _backfill_schema_8(db):
    """Seed initial policy_epochs and logical projects when migrating an existing catalog."""
    gen_rows = db.execute("SELECT g, policy_hash, created FROM generations ORDER BY g").fetchall()
    if not gen_rows:
        return
    if not db.execute("SELECT 1 FROM policy_epochs LIMIT 1").fetchone():
        first = gen_rows[0]
        db.execute(
            "INSERT INTO policy_epochs(policy_hash, g, reason, created) VALUES(?,?,?,?)",
            (first["policy_hash"], first["g"], "migration-008-init", first["created"]),
        )
    latest_g = current(db)
    epoch = current_policy_epoch(db)
    existing = {row[0] for row in db.execute("SELECT canonical_name FROM projects")}
    names = set()
    names.update(row[0] for row in db.execute("SELECT DISTINCT project FROM project_roots WHERE g<=?", (latest_g,)))
    names.update(
        row[0] for row in db.execute("SELECT DISTINCT name FROM manifest_projects")
        if row[0] not in _ROLE_FOLDERS
    )
    names.update(
        row[0] for row in db.execute("SELECT DISTINCT json_extract(payload,'$.project') FROM handoffs")
        if row[0]
    )
    for name in sorted(names):
        if name not in existing:
            db.execute(
                """INSERT INTO projects(project_id,canonical_name,kind,status,created_g,updated_g,policy_epoch,metadata)
                   VALUES(?,?,?,?,?,?,?,?)""",
                (name, name, "single", "active", latest_g, latest_g, epoch, "{}"),
            )
    for row in db.execute("SELECT path, project, g FROM project_roots WHERE g<=? ORDER BY g, path", (latest_g,)):
        if not db.execute(
            "SELECT 1 FROM component_roots WHERE project_id=? AND path=? AND to_g IS NULL",
            (row["project"], row["path"]),
        ).fetchone():
            from .common import uid
            db.execute(
                """INSERT INTO component_roots(id,project_id,component_id,path,ownership,from_g,to_g)
                   VALUES(?,?,NULL,?,'owned',?,NULL)""",
                (uid(), row["project"], row["path"], row["g"]),
            )


def backfill_member_intervals(db):
    """Populate member_intervals deterministically from legacy members + generation_files."""
    if not _has_table(db, "member_intervals"):
        return
    if db.execute("SELECT 1 FROM member_intervals LIMIT 1").fetchone():
        return
    gens = db.execute("SELECT g FROM generations ORDER BY g").fetchall()
    if not gens:
        return
    active = {}
    prev_fg = None
    for gen_row in gens:
        g = gen_row["g"]
        fg_row = db.execute("SELECT file_g FROM generation_files WHERE g=?", (g,)).fetchone()
        fg = fg_row["file_g"] if fg_row else g
        if prev_fg is not None and fg == prev_fg:
            continue
        prev_fg = fg
        current_rows = {}
        for row in db.execute(
            """SELECT m.path, m.doc, m.rev, m.device, m.inode, m.mtime_ns, m.ctime_ns,
                      m.status, m.reason, m.parser, r.size, r.sha256
               FROM members m
               LEFT JOIN revisions r ON r.rev = m.rev
               WHERE m.g = ?""",
            (fg,),
        ):
            project_id = _default_project_id(db, row["path"], g)
            sig = (
                row["doc"], row["rev"], row["device"], row["inode"], row["mtime_ns"],
                row["ctime_ns"], row["size"], row["sha256"], row["status"], row["reason"],
                row["parser"], project_id,
            )
            current_rows[row["path"]] = sig
        for path in sorted(active.keys() - current_rows.keys()):
            interval_id, _ = active.pop(path)
            db.execute("UPDATE member_intervals SET to_g=? WHERE interval_id=?", (g, interval_id))
        for path in sorted(current_rows.keys()):
            sig = current_rows[path]
            prev = active.get(path)
            if prev is not None and prev[1] == sig:
                continue
            if prev is not None:
                db.execute("UPDATE member_intervals SET to_g=? WHERE interval_id=?", (g, prev[0]))
            cur = db.execute(
                """INSERT INTO member_intervals
                   (path,doc,rev,device,inode,mtime_ns,ctime_ns,size,sha256,status,reason,parser,project_id,from_g,to_g)
                   VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,NULL)""",
                (path, *sig, g),
            )
            active[path] = (cur.lastrowid, sig)


def migrate(db, path):
    version = db.execute("PRAGMA user_version").fetchone()[0]
    require(version <= SCHEMA, "UNAVAILABLE", "Catalog schema is newer than this installation")
    attempt = None
    if version and version < SCHEMA:
        # Every attempt keeps its own copy, so a retry can never lean on a stale one.
        from .upgrade import backup_attempt
        attempt = backup_attempt(db, path, version)
    for number in range(version + 1, SCHEMA + 1):
        schema = files("librarian").joinpath(f"migrations/{number:03}.sql").read_text()
        if number == 19:
            cols = {r[1] for r in db.execute("PRAGMA table_info(citations)")}
            statements = []
            if "withdrawn_at" not in cols:
                statements.append("ALTER TABLE citations ADD COLUMN withdrawn_at TEXT;")
            if "withdrawn_reason" not in cols:
                statements.append("ALTER TABLE citations ADD COLUMN withdrawn_reason TEXT;")
            statements.append(
                "CREATE INDEX IF NOT EXISTS citations_active ON citations(project, kind, recorded) "
                "WHERE withdrawn_at IS NULL;"
            )
            schema = "\n".join(statements)
        try:
            db.executescript(f"BEGIN IMMEDIATE;\n{schema}")
            if number == 6:
                if attempt:
                    from .upgrade import convert
                    convert(db, attempt)
            elif number >= 7:
                if number == 8:
                    _backfill_schema_8(db)
                elif number == 14:
                    from .privacy import mark_compaction, scrub_stored
                    mark_compaction(db)  # kept until compaction finishes, even across a kill
                    scrub_stored(db, None)
                elif number == 9:
                    backfill_member_intervals(db)
                    if db.execute("SELECT 1 FROM generations LIMIT 1").fetchone():
                        rebuild_active_chunks(db)
                if attempt:
                    from .upgrade import record_migration
                    record_migration(db, attempt, number)
                else:
                    db.execute("UPDATE packets SET expiry=0")
            elif number == 2:
                backfill_manifests(db)
            elif number == 5:
                if "report" not in {row[1] for row in db.execute("PRAGMA table_info(outcomes)")}:
                    db.execute("ALTER TABLE outcomes ADD COLUMN report TEXT")
                db.execute("UPDATE packets SET expiry=0")
            elif number == 4:
                # Project scoping and supersession changed, so sealed packets must be rebuilt.
                db.execute("UPDATE packets SET expiry=0")
            elif number == 3:
                db.execute("UPDATE packets SET expiry=0")
                db.execute("UPDATE plans SET state='invalidated'")
            db.execute(f"PRAGMA user_version={number}")
            db.commit()
        except BaseException:
            db.rollback()
            raise
    finish_compaction(db, path)


def finish_compaction(db, catalog):
    """Clear bytes left by an earlier delete. A busy reader or full disk leaves it owed."""
    from .privacy import compact, compaction_owed
    if compaction_owed(catalog):
        compact(db)


def registry(home):
    db = connect(home / "registry.sqlite")
    try:
        db.execute("""CREATE TABLE IF NOT EXISTS roots (
          name TEXT PRIMARY KEY, path TEXT NOT NULL, device INTEGER NOT NULL, inode INTEGER NOT NULL,
          policy TEXT NOT NULL, policy_hash TEXT NOT NULL, schema_version INTEGER NOT NULL
        )""")
    except BaseException:
        db.close()
        raise
    return db


def overlap(a, b):
    return a.is_relative_to(b) or b.is_relative_to(a)


class Workspace:
    def __init__(self, name):
        self.name = workspace_name(name)
        self.home = private_dir(state_path())
        with closing(registry(self.home)) as db:
            row = db.execute("SELECT * FROM roots WHERE name=?", (self.name,)).fetchone()
        require(row, "NOT_FOUND", "Workspace is unregistered")
        require(row["schema_version"] <= SCHEMA, "UNAVAILABLE", "Workspace schema is newer")
        self.path = Path(row["path"])
        self.binding = row["device"], row["inode"]
        self.directory = private_dir(self.home / "workspaces" / self.name)
        self.catalog = self.directory / "catalog.sqlite"
        self.policy_hash = row["policy_hash"]
        try:
            self.policy = json.loads((self.directory / "policy.json").read_text(encoding="utf-8"))
            policy_valid = fingerprint(self.policy) == self.policy_hash and packed(self.policy) == row["policy"]
        except (ValueError, OSError):
            policy_valid = False
        require(policy_valid, "STALE", "Workspace policy has changed")
        with self.source():
            pass
        with self.database() as db:
            if db.execute("PRAGMA user_version").fetchone()[0] != SCHEMA:
                with self.writer():
                    migrate(db, self.catalog)
            elif Path(f"{self.catalog}.compact-pending").exists():
                try:
                    with self.writer():
                        finish_compaction(db, self.catalog)
                except Error as error:
                    if error.code != "UNAVAILABLE":
                        raise
        if row["schema_version"] != SCHEMA:
            with closing(registry(self.home)) as reg:
                reg.execute("UPDATE roots SET schema_version=? WHERE name=?", (SCHEMA, self.name))

    def source(self):
        return BoundSource(self.path, *self.binding, self.policy.get("exclude_prefixes", ()))

    def database(self):
        require(self.catalog.is_file(), "UNAVAILABLE", "Workspace catalog is missing")
        return closing(connect(self.catalog))

    def writer(self):
        return lock(self.directory / "writer.lock")


class BoundSource(Source):
    def __enter__(self):
        try:
            return super().__enter__()
        except OSError:
            raise Error("STALE", "Registered root is unavailable") from None


def init(root, name, policy):
    name = workspace_name(name)
    root = absolute(root)
    require(root != Path(root.anchor) and root != Path.home().resolve(),
            "DENIED", "Choose a project folder below the filesystem root or home")
    home_path = state_path()
    require(not overlap(root, home_path.resolve()), "DENIED", "Source and state overlap")
    home = private_dir(home_path)
    device, inode = identity(root.stat())
    with Source(root, device, inode):
        pass
    policy_hash = fingerprint(policy)
    with lock(home / "registry.lock"), closing(registry(home)) as db:
        for entry in db.execute("SELECT * FROM roots"):
            if entry["name"] == name:
                require((str(root), device, inode, policy_hash) ==
                        tuple(entry[key] for key in ("path", "device", "inode", "policy_hash")),
                        "CONFLICT", "Workspace name, root identity or policy conflicts")
                Workspace(name)
                return {"workspace_id": name, "policy_hash": policy_hash}
            require(not overlap(root, Path(entry["path"])) and (device, inode) !=
                    (entry["device"], entry["inode"]), "DENIED", "Workspace roots overlap")
        private_dir(home / "workspaces")
        directory = private_dir(home / "workspaces" / name)
        for subdir in ("views", "blobs", "staging", "logs"):
            private_dir(directory / subdir)
        catalog = directory / "catalog.sqlite"
        policy_file = directory / "policy.json"
        with lock(directory / "writer.lock"), closing(connect(catalog)) as catalog_db:
            migrate(catalog_db, catalog)
            with transaction(catalog_db, write=True):
                row = catalog_db.execute("SELECT policy_hash FROM generations WHERE g=0").fetchone()
                require(not row or row[0] == policy_hash, "CONFLICT", "Unregistered state already exists")
                now = utc()
                catalog_db.execute("INSERT OR IGNORE INTO generations VALUES(0,NULL,?,?,?,'init')",
                                   (now, policy_hash, packed(EMPTY)))
                catalog_db.execute("INSERT OR IGNORE INTO generation_files VALUES(0,0)")
                catalog_db.execute("INSERT OR IGNORE INTO workspace(singleton,current_g) VALUES(1,0)")
                if _has_table(catalog_db, "policy_epochs") and not catalog_db.execute(
                    "SELECT 1 FROM policy_epochs LIMIT 1"
                ).fetchone():
                    catalog_db.execute(
                        "INSERT INTO policy_epochs(policy_hash, g, reason, created) VALUES(?,?,?,?)",
                        (policy_hash, 0, "init", now),
                    )
            if not policy_file.exists():
                with os.fdopen(os.open(policy_file, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600),
                               "w", encoding="utf-8") as stream:
                    stream.write(packed(policy))
            require(policy_file.read_text(encoding="utf-8") == packed(policy),
                    "CONFLICT", "Unregistered policy already exists")
        db.execute("INSERT INTO roots VALUES(?,?,?,?,?,?,?)",
                   (name, str(root), device, inode, packed(policy), policy_hash, SCHEMA))
    return {"workspace_id": name, "policy_hash": policy_hash}


def current(db):
    return db.execute("SELECT current_g FROM workspace WHERE singleton=1").fetchone()[0]


def advance(db, ws, kind, counts=None, copy=False):
    old = current(db)
    counts_json = (packed(counts) if counts is not None else
                   db.execute("SELECT counts FROM generations WHERE g=?", (old,)).fetchone()[0])
    new = old + 1
    db.execute("INSERT INTO generations VALUES(?,?,?,?,?,?)",
               (new, old, utc(), ws.policy_hash, counts_json, kind))
    db.execute("INSERT INTO generation_files VALUES(?,?)",
               (new, file_generation(db, old) if copy else new))
    db.execute("UPDATE workspace SET current_g=?", (new,))
    return new


def current_policy_epoch(db) -> int:
    if not _has_table(db, "policy_epochs"):
        return 1
    row = db.execute("SELECT max(epoch) FROM policy_epochs").fetchone()
    return row[0] if row and row[0] is not None else 1


def advance_policy_epoch(db, ws, reason: str) -> int:
    """Record a new policy epoch tied to the current generation inside the caller's transaction."""
    require(_has_table(db, "policy_epochs"), "UNAVAILABLE", "Policy epochs require schema 8+")
    g = current(db)
    cur = db.execute(
        "INSERT INTO policy_epochs(policy_hash, g, reason, created) VALUES(?,?,?,?)",
        (ws.policy_hash, g, reason, utc()),
    )
    db.execute("UPDATE packets SET expiry=0")
    return cur.lastrowid


def _normalize_interval_entry(path, item, project_resolver, db, generation):
    if isinstance(item, dict):
        doc = item.get("doc")
        rev = item.get("rev")
        device = item.get("device")
        inode = item.get("inode")
        mtime_ns = item.get("mtime_ns")
        ctime_ns = item.get("ctime_ns")
        size = item.get("size")
        sha256 = item.get("sha256")
        status = item["status"]
        reason = item.get("reason")
        parser = item.get("parser")
        project_id = item.get("project_id")
    else:
        # Compatible with scan.candidates tuple (path, doc, rev, device, inode, mtime_ns, status, reason, parser, ctime_ns)
        _, doc, rev, device, inode, mtime_ns, status, reason, parser, ctime_ns = item
        size = None
        sha256 = None
        project_id = None
    if project_id is None:
        project_id = project_resolver(path) if project_resolver else _default_project_id(db, path, generation)
    return (doc, rev, device, inode, mtime_ns, ctime_ns, size, sha256, status, reason, parser, project_id)


def apply_member_deltas(db, generation: int, entries: dict, *, project_resolver=None) -> dict:
    """Apply O(changed_files) path-validity interval updates at generation inside caller's write tx."""
    require(_has_table(db, "member_intervals"), "UNAVAILABLE", "member_intervals requires schema 9+")
    active = {
        row["path"]: (
            row["interval_id"],
            (row["doc"], row["rev"], row["device"], row["inode"], row["mtime_ns"], row["ctime_ns"],
             row["size"], row["sha256"], row["status"], row["reason"], row["parser"], row["project_id"]),
        )
        for row in db.execute(
            """SELECT interval_id, path, doc, rev, device, inode, mtime_ns, ctime_ns,
                      size, sha256, status, reason, parser, project_id
               FROM member_intervals WHERE to_g IS NULL"""
        )
    }
    rev_meta = {}
    need_rev = [
        item[2] if not isinstance(item, dict) else item.get("rev")
        for item in entries.values()
        if (item.get("rev") if isinstance(item, dict) else item[2]) is not None
        and (not isinstance(item, dict) or item.get("size") is None or item.get("sha256") is None)
    ]
    if need_rev:
        for rev_id in set(need_rev):
            r = db.execute("SELECT size, sha256 FROM revisions WHERE rev=?", (rev_id,)).fetchone()
            if r:
                rev_meta[rev_id] = (r["size"], r["sha256"])

    normalized = {}
    for path, item in entries.items():
        sig = _normalize_interval_entry(path, item, project_resolver, db, generation)
        if sig[1] in rev_meta and (sig[6] is None or sig[7] is None):
            r_size, r_sha = rev_meta[sig[1]]
            sig = (*sig[:6], r_size if sig[6] is None else sig[6], r_sha if sig[7] is None else sig[7], *sig[8:])
        normalized[path] = sig

    closed = 0
    inserted = 0
    unchanged = 0
    to_close = []
    to_insert = []
    for path in sorted(active.keys() - normalized.keys()):
        to_close.append((generation, active[path][0]))
    for path in sorted(normalized.keys()):
        sig = normalized[path]
        prev = active.get(path)
        if prev is not None and prev[1] == sig:
            unchanged += 1
            continue
        if prev is not None:
            to_close.append((generation, prev[0]))
        to_insert.append((path, *sig, generation))
    if to_close:
        db.executemany("UPDATE member_intervals SET to_g=? WHERE interval_id=?", to_close)
        closed = len(to_close)
    if to_insert:
        db.executemany(
            """INSERT INTO member_intervals
               (path,doc,rev,device,inode,mtime_ns,ctime_ns,size,sha256,status,reason,parser,project_id,from_g,to_g)
               VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,NULL)""",
            to_insert,
        )
        inserted = len(to_insert)
    return {"inserted": inserted, "closed": closed, "unchanged": unchanged}


def _interval_where(db, generation, project_id=None, status=None):
    latest = current(db)
    if generation == latest and db.execute("SELECT 1 FROM member_intervals WHERE to_g IS NULL LIMIT 1").fetchone():
        clauses = ["to_g IS NULL", "from_g <= ?"]
        params = [generation]
    else:
        clauses = ["from_g <= ?", "(to_g IS NULL OR to_g > ?)"]
        params = [generation, generation]
    if project_id is not None:
        clauses.append("project_id = ?")
        params.append(project_id)
    if status is not None:
        clauses.append("status = ?")
        params.append(status)
    return " AND ".join(clauses), params


def list_member_metadata(db, generation: int, *, project_id=None, status=None, offset: int = 0, limit: int = 100) -> dict:
    """Pure SQL metadata pagination on a pinned generation with zero filesystem content reads."""
    require(type(generation) is int and generation >= 0, "INVALID", "Invalid generation")
    require(type(offset) is int and offset >= 0, "INVALID", "Invalid offset")
    require(type(limit) is int and 1 <= limit <= 500, "INVALID", "Invalid limit")
    if _has_table(db, "member_intervals") and db.execute(
        "SELECT 1 FROM member_intervals WHERE from_g<=? LIMIT 1", (generation,)
    ).fetchone():
        where, params = _interval_where(db, generation, project_id, status)
        total = db.execute(f"SELECT count(*) FROM member_intervals WHERE {where}", params).fetchone()[0]
        rows = db.execute(
            f"""SELECT interval_id, path, doc, rev, device, inode, mtime_ns, ctime_ns,
                       size, sha256, status, reason, parser, project_id, from_g, to_g
                FROM member_intervals WHERE {where}
                ORDER BY path LIMIT ? OFFSET ?""",
            [*params, limit, offset],
        ).fetchall()
        entries = [dict(row) for row in rows]
    else:
        clauses = ["m.g = ?"]
        params = [generation]
        if status is not None:
            clauses.append("m.status = ?")
            params.append(status)
        where = " AND ".join(clauses)
        total = db.execute(f"SELECT count(*) FROM visible_members m WHERE {where}", params).fetchone()[0]
        rows = db.execute(
            f"""SELECT m.path, m.doc, m.rev, m.device, m.inode, m.mtime_ns, m.ctime_ns,
                       r.size, r.sha256, m.status, m.reason, m.parser
                FROM visible_members m LEFT JOIN revisions r ON r.rev = m.rev
                WHERE {where} ORDER BY m.path LIMIT ? OFFSET ?""",
            [*params, limit, offset],
        ).fetchall()
        entries = [dict(row) for row in rows]
    has_more = offset + len(entries) < total
    return {
        "generation": generation,
        "total": total,
        "offset": offset,
        "limit": limit,
        "entries": entries,
        "has_more": has_more,
        "next_offset": offset + len(entries) if has_more else None,
    }


def list_member_metadata_keyset(db, generation: int, *, project_id=None, status=None,
                                after_path: str | None = None, limit: int = 100) -> dict:
    """Keyset-paginated pure SQL metadata listing with zero filesystem reads."""
    require(type(generation) is int and generation >= 0, "INVALID", "Invalid generation")
    require(type(limit) is int and 1 <= limit <= 500, "INVALID", "Invalid limit")
    require(_has_table(db, "member_intervals"), "UNAVAILABLE", "member_intervals requires schema 9+")
    where, params = _interval_where(db, generation, project_id, status)
    if after_path is not None:
        where += " AND path > ?"
        params.append(after_path)
    rows = db.execute(
        f"""SELECT interval_id, path, doc, rev, device, inode, mtime_ns, ctime_ns,
                   size, sha256, status, reason, parser, project_id, from_g, to_g
            FROM member_intervals WHERE {where}
            ORDER BY path LIMIT ?""",
        [*params, limit + 1],
    ).fetchall()
    has_more = len(rows) > limit
    entries = [dict(row) for row in rows[:limit]]
    return {
        "generation": generation,
        "limit": limit,
        "entries": entries,
        "has_more": has_more,
        "next_after_path": entries[-1]["path"] if has_more and entries else None,
    }


def get_member_at(db, generation: int, path: str):
    """Return single member metadata row at generation from member_intervals (or visible_members fallback)."""
    if _has_table(db, "member_intervals") and db.execute(
        "SELECT 1 FROM member_intervals WHERE from_g<=? LIMIT 1", (generation,)
    ).fetchone():
        row = db.execute(
            """SELECT interval_id, path, doc, rev, device, inode, mtime_ns, ctime_ns,
                      size, sha256, status, reason, parser, project_id, from_g, to_g
               FROM member_intervals
               WHERE path=? AND from_g<=? AND (to_g IS NULL OR to_g>?)
               LIMIT 1""",
            (path, generation, generation),
        ).fetchone()
        if row:
            return dict(row)
        return None
    row = db.execute(
        """SELECT m.path, m.doc, m.rev, m.device, m.inode, m.mtime_ns, m.ctime_ns,
                  r.size, r.sha256, m.status, m.reason, m.parser
           FROM visible_members m LEFT JOIN revisions r ON r.rev = m.rev
           WHERE m.g=? AND m.path=? LIMIT 1""",
        (generation, path),
    ).fetchone()
    return dict(row) if row else None


def active_member_count(db, generation: int, project_id=None, status=None) -> int:
    if _has_table(db, "member_intervals") and db.execute(
        "SELECT 1 FROM member_intervals WHERE from_g<=? LIMIT 1", (generation,)
    ).fetchone():
        where, params = _interval_where(db, generation, project_id, status)
        return db.execute(f"SELECT count(*) FROM member_intervals WHERE {where}", params).fetchone()[0]
    clauses = ["g=?"]
    params = [generation]
    if status is not None:
        clauses.append("status=?")
        params.append(status)
    return db.execute(f"SELECT count(*) FROM visible_members WHERE {' AND '.join(clauses)}", params).fetchone()[0]


def _active_chunk_rows(db, generation, project_resolver=None):
    use_intervals = _has_table(db, "member_intervals") and db.execute(
        "SELECT 1 FROM member_intervals WHERE from_g<=? LIMIT 1", (generation,)
    ).fetchone()
    if use_intervals:
        members = db.execute(
            """SELECT path, doc, rev, parser, project_id FROM member_intervals
               WHERE from_g<=? AND (to_g IS NULL OR to_g>?) AND status='indexed'
               ORDER BY path""",
            (generation, generation),
        ).fetchall()
    else:
        members = db.execute(
            """SELECT path, doc, rev, parser, '' AS project_id FROM visible_members
               WHERE g=? AND status='indexed' ORDER BY path""",
            (generation,),
        ).fetchall()
    ft = None
    if _has_table(db, "forget_events") or _has_table(db, "md_versions"):
        from . import privacy
        ft = privacy.forgotten_targets(db)
    # Looked up once: these ran for every chunk in the catalog on each one-file update.
    roots = _reviewed_roots(db, generation)
    has_symbols = _has_table(db, "symbols")
    for m in members:
        project_id = project_resolver(m["path"]) if project_resolver else (
            m["project_id"] or _default_project_id(db, m["path"], generation, roots)
        )
        if ft is not None:
            rev_sha_row = db.execute("SELECT sha256 FROM revisions WHERE rev=?", (m["rev"],)).fetchone()
            rev_sha = rev_sha_row[0] if rev_sha_row else None
            if privacy.row_is_forgotten(
                ft, project_id=project_id, doc=m["doc"], rev=m["rev"], path=m["path"], sha256=rev_sha
            ):
                continue
        title = Path(m["path"]).stem
        # Read once per file. Asking per chunk made the cost grow with the square of the file size.
        by_chunk = {}
        if has_symbols:
            for owner, tokens in db.execute(
                    "SELECT chunk, split_tokens FROM symbols WHERE rev=? ORDER BY rowid", (m["rev"],)):
                by_chunk.setdefault(owner, []).append(tokens)
        shared = by_chunk.get(None, [])
        for c in db.execute(
            """SELECT chunk, heading, body, locator, sha256 FROM chunks
               WHERE rev=? AND parser=? ORDER BY sequence""",
            (m["rev"], m["parser"]),
        ):
            sym_row = " ".join(dict.fromkeys(shared + by_chunk.get(c["chunk"], [])))
            yield (
                c["chunk"], project_id, m["doc"], m["rev"], m["path"],
                title, c["heading"], c["body"], sym_row, c["locator"], c["sha256"],
            )


def sync_active_chunks(db, generation: int, *, project_resolver=None) -> dict:
    """Incrementally align active_chunks (+ active_chunks_fts) with active indexed members."""
    require(_has_table(db, "active_chunks"), "UNAVAILABLE", "active_chunks requires schema 9+")
    if not db.execute("SELECT 1 FROM active_chunks LIMIT 1").fetchone():
        # Nothing to compare with, as on a first scan: stream instead of holding every row.
        inserted = db.executemany(
            """INSERT INTO active_chunks
               (chunk,project_id,doc,rev,path,title,heading,body,symbols,locator,sha256)
               VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
            _active_chunk_rows(db, generation, project_resolver),
        ).rowcount
        return {"deleted": 0, "updated": 0, "inserted": max(inserted, 0)}
    desired = {row[0]: row for row in _active_chunk_rows(db, generation, project_resolver)}
    existing = {
        row["chunk"]: (
            row["chunk"], row["project_id"], row["doc"], row["rev"], row["path"],
            row["title"], row["heading"], row["body"], row["symbols"], row["locator"], row["sha256"],
        )
        for row in db.execute(
            "SELECT chunk,project_id,doc,rev,path,title,heading,body,symbols,locator,sha256 FROM active_chunks"
        )
    }
    removed = sorted(existing.keys() - desired.keys())
    changed = [cid for cid in existing.keys() & desired.keys() if existing[cid] != desired[cid]]
    to_delete = [(cid,) for cid in removed + changed]
    to_insert = [desired[cid] for cid in sorted((desired.keys() - existing.keys()) | set(changed))]
    if to_delete:
        db.executemany("DELETE FROM active_chunks WHERE chunk=?", to_delete)
    if to_insert:
        db.executemany(
            """INSERT INTO active_chunks
               (chunk,project_id,doc,rev,path,title,heading,body,symbols,locator,sha256)
               VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
            to_insert,
        )
    return {"deleted": len(removed), "updated": len(changed), "inserted": len(to_insert) - len(changed)}


def rebuild_active_chunks(db, generation: int | None = None, *, project_resolver=None) -> int:
    """Full deterministic rebuild of active_chunks and active_chunks_fts from active indexed members."""
    require(_has_table(db, "active_chunks"), "UNAVAILABLE", "active_chunks requires schema 9+")
    if generation is None:
        generation = current(db)
    rows = list(_active_chunk_rows(db, generation, project_resolver))
    db.execute("DELETE FROM active_chunks")
    db.execute("INSERT INTO active_chunks_fts(active_chunks_fts) VALUES('delete-all')")
    if rows:
        db.executemany(
            """INSERT INTO active_chunks
               (chunk,project_id,doc,rev,path,title,heading,body,symbols,locator,sha256)
               VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
            rows,
        )
    db.execute("INSERT INTO active_chunks_fts(active_chunks_fts) VALUES('rebuild')")
    return len(rows)


def query_plan(db, sql: str, params=()) -> list[str]:
    """Return EXPLAIN QUERY PLAN detail lines for index/scan verification."""
    return [row["detail"] for row in db.execute(f"EXPLAIN QUERY PLAN {sql}", params).fetchall()]


def status(db, ws):
    row = db.execute("""SELECT g, counts, last_success, dirty FROM workspace
      JOIN generations ON current_g=g""").fetchone()
    states = {r[0]: r[1] for r in db.execute("SELECT state,count(*) FROM jobs GROUP BY state")}
    fg = file_generation(db, row["g"])
    use_intervals = (
        _has_table(db, "member_intervals")
        and db.execute("SELECT 1 FROM member_intervals WHERE from_g<=? LIMIT 1", (row["g"],)).fetchone()
        and not db.execute("SELECT 1 FROM members WHERE g=? LIMIT 1", (fg,)).fetchone()
    )
    if use_intervals:
        skips = [dict(item) for item in db.execute(
            """SELECT status,reason,
              CASE WHEN lower(path) LIKE '%.pdf' THEN 'pdf' WHEN lower(path) LIKE '%.docx' THEN 'docx'
              ELSE 'other' END AS format,count(*) AS count FROM member_intervals
              WHERE from_g<=? AND (to_g IS NULL OR to_g>?) AND status!='indexed'
              GROUP BY status,reason,format ORDER BY status,format,reason""",
            (row["g"], row["g"]),
        )]
    else:
        skips = [dict(item) for item in db.execute(
            """SELECT status,reason,
              CASE WHEN lower(path) LIKE '%.pdf' THEN 'pdf' WHEN lower(path) LIKE '%.docx' THEN 'docx'
              ELSE 'other' END AS format,count(*) AS count FROM members
              WHERE g=? AND status!='indexed' GROUP BY status,reason,format ORDER BY status,format,reason""",
            (fg,),
        )]
    return {"workspace_id": ws.name, "generation": row["g"], "counts": json.loads(row["counts"]),
            "skips": skips,
            "last_success": row["last_success"], "dirty": bool(row["dirty"]),
            "new_revisions": 0, "extractions": 0, "jobs": states, "policy": ws.policy,
            "provider": {"enabled": False, "calls": 0, "cost": 0}}


def assert_reconciled(db):
    pending = db.execute("""SELECT 1 FROM plans WHERE state IN
      ('applying','rolling_back','needs_recovery','rollback_pending','rollback_conflict') LIMIT 1""").fetchone()
    require(not pending, "STALE", "A filing journal requires operator reconciliation")
