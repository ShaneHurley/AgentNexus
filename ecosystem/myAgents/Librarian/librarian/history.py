"""Lossless, project-scoped Markdown history store, search, diff, export, and verification."""
import difflib
import json
import os
from pathlib import Path
import re
import zlib

from . import config, privacy, scan, scope, store
from .common import Error, digest, fingerprint, packed, require, uid, utc, valid_text

CODEC_VERSION = 1
MAX_OBJECT_BYTES = config.MAX_INPUT
ZLIB_HEADER_OVERHEAD = 16
HEADING_RE = re.compile(r"^(#{1,6})[^\S\n]+(\S(?:.*\S)?)[^\S\n]*$", re.MULTILINE)
TERMS_RE = re.compile(r"[^\W_]+", re.UNICODE)
_SEARCH_SCAN_CAP = 1000


def import_markdown(ws, project_id, *, preview_id=None):
    """Review and capture indexed source Markdown without writing to the source."""
    with ws.writer(), ws.database() as db, store.transaction(db, write=True), ws.source() as source:
        _require_history_schema(db)
        store.assert_reconciled(db)
        generation = store.current(db)
        project_id = scope.explicit_project(db, generation, project_id)
        _check_grant(db, project_id, mutate=True)
        scan._managed_exclusions(db, ws, source)
        epoch = store.current_policy_epoch(db)
        paths, excluded = [], {}
        raw_total = 0
        approved = None
        if preview_id is not None:
            row = db.execute(
                "SELECT * FROM discovery_previews WHERE preview_id=? AND mode='markdown_import'",
                (preview_id,),
            ).fetchone()
            require(row, "NOT_FOUND", "Unknown Markdown import preview")
            require(row["state"] == "pending" and row["policy_hash"] == ws.policy_hash
                    and (row["device"], row["inode"]) == tuple(ws.binding)
                    and row["root_path"] == str(ws.path),
                    "STALE", "Markdown import preview is obsolete")
            approved = json.loads(row["payload"])
            require(row["fingerprint"] == fingerprint(approved), "INTERNAL", "Import preview failed integrity check")
            require((approved["project_id"], approved["generation"], approved["policy_epoch"])
                    == (project_id, generation, epoch), "STALE", "Project, inventory or policy changed since preview")

        rows = db.execute(
            """SELECT path, doc, rev, sha256, size, status, reason FROM member_intervals
               WHERE from_g<=? AND (to_g IS NULL OR to_g>?) ORDER BY path""",
            (generation, generation),
        )
        for item in rows:
            path = item["path"]
            if Path(path).suffix.lower() not in (".md", ".markdown"):
                continue
            if scope.project_key(db, path, generation) != project_id:
                continue
            reason = item["reason"]
            if item["status"] != "indexed" or reason in ("ambiguous-name", "excluded"):
                reason = "unavailable"
            elif (config.is_secret_path(path) or privacy.sanitize_filename(path, policy=ws.policy)[1]
                  or privacy.is_forgotten(db, project_id, path=path, doc_id=item["doc"],
                                          rev_id=item["rev"], content_key=item["sha256"])):
                reason = "policy"
            else:
                reason = None
            if reason:
                excluded[reason] = excluded.get(reason, 0) + 1
                continue
            try:
                stat, checksum, raw = source.read(path, capture=True)
            except OSError:
                raise Error("STALE", "A Markdown source could not be read. Refresh and preview again.") from None
            require(checksum == item["sha256"], "STALE", "Markdown changed since refresh")
            _, redactions = privacy.redact_text(raw.decode("utf-8", errors="replace"), db=db,
                                               generation=generation, policy=ws.policy,
                                               project_id=project_id, surface="storage")
            if redactions:
                excluded["policy"] = excluded.get("policy", 0) + 1
                continue
            paths.append({"path": path, "bytes": stat.st_size, "sha256": checksum, "revision_id": item["rev"]})
            raw_total += stat.st_size

        proposal = {"project_id": project_id, "generation": generation, "policy_epoch": epoch,
                    "paths": paths, "excluded": excluded, "raw_bytes": raw_total,
                    "catalog": str(ws.catalog)}
        if approved is None:
            preview_id = uid()
            db.execute(
                """INSERT INTO discovery_previews
                   (preview_id, root_path, device, inode, mode, fingerprint, payload, policy_hash, state, created)
                   VALUES(?,?,?,?,'markdown_import',?,?,?,'pending',?)""",
                (preview_id, str(ws.path), *ws.binding, fingerprint(proposal), packed(proposal), ws.policy_hash, utc()),
            )
            return {"preview_id": preview_id, **proposal}

        require(proposal == approved, "STALE", "Markdown import scope changed since preview")
        versions, created = [], 0
        for item in paths:
            path = item["path"]
            try:
                _, checksum, raw = source.read(path, capture=True, limit=item["bytes"])
            except OSError:
                raise Error("STALE", "A reviewed Markdown source became inaccessible") from None
            require(checksum == item["sha256"], "STALE", "A reviewed Markdown source changed")
            version = capture_version(
                db, project_id, "source:" + digest(path.encode()), path, raw,
                generation=generation, source_rev=item["revision_id"], origin="import",
                reason="Reviewed source Markdown import",
                quota_bytes=_import_quota(ws),
            )
            created += version["created"]
            versions.append({"rel_path": path, "version_id": version["version_id"]})
        db.execute("UPDATE discovery_previews SET state='confirmed', confirmed_g=? WHERE preview_id=?",
                   (generation, preview_id))
        return {"project_id": project_id, "versions": versions, "versions_created": created,
                "raw_bytes": raw_total, "excluded": excluded}


