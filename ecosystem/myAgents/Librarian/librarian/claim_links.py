"""Check project-local document links without searching outside a granted inventory."""
from pathlib import PurePosixPath
import posixpath

from . import layout, plans, store
from .common import Error


def detect_span_drift(old_text: str, new_text: str, support_span: tuple[int, int]) -> dict:
    """Span-aware drift detector (N10): ignores edits/whitespace strictly outside support_span.

    support_span is 1-based inclusive (start_line, end_line).
    """
    start, end = support_span
    old_lines = old_text.splitlines()
    new_lines = new_text.splitlines()
    if start < 1 or start > len(old_lines):
        return {"drifted": False, "kind": "invalid_span"}
    end = min(end, len(old_lines))
    old_slice = "\n".join(line.strip() for line in old_lines[start - 1:end])
    if start > len(new_lines):
        return {"drifted": True, "kind": "deleted_support_line"}
    new_end = min(end, len(new_lines))
    new_slice = "\n".join(line.strip() for line in new_lines[start - 1:new_end])
    if new_end - (start - 1) < end - (start - 1):
        return {"drifted": True, "kind": "deleted_support_line"}
    if old_slice != new_slice:
        return {"drifted": True, "kind": "support_span_changed"}
    return {"drifted": False, "kind": "unchanged"}


def inspect_links(db, ws, project):
    from .briefs import _source
    entries = layout._inventory(db, ws, project, store.current(db))
    files = {e["path"] for e in entries if not e["excluded"]}
    known = files | {str(parent) for name in files for parent in PurePosixPath(name).parents}
    pending = []
    checked = skipped = total = 0
    for name in sorted(files):
        if not name.lower().endswith((".md", ".markdown")):
            continue
        try:
            _, data = _source(db, ws, project, name)
        except (Error, OSError):
            skipped += 1
            continue
        checked += 1
        doc_link_number = 0
        for target in plans._extract_markdown_targets(data, posixpath.dirname(name)):
            total += 1
            doc_link_number += 1
            if target["resolved"] not in known:
                # Never probe the missing path or disclose an out-of-scope target.
                pending.append({"document": name, "link_number": doc_link_number,
                                "state": "unresolved-in-project"})
    return {"documents_checked": checked, "documents_skipped": skipped,
            "links_checked": total, "unresolved": pending,
            "coverage": "recognized local Markdown links only, including possible excluded targets"}


def _active_rev_for_doc(db, doc_id: str, g: int):
    """Return (rev, path, status) for doc_id at generation g, or None."""
    from . import scope
    if scope._has_table(db, "visible_members"):
        row = db.execute(
            """SELECT rev, path, status FROM visible_members
               WHERE doc=? AND g=? AND status='indexed'
               ORDER BY path LIMIT 1""",
            (doc_id, g),
        ).fetchone()
        if row is not None:
            return row
    if scope._has_table(db, "member_intervals"):
        return db.execute(
            """SELECT rev, path, status FROM member_intervals
               WHERE doc=? AND from_g<=? AND (to_g IS NULL OR to_g>?) AND status='indexed'
               ORDER BY path LIMIT 1""",
            (doc_id, g, g),
        ).fetchone()
    return None


