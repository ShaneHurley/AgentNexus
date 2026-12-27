"""Checksummed, scoped catalog snapshots, footprint accounting, and isolated restore."""
from contextlib import closing, nullcontext
import json
import os
from pathlib import Path
import re
import shutil
from tempfile import mkdtemp
import time
import zlib

from .access import Source, identity
from .common import Error, digest, fingerprint, packed, require, utc
from .config import absolute, private_dir, state_path, workspace_name
from .search import member_rows, reindex, verify
from .store import (
    SCHEMA,
    Workspace,
    _has_table,
    connect,
    current,
    current_policy_epoch,
    lock,
    migrate,
    overlap,
    rebuild_active_chunks,
    registry,
    transaction,
)

HASH = re.compile(r"[a-f0-9]{64}\Z")

RESIDUAL_BOUNDARIES = {
    "sqlite_physical_erasure_guaranteed": False,
    "reasons": [
        "SQLite DELETE/UPDATE may leave unvacuumed freed pages or WAL frames until checkpoint/VACUUM.",
        "Backup archives retain historical catalog and md_* objects independently until replaced or expired per policy.",
        "Original source files in the workspace are read-only and never modified or deleted by Librarian.",
    ],
}


def write(path, data):
    with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as handle:
        handle.write(data)
        handle.flush()
        os.fsync(handle.fileno())