def _has_history_tables(db) -> bool:
    row = db.execute(
        "SELECT count(*) FROM sqlite_master WHERE type='table' AND name IN ('md_objects','md_versions','md_heads','md_search_entries')"
    ).fetchone()
    return bool(row and row[0] == 4)


def _import_quota(ws):
    mib = ws.policy.get("retain_mib", 0) if isinstance(ws.policy, dict) else 0
    return int(mib) * 1048576 if mib and mib > 0 else None


def _require_history_schema(db):
    require(_has_history_tables(db), "UNAVAILABLE", "Markdown history requires schema 10+")


def _check_grant(db, project_id: str, *, scope: str = "history", grantee: str = "default",
                 mutate: bool = False):
    """Reads accept a history or read grant; mutations require the history scope itself."""
    if mutate:
        allowed = privacy.has_active_grant(db, project_id, grantee=grantee, scope="history")
    else:
        allowed = (
            privacy.has_active_grant(db, project_id, grantee=grantee, scope=scope)
            or privacy.has_active_grant(db, project_id, grantee=grantee, scope="read")
        )
    require(allowed, "DENIED", "History access is denied by current project grant")
    require(not privacy.is_forgotten(db, project_id, target_type="project", target_id=project_id),
            "DENIED", "Project history was forgotten by privacy policy")


def encode_object(raw: bytes, *, max_bytes: int = MAX_OBJECT_BYTES) -> dict:
    """Encode exact original bytes using zlib (when smaller with header) or raw fallback."""
    require(isinstance(raw, (bytes, bytearray)), "INVALID", "Markdown object must be bytes")
    data = bytes(raw)
    require(len(data) <= max_bytes, "UNAVAILABLE", "Markdown object exceeds maximum size")
    content_key = digest(data)
    compressed = zlib.compress(data, level=6)
    if len(compressed) + ZLIB_HEADER_OVERHEAD < len(data):
        codec, payload = "zlib", compressed
    else:
        codec, payload = "raw", data
    meta = {
        "integrity_sha256": content_key,
        "raw_bytes": len(data),
        "stored_bytes": len(payload),
        "codec": codec,
        "codec_version": CODEC_VERSION,
    }
    return {
        "content_key": content_key,
        "raw_bytes": len(data),
        "stored_bytes": len(payload),
        "codec": codec,
        "codec_version": CODEC_VERSION,
        "payload": payload,
        "integrity_meta": meta,
    }


def decode_object(row, *, max_bytes: int = MAX_OBJECT_BYTES) -> bytes:
    """Decode and rigorously verify exact length, zlib EOF/no trailing bytes, and SHA-256."""
    require(row is not None, "NOT_FOUND", "History object is missing")
    try:
        meta = json.loads(row["integrity_meta"]) if row["integrity_meta"] else {}
    except (ValueError, TypeError):
        raise Error("INTERNAL", "Corrupt history object integrity metadata") from None
    if isinstance(meta, dict) and meta.get("purged"):
        raise Error("NOT_FOUND", "History object was purged by forget policy")
    codec = row["codec"]
    codec_version = row["codec_version"]
    require(codec in ("raw", "zlib") and codec_version == CODEC_VERSION,
            "INTERNAL", "Unknown or unsupported history object codec")
    raw_bytes = row["raw_bytes"]
    stored_bytes = row["stored_bytes"]
    payload = bytes(row["payload"])
    require(type(raw_bytes) is int and 0 <= raw_bytes <= max_bytes,
            "INTERNAL", "History object exceeds decoded size cap")
    require(type(stored_bytes) is int and len(payload) == stored_bytes,
            "INTERNAL", "History object payload truncated or size mismatch")
    if isinstance(meta, dict) and "integrity_sha256" in meta:
        require(meta["integrity_sha256"] == row["content_key"],
                "INTERNAL", "History object integrity metadata digest mismatch")
    if codec == "raw":
        raw = payload
    else:
        try:
            decomp = zlib.decompressobj()
            chunk = decomp.decompress(payload, max_bytes + 1)
            require(len(chunk) <= max_bytes, "INTERNAL", "Decoded history object exceeds size cap")
            tail = decomp.flush()
            raw = chunk + tail
            require(len(raw) <= max_bytes, "INTERNAL", "Decoded history object exceeds size cap")
            require(decomp.eof and not decomp.unused_data and not decomp.unconsumed_tail,
                    "INTERNAL", "Corrupt zlib history payload: missing EOF or trailing bytes")
        except zlib.error:
            raise Error("INTERNAL", "Corrupt zlib history payload") from None
    require(len(raw) == raw_bytes, "INTERNAL", "Decoded history object length mismatch")
    require(digest(raw) == row["content_key"], "INTERNAL", "Decoded history object digest mismatch")
    return raw