def register_claim(
    db,
    ws,
    *,
    project: str,
    document_path: str,
    start_byte: int,
    end_byte: int,
    predicate: str,
    expected: str,
    unit: str = "",
    conditions: str = "",
    date: str = "",
    locked: bool = False,
    support_paths: list[str] | tuple[str, ...] = (),
) -> dict:
    """Register a tracked documentation claim bound to a byte span and support docs."""
    from . import scope
    from .briefs import _source
    from .common import digest, fingerprint, require, uid
    from .contracts import canonical_json

    resolved_pid = scope._resolve_project_id(db, project)
    require(bool(predicate and predicate.strip()), "INVALID", "Claim predicate is required")
    require(bool(expected is not None and str(expected).strip()), "INVALID", "Claim expected value is required")
    require(type(start_byte) is int and type(end_byte) is int and 0 <= start_byte < end_byte,
            "INVALID", "Claim byte span must satisfy 0 <= start_byte < end_byte")

    g = store.current(db)
    doc_rev, raw = _source(db, ws, resolved_pid, document_path)
    require(end_byte <= len(raw), "INVALID", "Claim end_byte exceeds document length")
    span_bytes = raw[start_byte:end_byte]
    span_sha = digest(span_bytes)
    member = store.get_member_at(db, g, document_path)
    require(member is not None, "STALE", "Document is not indexed at current generation")
    doc_id = member["doc"]

    span_id = uid()
    if scope._has_table(db, "evidence_spans"):
        db.execute(
            """INSERT INTO evidence_spans(id, doc, rev, start_byte, end_byte, span_digest, anchor, kind)
               VALUES(?,?,?,?,?,?,?,?)""",
            (span_id, doc_id, doc_rev, start_byte, end_byte, span_sha, document_path, "claim_text"),
        )

    support_records = []
    for spath in sorted(set(support_paths)):
        srev, _ = _source(db, ws, resolved_pid, spath)
        smem = store.get_member_at(db, g, spath)
        require(smem is not None, "STALE", f"Support document not indexed: {spath}")
        support_records.append((smem["doc"], srev, spath))

    doc_span_json = canonical_json({
        "doc_id": doc_id,
        "path": document_path,
        "rev": doc_rev,
        "start_byte": start_byte,
        "end_byte": end_byte,
        "span_digest": span_sha,
    })
    claim_id = uid()
    base_digest = fingerprint([
        resolved_pid, doc_id, doc_rev, span_sha, predicate, str(expected), unit, conditions, date,
        [(d, r) for d, r, _ in support_records],
    ])
    state = "historical" if locked else "current"
    db.execute(
        """INSERT INTO claims(id, project, document_span, predicate, expected, unit, conditions,
                              date, locked, historical_rev, state, base_digest)
           VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""",
        (claim_id, resolved_pid, doc_span_json, predicate.strip(), str(expected), unit,
         conditions, date, 1 if locked else 0, doc_rev if locked else None, state, base_digest),
    )
    # Record the claim's own document and all supporting docs in claim_support.
    db.execute(
        "INSERT INTO claim_support(claim_id, kind, source_id, span_id, receipt_id) VALUES(?,?,?,?,?)",
        (claim_id, "document", doc_id, span_id, doc_rev),
    )
    for sdoc, srev, _ in support_records:
        db.execute(
            "INSERT INTO claim_support(claim_id, kind, source_id, span_id, receipt_id) VALUES(?,?,?,?,?)",
            (claim_id, "support_doc", sdoc, None, srev),
        )
    return {
        "id": claim_id,
        "project": resolved_pid,
        "document_path": document_path,
        "document_rev": doc_rev,
        "span_id": span_id,
        "span_digest": span_sha,
        "predicate": predicate.strip(),
        "expected": str(expected),
        "locked": bool(locked),
        "state": state,
        "base_digest": base_digest,
        "support_count": len(support_records),
    }


def refresh_claim_queue(db, project: str | None = None, g: int | None = None, *, reason: str = "source_changed") -> dict:
    """Detect drifted claims against current generation g and enqueue review items.

    Never auto-edits documents. Locked historical claims remain 'historical' and
    are never silently rewritten.
    """
    from . import scope
    if not (scope._has_table(db, "claims") and scope._has_table(db, "claim_support") and scope._has_table(db, "claim_queue")):
        return {"checked": 0, "enqueued": 0, "items": []}

    gen = store.current(db) if g is None else int(g)
    params: list = []
    where = ""
    if project is not None:
        resolved_pid = scope._resolve_project_id(db, project)
        where = "WHERE project=?"
        params.append(resolved_pid)

    claim_rows = db.execute(f"SELECT * FROM claims {where} ORDER BY id", params).fetchall()
    enqueued = []
    for claim in claim_rows:
        claim_id = claim["id"]
        supports = db.execute(
            "SELECT kind, source_id, span_id, receipt_id FROM claim_support WHERE claim_id=?",
            (claim_id,),
        ).fetchall()
        drift_reasons = []
        for sup in supports:
            active = _active_rev_for_doc(db, sup["source_id"], gen)
            if active is None:
                drift_reasons.append(f"{sup['kind']}_missing")
                continue
            if scope.is_forgotten(db, project_id=claim["project"], path=active["path"],
                                  doc=sup["source_id"], rev=active["rev"]):
                drift_reasons.append(f"{sup['kind']}_forgotten")
                continue
            if sup["receipt_id"] and active["rev"] != sup["receipt_id"]:
                drift_reasons.append(f"{sup['kind']}_revision_changed")
        if not drift_reasons:
            continue
        combined_reason = f"{reason}:{','.join(sorted(set(drift_reasons)))}"
        if claim["locked"]:
            # Preserve historical claims as locked historical snapshots.
            continue
        cur = db.execute(
            """INSERT OR IGNORE INTO claim_queue(claim_id, g, reason, state)
               VALUES(?,?,?,'pending')""",
            (claim_id, gen, combined_reason),
        )
        db.execute("UPDATE claims SET state='review_required' WHERE id=? AND locked=0", (claim_id,))
        if cur.rowcount:
            enqueued.append({"claim_id": claim_id, "g": gen, "reason": combined_reason, "state": "pending"})

    return {"checked": len(claim_rows), "enqueued": len(enqueued), "items": enqueued}


