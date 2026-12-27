"""Upgrade to current schema: a verified backup per attempt, conservative conversion and a report."""
from contextlib import closing
import json
import os
import re
from pathlib import Path
import shutil

from . import obligations, tasks
from .common import Error, digest, fingerprint, packed, require, uid, utc
from .config import absolute, private_dir
from .store import SCHEMA, connect, current, overlap, registry

_SINCE_TABLES = ("handoffs", "task_events", "outcomes", "executions", "obligations",
                 "resolution_events", "reactivations", "project_roots")
_SINCE_TABLES_OPT = (
    ("execution_occurrences", "g", None),
    ("policy_epochs", "g", None),
    ("projects", "updated_g", None),
    ("components", "valid_from", "valid_to"),
    ("component_roots", "from_g", "to_g"),
    ("project_grants", "granted_g", "revoked_g"),
    ("forget_events", "g", None),
    ("redaction_rules", "valid_from", "valid_to"),
    ("md_versions", "generation", None),
    ("md_publications", "generation", None),
    ("docs_manifests", "generation", None),
)


def _write(path, data):
    with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as handle:
        handle.write(data)
        handle.flush()
        os.fsync(handle.fileno())


def backup_attempt(db, catalog, version):
    """Copy and verify the catalog, registry and policy before anything is changed."""
    identifier = uid()
    root = private_dir(catalog.parent / "upgrade-backups")
    folder = private_dir(root / identifier)
    try:
        with closing(connect(folder / "catalog.sqlite")) as copy:
            db.backup(copy)
            require(copy.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
                    and not copy.execute("PRAGMA foreign_key_check").fetchone()
                    and copy.execute("PRAGMA user_version").fetchone()[0] == version,
                    "INTERNAL", "Upgrade backup failed verification")
        policy = catalog.parent / "policy.json"
        if policy.is_file():
            _write(folder / "policy.json", policy.read_bytes())
        # A registered workspace keeps the registry two levels up; a restore stage keeps it alongside.
        for source in (catalog.parent / "registry.sqlite", catalog.parent.parent.parent / "registry.sqlite"):
            if source.is_file():
                with closing(connect(source)) as live, closing(registry(folder)) as copy:
                    live.backup(copy)
                    require(copy.execute("PRAGMA integrity_check").fetchone()[0] == "ok",
                            "INTERNAL", "Upgrade backup failed verification")
                break
    except BaseException:
        shutil.rmtree(folder, ignore_errors=True)
        raise
    return {"id": identifier, "from": version, "folder": folder,
            "relative": folder.relative_to(catalog.parent).as_posix()}


def _snapshot(folder):
    with closing(connect(folder / "catalog.sqlite")) as copy:
        return digest("\n".join(copy.iterdump()).encode("utf-8"))


def convert(db, attempt):
    """Fill the new tables from old records, inside the schema 6 transaction. Nothing is deleted."""
    from .authority import is_superseded, needs_lineage_review

    generation = current(db)
    for row in db.execute("SELECT * FROM handoffs ORDER BY sequence").fetchall():
        tasks.import_legacy(db, row)
    tasks.flag_ambiguous(db)
    for row in db.execute("""SELECT o.*,m.path FROM outcomes o
      LEFT JOIN (SELECT rev, max(path) AS path FROM members GROUP BY rev) m ON m.rev=o.rev
      ORDER BY o.g, o.created""").fetchall():
        report = json.loads(row["report"]) if row["report"] else None
        failing = (report["result"] in ("failed", "error") if report
                   else obligations.is_failing_text(row["result"]))
        if not failing:
            continue  # An old pass stays an assertion. It closes nothing, even on an exact match.
        scope = json.loads(row["input_scope"]) if row["input_scope"] else {}
        owner = scope.get("project")
        if owner is None:
            from .scope import project_key
            owner = project_key(db, row["path"] or "", generation)
        if report:
            report = dict(report, ended_at=report.get("ended_at"), suite=None, selection=None)
            if report["ended_at"] is None:
                from .observations import timestamp
                report["ended_at"] = timestamp(report["ended"])
        obligations.record(db, generation=row["g"], project=owner or "", command=row["command"],
                           environment=row["environment"], report=report, result=row["result"],
                           outcome_id=row["id"])
    expired = db.execute("SELECT count(*) FROM packets WHERE expiry>0").fetchone()[0]
    db.execute("UPDATE packets SET expiry=0")
    plans = db.execute("UPDATE plans SET state='invalidated' WHERE state IN ('proposed','approved')").rowcount
    jobs = db.execute("""UPDATE jobs SET state='failed',error='migration-invalidated'
      WHERE state IN ('queued','running')""").rowcount

    changed = []
    for row in db.execute("""SELECT path,rev FROM visible_members
      WHERE g=? AND status='indexed' ORDER BY path""", (generation,)).fetchall():
        role = ("superseded" if is_superseded(db, row["rev"], generation, legacy_schema=True)
                else "requires_review" if needs_lineage_review(db, row["rev"], generation) else None)
        if not role:
            continue
        review = db.execute("""SELECT role FROM assertions WHERE rev=? AND valid_to IS NULL
          AND role!='superseded' ORDER BY valid_from DESC LIMIT 1""", (row["rev"],)).fetchone()
        changed.append({"path": row["path"], "revision_id": row["rev"], "now": role,
                        "had_review": review["role"] if review else None})
    report = {
        "migration_id": attempt["id"], "from_schema": attempt["from"], "to_schema": 6,
        "source_generation": generation,
        "counts": {name: db.execute(f"SELECT count(*) FROM {name}").fetchone()[0]
                   for name in ("handoffs", "outcomes", "edges", "assertions", "tasks", "obligations")},
        "tasks_requiring_review": [dict(row) for row in db.execute(
            """SELECT t.project,t.task_id,e.review FROM tasks t JOIN task_events e ON e.event_id=t.head
               WHERE e.review IS NOT NULL ORDER BY t.project,t.task_id""")],
        "open_obligations": [dict(row) for row in db.execute(
            "SELECT id,project,suite,environment,state FROM obligations ORDER BY opened,id")],
        "superseded_or_requires_review": changed[:500],
        "expired_packets": expired, "invalidated_plans": plans, "failed_jobs": jobs,
    }
    db.execute("INSERT INTO migrations VALUES(?,?,?,?,?,?,?,?)",
               (attempt["id"], attempt["from"], 6, attempt["relative"], _snapshot(attempt["folder"]),
                generation, packed(report), utc()))