def _extract_headings(text: str) -> str:
    return " / ".join(match.group(2).strip() for match in HEADING_RE.finditer(text))[:600]


def _delete_fts_row(db, rowid: int, project_id: str, content_key: str, rel_paths: str, headings: str, body: str):
    db.execute(
        "INSERT INTO md_search(md_search, rowid, project_id, content_key, rel_paths, headings, body) "
        "VALUES('delete', ?, ?, ?, ?, ?, ?)",
        (rowid, project_id, content_key, rel_paths, headings, body),
    )


def _sync_md_search_entry(db, project_id: str, content_key: str):
    """Index each eligible (project_id, content_key) once in md_search after redaction."""
    if not _has_history_tables(db):
        return
    eligible = db.execute(
        """SELECT rel_path FROM md_versions
           WHERE project_id=? AND content_key=? AND policy_state IN ('active', 'retained')
           ORDER BY rel_path""",
        (project_id, content_key),
    ).fetchall()
    existing = db.execute(
        "SELECT rowid, rel_paths, headings FROM md_search_entries WHERE project_id=? AND content_key=?",
        (project_id, content_key),
    ).fetchone()
    obj = db.execute(
        "SELECT * FROM md_objects WHERE project_id=? AND content_key=?",
        (project_id, content_key),
    ).fetchone()

    if not eligible or not obj:
        if existing:
            if obj:
                try:
                    raw = decode_object(obj)
                    clean_body, _, _ = privacy.redact_chunk_text(
                        raw.decode("utf-8", errors="replace"), "", db=db, project_id=project_id, surface="storage"
                    )
                    _delete_fts_row(db, existing["rowid"], project_id, content_key,
                                    existing["rel_paths"], existing["headings"], clean_body)
                    db.execute("DELETE FROM md_search_entries WHERE rowid=?", (existing["rowid"],))
                    return
                except Error:
                    pass
            db.execute("DELETE FROM md_search_entries WHERE rowid=?", (existing["rowid"],))
            rebuild_history_search(db)
        return

    raw = decode_object(obj)
    text = raw.decode("utf-8", errors="replace")
    raw_headings = _extract_headings(text)
    clean_body, clean_headings, _ = privacy.redact_chunk_text(
        text, raw_headings, db=db, project_id=project_id, surface="storage"
    )
    rel_paths = " ".join(dict.fromkeys(r["rel_path"] for r in eligible))

    if existing:
        if existing["rel_paths"] == rel_paths and existing["headings"] == clean_headings:
            return
        _delete_fts_row(db, existing["rowid"], project_id, content_key,
                        existing["rel_paths"], existing["headings"], clean_body)
        db.execute(
            "UPDATE md_search_entries SET rel_paths=?, headings=? WHERE rowid=?",
            (rel_paths, clean_headings, existing["rowid"]),
        )
        db.execute(
            "INSERT INTO md_search(rowid, project_id, content_key, rel_paths, headings, body) VALUES(?,?,?,?,?,?)",
            (existing["rowid"], project_id, content_key, rel_paths, clean_headings, clean_body),
        )
    else:
        cur = db.execute(
            "INSERT INTO md_search_entries(project_id, content_key, rel_paths, headings) VALUES(?,?,?,?)",
            (project_id, content_key, rel_paths, clean_headings),
        )
        db.execute(
            "INSERT INTO md_search(rowid, project_id, content_key, rel_paths, headings, body) VALUES(?,?,?,?,?,?)",
            (cur.lastrowid, project_id, content_key, rel_paths, clean_headings, clean_body),
        )


def rebuild_history_search(db, project_id: str | None = None) -> dict:
    """Rebuild contentless FTS5 md_search from stored md_objects for permitted non-forgotten/non-deindexed versions."""
    _require_history_schema(db)
    # The contentless FTS index cannot delete a subset of rows, so every rebuild
    # (whatever project_id was requested) rebuilds all projects consistently.
    db.execute("DELETE FROM md_search_entries")
    db.execute("INSERT INTO md_search(md_search) VALUES('delete-all')")
    pairs = db.execute(
        """SELECT DISTINCT project_id, content_key FROM md_versions
           WHERE policy_state IN ('active', 'retained')
           ORDER BY project_id, content_key"""
    ).fetchall()

    indexed = 0
    for pair in pairs:
        proj, key = pair["project_id"], pair["content_key"]
        if privacy.is_forgotten(db, proj, content_key=key):
            continue
        obj = db.execute(
            "SELECT * FROM md_objects WHERE project_id=? AND content_key=?",
            (proj, key),
        ).fetchone()
        if not obj:
            continue
        try:
            raw = decode_object(obj)
        except Error as err:
            if err.code == "NOT_FOUND":
                continue
            raise
        eligible = db.execute(
            """SELECT rel_path FROM md_versions
               WHERE project_id=? AND content_key=? AND policy_state IN ('active', 'retained')
               ORDER BY rel_path""",
            (proj, key),
        ).fetchall()
        if not eligible:
            continue
        text = raw.decode("utf-8", errors="replace")
        raw_headings = _extract_headings(text)
        clean_body, clean_headings, _ = privacy.redact_chunk_text(
            text, raw_headings, db=db, project_id=proj, surface="storage"
        )
        rel_paths = " ".join(dict.fromkeys(r["rel_path"] for r in eligible))
        cur = db.execute(
            "INSERT INTO md_search_entries(project_id, content_key, rel_paths, headings) VALUES(?,?,?,?)",
            (proj, key, rel_paths, clean_headings),
        )
        db.execute(
            "INSERT INTO md_search(rowid, project_id, content_key, rel_paths, headings, body) VALUES(?,?,?,?,?,?)",
            (cur.lastrowid, proj, key, rel_paths, clean_headings, clean_body),
        )
        indexed += 1
    return {"entries_indexed": indexed}