def write_stream(path, source):
    """Copy a file in bounded chunks to a new private file and fsync it."""
    with open(source, "rb") as read, os.fdopen(
            os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as handle:
        shutil.copyfileobj(read, handle, 1024 ** 2)
        handle.flush()
        os.fsync(handle.fileno())


def fsync_dir(path):
    fd = os.open(path, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def file_digest(path):
    import hashlib

    hashed = hashlib.sha256()
    with path.open("rb") as handle:
        while block := handle.read(1024**2):
            hashed.update(block)
    return hashed.hexdigest()


def check_database(db, catalog=False):
    require(db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
            and not db.execute("PRAGMA foreign_key_check").fetchone(), "INVALID", "Backup database is inconsistent")
    if catalog:
        for item in db.execute("SELECT * FROM packets"):
            require(fingerprint(json.loads(item["data"])) == item["sha256"], "INVALID",
                    "Packet checksum failure")


def _fts_shadow_bytes(db, prefix: str) -> int:
    total = 0
    for suffix in ("data", "idx", "docsize", "config"):
        name = f"{prefix}_{suffix}"
        if _has_table(db, name):
            cols = [r[1] for r in db.execute(f"PRAGMA table_info({name})")]
            if "block" in cols:
                total += db.execute(f"SELECT coalesce(sum(length(block)), 0) FROM {name}").fetchone()[0]
            elif "sz" in cols:
                total += db.execute(f"SELECT coalesce(sum(length(sz)), 0) FROM {name}").fetchone()[0]
    return int(total)


def _history_manifest(db) -> dict | None:
    if not (_has_table(db, "md_objects") and _has_table(db, "md_versions") and _has_table(db, "md_heads")):
        return None
    objs = db.execute(
        """SELECT project_id, content_key, raw_bytes, stored_bytes, codec, codec_version
           FROM md_objects ORDER BY project_id, content_key"""
    ).fetchall()
    vers = db.execute(
        """SELECT version_id, project_id, logical_doc_id, rel_path, content_key, policy_state
           FROM md_versions ORDER BY version_id"""
    ).fetchall()
    heads = db.execute(
        """SELECT project_id, logical_doc_id, rel_path, head_version_id
           FROM md_heads ORDER BY project_id, logical_doc_id, rel_path"""
    ).fetchall()
    return {
        "objects_count": len(objs),
        "versions_count": len(vers),
        "heads_count": len(heads),
        "raw_bytes": sum(int(r["raw_bytes"]) for r in objs),
        "stored_bytes": sum(int(r["stored_bytes"]) for r in objs),
        "objects_digest": fingerprint([tuple(r) for r in objs]),
        "versions_digest": fingerprint([tuple(r) for r in vers]),
        "heads_digest": fingerprint([tuple(r) for r in heads]),
    }


def _policy_state_summary(db) -> dict:
    summary = {"policy_epoch": current_policy_epoch(db)}
    for table in ("projects", "project_grants", "forget_events", "redaction_rules", "policy_epochs"):
        if _has_table(db, table):
            summary[table] = db.execute(f"SELECT count(*) FROM {table}").fetchone()[0]
    if _has_table(db, "project_grants"):
        summary["active_grants"] = db.execute(
            "SELECT count(*) FROM project_grants WHERE revoked_g IS NULL"
        ).fetchone()[0]
    return summary


def footprint(ws, db=None, backup_dir: Path | str | None = None) -> dict:
    """Measure exact catalog, history payload, FTS index, WAL, and backup storage bytes."""
    ctx = nullcontext(db) if db is not None else ws.database()
    with ctx as conn:
        raw_bytes = 0
        stored_bytes = 0
        objects_count = 0
        versions_count = 0
        compressed_objects = 0
        if _has_table(conn, "md_objects"):
            row = conn.execute(
                """SELECT count(*), coalesce(sum(raw_bytes), 0), coalesce(sum(stored_bytes), 0),
                          coalesce(sum(CASE WHEN codec='zlib' THEN 1 ELSE 0 END), 0)
                   FROM md_objects"""
            ).fetchone()
            objects_count, raw_bytes, stored_bytes, compressed_objects = (int(v) for v in row)
        if _has_table(conn, "md_versions"):
            versions_count = int(conn.execute("SELECT count(*) FROM md_versions").fetchone()[0])

        chunks_bytes = int(conn.execute("SELECT coalesce(sum(length(CAST(body AS BLOB))), 0) FROM chunks").fetchone()[0])
        active_chunks_bytes = 0
        if _has_table(conn, "active_chunks"):
            active_chunks_bytes = int(conn.execute(
                "SELECT coalesce(sum(length(CAST(body AS BLOB))), 0) FROM active_chunks"
            ).fetchone()[0])
        fts_bytes = (
            _fts_shadow_bytes(conn, "chunks_fts")
            + _fts_shadow_bytes(conn, "active_chunks_fts")
            + _fts_shadow_bytes(conn, "md_search")
        )
        page_count = int(conn.execute("PRAGMA page_count").fetchone()[0])
        page_size = int(conn.execute("PRAGMA page_size").fetchone()[0])
        freelist_count = int(conn.execute("PRAGMA freelist_count").fetchone()[0])

    catalog_bytes = ws.catalog.stat().st_size if ws.catalog.is_file() else 0
    wal_path = Path(str(ws.catalog) + "-wal")
    wal_bytes = wal_path.stat().st_size if wal_path.is_file() else 0
    reg_path = ws.home / "registry.sqlite"
    registry_bytes = reg_path.stat().st_size if reg_path.is_file() else 0
    backup_bytes = 0
    if backup_dir is not None:
        bdir = Path(backup_dir)
        if bdir.is_dir():
            backup_bytes = sum(f.stat().st_size for f in bdir.rglob("*") if f.is_file() and not f.is_symlink())

    return {
        "raw_payload_bytes": raw_bytes,
        "stored_object_bytes": stored_bytes,
        "compression_saved_bytes": raw_bytes - stored_bytes,
        "compression_ratio": round(stored_bytes / raw_bytes, 4) if raw_bytes else 1.0,
        "objects_count": objects_count,
        "compressed_objects_count": compressed_objects,
        "versions_count": versions_count,
        "chunks_bytes": chunks_bytes,
        "active_chunks_bytes": active_chunks_bytes,
        "fts_index_bytes": fts_bytes,
        "sqlite_allocated_bytes": page_count * page_size,
        "sqlite_free_bytes": freelist_count * page_size,
        "catalog_db_bytes": catalog_bytes,
        "wal_bytes": wal_bytes,
        "registry_db_bytes": registry_bytes,
        "backup_bytes": backup_bytes,
    }


def _fallback_verify_and_rebuild_history(db):
    """Self-contained Schema 10 verification and SQLite 3.42.0 md_search rebuild if history.py is unavailable."""
    if not _has_table(db, "md_objects"):
        return {"entries_indexed": 0}
    for row in db.execute("SELECT * FROM md_objects").fetchall():
        meta = json.loads(row["integrity_meta"]) if row["integrity_meta"] else {}
        if isinstance(meta, dict) and meta.get("purged"):
            continue
        codec = row["codec"]
        require(codec in ("raw", "zlib") and row["codec_version"] == 1, "INTERNAL", "Unknown history codec")
        payload = bytes(row["payload"])
        require(len(payload) == row["stored_bytes"], "INTERNAL", "Corrupt history payload length")
        if codec == "raw":
            raw = payload
        else:
            decomp = zlib.decompressobj()
            raw = decomp.decompress(payload) + decomp.flush()
            require(decomp.eof and not decomp.unused_data and not decomp.unconsumed_tail,
                    "INTERNAL", "Corrupt zlib history stream")
        require(len(raw) == row["raw_bytes"] and digest(raw) == row["content_key"],
                "INTERNAL", "Corrupt history object digest")
    db.execute("DELETE FROM md_search_entries")
    db.execute("INSERT INTO md_search(md_search) VALUES('delete-all')")
    indexed = 0
    for row in db.execute(
        """SELECT DISTINCT project_id, content_key FROM md_versions
           WHERE policy_state IN ('active', 'retained') ORDER BY project_id, content_key"""
    ).fetchall():
        proj, key = row["project_id"], row["content_key"]
        if _has_table(db, "forget_events") and db.execute(
            """SELECT 1 FROM forget_events WHERE project_id=? AND (
                 (target_type='project' AND target_id=?)
                 OR (target_type='content_key' AND target_id=?)
                 OR content_key=?) LIMIT 1""",
            (proj, proj, key, key),
        ).fetchone():
            continue
        obj = db.execute("SELECT * FROM md_objects WHERE project_id=? AND content_key=?", (proj, key)).fetchone()
        if not obj:
            continue
        raw = bytes(obj["payload"]) if obj["codec"] == "raw" else zlib.decompress(bytes(obj["payload"]))
        text = raw.decode("utf-8", errors="replace")
        paths = " ".join(dict.fromkeys(
            r[0] for r in db.execute(
                "SELECT rel_path FROM md_versions WHERE project_id=? AND content_key=? AND policy_state IN ('active','retained')",
                (proj, key),
            )
        ))
        cur = db.execute(
            "INSERT INTO md_search_entries(project_id, content_key, rel_paths, headings) VALUES(?,?,?,'')",
            (proj, key, paths),
        )
        db.execute(
            "INSERT INTO md_search(rowid, project_id, content_key, rel_paths, headings, body) VALUES(?,?,?,?,'',?)",
            (cur.lastrowid, proj, key, paths, text),
        )
        indexed += 1
    return {"entries_indexed": indexed}


def _verify_and_rebuild_history(db):
    if not (_has_table(db, "md_objects") and _has_table(db, "md_versions") and _has_table(db, "md_heads")):
        return None
    try:
        from . import history as hist_mod
        hist_mod.verify_history(db, raise_on_error=True)
        rebuild = hist_mod.rebuild_history_search(db)
        return {"verified": True, **rebuild, **_history_manifest(db)}
    except ImportError:
        rebuild = _fallback_verify_and_rebuild_history(db)
        return {"verified": True, **rebuild, **_history_manifest(db)}


def backup(ws, output, *, witness_output=None):
    requested = Path(output).expanduser().absolute()
    parent = absolute(requested.parent)
    dest = parent / requested.name
    require(dest.name not in (".", "..", "") and not dest.exists() and not dest.is_symlink(),
            "DENIED", "Backup destination must be a new directory")
    require(not overlap(ws.home, dest), "DENIED", "Backup destination overlaps application state")
    with lock(ws.home / "registry.lock"), closing(registry(ws.home)) as roots:
        require(not any(overlap(Path(row["path"]), dest) for row in roots.execute("SELECT path FROM roots")),
                "DENIED", "Backup destination overlaps a source root")
        entry = dict(roots.execute("SELECT * FROM roots WHERE name=?", (ws.name,)).fetchone())
        stage = Path(mkdtemp(prefix=".librarian-backup-", dir=parent))
        try:
            with ws.writer(), ws.database() as live:
                with closing(registry(stage)) as reg_copy:
                    roots.backup(reg_copy)
                    reg_copy.execute("DELETE FROM roots WHERE name!=?", (ws.name,))
                    reg_copy.execute("VACUUM")
                with closing(connect(stage / "catalog.sqlite")) as catalog:
                    live.backup(catalog)
                write(stage / "policy.json", packed(ws.policy).encode())
                (stage / "blobs").mkdir(mode=0o700)
                keys = {row[0] for row in live.execute("SELECT DISTINCT blob FROM revisions WHERE blob IS NOT NULL")}
                for key in keys:
                    require(HASH.fullmatch(key), "INTERNAL", "Invalid snapshot key")
                    src = ws.directory / "blobs" / key
                    require(src.is_file() and not src.is_symlink() and file_digest(src) == key,
                            "UNAVAILABLE", "Snapshot storage failed validation")
                    write_stream(stage / "blobs" / key, src)
                # D04/D09: snapshot RestrictionLedger and MethodStore when present (no side-effect creation).
                import sqlite3 as _sqlite3
                from . import ledger
                src_ledger = ws.directory / "restrictions.sqlite"
                if src_ledger.is_file() and not src_ledger.is_symlink():
                    with closing(_sqlite3.connect(f"file:{src_ledger.resolve().as_posix()}?mode=ro", uri=True)) as lsrc, \
                         closing(_sqlite3.connect(str(stage / "restrictions.sqlite"))) as ldst:
                        lsrc.backup(ldst)
                        ldst.execute("PRAGMA journal_mode=DELETE")
                    os.chmod(stage / "restrictions.sqlite", 0o600)
                    rest_head = ledger.read_head_if_exists(stage / "restrictions.sqlite", fallback_installation=str(ws.name))
                else:
                    rest_head = ledger.workspace_ledger_head_readonly(ws)
                src_methods = ws.directory / "methods.sqlite"
                if src_methods.is_file() and not src_methods.is_symlink():
                    with closing(_sqlite3.connect(f"file:{src_methods.resolve().as_posix()}?mode=ro", uri=True)) as msrc, \
                         closing(_sqlite3.connect(str(stage / "methods.sqlite"))) as mdst:
                        msrc.backup(mdst)
                        mdst.execute("PRAGMA journal_mode=DELETE")
                    os.chmod(stage / "methods.sqlite", 0o600)
                files = {file.relative_to(stage).as_posix(): file_digest(file)
                         for file in stage.rglob("*") if file.is_file()}
                hist_summary = _history_manifest(live)
                policy_state = _policy_state_summary(live)
                manifest = {
                    "schema": SCHEMA,
                    "captured": utc(),
                    "workspace_id": ws.name,
                    "generation": current(live),
                    "source": [entry["device"], entry["inode"]],
                    "policy_epoch": policy_state["policy_epoch"],
                    "policy_state": policy_state,
                    "restrictions_head": rest_head,
                    "residual_boundaries": RESIDUAL_BOUNDARIES,
                    "files": files,
                }
                if hist_summary is not None:
                    manifest["history"] = hist_summary
                write(stage / "manifest.json", packed(manifest).encode())
                fp = footprint(ws, live, backup_dir=stage)
            require(not dest.exists() and not dest.is_symlink(), "CONFLICT", "Backup target appeared")
            fsync_dir(stage)
            stage.chmod(0o700)
            # One atomic rename publishes the complete backup; a crash leaves no partial destination.
            os.rename(stage, dest)
            fsync_dir(parent)
            # D04 two-channel freshness witness exported separately from backup dir.
            witness = ledger.export_witness(rest_head)
            witness_written = None
            if witness_output is not None:
                wpath = Path(witness_output).expanduser().resolve(strict=False)
                require(not overlap(dest, wpath), "DENIED",
                        "Freshness witness must be stored separately from the backup directory")
                require(not wpath.exists() and not wpath.is_symlink(), "CONFLICT",
                        "Freshness witness path already exists")
                wpath.parent.mkdir(parents=True, exist_ok=True)
                write(wpath, packed(witness).encode("utf-8"))
                witness_written = str(wpath)
            result = {
                "backup": str(dest),
                "generation": manifest["generation"],
                "files": len(files),
                "policy_epoch": manifest["policy_epoch"],
                "history": hist_summary,
                "footprint": fp,
                "residual_boundaries": RESIDUAL_BOUNDARIES,
                "witness": witness,
            }
            if witness_written is not None:
                result["witness_path"] = witness_written
            return result
        finally:
            shutil.rmtree(stage, ignore_errors=True)


def checked_manifest(directory):
    directory = absolute(directory)
    file = directory / "manifest.json"
    require(file.is_file() and not file.is_symlink() and file.stat().st_size <= 16 * 1024**2,
            "INVALID", "Backup manifest is missing or unsafe")
    manifest = json.loads(file.read_text(encoding="utf-8"))
    name = workspace_name(manifest.get("workspace_id"))
    require(isinstance(manifest.get("schema"), int) and 1 <= manifest.get("schema") <= SCHEMA
            and isinstance(manifest.get("files"), dict),
            "INVALID", "Backup schema is unsupported")
    listing = manifest["files"]
    required = {"catalog.sqlite", "registry.sqlite", "policy.json"}
    optional = {"restrictions.sqlite", "methods.sqlite"}
    require(required <= listing.keys(), "INVALID", "Backup files are missing")
    require(not (directory / "blobs").is_symlink(), "INVALID", "Unsafe blob directory")
    present = {path.relative_to(directory).as_posix() for path in directory.rglob("*")
               if path.is_file() or path.is_symlink()}
    extra = present - set(listing) - {"manifest.json"}
    require(not extra, "INVALID", "Backup contains files that its manifest does not list")
    for key, sha in listing.items():
        require((key in required or key in optional or (key.startswith("blobs/") and HASH.fullmatch(key[6:])))
                and isinstance(sha, str) and HASH.fullmatch(sha), "INVALID", "Unsafe backup manifest entry")
        path = directory / key
        require(path.is_file() and not path.is_symlink() and file_digest(path) == sha,
                "INVALID", "Backup checksum mismatch")
    return directory, name, manifest


def restore(directory, workspace, root=None, *, witness=None, local_head=None):
    t0 = time.perf_counter()
    directory, name, manifest = checked_manifest(directory)
    from . import contracts, ledger
    witness_data = None
    if witness is not None:
        if isinstance(witness, (str, Path)):
            try:
                witness_data = contracts.parse_json_strict(Path(witness).read_bytes())
            except (OSError, TypeError, ValueError) as exc:
                raise Error("INVALID", f"Invalid freshness witness file: {exc}") from exc
        elif isinstance(witness, dict):
            witness_data = witness
        else:
            raise Error("INVALID", "Freshness witness must be a path or mapping")
    require(name == workspace_name(workspace), "DENIED", "Backup is for a different workspace")
    home_path = state_path()
    require(not overlap(home_path.resolve(), directory), "DENIED", "Backup and restore state overlap")
    use_root = absolute(root) if root is not None else None
    if use_root:
        require(not overlap(use_root, home_path.resolve()) and not overlap(use_root, directory)
                and use_root != Path.home().resolve() and use_root != Path(use_root.anchor),
                "DENIED", "Unsafe replacement root")
    home = private_dir(home_path)
    with lock(home / "registry.lock"):
        require(not any(path.name != "registry.lock" for path in home.iterdir()),
                "DENIED", "Restore needs a new isolated application home")
        stage = Path(mkdtemp(prefix=".restore-", dir=home))
        try:
            for relative in manifest["files"]:
                file = stage / relative
                file.parent.mkdir(mode=0o700, exist_ok=True)
                write_stream(file, directory / relative)
                require(file_digest(file) == manifest["files"][relative], "INVALID", "Backup changed during copy")
            restored_history = None
            with closing(connect(stage / "registry.sqlite")) as reg, closing(connect(stage / "catalog.sqlite")) as db:
                check_database(reg)
                check_database(db, catalog=True)
                entry = reg.execute("SELECT * FROM roots WHERE name=?", (name,)).fetchone()
                policy = json.loads((stage / "policy.json").read_text(encoding="utf-8"))
                require(entry and packed(policy) == entry["policy"] and fingerprint(policy) == entry["policy_hash"]
                        and list((entry["device"], entry["inode"])) == manifest["source"]
                        and current(db) == manifest["generation"], "INVALID", "Backup metadata is inconsistent")
                for row in db.execute("SELECT DISTINCT blob,sha256 FROM revisions WHERE blob IS NOT NULL"):
                    require(row["blob"] == row["sha256"] and "blobs/" + row["blob"] in manifest["files"],
                            "INVALID", "Backup snapshot is missing")
                require(db.execute("PRAGMA user_version").fetchone()[0] == manifest["schema"],
                        "INVALID", "Backup catalog schema differs from manifest")
                if manifest["schema"] >= 8:
                    actual_state = _policy_state_summary(db)
                    require(manifest.get("policy_epoch") == actual_state["policy_epoch"]
                            and packed(manifest.get("policy_state")) == packed(actual_state),
                            "INVALID", "Backup policy epoch or state does not match its catalog")
                if _has_table(db, "md_objects") and manifest["schema"] >= 10:
                    require("history" in manifest, "INVALID", "Backup history digest is missing")
                if "history" in manifest and _has_table(db, "md_objects"):
                    actual_hist = _history_manifest(db)
                    for key in ("objects_digest", "versions_digest", "heads_digest"):
                        require(actual_hist[key] == manifest["history"][key],
                                "INVALID", "Backup history digest mismatch")
                migrate(db, stage / "catalog.sqlite")
                reg.execute("UPDATE roots SET schema_version=? WHERE name=?", (SCHEMA, name))
                if use_root:
                    new_identity = identity(use_root.stat())
                    with Source(use_root, *new_identity, policy.get("exclude_prefixes", ())) as source:
                        for row in member_rows(db, current(db)):
                            verify(None, source, row)
                    reg.execute("UPDATE roots SET path=?,device=?,inode=? WHERE name=?",
                                (str(use_root), *new_identity, name))
                with transaction(db, write=True):
                    # A transfer cannot re-authorize an old agent session.
                    db.execute("UPDATE project_grants SET revoked_g=? WHERE revoked_g IS NULL", (current(db),))
                    db.execute("DELETE FROM method_terms")
                    reindex(db)
                    restored_history = _verify_and_rebuild_history(db)
                    if _has_table(db, "refresh_journal"):
                        db.execute("UPDATE refresh_journal SET state='interrupted' WHERE state IN ('started','staging')")
                    db.execute("UPDATE plans SET state='invalidated'")
                    db.execute("UPDATE jobs SET state='failed',error='restore-invalidated' WHERE state IN ('queued','running')")
                    db.execute("UPDATE packets SET expiry=0")
                    if _has_table(db, "output_journal"):
                        db.execute("UPDATE output_journal SET phase='interrupted' WHERE phase IN ('staging','staged')")
            # Verify optional RestrictionLedger and MethodStore backups, stripping method grants on restore.
            import sqlite3 as _sqlite3
            stage_ledger = stage / "restrictions.sqlite"
            backup_head = local_head
            if stage_ledger.is_file():
                with closing(_sqlite3.connect(str(stage_ledger))) as ldb:
                    require(ldb.execute("PRAGMA integrity_check").fetchone()[0] == "ok",
                            "INVALID", "Backup restrictions ledger failed integrity check")
                file_head = ledger.read_head_if_exists(stage_ledger, fallback_installation=name)
                if "restrictions_head" in manifest:
                    mh = manifest["restrictions_head"]
                    require(
                        mh.get("installation") == file_head["installation"]
                        and mh.get("restriction_seq") == file_head["restriction_seq"]
                        and mh.get("ledger_sha256") == file_head["ledger_sha256"],
                        "INVALID", "Backup restrictions ledger does not match manifest head",
                    )
                if backup_head is None:
                    backup_head = file_head
            elif backup_head is None and "restrictions_head" in manifest:
                backup_head = manifest["restrictions_head"]
            stage_methods = stage / "methods.sqlite"
            if stage_methods.is_file():
                with closing(_sqlite3.connect(str(stage_methods), autocommit=True, isolation_level=None)) as mdb:
                    require(mdb.execute("PRAGMA integrity_check").fetchone()[0] == "ok",
                            "INVALID", "Backup methods database failed integrity check")
                    if mdb.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='collection_grant'").fetchone():
                        mdb.execute("BEGIN IMMEDIATE")
                        try:
                            mdb.execute("UPDATE collection_grant SET revoked=1 WHERE revoked=0")
                            mdb.execute("COMMIT")
                        except BaseException:
                            if mdb.in_transaction:
                                mdb.execute("ROLLBACK")
                            raise
            if witness_data is not None and backup_head is not None:
                freshness_check = ledger.verify_freshness_witness(backup_head, witness_data)
            elif witness_data is not None:
                # Legacy backup without a ledger head: still validate witness digest & schema.
                prelim = ledger.verify_freshness_witness(
                    {"installation": "__missing__", "restriction_seq": -1, "ledger_sha256": ""},
                    witness_data,
                )
                if prelim.get("reason") in ("invalid_witness_digest", "malformed_witness", "witness_tampered"):
                    freshness_check = prelim
                else:
                    freshness_check = {"verified": False, "reason": "backup_missing_ledger_head",
                                       "witness_seq": witness_data.get("restriction_seq")}
            else:
                freshness_check = {"verified": False, "reason": "missing_witness"}
            recovery_mode = "verified" if freshness_check.get("verified") else "unverified_freshness_read_only"
            if use_root:
                base = stage / "workspaces" / name
                base.mkdir(parents=True, mode=0o700)
                base.parent.chmod(0o700)
                for file in ("policy.json", "catalog.sqlite", "blobs", "upgrade-backups",
                             "restrictions.sqlite", "methods.sqlite"):
                    item = stage / file
                    if item.exists():
                        os.rename(item, base / file)
                        if file in ("restrictions.sqlite", "methods.sqlite"):
                            os.chmod(base / file, 0o600)
                write(base / "recovery.json", packed({
                    "recovery_mode": recovery_mode,
                    "freshness_check": freshness_check,
                    "approvals_invalidated": True,
                    "restored_at": utc(),
                }).encode("utf-8"))
                for subdir in ("staging", "views", "logs", "blobs"):
                    (base / subdir).mkdir(mode=0o700, exist_ok=True)
                os.rename(stage / "workspaces", home / "workspaces")
                try:
                    os.rename(stage / "registry.sqlite", home / "registry.sqlite")
                except BaseException:
                    shutil.rmtree(home / "workspaces", ignore_errors=True)
                    raise
            restore_ms = round((time.perf_counter() - t0) * 1000, 3)
            result = {
                "workspace_id": name,
                "checked": True,
                "restored": bool(use_root),
                "generation": manifest["generation"],
                "approvals_invalidated": True,
                "freshness_check": freshness_check,
                "recovery_mode": recovery_mode,
                "restore_ms": restore_ms,
                "history": restored_history,
                "residual_boundaries": RESIDUAL_BOUNDARIES,
            }
            if use_root:
                result["footprint"] = footprint(Workspace(name), backup_dir=directory)
            return result
        finally:
            shutil.rmtree(stage, ignore_errors=True)


def read_recovery_status(ws) -> dict:
    """Read workspace recovery.json strictly; defaults to normal if absent."""
    from . import contracts
    path = Path(ws.directory) / "recovery.json"
    if not path.is_file():
        return {"recovery_mode": "normal"}
    return contracts.parse_json_strict(path.read_bytes())


def require_not_quarantined(ws, action: str) -> None:
    """Block mutations, grants, exports, and non-owner serving while freshness is unverified."""
    status = read_recovery_status(ws)
    if status.get("recovery_mode") == "unverified_freshness_read_only":
        raise Error(
            "DENIED",
            f"Operation {action!r} is blocked while workspace is in unverified_freshness_read_only quarantine. "
            "Re-verify restrictions and run `librarian recovery-acknowledge --reason ...` first.",
        )


def acknowledge_recovery(ws, reason: str) -> dict:
    """Explicit owner acknowledgement clearing unverified_freshness_read_only quarantine."""
    require(isinstance(reason, str) and bool(reason.strip()), "INVALID",
            "Provide a non-empty --reason for recovery-acknowledge")
    path = Path(ws.directory) / "recovery.json"
    current_status = read_recovery_status(ws)
    updated = {
        **current_status,
        "recovery_mode": "owner_acknowledged",
        "acknowledged_at": utc(),
        "acknowledged_reason": reason.strip(),
    }
    from .common import uid
    tmp = path.parent / f".recovery-{uid()}.tmp"
    write(tmp, packed(updated).encode("utf-8"))
    os.chmod(tmp, 0o600)
    os.replace(tmp, path)
    return updated