def list_claim_queue(db, project: str | None = None, state: str | None = "pending") -> list[dict]:
    """List claim drift queue entries joined with claim metadata."""
    from . import scope
    if not scope._has_table(db, "claim_queue"):
        return []
    clauses = []
    params: list = []
    if project is not None:
        clauses.append("c.project=?")
        params.append(scope._resolve_project_id(db, project))
    if state is not None:
        clauses.append("q.state=?")
        params.append(state)
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    rows = db.execute(
        f"""SELECT q.claim_id, q.g, q.reason, q.state, c.project, c.predicate, c.expected, c.state AS claim_state
            FROM claim_queue q
            JOIN claims c ON c.id=q.claim_id
            {where}
            ORDER BY q.g DESC, q.claim_id ASC""",
        params,
    ).fetchall()
    return [dict(r) for r in rows]


def resolve_claim_queue(db, claim_id: str, g: int, *, action: str = "acknowledge", reason: str = "") -> dict:
    """Acknowledge or dismiss a pending claim drift queue entry without editing docs.

    On 'acknowledge', support revision baselines (claim_support.receipt_id) are
    advanced to the currently indexed unforgotten revisions so subsequent scans
    of unrelated files do not re-enqueue the already reviewed change. If any
    supporting doc is missing or forgotten, the claim remains review_required.
    """
    from . import scope
    from .common import require
    require(action in ("acknowledge", "dismiss"), "INVALID", "Action must be 'acknowledge' or 'dismiss'")
    new_state = "acknowledged" if action == "acknowledge" else "dismissed"
    cur = db.execute(
        "UPDATE claim_queue SET state=?, reason=CASE WHEN ?!='' THEN reason || ' | ' || ? ELSE reason END WHERE claim_id=? AND g=? AND state='pending'",
        (new_state, reason, reason, claim_id, int(g)),
    )
    require(cur.rowcount == 1, "NOT_FOUND", "No pending claim queue entry for that claim and generation")

    claim_row = db.execute("SELECT project, locked FROM claims WHERE id=?", (claim_id,)).fetchone()
    all_present = True
    if action == "acknowledge" and claim_row is not None and not claim_row["locked"]:
        gen = store.current(db)
        supports = db.execute(
            "SELECT rowid, kind, source_id, receipt_id FROM claim_support WHERE claim_id=?",
            (claim_id,),
        ).fetchall()
        for sup in supports:
            active = _active_rev_for_doc(db, sup["source_id"], gen)
            if active is None:
                all_present = False
                continue
            if scope.is_forgotten(db, project_id=claim_row["project"], path=active["path"],
                                  doc=sup["source_id"], rev=active["rev"]):
                all_present = False
                continue
            if sup["receipt_id"] != active["rev"]:
                db.execute(
                    "UPDATE claim_support SET receipt_id=? WHERE rowid=?",
                    (active["rev"], sup["rowid"]),
                )

    still_pending = db.execute(
        "SELECT 1 FROM claim_queue WHERE claim_id=? AND state='pending' LIMIT 1", (claim_id,)
    ).fetchone()
    if not still_pending and all_present:
        db.execute("UPDATE claims SET state='current' WHERE id=? AND locked=0", (claim_id,))
    return {"claim_id": claim_id, "g": int(g), "state": new_state, "rebaselined": action == "acknowledge" and all_present}