def capture_version(db, project_id: str, logical_doc_id: str, rel_path: str, raw_bytes: bytes,
                    *, generation: int | None = None, source_rev: str | None = None,
                    origin: str = "capture", reason: str = "capture",
                    expected_predecessor: str | None = None, last_published_hash: str | None = None,
                    branch_state: str = "clean", expected_head_version: str | None = None,
                    quota_bytes: int | None = None) -> dict:
    """Capture exact Markdown bytes into project-local md_objects/md_versions/md_heads."""
    _require_history_schema(db)
    require(valid_text(project_id, 128) and bool(project_id.strip()), "INVALID", "Invalid project_id")
    require(valid_text(logical_doc_id, 128) and bool(logical_doc_id.strip()), "INVALID", "Invalid logical_doc_id")
    config.relative(rel_path)
    require(not config.is_secret_path(rel_path), "DENIED", "Secret path cannot be stored in history")
    require(valid_text(origin, 64) and valid_text(reason, 2000), "INVALID", "Invalid origin or reason")
    require(isinstance(raw_bytes, (bytes, bytearray)), "INVALID", "raw_bytes must be bytes")
    data = bytes(raw_bytes)
    encoded = encode_object(data)
    content_key = encoded["content_key"]

    head_row = db.execute(
        "SELECT * FROM md_heads WHERE project_id=? AND logical_doc_id=? AND rel_path=?",
        (project_id, logical_doc_id, rel_path),
    ).fetchone()
    if expected_head_version is not None:
        require((head_row["head_version_id"] if head_row else None) == expected_head_version,
                "CONFLICT", "History head changed concurrently")

    if head_row:
        head_ver = db.execute(
            "SELECT * FROM md_versions WHERE version_id=?", (head_row["head_version_id"],)
        ).fetchone()
        if (head_ver and head_ver["content_key"] == content_key
                and head_ver["policy_state"] in ("active", "retained")
                and (last_published_hash is None or head_row["last_published_hash"] == last_published_hash)):
            decode_object(db.execute(
                "SELECT * FROM md_objects WHERE project_id=? AND content_key=?",
                (project_id, content_key),
            ).fetchone())  # an unreadable copy is not "already captured"
            return {
                "created": False,
                "noop": True,
                "version_id": head_ver["version_id"],
                "content_key": content_key,
                "object_created": False,
                "codec": encoded["codec"],
                "raw_bytes": encoded["raw_bytes"],
                "stored_bytes": encoded["stored_bytes"],
            }

    existing_obj = db.execute(
        "SELECT * FROM md_objects WHERE project_id=? AND content_key=?",
        (project_id, content_key),
    ).fetchone()
    obj_needs_insert = existing_obj is None
    obj_is_purged = False
    if existing_obj is not None:
        try:
            meta = json.loads(existing_obj["integrity_meta"]) if existing_obj["integrity_meta"] else {}
        except (ValueError, TypeError):
            meta = {}
        if isinstance(meta, dict) and meta.get("purged"):
            obj_is_purged = True
            obj_needs_insert = False  # Will rehydrate below only if not forgotten
            require(not privacy.is_forgotten(db, project_id, content_key=content_key),
                    "DENIED", "Content key was forgotten by privacy policy")

    if quota_bytes is not None and (obj_needs_insert or obj_is_purged):
        used = db.execute(
            "SELECT coalesce(sum(stored_bytes), 0) FROM md_objects WHERE project_id=?",
            (project_id,),
        ).fetchone()[0]
        require(used + encoded["stored_bytes"] <= quota_bytes,
                "UNAVAILABLE", "History storage quota exceeded")

    now = utc()
    g = store.current(db) if generation is None else generation
    object_created = False
    if existing_obj is None:
        db.execute(
            "INSERT INTO md_objects(project_id, content_key, raw_bytes, stored_bytes, codec, codec_version, payload, integrity_meta, created_at) "
            "VALUES(?,?,?,?,?,?,?,?,?)",
            (project_id, content_key, encoded["raw_bytes"], encoded["stored_bytes"],
             encoded["codec"], encoded["codec_version"], encoded["payload"],
             packed(encoded["integrity_meta"]), now),
        )
        object_created = True
    else:
        meta = json.loads(existing_obj["integrity_meta"]) if existing_obj["integrity_meta"] else {}
        if isinstance(meta, dict) and meta.get("purged"):
            db.execute(
                """UPDATE md_objects SET raw_bytes=?, stored_bytes=?, codec=?, codec_version=?, payload=?, integrity_meta=?
                   WHERE project_id=? AND content_key=?""",
                (encoded["raw_bytes"], encoded["stored_bytes"], encoded["codec"], encoded["codec_version"],
                 encoded["payload"], packed(encoded["integrity_meta"]), project_id, content_key),
            )
            object_created = True

    version_id = uid()
    parent_id = head_row["head_version_id"] if head_row else None
    db.execute(
        """INSERT INTO md_versions
           (version_id, project_id, logical_doc_id, rel_path, source_rev, generation,
            content_key, origin, captured_at, parent_version_id, reason, policy_state)
           VALUES(?,?,?,?,?,?,?,?,?,?,?,'active')""",
        (version_id, project_id, logical_doc_id, rel_path, source_rev, g,
         content_key, origin, now, parent_id, reason),
    )
    db.execute(
        """INSERT INTO md_heads
           (project_id, logical_doc_id, rel_path, head_version_id, expected_predecessor, last_published_hash, branch_state, updated_at)
           VALUES(?,?,?,?,?,?,?,?)
           ON CONFLICT(project_id, logical_doc_id, rel_path) DO UPDATE SET
             head_version_id=excluded.head_version_id,
             expected_predecessor=excluded.expected_predecessor,
             last_published_hash=coalesce(excluded.last_published_hash, md_heads.last_published_hash),
             branch_state=excluded.branch_state,
             updated_at=excluded.updated_at""",
        (project_id, logical_doc_id, rel_path, version_id, expected_predecessor,
         last_published_hash, branch_state, now),
    )
    _sync_md_search_entry(db, project_id, content_key)
    return {
        "created": True,
        "noop": False,
        "version_id": version_id,
        "parent_version_id": parent_id,
        "content_key": content_key,
        "object_created": object_created,
        "codec": encoded["codec"],
        "raw_bytes": encoded["raw_bytes"],
        "stored_bytes": encoded["stored_bytes"],
    }