def record_migration(db, attempt, target_schema=SCHEMA):
    """Record a migration row and invalidate derived packet caches for post-6 additive migrations."""
    generation = current(db)
    from_schema = attempt["from"] if target_schema == attempt["from"] + 1 else target_schema - 1
    mig_id = attempt["id"] if target_schema == attempt["from"] + 1 else uid()
    expired = db.execute("SELECT count(*) FROM packets WHERE expiry>0").fetchone()[0]
    db.execute("UPDATE packets SET expiry=0")
    counts = {name: db.execute(f"SELECT count(*) FROM {name}").fetchone()[0]
              for name in ("handoffs", "outcomes", "edges", "assertions", "tasks", "obligations")}
    for name in ("execution_occurrences", "projects", "member_intervals", "active_chunks",
                 "md_objects", "md_versions"):
        if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)).fetchone():
            counts[name] = db.execute(f"SELECT count(*) FROM {name}").fetchone()[0]
    report = {
        "migration_id": mig_id,
        "from_schema": from_schema,
        "to_schema": target_schema,
        "source_generation": generation,
        "counts": counts,
        "expired_packets": expired,
    }
    db.execute("INSERT INTO migrations VALUES(?,?,?,?,?,?,?,?)",
               (mig_id, from_schema, target_schema, attempt["relative"], _snapshot(attempt["folder"]),
                generation, packed(report), utc()))


def latest_report(db, ws):
    row = db.execute("SELECT * FROM migrations ORDER BY rowid DESC LIMIT 1").fetchone()
    if not row:
        return {"migration": None}
    return {"migration": json.loads(row["report"]), "backup": str(ws.directory / row["backup"]),
            "created": row["created"]}


def export_since_upgrade(ws, output):
    """Write out what was recorded after the upgrade, because restoring the old backup discards it."""
    requested = Path(output).expanduser().absolute()
    target = absolute(requested.parent) / requested.name
    require(not target.exists() and not target.is_symlink(), "DENIED", "Export file must be new")
    require(not overlap(ws.home, target) and not overlap(ws.path, target), "DENIED",
            "Export outside the source folder and the application state")
    with ws.database() as db:
        row = db.execute("SELECT * FROM migrations ORDER BY rowid DESC LIMIT 1").fetchone()
        since = row["source_g"] if row else 0
        records = {name: [dict(item) for item in db.execute(f"SELECT * FROM {name} WHERE g>?", (since,))]
                   for name in _SINCE_TABLES}
        for name, col, end_col in _SINCE_TABLES_OPT:
            if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)).fetchone():
                if end_col:
                    records[name] = [dict(item) for item in db.execute(
                        f"SELECT * FROM {name} WHERE {col}>? OR {end_col}>?", (since, since)
                    )]
                else:
                    records[name] = [dict(item) for item in db.execute(
                        f"SELECT * FROM {name} WHERE {col}>?", (since,)
                    )]
        records["assertions"] = [dict(item) for item in db.execute(
            "SELECT * FROM assertions WHERE valid_from>?", (since,))]
        records["relationships"] = [dict(item) for item in db.execute(
            "SELECT * FROM edges WHERE valid_from>? OR revoked_g>?", (since, since))]
        records["aliases"] = [dict(item) for item in db.execute(
            "SELECT * FROM project_alias_spans WHERE from_g>? OR to_g>?", (since, since))]
    _write(target, json.dumps({"workspace_id": ws.name, "since_generation": since,
                               "records": records}, indent=2, ensure_ascii=False).encode("utf-8"))
    return {"output": str(target), "since_generation": since,
            "records": {name: len(items) for name, items in records.items()}}