def search_history(db, project_id: str, query: str, *, limit: int = 20,
                   surface: str = "local", policy=None, grantee: str = "default") -> dict:
    """Search permitted historical Markdown objects via contentless FTS5 md_search."""
    _require_history_schema(db)
    _check_grant(db, project_id, scope="history", grantee=grantee)
    require(valid_text(query, 512), "INVALID", "Invalid history search query")
    require(type(limit) is int and 1 <= limit <= 100, "INVALID", "Limit must be 1–100")
    terms = list(dict.fromkeys(TERMS_RE.findall(query.lower())))
    require(0 < len(terms) <= 20, "INVALID", "History query must contain 1–20 searchable terms")

    and_expr = " AND ".join(f'"{t}"' for t in terms)
    or_expr = " OR ".join(f'"{t}"' for t in terms)
    rows = db.execute(
        """SELECT e.project_id, e.content_key, e.rel_paths, e.headings, bm25(md_search) AS rank
           FROM md_search
           JOIN md_search_entries e ON e.rowid=md_search.rowid
           WHERE md_search MATCH ? AND e.project_id=?
           ORDER BY rank, e.content_key LIMIT ?""",
        (and_expr, project_id, _SEARCH_SCAN_CAP),
    ).fetchall()
    if not rows and len(terms) > 1:
        rows = db.execute(
            """SELECT e.project_id, e.content_key, e.rel_paths, e.headings, bm25(md_search) AS rank
               FROM md_search
               JOIN md_search_entries e ON e.rowid=md_search.rowid
               WHERE md_search MATCH ? AND e.project_id=?
               ORDER BY rank, e.content_key LIMIT ?""",
            (or_expr, project_id, _SEARCH_SCAN_CAP),
        ).fetchall()

    hits = []
    for row in rows:
        if len(hits) >= limit:
            break
        key = row["content_key"]
        if privacy.is_forgotten(db, project_id, content_key=key):
            continue
        obj = db.execute(
            "SELECT * FROM md_objects WHERE project_id=? AND content_key=?",
            (project_id, key),
        ).fetchone()
        if not obj:
            continue
        raw = decode_object(obj)
        versions = db.execute(
            """SELECT version_id, logical_doc_id, rel_path, generation, origin, captured_at, policy_state
               FROM md_versions
               WHERE project_id=? AND content_key=? AND policy_state IN ('active', 'retained')
               ORDER BY captured_at DESC, rowid DESC""",
            (project_id, key),
        ).fetchall()
        if not versions:
            continue
        text = raw.decode("utf-8", errors="replace")
        head_v = versions[0]
        hits.append({
            "project_id": project_id,
            "content_key": key,
            "version_id": head_v["version_id"],
            "logical_doc_id": head_v["logical_doc_id"],
            "rel_path": head_v["rel_path"],
            "generation": head_v["generation"],
            "versions": [dict(v) for v in versions],
            "headings": row["headings"],
            "quote": text[:600],
            "raw_bytes": len(raw),
            "codec": obj["codec"],
        })
    return privacy.filter_output(
        {"project_id": project_id, "query": query, "hits": hits},
        surface=surface, db=db, project_id=project_id, policy=policy, grantee=grantee, scope="history",
    )


def show_version(db, project_id: str, version_id: str, *, surface: str = "local",
                 policy=None, grantee: str = "default", max_bytes: int = MAX_OBJECT_BYTES) -> dict:
    """Inspect a permitted historical Markdown version and verify its decoded bytes."""
    _require_history_schema(db)
    _check_grant(db, project_id, scope="history", grantee=grantee)
    require(not privacy.is_forgotten(db, project_id, version_id=version_id),
            "NOT_FOUND", "History version is unavailable")
    ver = db.execute(
        "SELECT * FROM md_versions WHERE project_id=? AND version_id=?",
        (project_id, version_id),
    ).fetchone()
    require(ver and ver["policy_state"] != "forgotten", "NOT_FOUND", "Unknown history version")
    obj = db.execute(
        "SELECT * FROM md_objects WHERE project_id=? AND content_key=?",
        (project_id, ver["content_key"]),
    ).fetchone()
    raw = decode_object(obj, max_bytes=max_bytes)
    payload = {
        "version_id": ver["version_id"],
        "project_id": ver["project_id"],
        "logical_doc_id": ver["logical_doc_id"],
        "rel_path": ver["rel_path"],
        "source_rev": ver["source_rev"],
        "generation": ver["generation"],
        "content_key": ver["content_key"],
        "origin": ver["origin"],
        "captured_at": ver["captured_at"],
        "parent_version_id": ver["parent_version_id"],
        "reason": ver["reason"],
        "policy_state": ver["policy_state"],
        "raw_bytes": obj["raw_bytes"],
        "stored_bytes": obj["stored_bytes"],
        "codec": obj["codec"],
        "sha256": ver["content_key"],
        "body": raw.decode("utf-8", errors="replace"),
    }
    return privacy.filter_output(
        payload, surface=surface, db=db, project_id=project_id, policy=policy, grantee=grantee, scope="history"
    )


def list_versions(db, project_id: str, *, logical_doc_id: str | None = None,
                  rel_path: str | None = None, grantee: str = "default") -> list[dict]:
    """List non-forgotten historical Markdown versions for project_id in chronological order."""
    _require_history_schema(db)
    _check_grant(db, project_id, scope="history", grantee=grantee)
    clauses = ["project_id=?", "policy_state!='forgotten'"]
    params = [project_id]
    if logical_doc_id is not None:
        clauses.append("logical_doc_id=?")
        params.append(logical_doc_id)
    if rel_path is not None:
        clauses.append("rel_path=?")
        params.append(rel_path)
    rows = db.execute(
        f"SELECT * FROM md_versions WHERE {' AND '.join(clauses)} ORDER BY captured_at ASC, rowid ASC",
        params,
    ).fetchall()
    return [dict(r) for r in rows if not privacy.is_forgotten(db, project_id, version_id=r["version_id"])]


def diff_versions(db, project_id: str, from_version_id: str, to_version_id: str,
                  *, surface: str = "local", policy=None, grantee: str = "default") -> dict:
    """Compute a mechanical unified diff between two verified historical versions."""
    _require_history_schema(db)
    _check_grant(db, project_id, scope="history", grantee=grantee)
    left = show_version(db, project_id, from_version_id, surface=surface, policy=policy, grantee=grantee)
    right = show_version(db, project_id, to_version_id, surface=surface, policy=policy, grantee=grantee)
    diff_lines = list(
        difflib.unified_diff(
            left["body"].splitlines(keepends=True),
            right["body"].splitlines(keepends=True),
            fromfile=f"{left['rel_path']}@{from_version_id[:8]}",
            tofile=f"{right['rel_path']}@{to_version_id[:8]}",
        )
    )
    return privacy.filter_output(
        {
            "project_id": project_id,
            "from_version_id": from_version_id,
            "to_version_id": to_version_id,
            "from_content_key": left["content_key"],
            "to_content_key": right["content_key"],
            "changed": left["content_key"] != right["content_key"],
            "diff": "".join(line if line.endswith(("\n", "\r")) else line + "\n\\ No newline at end of file\n"
                            for line in diff_lines),
            "untrusted_data": True,
            "authority_granted": False,
        },
        surface=surface, db=db, project_id=project_id, policy=policy, grantee=grantee, scope="history",
    )