_ATTEMPT_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")


def _copy_stream(src: Path, dst: Path):
    """Copy a file in bounded chunks without loading it into memory; durable and exclusive."""
    with open(src, "rb") as read, os.fdopen(os.open(dst, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as out:
        shutil.copyfileobj(read, out, 1024 * 1024)
        out.flush()
        os.fsync(out.fileno())


def _sqlite_copy(src: Path, dst: Path):
    """Consistent copy of a SQLite database including committed WAL frames."""
    with closing(connect(src)) as source, closing(connect(dst)) as target:
        source.backup(target)
        target.execute("PRAGMA wal_checkpoint(TRUNCATE)")


def _fsync_dir(path: Path):
    fd = os.open(path, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _keys(db, table, column):
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)).fetchone():
        return set()
    return {row[0] for row in db.execute(f"SELECT {column} FROM {table}")}


def _refuse_revival(current: Path, staged: Path):
    """A backup older than a forget or a redaction rule would undo it."""
    with closing(connect(current)) as now, closing(connect(staged)) as then:
        for table, column in (("forget_events", "forget_id"), ("redaction_rules", "rule_id")):
            require(_keys(now, table, column) <= _keys(then, table, column), "DENIED",
                    "Rollback refused: text was forgotten or redaction rules changed after this backup")


def _redact_restored(staged: Path, policy):
    """Apply today's redaction to the restored copy before anything can read it."""
    from .privacy import compact, mark_compaction, scrub_stored
    from .store import transaction

    with closing(connect(staged)) as db:
        mark_compaction(db)
        with transaction(db, write=True):
            scrub_stored(db, policy)
        require(compact(db) == "complete", "UNAVAILABLE", "Could not clean the restored copy")


def _set_registry_row(path: Path, name: str, row: dict):
    """Change one workspace's registration. Other workspaces share this file."""
    columns = [key for key in row if key != "name"]
    with closing(connect(path)) as db:
        db.execute(f"UPDATE roots SET {', '.join(f'{key}=?' for key in columns)} WHERE name=?",
                   [row[key] for key in columns] + [name])


def rollback_upgrade(ws, attempt_id: str | None = None) -> dict:
    """Restore this workspace's catalog, policy and registry row from an upgrade backup."""
    from .store import lock

    backups_dir = ws.directory / "upgrade-backups"
    require(backups_dir.is_dir() and not backups_dir.is_symlink(), "NOT_FOUND", "No upgrade backups exist")
    if attempt_id is not None:
        require(isinstance(attempt_id, str) and _ATTEMPT_RE.match(attempt_id) and ".." not in attempt_id,
                "INVALID", "Invalid upgrade backup identifier")
        folder = backups_dir / attempt_id
    else:
        candidates = sorted(
            (p for p in backups_dir.iterdir() if p.is_dir() and not p.is_symlink()),
            key=lambda p: p.stat().st_mtime_ns,
            reverse=True,
        )
        require(candidates, "NOT_FOUND", "No upgrade backup folders found")
        folder = candidates[0]
    require(folder.is_dir() and not folder.is_symlink(), "NOT_FOUND", "Unknown upgrade backup")
    require(folder.resolve().parent == backups_dir.resolve(), "INVALID", "Upgrade backup is outside the backup folder")
    cat_bak = folder / "catalog.sqlite"
    reg_bak = folder / "registry.sqlite"
    pol_bak = folder / "policy.json"
    for name in (cat_bak, reg_bak):
        require(name.is_file() and not name.is_symlink(), "INVALID", "Upgrade backup is incomplete")
    require(not pol_bak.is_symlink(), "INVALID", "Upgrade backup policy cannot be a symlink")

    with closing(connect(cat_bak)) as cdb, closing(connect(reg_bak)) as rdb:
        require(cdb.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
                and not cdb.execute("PRAGMA foreign_key_check").fetchone(),
                "INVALID", "Backup catalog failed integrity check")
        require(rdb.execute("PRAGMA integrity_check").fetchone()[0] == "ok",
                "INVALID", "Backup registry failed integrity check")
        target_version = int(cdb.execute("PRAGMA user_version").fetchone()[0])
        found = rdb.execute("SELECT * FROM roots WHERE name=?", (ws.name,)).fetchone()
        require(found, "INVALID", "Backup registry does not list this workspace")
        restored_row = dict(found)
        if pol_bak.is_file():
            row = found
            if row is not None:
                try:
                    stored = json.loads(pol_bak.read_text(encoding="utf-8"))
                except ValueError:
                    raise Error("INVALID", "Backup policy is not valid JSON") from None
                require(fingerprint(stored) == row["policy_hash"], "INVALID",
                        "Backup policy does not match its registry hash")

    reg_path = ws.home / "registry.sqlite"
    pol_path = ws.directory / "policy.json"
    with lock(ws.home / "registry.lock"), ws.writer():
        pid = os.getpid()
        new = {"cat": ws.catalog.with_name(f".rollback-cat-{pid}"),
               "pol": pol_path.with_name(f".rollback-pol-{pid}")}
        old = {"cat": ws.catalog.with_name(f".rollback-old-cat-{pid}"),
               "pol": pol_path.with_name(f".rollback-old-pol-{pid}")}
        targets = {"cat": ws.catalog, "pol": pol_path}
        with closing(connect(reg_path)) as live:
            current_row = dict(live.execute("SELECT * FROM roots WHERE name=?", (ws.name,)).fetchone())
        replaced, registered = [], False
        try:
            # Stage the new state and a consistent copy of the current state first.
            _sqlite_copy(cat_bak, new["cat"])
            if pol_bak.is_file():
                _copy_stream(pol_bak, new["pol"])
            if ws.catalog.is_file():
                _sqlite_copy(ws.catalog, old["cat"])
                _refuse_revival(old["cat"], new["cat"])
            if pol_path.is_file():
                _copy_stream(pol_path, old["pol"])
            _redact_restored(new["cat"], ws.policy)
            for suffix in ("-wal", "-shm"):
                Path(str(ws.catalog) + suffix).unlink(missing_ok=True)
            # Catalog first, registry second, policy last: policy.json never leads the database.
            os.replace(new["cat"], targets["cat"])
            replaced.append("cat")
            _set_registry_row(reg_path, ws.name, restored_row)
            registered = True
            if new["pol"].exists():
                os.replace(new["pol"], targets["pol"])
                replaced.append("pol")
            Path(f"{ws.catalog}.compact-pending").unlink(missing_ok=True)
            _fsync_dir(ws.directory)
            _fsync_dir(ws.home)
        except BaseException:
            for key in reversed(replaced):
                if old[key].exists():
                    os.replace(old[key], targets[key])
            if registered:
                _set_registry_row(reg_path, ws.name, current_row)
            raise
        finally:
            for group in (new, old):
                for leftover in group.values():
                    leftover.unlink(missing_ok=True)
                    for suffix in ("-wal", "-shm", ".compact-pending"):
                        Path(str(leftover) + suffix).unlink(missing_ok=True)
    return {"rolled_back": True, "backup_id": folder.name, "schema_version": target_version}


def verify_upgrade_consistency(ws) -> dict:
    """Confirm catalog.sqlite and registry.sqlite schema versions and integrity agree."""
    with closing(registry(ws.home)) as reg, ws.database() as db:
        reg_row = reg.execute("SELECT schema_version FROM roots WHERE name=?", (ws.name,)).fetchone()
        require(reg_row is not None, "NOT_FOUND", "Workspace missing from registry")
        cat_ver = int(db.execute("PRAGMA user_version").fetchone()[0])
        reg_ver = int(reg_row["schema_version"])
        integrity = db.execute("PRAGMA integrity_check").fetchone()[0]
        fk_errors = db.execute("PRAGMA foreign_key_check").fetchall()
        pol_file = ws.directory / "policy.json"
        if pol_file.is_file():
            row = reg.execute("SELECT policy_hash FROM roots WHERE name=?", (ws.name,)).fetchone()
            try:
                on_disk = fingerprint(json.loads(pol_file.read_text(encoding="utf-8")))
            except ValueError:
                on_disk = None
            require(row is not None and on_disk == row["policy_hash"], "INVALID",
                    "policy.json does not match the registry policy hash")
        require(cat_ver == reg_ver and integrity == "ok" and not fk_errors,
                "INVALID", "Catalog and registry state mismatch")
        return {"workspace_id": ws.name, "catalog_schema": cat_ver, "registry_schema": reg_ver,
                "integrity": integrity, "foreign_key_errors": len(fk_errors)}