def export_version(db, ws, project_id: str, version_id: str, output_path: Path | str,
                   *, grantee: str = "default", max_bytes: int = MAX_OBJECT_BYTES,
                   redacted: bool = False) -> dict:
    """Write exact original bytes of version_id to a fresh, non-symlink, non-overlapping file."""
    _require_history_schema(db)
    dest = privacy.authorize_export(db, ws, project_id, output_path, grantee=grantee)
    require(not dest.exists() and not dest.is_symlink(), "DENIED", "Export destination already exists")
    require(not privacy.is_forgotten(db, project_id, version_id=version_id),
            "DENIED", "History version was forgotten by privacy policy")
    ver = db.execute(
        "SELECT * FROM md_versions WHERE project_id=? AND version_id=?",
        (project_id, version_id),
    ).fetchone()
    require(ver, "NOT_FOUND", "Unknown history version")
    require(ver["policy_state"] != "forgotten", "DENIED", "History version was forgotten by privacy policy")
    obj = db.execute(
        "SELECT * FROM md_objects WHERE project_id=? AND content_key=?",
        (project_id, ver["content_key"]),
    ).fetchone()
    raw = decode_object(obj, max_bytes=max_bytes)
    was_redacted = False
    text = raw.decode("utf-8", errors="replace")
    clean, omissions = privacy.redact_text(text, policy=ws.policy, db=db, project_id=project_id, surface="all")
    if omissions:
        require(redacted, "DENIED",
                "Version matches an active redaction rule; export with redacted=True for redacted bytes")
        raw = clean.encode("utf-8")
        was_redacted = True
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0)
    try:
        fd = os.open(dest, flags, 0o600)
    except FileExistsError:
        raise Error("DENIED", "Export destination already exists") from None
    except OSError as exc:
        raise Error("UNAVAILABLE", f"Could not create export file: {exc}") from None
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(raw)
            stream.flush()
            os.fsync(stream.fileno())
    except OSError as exc:
        try:
            dest.unlink(missing_ok=True)
        except OSError:
            pass
        raise Error("UNAVAILABLE", f"Export write failed: {exc}") from None
    return {
        "output": str(dest),
        "project_id": project_id,
        "version_id": version_id,
        "content_key": ver["content_key"],
        "bytes_written": len(raw),
        "redacted": was_redacted,
    }


def restore_version_as_head(db, project_id: str, version_id: str, reason: str,
                            *, generation: int | None = None, origin: str = "restore",
                            expected_head_version: str | None = None, grantee: str = "default") -> dict:
    """Restore a historical version as the current managed head by creating a NEW immutable md_versions row."""
    _require_history_schema(db)
    _check_grant(db, project_id, scope="history", grantee=grantee, mutate=True)
    require(valid_text(reason, 2000) and bool(reason.strip()), "INVALID", "Restore requires a reason")
    require(not privacy.is_forgotten(db, project_id, version_id=version_id),
            "DENIED", "Cannot restore a forgotten version")
    ver = db.execute(
        "SELECT * FROM md_versions WHERE project_id=? AND version_id=?",
        (project_id, version_id),
    ).fetchone()
    require(ver, "NOT_FOUND", "Unknown history version")
    require(ver["policy_state"] != "forgotten", "DENIED", "Cannot restore a forgotten version")
    obj = db.execute(
        "SELECT * FROM md_objects WHERE project_id=? AND content_key=?",
        (project_id, ver["content_key"]),
    ).fetchone()
    # Verify round-trip integrity before promoting historical bytes to head.
    decode_object(obj)

    head_row = db.execute(
        "SELECT * FROM md_heads WHERE project_id=? AND logical_doc_id=? AND rel_path=?",
        (project_id, ver["logical_doc_id"], ver["rel_path"]),
    ).fetchone()
    if expected_head_version is not None:
        require((head_row["head_version_id"] if head_row else None) == expected_head_version,
                "CONFLICT", "History head changed concurrently")

    now = utc()
    g = store.current(db) if generation is None else generation
    new_version_id = uid()
    parent_id = head_row["head_version_id"] if head_row else None
    db.execute(
        """INSERT INTO md_versions
           (version_id, project_id, logical_doc_id, rel_path, source_rev, generation,
            content_key, origin, captured_at, parent_version_id, reason, policy_state)
           VALUES(?,?,?,?,?,?,?,?,?,?,?,'active')""",
        (new_version_id, project_id, ver["logical_doc_id"], ver["rel_path"], ver["source_rev"], g,
         ver["content_key"], origin, now, parent_id, reason),
    )
    db.execute(
        """INSERT INTO md_heads
           (project_id, logical_doc_id, rel_path, head_version_id, expected_predecessor, last_published_hash, branch_state, updated_at)
           VALUES(?,?,?,?,?,?,?,?)
           ON CONFLICT(project_id, logical_doc_id, rel_path) DO UPDATE SET
             head_version_id=excluded.head_version_id,
             expected_predecessor=excluded.expected_predecessor,
             branch_state='clean',
             updated_at=excluded.updated_at""",
        (project_id, ver["logical_doc_id"], ver["rel_path"], new_version_id,
         parent_id, head_row["last_published_hash"] if head_row else None, "clean", now),
    )
    _sync_md_search_entry(db, project_id, ver["content_key"])
    return {
        "version_id": new_version_id,
        "restored_from": version_id,
        "parent_version_id": parent_id,
        "project_id": project_id,
        "logical_doc_id": ver["logical_doc_id"],
        "rel_path": ver["rel_path"],
        "content_key": ver["content_key"],
        "head_updated": True,
    }


def forget_version(db, ws, project_id: str, version_id: str, reason: str,
                   *, actor: str = "local", purge: bool = False) -> dict:
    """Forget a Markdown version via privacy policy and sync md_search only when zero permitted refs remain."""
    _require_history_schema(db)
    ver = db.execute(
        "SELECT content_key FROM md_versions WHERE project_id=? AND version_id=?",
        (project_id, version_id),
    ).fetchone()
    require(ver, "NOT_FOUND", "Unknown history version")
    res = privacy.record_forget_event(
        db, ws, project_id, "version", version_id, reason,
        actor=actor, content_key=ver["content_key"], purge=purge,
    )
    _advance_heads_past(db, project_id, version_id)
    _sync_md_search_entry(db, project_id, ver["content_key"])
    return res


def _advance_heads_past(db, project_id: str, version_id: str):
    """Move any head that points at a forgotten version to its nearest permitted ancestor."""
    for head in db.execute(
        "SELECT * FROM md_heads WHERE project_id=? AND head_version_id=?", (project_id, version_id)
    ).fetchall():
        cursor, seen, target = version_id, set(), None
        while cursor and cursor not in seen:
            seen.add(cursor)
            row = db.execute(
                "SELECT parent_version_id FROM md_versions WHERE project_id=? AND version_id=?",
                (project_id, cursor),
            ).fetchone()
            cursor = row["parent_version_id"] if row else None
            if not cursor:
                break
            cand = db.execute(
                "SELECT version_id, policy_state, content_key FROM md_versions WHERE project_id=? AND version_id=?",
                (project_id, cursor),
            ).fetchone()
            if cand and cand["policy_state"] != "forgotten" and not privacy.is_forgotten(
                    db, project_id, version_id=cand["version_id"], content_key=cand["content_key"]):
                target = cand["version_id"]
                break
        if target:
            db.execute(
                "UPDATE md_heads SET head_version_id=?, updated_at=? WHERE project_id=? AND logical_doc_id=? AND rel_path=?",
                (target, utc(), project_id, head["logical_doc_id"], head["rel_path"]),
            )
        else:
            db.execute(
                "DELETE FROM md_heads WHERE project_id=? AND logical_doc_id=? AND rel_path=?",
                (project_id, head["logical_doc_id"], head["rel_path"]),
            )


def verify_history(db, project_id: str | None = None, *, max_bytes: int = MAX_OBJECT_BYTES,
                   raise_on_error: bool = False) -> dict:
    """Verify every md_objects round trip, md_versions linkage, and md_heads integrity."""
    _require_history_schema(db)
    errors = []
    objects_checked, purged_tombstones = 0, 0
    q_obj = "SELECT * FROM md_objects" + (" WHERE project_id=?" if project_id is not None else "")
    params = (project_id,) if project_id is not None else ()
    for row in db.execute(q_obj, params).fetchall():
        try:
            meta = json.loads(row["integrity_meta"]) if row["integrity_meta"] else {}
        except (ValueError, TypeError):
            meta = {}
        if isinstance(meta, dict) and meta.get("purged"):
            purged_tombstones += 1
            continue
        try:
            decode_object(row, max_bytes=max_bytes)
            objects_checked += 1
        except Error as exc:
            errors.append({
                "kind": "object_corrupt",
                "project_id": row["project_id"],
                "content_key": row["content_key"],
                "message": str(exc),
            })

    q_ver = "SELECT * FROM md_versions" + (" WHERE project_id=?" if project_id is not None else "")
    versions_checked = 0
    for row in db.execute(q_ver, params).fetchall():
        versions_checked += 1
        has_obj = db.execute(
            "SELECT 1 FROM md_objects WHERE project_id=? AND content_key=?",
            (row["project_id"], row["content_key"]),
        ).fetchone()
        if not has_obj:
            errors.append({
                "kind": "missing_object",
                "project_id": row["project_id"],
                "version_id": row["version_id"],
                "content_key": row["content_key"],
            })

    q_heads = "SELECT * FROM md_heads" + (" WHERE project_id=?" if project_id is not None else "")
    heads_checked = 0
    for row in db.execute(q_heads, params).fetchall():
        heads_checked += 1
        ver = db.execute(
            "SELECT 1 FROM md_versions WHERE project_id=? AND version_id=?",
            (row["project_id"], row["head_version_id"]),
        ).fetchone()
        if not ver:
            errors.append({
                "kind": "dangling_head",
                "project_id": row["project_id"],
                "head_version_id": row["head_version_id"],
            })

    if raise_on_error and errors:
        raise Error("INTERNAL", f"History verification failed ({len(errors)} error(s))")
    return {
        "ok": not errors,
        "objects_checked": objects_checked,
        "purged_tombstones": purged_tombstones,
        "versions_checked": versions_checked,
        "heads_checked": heads_checked,
        "errors": errors,
    }
