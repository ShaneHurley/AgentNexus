"""Literal FTS retrieval, isolated scoped BM25, symbol/path lookup, and unified lookup routing."""
import json
import math
from pathlib import Path
import re
from functools import lru_cache
import unicodedata

from .authority import (
    FOLDERS,
    LINK_BROKEN,
    ROLE_SQL,
    ROLES,
    default_role as _default_role,
    effective_role,
    is_superseded,
    obsolete_twin,
    possible_lineage,
    supersession,
)
from .common import Error, digest, fingerprint, require, valid_text
from .config import comparison
from .extract.text import snippet
from .scope import (
    _has_table,
    _not_forgotten_sql,
    ambiguous_names,
    canonical_projects,
    check_project_grant,
    cross_project_reuse_label,
    explicit_project,
    grant_filter_sql,
    match_projects,
    normalized as scope_normalized,
    project_index,
    project_key,
)
from .store import current, current_policy_epoch, rebuild_active_chunks

TERMS = re.compile(r"[^\W_]+", re.UNICODE)
LOOKUP_MODES = frozenset({"auto", "exact", "reuse", "resume", "related", "compare", "history"})
_CAMEL_RE = re.compile(r"[A-Z]+(?=[A-Z][a-z0-9]|$)|[A-Z]?[a-z]+|[A-Z]+|[0-9]+")
_UNICODE_PART_RE = re.compile(r"[^\W\d_]+|\d+", re.UNICODE)
_PATH_LIKE_RE = re.compile(r"^(?:\./|\.\\|[^\s]+[/\\][^\s]+|[^\s]+\.[A-Za-z0-9]{1,10})$")
_HEX_ID_RE = re.compile(r"^[a-f0-9]{16,64}$")
_STOPWORDS = frozenset(
    "a an and are as at be by did do does for from had has have how i in is it its many much of on or our "
    "that the their there these this those to was we were what when where which who why will with".split())
_RESUME_HINTS = ("resume", "leave off", "what should i do next", "next step", "continue task", "where did i")
_RELATED_HINTS = ("related to", "depends on", "dependencies of", "callers of", "what depends on", "linked to")
_COMPARE_HINTS = ("compare ", " vs ", "difference between ", "diff ")


def _nfc(text: str) -> str:
    return unicodedata.normalize("NFC", text)


def split_identifier(name: str) -> list[str]:
    """Split camelCase, PascalCase, snake_case, kebab-case, acronyms, and digits."""
    return list(_split_cached(name))


# Ranking splits the same words across thousands of candidate chunks.
@lru_cache(maxsize=262144)
def _split_cached(name: str) -> tuple[str, ...]:
    tokens = []
    for segment in re.findall(r"[^\W_]+", _nfc(name), re.UNICODE):
        if segment.isascii():
            for part in _CAMEL_RE.findall(segment):
                tokens.append(part.casefold())
        else:
            sub_tokens = []
            for piece in _UNICODE_PART_RE.findall(segment):
                if piece.isascii():
                    sub_tokens.extend(part.casefold() for part in _CAMEL_RE.findall(piece))
                else:
                    buf = []
                    for ch in piece:
                        if buf and buf[-1].islower() and ch.isupper():
                            sub_tokens.append("".join(buf).casefold())
                            buf = [ch]
                        else:
                            buf.append(ch)
                    if buf:
                        sub_tokens.append("".join(buf).casefold())
            tokens.extend(sub_tokens or [segment.casefold()])
    return tuple(tokens)


def _normalize_path_query(query: str) -> str:
    cleaned = _nfc(query.strip()).replace("\\", "/")
    while cleaned.startswith("./"):
        cleaned = cleaned[2:]
    return cleaned.strip("/")


def _looks_like_path(query: str) -> bool:
    stripped = query.strip()
    return bool(stripped and not any(ch.isspace() for ch in stripped) and _PATH_LIKE_RE.match(stripped))


def words(query):
    require(valid_text(query, 512), "INVALID", "Query must contain 1–512 characters")
    parts = list(dict.fromkeys(TERMS.findall(_nfc(query).lower())))
    require(0 < len(parts) <= 20, "INVALID", "Query must contain 1–20 searchable terms")
    return parts


def _query_terms_with_splits(query: str) -> list[str]:
    raw_parts = words(query)
    split_parts = []
    for part in raw_parts:
        split_parts.append(part)
        for sub in split_identifier(part):
            if sub not in split_parts:
                split_parts.append(sub)
    return split_parts[:20]


def selected_generation(db, generation):
    latest = current(db)
    if generation is None:
        return latest, latest
    require(type(generation) is int and generation >= 0, "INVALID", "Invalid generation")
    require(db.execute("SELECT 1 FROM generations WHERE g=?", (generation,)).fetchone(),
            "NOT_FOUND", "Generation is unknown")
    return generation, latest


def needs_retained_bytes(db, pinned, latest):
    """False when only catalog records changed since pinned, so the live files still are that snapshot."""
    if pinned == latest:
        return False
    query = "SELECT file_g FROM generation_files WHERE g=?"
    return db.execute(query, (pinned,)).fetchone()[0] != db.execute(query, (latest,)).fetchone()[0]


def member_rows(db, generation):
    return db.execute("""SELECT m.*,r.sha256,r.blob FROM visible_members m JOIN revisions r USING(rev)
      WHERE m.g=? AND m.status='indexed' ORDER BY m.path""", (generation,))


def default_role(path, roots=()):
    return _default_role(path, roots)


def role(db, rev, path, generation):
    return effective_role(db, rev, path, generation)


def verify(ws, source, row, historical=False):
    if historical:
        key = row["blob"]
        require(key and re.fullmatch(r"[a-f0-9]{64}", key), "NOT_FOUND", "missing_history")
        blob = ws.directory / "blobs" / key
        require(blob.is_file() and not blob.is_symlink(), "NOT_FOUND", "missing_history")
        require(digest(blob.read_bytes()) == row["sha256"], "NOT_FOUND", "missing_history")
        return
    try:
        _, sha, _ = source.read(row["path"])
    except (OSError, Error):
        raise Error("STALE", "A selected source is missing or inaccessible. Scan again.") from None
    require(sha == row["sha256"], "STALE", "A selected source changed. Scan again.")


def annotate(db, hit, generation):
    """Say what a reviewed link means for this excerpt, so no reader has to guess."""
    link = supersession(db, hit["revision_id"], generation)
    if link:
        hit["supersession"] = link
    if link and link["status"] != "replacement_missing" and not is_superseded(db, hit["revision_id"], generation):
        hit["competing_authority"] = True
    if hit["authority"] not in ("superseded", "approved"):
        former = possible_lineage(db, hit["path"], hit["document_id"], generation)
        if former and not db.execute("SELECT 1 FROM assertions WHERE rev=? AND valid_from<=?",
                                     (hit["revision_id"], generation)).fetchone():
            hit["possible_lineage"] = former
    twin = obsolete_twin(db, hit["revision_id"], hit["path"], generation)
    if twin:
        hit["content_matches_superseded_revision"] = twin
    return hit


def hit_for(row, generation):
    require(digest(row["body"].encode("utf-8")) == row["chunk_hash"], "INTERNAL",
            "Catalog excerpt failed its integrity check")
    quote, locator = snippet(row["body"], json.loads(row["locator"]))
    return {"document_id": row["doc"], "revision_id": row["rev"], "chunk_id": row["chunk"],
            "path": row["path"], "sha256": row["sha256"], "quote_sha256": digest(quote.encode()),
            "locator": locator, "quote": quote, "authority": row["authority"],
            "status": row["status"], "generation": generation}


def _scope_sql_and_params(db, pinned, latest, project, allow_cross_project=False, grantee=None):
    if _has_table(db, "project_grants"):
        sql = grant_filter_sql(
            alias="m",
            project_sql=":project",
            latest_g_sql=":latest_g",
            epoch_sql=":policy_epoch",
            grantee_sql=":grantee" if grantee is not None else None,
            scope="read",
            allow_cross_project=allow_cross_project,
        )
        params = {
            "g": pinned,
            "project": project,
            "latest_g": latest,
            "policy_epoch": current_policy_epoch(db),
        }
        if grantee is not None:
            params["grantee"] = grantee
        return sql, params
    from .scope import membership_sql
    return membership_sql(), {"g": pinned, "project": project}


def _use_active_chunks(db, pinned: int, latest: int) -> bool:
    if pinned != latest or not _has_table(db, "active_chunks"):
        return False
    return db.execute("SELECT 1 FROM active_chunks LIMIT 1").fetchone() is not None


def _exact_path_matches(db, pinned, latest, project, norm_query, omit_chunks,
                        allow_cross_project=False, grantee=None):
    """Resolve exact normalized path (or exact basename when no slash) before lexical FTS."""
    scope_sql, scope_params = _scope_sql_and_params(
        db, pinned, latest, project, allow_cross_project=allow_cross_project, grantee=grantee
    )
    member_query = (
        f"""SELECT m.path, m.doc, m.rev, m.status, m.reason, m.parser, r.sha256, r.blob, {ROLE_SQL} AS authority
            FROM visible_members m JOIN revisions r USING(rev)
            WHERE m.g=:g AND m.status='indexed' AND {scope_sql}"""
    )
    direct = db.execute(
        member_query + " AND m.path=:raw_path",
        dict(scope_params, raw_path=norm_query),
    ).fetchone()
    target_cf = comparison(norm_query)
    basename_matches = []
    if direct is not None and direct["reason"] != "ambiguous-name":
        full_matches = [direct]
    else:
        rows = db.execute(member_query + " ORDER BY m.path", scope_params).fetchall()
        full_matches = [row for row in rows if comparison(_normalize_path_query(row["path"])) == target_cf]
        if not full_matches and "/" not in norm_query:
            basename_matches = [
                row for row in rows if comparison(Path(row["path"]).name) == target_cf
            ]
    matched_members = full_matches or basename_matches
    if not matched_members:
        return [], False

    is_collision = len(full_matches) > 1 or ((not full_matches) and len(basename_matches) > 1)
    omit_set = set(omit_chunks)
    hydrated = []
    for member in matched_members:
        chunks = db.execute(
            """SELECT c.chunk, c.body, c.locator, c.sha256 AS chunk_hash, c.sequence, c.heading
               FROM chunks c WHERE c.rev=? AND c.parser=? ORDER BY c.sequence""",
            (member["rev"], member["parser"]),
        ).fetchall()
        for ch in chunks:
            if ch["chunk"] in omit_set:
                continue
            item = dict(member)
            item.update(dict(ch))
            item["symbols_text"] = ""
            item["rank"] = -1000.0
            item["_exact_path"] = True
            hydrated.append(item)
    return hydrated, is_collision


def _exact_id_matches(db, pinned, latest, project, raw_query, omit_chunks,
                      allow_cross_project=False, grantee=None):
    scope_sql, scope_params = _scope_sql_and_params(
        db, pinned, latest, project, allow_cross_project=allow_cross_project, grantee=grantee
    )
    scope_params["qid"] = raw_query.strip()
    scope_params["omit"] = json.dumps(list(omit_chunks))
    rows = db.execute(
        f"""SELECT m.path, m.doc, m.rev, m.status, c.chunk, c.body, c.locator, c.sha256 AS chunk_hash,
                   c.sequence, c.heading, r.sha256, r.blob, {ROLE_SQL} AS authority,
                   '' AS symbols_text, -1000.0 AS rank
            FROM visible_members m
            JOIN revisions r ON r.rev = m.rev
            JOIN chunks c ON c.rev = m.rev AND c.parser = m.parser
            WHERE m.g=:g AND m.status='indexed' AND {scope_sql}
              AND (m.doc=:qid OR m.rev=:qid OR c.chunk=:qid)
              AND c.chunk NOT IN (SELECT value FROM json_each(:omit))
            ORDER BY m.path, c.sequence""",
        scope_params,
    ).fetchall()
    return [dict(row, _exact_path=True) for row in rows]


def _symbol_matches(db, pinned, latest, project, query, omit_chunks,
                    allow_cross_project=False, grantee=None):
    """Find matching chunks via the Schema 9 symbols index (raw, normalized, and split tokens)."""
    if not _has_table(db, "symbols") or not db.execute("SELECT 1 FROM symbols LIMIT 1").fetchone():
        return []
    scope_sql, scope_params = _scope_sql_and_params(
        db, pinned, latest, project, allow_cross_project=allow_cross_project, grantee=grantee
    )
    raw_stripped = _nfc(query.strip())
    split_parts = split_identifier(raw_stripped)
    collapsed = "".join(split_parts)
    if not collapsed:
        return []

    scope_params.update({
        "raw_cf": raw_stripped.casefold(),
        "collapsed": collapsed,
        "omit": json.dumps(list(omit_chunks)),
    })
    # Resolve the (few) matching revisions from the symbol indexes first, then fetch each one by
    # revision, so the cost follows the number of matches and not the size of the catalog.
    cand_revs = [row[0] for row in db.execute(
        """SELECT rev FROM symbols WHERE lower(raw_symbol)=:raw_cf
           UNION SELECT rev FROM symbols WHERE normalized_symbol=:collapsed""",
        {"raw_cf": scope_params["raw_cf"], "collapsed": collapsed},
    )]
    exact_rows = []
    exact_sql = f"""SELECT DISTINCT m.path, m.doc, m.rev, m.status, c.chunk, c.body, c.locator,
                            c.sha256 AS chunk_hash, c.sequence, c.heading, r.sha256, r.blob,
                            {ROLE_SQL} AS authority, s.split_tokens AS symbols_text,
                            CASE WHEN lower(s.raw_symbol)=:raw_cf THEN -900.0 ELSE -800.0 END AS rank
            FROM symbols s
            JOIN visible_members m ON m.rev = s.rev AND m.g = :g AND m.status = 'indexed'
            JOIN revisions r ON r.rev = m.rev
            JOIN chunks c ON c.chunk = s.chunk
            WHERE {scope_sql}
              AND s.rev = :one_rev
              AND (lower(s.raw_symbol) = :raw_cf OR s.normalized_symbol = :collapsed)
              AND c.chunk NOT IN (SELECT value FROM json_each(:omit))"""
    if len(cand_revs) <= 500:
        for one_rev in cand_revs:
            exact_rows.extend(db.execute(exact_sql, dict(scope_params, one_rev=one_rev)).fetchall())
        exact_rows.sort(key=lambda row: (row["rank"], row["path"], row["sequence"]))
    else:
        exact_rows = db.execute(
            exact_sql.replace("AND s.rev = :one_rev", "")
            + " ORDER BY rank, m.path, c.sequence", scope_params,
        ).fetchall()
    if exact_rows:
        return [dict(row, _exact_symbol=True) for row in exact_rows]

    # Fallback: match all split tokens on symbols.split_tokens
    if len(split_parts) >= 2:
        like_clauses = []
        for idx, tok in enumerate(split_parts[:6]):
            scope_params[f"stok_{idx}"] = f"%{tok}%"
            like_clauses.append(f"s.split_tokens LIKE :stok_{idx}")
        rows = db.execute(
            f"""SELECT DISTINCT m.path, m.doc, m.rev, m.status, c.chunk, c.body, c.locator,
                                c.sha256 AS chunk_hash, c.sequence, c.heading, r.sha256, r.blob,
                                {ROLE_SQL} AS authority, s.split_tokens AS symbols_text,
                                -700.0 AS rank
                FROM symbols s
                JOIN visible_members m ON m.rev = s.rev AND m.g = :g AND m.status = 'indexed'
                JOIN revisions r ON r.rev = m.rev
                JOIN chunks c ON c.chunk = s.chunk
                WHERE {scope_sql}
                  AND {' AND '.join(like_clauses)}
                  AND c.chunk NOT IN (SELECT value FROM json_each(:omit))
                ORDER BY m.path, c.sequence
                """,
            scope_params,
        ).fetchall()
        matched = []
        wanted_set = set(split_parts)
        for row in rows:
            tok_set = set(row["symbols_text"].split())
            if wanted_set <= tok_set:
                matched.append(dict(row, _exact_symbol=True))
        return matched
    return []


def _scoped_stats(db, pinned, latest, project, terms, use_active, allow_cross_project=False, grantee=None):
    """Compute document frequencies, total docs, and avg chunk length strictly within scope."""
    scope_sql, base_params = _scope_sql_and_params(
        db, pinned, latest, project, allow_cross_project=allow_cross_project, grantee=grantee
    )
    if use_active:
        row = db.execute(
            f"""SELECT count(DISTINCT m.doc) AS n_docs,
                       coalesce(avg(length(m.body)), 1.0) AS avg_len
                FROM (SELECT :g AS g, path, doc, rev, 'indexed' AS status, chunk, body FROM active_chunks) m
                WHERE {scope_sql}""",
            base_params,
        ).fetchone()
    else:
        row = db.execute(
            f"""SELECT count(DISTINCT m.doc) AS n_docs,
                       coalesce(avg(length(c.body)), 1.0) AS avg_len
                FROM chunks c
                JOIN visible_members m ON m.g=:g AND m.rev=c.rev AND m.parser=c.parser AND m.status='indexed'
                WHERE {scope_sql}""",
            base_params,
        ).fetchone()
    doc_count = max(int(row["n_docs"] or 0), 1)
    avg_len = max(float(row["avg_len"] or 1.0), 1.0)

    df = {}
    for term in terms:
        match_expr = '"' + term.replace('"', "") + '"'
        p = dict(base_params, match=match_expr)
        if use_active:
            df[term] = db.execute(
                f"""SELECT count(DISTINCT m.doc)
                    FROM active_chunks_fts
                    JOIN (SELECT :g AS g, rowid AS rid, path, doc, rev, 'indexed' AS status, chunk
                          FROM active_chunks) m ON m.rid = active_chunks_fts.rowid
                    WHERE active_chunks_fts MATCH :match AND {scope_sql}""",
                p,
            ).fetchone()[0]
        else:
            df[term] = db.execute(
                f"""SELECT count(DISTINCT m.doc)
                    FROM chunks_fts
                    JOIN chunks c ON c.rowid = chunks_fts.rowid
                    JOIN visible_members m ON m.rev=c.rev AND m.parser=c.parser
                    WHERE chunks_fts MATCH :match AND m.g=:g AND m.status='indexed' AND {scope_sql}""",
                p,
            ).fetchone()[0]
    doc_count = max([doc_count, *df.values()])
    return df, doc_count, avg_len


# A query that matches more passages than this is narrowed by SQL rank before Python rescoring.
SHORTLIST_CAP = 5000
RARE_TERM = 200  # every passage holding a term this rare in scope is kept
_ALWAYS_KEEP = "('approved','superseded','requires_review')"


def _fetch_shortlist_rows(
    db, pinned, latest, project, nonzero_terms, omit_chunks, authority_filter,
    use_active, shortlist_cap, allow_cross_project=False, grantee=None, per_doc=1, rare_terms=(),
):
    """Passages matching any term, with bodies. A broad match on current files is narrowed.

    Narrowing keeps the best-ranked passages of each document, plus the best that hold every term,
    every passage with a rare term, and every approved, obsolete, unreviewed or contradicted one.
    """
    scope_sql, base_params = _scope_sql_and_params(
        db, pinned, latest, project, allow_cross_project=allow_cross_project, grantee=grantee
    )
    match_expr = " OR ".join('"' + t.replace('"', "") + '"' for t in nonzero_terms)
    params = dict(
        base_params,
        match=match_expr,
        omit=json.dumps(list(omit_chunks)),
        authority=authority_filter,
    )
    narrow = use_active and shortlist_cap is not None and db.execute(
        "SELECT count(*) FROM active_chunks_fts WHERE active_chunks_fts MATCH ?", (match_expr,)
    ).fetchone()[0] > shortlist_cap

    if use_active:
        source = f"""FROM active_chunks_fts
                  JOIN (SELECT :g AS g, rowid AS rid, path, doc, rev, 'indexed' AS status, chunk
                        FROM active_chunks) m ON m.rid = active_chunks_fts.rowid
                  JOIN chunks c ON c.chunk = m.chunk
                  WHERE active_chunks_fts MATCH :match AND {scope_sql}
                    AND m.chunk NOT IN (SELECT value FROM json_each(:omit))"""
        if narrow:
            quoted = ['"' + t.replace('"', "") + '"' for t in nonzero_terms]
            params.update(
                every=" AND ".join(quoted), cap=shortlist_cap, per=max(per_doc * 4, 8),
                rare=" OR ".join('"' + t.replace('"', "") + '"' for t in rare_terms),
            )
            # Only a recorded link or assertion can make a passage one that is always kept.
            flagged = authority_filter is not None or db.execute(
                f"""SELECT EXISTS (SELECT 1 FROM edges WHERE relation IN ('supersedes','contradicts'))
                    OR EXISTS (SELECT 1 FROM assertions WHERE role IN {_ALWAYS_KEEP})"""
            ).fetchone()[0]
            role_sql = ROLE_SQL if flagged else "'unknown'"
            disputed_sql = f"""EXISTS (SELECT 1 FROM edges e WHERE (e.subject=m.rev OR e.target=m.rev)
                AND e.relation='contradicts' AND e.reviewed=1 AND e.valid_from<=:g
                AND (e.revoked_g IS NULL OR e.revoked_g>:g))""" if flagged else "0"
            rare_lane = ("""UNION SELECT rid FROM base WHERE rid IN
                    (SELECT rowid FROM active_chunks_fts WHERE active_chunks_fts MATCH :rare)"""
                         if rare_terms else "")
            ranked = f"""base AS MATERIALIZED (
                  SELECT m.rid, m.doc, m.path, c.sequence,
                         bm25(active_chunks_fts, 0, 6, 3, 1, 4, 5) AS score, {role_sql} AS role,
                         {disputed_sql} AS disputed
                  {source}
                ), per_doc AS (
                  SELECT rid, score, path, sequence,
                         row_number() OVER (PARTITION BY doc ORDER BY score, sequence) AS place
                  FROM base WHERE role NOT IN {_ALWAYS_KEEP} AND NOT disputed
                    AND (:authority IS NULL OR role = :authority)
                ), ranked AS (
                  SELECT rid FROM (SELECT rid FROM per_doc WHERE place <= :per
                                   ORDER BY score, path, sequence LIMIT :cap)
                  UNION SELECT rid FROM (SELECT rid FROM base WHERE rid IN
                    (SELECT rowid FROM active_chunks_fts WHERE active_chunks_fts MATCH :every)
                    ORDER BY score, path, sequence LIMIT :cap)
                  UNION SELECT rid FROM base WHERE role IN {_ALWAYS_KEEP} OR disputed
                  {rare_lane}
                )"""
        else:
            ranked = f"ranked AS (SELECT m.rid {source})"
        shortlist = db.execute(
            f"""WITH {ranked}
                SELECT m.path, m.doc, m.rev, m.status, ac.chunk, ac.body, ac.locator,
                       ac.sha256 AS chunk_hash, c.sequence, ac.heading, r.sha256, r.blob,
                       {ROLE_SQL} AS authority, ac.symbols AS symbols_text, 0.0 AS rank
                FROM ranked
                JOIN active_chunks ac ON ac.rowid = ranked.rid
                JOIN chunks c ON c.chunk = ac.chunk
                JOIN (SELECT :g AS g, path, doc, rev, 'indexed' AS status, chunk FROM active_chunks) m
                      ON m.chunk=ac.chunk
                JOIN revisions r ON r.rev = m.rev
                WHERE (:authority IS NULL OR {ROLE_SQL} = :authority)""",
            params,
        ).fetchall()
    else:
        shortlist = db.execute(
            f"""WITH ranked AS (
                  SELECT c.rowid AS rid, bm25(chunks_fts, 6, 3, 1, 4) AS rank
                  FROM chunks_fts
                  JOIN chunks c ON c.rowid = chunks_fts.rowid
                  JOIN visible_members m ON m.rev=c.rev AND m.parser=c.parser
                  WHERE chunks_fts MATCH :match AND m.g=:g AND m.status='indexed' AND {scope_sql}
                    AND c.chunk NOT IN (SELECT value FROM json_each(:omit))
                  ORDER BY rank, m.path, c.sequence
                )
                SELECT m.path, m.doc, m.rev, m.status, c.chunk, c.body, c.locator,
                       c.sha256 AS chunk_hash, c.sequence, c.heading, r.sha256, r.blob,
                       {ROLE_SQL} AS authority, '' AS symbols_text, ranked.rank
                FROM ranked
                JOIN chunks c ON c.rowid = ranked.rid
                JOIN visible_members m ON m.rev=c.rev AND m.parser=c.parser AND m.g=:g AND m.status='indexed'
                JOIN revisions r ON r.rev = m.rev
                WHERE (:authority IS NULL OR {ROLE_SQL} = :authority)""",
            params,
        ).fetchall()

    return [dict(row) for row in shortlist]


def _scoped_bm25(row, nonzero_terms, df, doc_count, avg_len) -> float:
    """Deterministic BM25 computed strictly from scoped corpus statistics (zero neighbor drift)."""
    title_toks = Counter_tokens(Path(row["path"]).stem)
    head_toks = Counter_tokens(row["heading"])
    body_toks = Counter_tokens(row["body"])
    path_toks = Counter_tokens(row["path"])
    sym_toks = Counter_tokens(row.get("symbols_text") or "")

    dl = max(float(len(row["body"])), 1.0)
    k1 = 1.2
    b = 0.75
    norm = k1 * (1.0 - b + b * (dl / avg_len))
    score = 0.0
    for term in nonzero_terms:
        tf = (
            6.0 * title_toks.get(term, 0)
            + 3.0 * head_toks.get(term, 0)
            + 1.0 * body_toks.get(term, 0)
            + 4.0 * path_toks.get(term, 0)
            + 5.0 * sym_toks.get(term, 0)
        )
        if tf <= 0:
            continue
        n_q = df.get(term, 0)
        idf = math.log((doc_count - n_q + 0.5) / (n_q + 0.5) + 1.0)
        score += idf * (tf * (k1 + 1.0)) / (tf + norm)
    return score


def Counter_tokens(text: str) -> dict[str, int]:
    counts: dict[str, int] = {}
    if not text:
        return counts
    for tok in TERMS.findall(_nfc(text).lower()):
        counts[tok] = counts.get(tok, 0) + 1
        for sub in _split_cached(tok):
            if sub != tok:
                counts[sub] = counts.get(sub, 0) + 1
    return counts


def _apply_privacy_to_hits(db, hits: list[dict], pinned: int, project: str | None,
                           grantee: str | None = None) -> tuple[list[dict], list[dict]]:
    """Filter forgotten targets and redact/wrap untrusted text if privacy module is present."""
    try:
        from . import privacy
    except ImportError:
        return hits, []
    cleaned = []
    omissions = []
    for hit in hits:
        owner = project_key(db, hit["path"], pinned) or (project or "")
        if privacy.is_forgotten(
            db, owner, doc_id=hit["document_id"], rev_id=hit["revision_id"], path=hit["path"]
        ):
            omissions.append({"kind": "forgotten_by_policy", "label": "[redacted:forgotten_by_policy]"})
            continue
        is_shared = False
        if project and owner and owner != project and _has_table(db, "component_roots"):
            for (cr_path,) in db.execute(
                """SELECT cr.path FROM component_roots cr LEFT JOIN projects p ON p.project_id=cr.project_id
                   WHERE cr.ownership='shared' AND coalesce(p.canonical_name, cr.project_id)=?
                     AND cr.from_g<=? AND (cr.to_g IS NULL OR cr.to_g>?)""",
                (project, pinned, pinned),
            ):
                if cr_path in (".", "") or hit["path"] == cr_path or hit["path"].startswith(cr_path + "/"):
                    is_shared = True
                    break
        is_cross = bool(project and owner and owner != project and not is_shared)
        eff_grantee = project if is_cross else (grantee or "default")
        eff_scope = "reuse" if is_cross else "read"
        check_proj = project if is_shared else (owner or None)
        if check_proj and not is_cross and grantee is None and not privacy.has_active_grant(db, check_proj):
            # Local owner access when project_grants only contains scoped host/cross-project entries.
            check_proj = None
        filtered = privacy.filter_output(
            hit, surface="local", db=db, generation=pinned, project_id=check_proj,
            grantee=eff_grantee, scope=eff_scope,
        )
        if isinstance(filtered, dict) and filtered.get("omitted"):
            omissions.append({"kind": filtered.get("reason", "redacted"), "label": filtered.get("label", "[redacted]")})
            continue
        cleaned.append(filtered)
    return cleaned, omissions


def search(
    db,
    ws,
    query,
    limit=20,
    generation=None,
    project=None,
    authority=None,
    status_filter=None,
    omit_chunks=(),
    specific=False,
    current_view=None,
    per_doc=1,
    *,
    allow_cross_project: bool = False,
    grantee: str | None = None,
    exact: bool = False,
    _all: bool = False,
    _needed: int | None = None,
):
    terms = words(query)
    require(type(limit) is int and 1 <= limit <= 100, "INVALID", "Limit must be 1–100")
    require(authority is None or authority in ROLES, "INVALID", "Invalid authority filter")
    require(status_filter is None or status_filter == "indexed", "INVALID", "Invalid status filter")
    require(project is None or valid_text(project, 128), "INVALID", "Invalid project filter")
    pinned, latest = selected_generation(db, generation)
    project = explicit_project(db, pinned, project)

    if project is not None:
        grant = check_project_grant(
            db, project, grantee=grantee, scope="read", generation=pinned,
            allow_cross_project=allow_cross_project,
        )
        require(grant["allowed"], "DENIED", f"Access denied by current project grant ({grant['reason']})")
    elif grantee is not None:
        # Credentialed call with no project filter still requires active check per returned hit.
        pass

    current_view = specific if current_view is None else current_view
    norm_q = _normalize_path_query(query)
    path_like = _looks_like_path(query)
    id_like = bool(_HEX_ID_RE.match(query.strip()))

    exact_rows = []
    exact_path_mode = False
    path_collision = False
    if id_like:
        exact_rows = _exact_id_matches(
            db, pinned, latest, project, query, omit_chunks,
            allow_cross_project=allow_cross_project, grantee=grantee,
        )
        if exact_rows:
            exact_path_mode = True

    if not exact_rows and (path_like or exact):
        exact_rows, path_collision = _exact_path_matches(
            db, pinned, latest, project, norm_q, omit_chunks,
            allow_cross_project=allow_cross_project, grantee=grantee,
        )
        if exact_rows:
            exact_path_mode = True

    symbol_rows = []
    if not exact_path_mode:
        symbol_rows = _symbol_matches(
            db, pinned, latest, project, query, omit_chunks,
            allow_cross_project=allow_cross_project, grantee=grantee,
        )
        if authority is not None:
            symbol_rows = [r for r in symbol_rows if r["authority"] == authority]

    split_terms = _query_terms_with_splits(query)
    use_active = not exact_path_mode and _use_active_chunks(db, pinned, latest)
    literal_rows = []
    identifiers = [term for term in terms if len(term) >= 3 and term[0].isalpha()
                   and any(char.isdecimal() for char in term)]
    if not exact_path_mode and not exact and identifiers and (specific or len(terms) == 1):
        # Prefer the whole numbered identifier when it exists in the eligible corpus.
        literal_rows = _fetch_shortlist_rows(
            db, pinned, latest, project, identifiers, omit_chunks, authority,
            use_active, None, allow_cross_project=allow_cross_project, grantee=grantee,
        )
    literal_only = bool(identifiers and len(terms) == 1 and not symbol_rows and not exact)
    if exact_path_mode or literal_rows or literal_only:
        df, doc_count, avg_len = {}, 0, 0
    else:
        df, doc_count, avg_len = _scoped_stats(
            db, pinned, latest, project, split_terms, use_active,
            allow_cross_project=allow_cross_project, grantee=grantee,
        )
    # A file that only shares "the" or "is" with a question is not evidence for it.
    content_terms = [t for t in split_terms if t not in _STOPWORDS] or split_terms
    nonzero_terms = [t for t in content_terms if df.get(t, 0) > 0]

    selected_rows, links, withheld, unread = [], {}, [], {}
    candidate_map = {}

    if exact_path_mode:
        for row in exact_rows:
            if authority is None or row["authority"] == authority:
                candidate_map[row["chunk"]] = row
    elif literal_rows or literal_only:
        for row in symbol_rows:
            candidate_map[row["chunk"]] = row
        for row in literal_rows:
            candidate_map.setdefault(row["chunk"], row)
    elif exact:
        for row in symbol_rows:
            candidate_map[row["chunk"]] = row
    else:
        for row in symbol_rows:
            candidate_map[row["chunk"]] = row
        if nonzero_terms:
            # Callers that need every match, or very deep pages, are never narrowed.
            narrowable = not (_all and _needed is None) and max(limit, _needed or 0) <= SHORTLIST_CAP // 4
            for row in _fetch_shortlist_rows(
                db, pinned, latest, project, nonzero_terms, omit_chunks, authority,
                use_active, SHORTLIST_CAP if narrowable else None,
                allow_cross_project=allow_cross_project, grantee=grantee, per_doc=per_doc,
                rare_terms=[t for t in nonzero_terms if df[t] <= RARE_TERM],
            ):
                candidate_map.setdefault(row["chunk"], row)

    rows = list(candidate_map.values())
    if current_view and rows:
        for row in rows:
            if row["authority"] == "superseded" and row["rev"] not in links:
                link = links[row["rev"]] = supersession(db, row["rev"], pinned)
                if link and link["status"] != "intact":
                    withheld.append(dict(link, path=row["path"], revision_id=row["rev"]))
        for row in rows:
            if row["authority"] == "requires_review" and row["rev"] not in unread:
                unread[row["rev"]] = {
                    "status": "requires_review", "path": row["path"],
                    "revision_id": row["rev"], "document_id": row["doc"],
                }
        rows = [
            row for row in rows
            if (row["authority"] != "superseded" or authority == "superseded"
                or (links.get(row["rev"]) or {}).get("status") in LINK_BROKEN)
            and (row["authority"] != "requires_review" or authority == "requires_review")
        ]

    if exact_path_mode:
        by_doc = {}
        for row in sorted(rows, key=lambda row: (row["path"], row["sequence"])):
            by_doc.setdefault(row["doc"], []).append(row)
        selected_rows = [entry[tier] for tier in range(per_doc)
                         for entry in by_doc.values() if len(entry) > tier]
    elif literal_rows:
        # Rank whole-identifier candidates by how many query terms they carry,
        # then by occurrence count, so alphabetical path order never decides.
        lit_terms = [t for t in dict.fromkeys(split_terms)]
        def _lit_key(row):
            searchable = _nfc(
                f"{Path(row['path']).stem} {row['heading']} {row['body']} {row['path']} {row.get('symbols_text', '')}"
            ).lower()
            tokens = TERMS.findall(searchable)
            token_set = set(tokens)
            for tok in list(token_set):
                token_set.update(_split_cached(tok))
            matched = sum(1 for t in lit_terms if t in token_set)
            tf = sum(tokens.count(t) for t in lit_terms)
            exact_rank = 1 if row.get("_exact_symbol") else 2
            return (exact_rank, -matched, -tf, row["path"], row["sequence"])
        by_doc = {}
        for row in sorted(rows, key=_lit_key):
            by_doc.setdefault(row["doc"], []).append(row)
        ordered_docs = sorted(by_doc.values(), key=lambda entry: _lit_key(entry[0]))
        selected_rows = [entry[tier] for tier in range(per_doc)
                         for entry in ordered_docs if len(entry) > tier]
    elif rows:
        query_lower = _nfc(query).lower()
        scored = []
        effective_terms = nonzero_terms or split_terms
        for row in rows:
            searchable = f"{Path(row['path']).stem} {row['heading']} {row['body']} {row['path']} {row.get('symbols_text', '')}".lower()
            chunk_tokens = set(TERMS.findall(_nfc(searchable)))
            for tok in list(chunk_tokens):
                chunk_tokens.update(_split_cached(tok))
            matched = [term for term in effective_terms if term in chunk_tokens]
            matched_terms = len(matched)
            idf_sum = sum(math.log((doc_count + 1) / (df.get(term, 0) + 1)) + 1.0 for term in matched)
            exact_rank = (
                0 if (row.get("_exact_path") or row["path"].lower() == query_lower or row["heading"].lower() == query_lower)
                else 1 if row.get("_exact_symbol")
                else 2
            )
            bm25_score = _scoped_bm25(row, effective_terms, df, doc_count, avg_len)
            scored.append((row, exact_rank, matched_terms, idf_sum, bm25_score, matched))

        by_doc = {}
        for row, exact_rank, matched_terms, idf_sum, bm25_score, _ in scored:
            doc_key = (
                exact_rank, -matched_terms, -bm25_score, -idf_sum,
                row["sequence"] if specific else 0, row["sequence"],
            )
            sort_key = (exact_rank, -matched_terms, -bm25_score, -idf_sum, row["path"], row["sequence"])
            by_doc.setdefault(row["doc"], []).append((doc_key, sort_key, row))

        tiers = [[] for _ in range(per_doc)]
        for entries in by_doc.values():
            ranked = sorted(entries, key=lambda item: item[0])[:per_doc]
            if specific and per_doc > 1:
                # Preserve source order among the selected passages of each document.
                ranked.sort(key=lambda item: item[2]["sequence"])
            for tier, entry in zip(tiers, ranked):
                tier.append(entry)
        ordered = [entry for tier in tiers for entry in sorted(tier, key=lambda item: item[1])]
        selected_rows = [entry[2] for entry in ordered]

    hits, gaps = [], []
    privacy_omissions = []
    historical = needs_retained_bytes(db, pinned, latest)
    with ws.source() as source:
        for row in selected_rows:
            try:
                verify(ws, source, row, historical)
            except Error as error:
                if pinned == latest or error.code not in ("NOT_FOUND", "STALE"):
                    raise
                gaps.append("missing_history")
                continue
            found = annotate(db, hit_for(row, pinned), pinned)
            owner = project_key(db, found["path"], pinned)
            if project is not None:
                if not owner:
                    found["ownership"] = "referenced"
                elif owner != project:
                    labeled = cross_project_reuse_label(owner, project, found["authority"])
                    found["ownership"] = labeled["ownership"]
                    found["authority"] = labeled["authority"]
                    found["inherited_approval"] = labeled["inherited_approval"]
            cleaned, omitted = _apply_privacy_to_hits(db, [found], pinned, project, grantee=grantee)
            privacy_omissions += omitted
            hits.extend(cleaned)
            if len(hits) >= (_needed if _needed is not None else limit) and (not _all or _needed is not None):
                break
    if privacy_omissions:
        gaps.append("content_redacted_or_forgotten")
    if not _all:
        hits = hits[:limit]

    timestamp = db.execute("SELECT last_success FROM workspace").fetchone()[0]
    states = {link["status"] for link in links.values() if link}
    if states & set(LINK_BROKEN):
        gaps.append("supersession_link_broken")
    if states - set(LINK_BROKEN) - {"intact"} or unread:
        gaps.append("supersession_requires_review")
    if any(link and link.get("competing") for link in links.values()):
        gaps.append("conflicting_replacements")
    if path_collision:
        gaps.append("basename_collision")
    if exact and not hits:
        gaps.append("no_exact_match")
    withheld.extend(unread.values())
    result = {
        **({"supersession": withheld[:5]} if withheld else {}),
        "hits": hits,
        "generation": pinned,
        "last_success": timestamp,
        "gaps": sorted(set(gaps)),
        "snapshot_time": db.execute("SELECT created FROM generations WHERE g=?", (pinned,)).fetchone()[0],
    }
    if path_collision:
        result["collisions"] = sorted({h["path"] for h in hits})
    return result


def get(db, ws, document, revision, chunk=None, generation=None, *,
        project=None, allow_cross_project=False, grantee=None):
    require(valid_text(document, 64) and valid_text(revision, 64)
            and (chunk is None or valid_text(chunk, 64)), "INVALID", "Invalid evidence handle")
    pinned, latest = selected_generation(db, generation)
    project = explicit_project(db, pinned, project)
    if project is not None:
        grant = check_project_grant(
            db, project, grantee=grantee, scope="read", generation=pinned,
            allow_cross_project=allow_cross_project,
        )
        require(grant["allowed"], "DENIED", f"Access denied by current project grant ({grant['reason']})")

    row = db.execute(f"""SELECT m.path,m.doc,m.rev,m.status,c.chunk,c.body,c.locator,c.sha256
      AS chunk_hash,r.sha256,r.blob,{ROLE_SQL} AS authority
      FROM visible_members m JOIN revisions r USING(rev) JOIN chunks c
        ON c.rev=m.rev AND c.parser=m.parser
      WHERE m.g=? AND m.doc=? AND m.rev=? AND m.status='indexed'
        AND (? IS NULL OR c.chunk=?) ORDER BY c.sequence LIMIT 1""",
                     (pinned, document, revision, chunk, chunk)).fetchone()
    if not row:
        known = db.execute("SELECT 1 FROM revisions WHERE doc=? AND rev=?", (document, revision)).fetchone()
        if pinned == latest and known:
            raise Error("STALE", "Evidence handle is outside the current generation or unavailable")
        raise Error("NOT_FOUND", "No evidence at that handle")

    from .scope import is_forgotten, permitted
    owner = project_key(db, row["path"], pinned)
    require(not is_forgotten(db, project_id=owner or None, doc=row["doc"], rev=row["rev"], path=row["path"]),
            "DENIED", "Document is unavailable under forget policy")
    if project is not None or grantee is not None:
        require(permitted(db, pinned, project, row["rev"],
                          allow_cross_project=allow_cross_project, grantee=grantee),
                "DENIED", "Document is outside authorized project scope")

    with ws.source() as source:
        try:
            verify(ws, source, row, needs_retained_bytes(db, pinned, latest))
        except Error as error:
            if pinned == latest or error.code != "STALE":
                raise
            raise Error("NOT_FOUND", "missing_history") from None
    hit = annotate(db, hit_for(row, pinned), pinned)
    if project is not None and owner and owner != project:
        labeled = cross_project_reuse_label(owner, project, hit["authority"])
        hit["ownership"] = labeled["ownership"]
        hit["authority"] = labeled["authority"]
        hit["inherited_approval"] = labeled["inherited_approval"]
    cleaned, _ = _apply_privacy_to_hits(db, [hit], pinned, project, grantee=grantee)
    require(cleaned, "DENIED", "Document is unavailable under privacy policy")
    return cleaned[0]


def _encode_cursor(offset: int, last_key: str, scope_meta: dict) -> str:
    token = fingerprint({"offset": offset, "last_key": last_key, **scope_meta})
    return f"{offset}.{token}"


def _decode_cursor(cursor: str, scope_meta: dict) -> int:
    require(isinstance(cursor, str) and "." in cursor and len(cursor) < 512, "INVALID", "Invalid lookup cursor")
    raw_offset, raw_sig = cursor.split(".", 1)
    require(raw_offset.isascii() and raw_offset.isdecimal(), "INVALID", "Invalid lookup cursor offset")
    offset = int(raw_offset)
    expected = fingerprint({"offset": offset, "last_key": "", **scope_meta})
    require(raw_sig == expected, "STALE", "Lookup cursor is stale or bound to another scope")
    return offset


def _infer_lookup_mode(query: str, *, generation=None, document_id=None, revision_id=None, compare_with=None) -> str:
    if compare_with is not None:
        return "compare"
    if document_id is not None or revision_id is not None:
        return "exact"
    low = _nfc(query).strip().casefold()
    if any(low.startswith(h) or h in low for h in _COMPARE_HINTS):
        return "compare"
    if any(h in low for h in _RELATED_HINTS):
        return "related"
    if any(h in low for h in _RESUME_HINTS):
        return "resume"
    if _looks_like_path(query) or _HEX_ID_RE.match(query.strip()):
        return "exact"
    if generation is not None and ("history" in low or "previously" in low or "older" in low):
        return "history"
    return "reuse"


def _strip_route_words(query: str, prefixes: tuple[str, ...]) -> str:
    cleaned = query.strip()
    for p in prefixes:
        if cleaned.casefold().startswith(p):
            cleaned = cleaned[len(p):].strip()
    return cleaned or query.strip()


def lookup(
    db,
    ws,
    query: str,
    *,
    mode: str = "auto",
    limit: int = 20,
    generation: int | None = None,
    project: str | None = None,
    authority: str | None = None,
    allow_cross_project: bool = False,
    grantee: str | None = None,
    cursor: str | None = None,
    direction: str = "both",
    max_hops: int = 2,
    document_id: str | None = None,
    revision_id: str | None = None,
    compare_with: str | None = None,
) -> dict:
    """Unified lookup entrypoint supporting auto/exact/reuse/resume/related/compare/history modes."""
    require(mode in LOOKUP_MODES, "INVALID", f"Invalid lookup mode: {mode!r}")
    require(valid_text(query, 512), "INVALID", "Query must contain 1–512 characters")
    require(type(limit) is int and 1 <= limit <= 100, "INVALID", "Limit must be 1–100")

    pinned, latest = selected_generation(db, generation)
    explicit = explicit_project(db, pinned, project) if project is not None else None
    if explicit is not None:
        grant = check_project_grant(
            db, explicit, grantee=grantee, scope="read", generation=pinned,
            allow_cross_project=allow_cross_project,
        )
        require(grant["allowed"], "DENIED", f"Access denied by current project grant ({grant['reason']})")

    resolved_project = explicit
    choices = []
    if resolved_project is None:
        named, unclear = match_projects(
            project_index(db, pinned), query, canonical_projects(db, pinned), ambiguous_names(db, pinned)
        )
        if grantee is not None:
            allowed = lambda p: check_project_grant(db, p, grantee=grantee, scope="read", generation=pinned)["allowed"]
            named = [p for p in named if allowed(p)]
            unclear = [p for p in unclear if allowed(p)]
        if len(named) == 1 and not unclear:
            resolved_project = named[0]
        elif len(named) > 1 or unclear:
            choices = unclear or named

    effective_mode = (
        mode if mode != "auto"
        else _infer_lookup_mode(
            query, generation=generation, document_id=document_id,
            revision_id=revision_id, compare_with=compare_with,
        )
    )

    scope_meta = {
        "workspace": ws.name,
        "generation": pinned,
        "policy": ws.policy_hash,
        "epoch": current_policy_epoch(db),
        "project": resolved_project,
        "mode": effective_mode,
        "query": query,
        "allow_cross_project": allow_cross_project,
        "grantee": grantee, "authority": authority, "direction": direction,
        "max_hops": max_hops, "document_id": document_id,
        "revision_id": revision_id, "compare_with": compare_with,
    }
    offset = _decode_cursor(cursor, scope_meta) if cursor is not None else 0

    if choices and effective_mode in ("resume", "reuse"):
        return {
            "mode": effective_mode, "requested_mode": mode, "generation": pinned,
            "latest_generation": latest, "project": None, "projects": choices,
            "hits": [], "next_cursor": None, "gaps": ["choose_project"],
            "authorization": "not_evaluated",
        }

    if effective_mode == "exact":
        if document_id and revision_id:
            hit = get(
                db, ws, document_id, revision_id, generation=pinned, project=resolved_project,
                allow_cross_project=allow_cross_project, grantee=grantee,
            )
            return {
                "mode": "exact", "requested_mode": mode, "generation": pinned,
                "latest_generation": latest, "project": resolved_project,
                "hits": [hit], "next_cursor": None, "gaps": [], "authorization": "not_evaluated",
            }
        res = search(
            db, ws, query, limit=limit, generation=pinned,
            project=resolved_project, authority=authority, specific=True, current_view=True,
            allow_cross_project=allow_cross_project, grantee=grantee, exact=True, _all=True, _needed=offset + limit + 1,
        )
        all_hits = res["hits"]
        page = all_hits[offset:offset + limit]
        has_more = len(all_hits) > offset + limit
        next_cursor = _encode_cursor(offset + len(page), "", scope_meta) if has_more else None
        out = {
            "mode": "exact", "requested_mode": mode, "generation": pinned,
            "latest_generation": latest, "project": resolved_project,
            "hits": page, "next_cursor": next_cursor, "gaps": list(res["gaps"]),
            "authorization": "not_evaluated",
        }
        if not all_hits and "no_exact_match" in res["gaps"]:
            # Label near lexical suggestions separately from exact hits.
            near = search(
                db, ws, query, limit=5, generation=pinned, project=resolved_project,
                authority=authority, specific=False, current_view=True,
                allow_cross_project=allow_cross_project, grantee=grantee, exact=False,
            )
            if near["hits"]:
                out["suggestions"] = near["hits"]
        if res.get("collisions"):
            out["collisions"] = res["collisions"]
        return out

    if effective_mode == "resume":
        from .eligibility import decision_summary
        from .tasks import CLOSED, heads

        all_task_ids = {str(r["task_id"]).lower() for (r, _d) in heads(db, pinned).values()}
        task_families = {i.rsplit("-", 1)[0] for i in all_task_ids if "-" in i}
        id_tokens = [t.lower() for t in re.findall(r"\b[A-Za-z][A-Za-z0-9_]*-\d+\b", query)]
        task_id_like = [t for t in id_tokens if t.rsplit("-", 1)[0] in task_families]

        def document_fallback(gap):
            # A task identifier denotes a specific record, never a request to
            # substitute an unrelated document or task. Technical tokens such
            # as utf-8 or sha-256 are not task identifiers.
            if task_id_like:
                return {"mode": "resume", "requested_mode": mode, "generation": pinned,
                        "latest_generation": latest, "project": resolved_project,
                        "hits": [], "next_cursor": None, "gaps": [gap],
                        "authorization": "not_evaluated"}
            available = sorted(canonical_projects(db, pinned))
            if grantee is not None:
                available = [p for p in available if check_project_grant(
                    db, p, grantee=grantee, scope="read", generation=pinned)["allowed"]]
            if resolved_project is None and len(available) > 1:
                return {"mode": "resume", "requested_mode": mode, "generation": pinned,
                        "latest_generation": latest, "project": None, "projects": available,
                        "hits": [], "next_cursor": None, "gaps": ["choose_project", gap],
                        "authorization": "not_evaluated"}
            selected = resolved_project or (available[0] if len(available) == 1 else None)
            cleaned = _strip_route_words(query, ("resume ", "continue ", "pick up "))
            result = search(db, ws, cleaned, limit=limit, generation=pinned, project=selected,
                            specific=True, current_view=True, allow_cross_project=allow_cross_project,
                            grantee=grantee)
            return {"mode": "resume", "requested_mode": mode, "generation": pinned,
                    "latest_generation": latest, "project": selected, "hits": result["hits"],
                    "next_cursor": None, "gaps": sorted(set(result["gaps"] + [gap])),
                    "authorization": "not_evaluated"}

        head_rows = [
            (row, data) for (_, _), (row, data) in heads(db, pinned).items()
            if row["status"] not in CLOSED and (resolved_project is None or data["project"] == resolved_project)
            and (grantee is None or check_project_grant(
                db, data["project"], grantee=grantee, scope="read", generation=pinned)["allowed"])
        ]
        head_rows.sort(key=lambda item: item[0]["sequence"], reverse=True)
        if task_id_like and not any(t in all_task_ids for t in task_id_like):
            return document_fallback("no_matching_task")
        q_terms = set(words(query))
        scored_tasks = []
        for row, data in head_rows:
            text_terms = set(TERMS.findall(scope_normalized(f"{data['goal']} {' '.join(data['refs'])} {row['task_id']}")))
            overlap_score = len(q_terms & text_terms)
            scored_tasks.append((overlap_score, row["sequence"], row, data))
        scored_tasks.sort(key=lambda x: (x[0], x[1]), reverse=True)
        if not scored_tasks:
            return document_fallback("no_open_task")
        top_score = scored_tasks[0][0]
        if top_score == 0:
            return document_fallback("no_matching_task")
        tied = [item for item in scored_tasks if item[0] == top_score]
        if len(tied) > 1 and not any(item[2]["task_id"].lower() in query.lower() for item in tied):
            return {
                "mode": "resume", "requested_mode": mode, "generation": pinned,
                "latest_generation": latest, "project": resolved_project,
                "tasks": [{"task_id": r["task_id"], "project": d["project"], "goal": d["goal"],
                           "status": r["status"], "event_id": r["event_id"]} for _, _, r, d in tied[:10]],
                "hits": [], "next_cursor": None, "gaps": ["choose_task"],
                "authorization": "not_evaluated",
            }
        row, data = tied[0][2], tied[0][3]
        decision = decision_summary(db, ws, row, data, pinned, latest)
        step = {
            "task_id": row["task_id"], "event_id": row["event_id"], "project": data["project"],
            "status": row["status"], "eligibility": decision["eligibility"],
            "reasons": decision["reasons"], "validated": decision["validated"],
            "authorization": "not_evaluated",
        }
        if row["status"] == "blocked" and data.get("blocker"):
            step["blocker"] = data["blocker"]
        if decision["deliver"] and row["status"] != "blocked":
            step["next"] = data["next"]
        res = search(
            db, ws, data["goal"], limit=limit, generation=pinned, project=data["project"],
            specific=True, current_view=True, allow_cross_project=allow_cross_project, grantee=grantee,
        )
        return {
            "mode": "resume", "requested_mode": mode, "generation": pinned,
            "latest_generation": latest, "project": data["project"],
            "task": step, "handoff_freshness": decision["freshness"],
            "hits": res["hits"], "next_cursor": None, "gaps": list(res["gaps"]),
            "authorization": "not_evaluated",
        }

    if effective_mode == "related":
        from .graph import safe_neighbors

        target_rev = revision_id
        target_hits = []
        if target_rev is None and document_id is not None:
            from .scope import permitted
            rows = db.execute(
                "SELECT rev FROM visible_members WHERE g=? AND doc=? AND status='indexed' ORDER BY path",
                (pinned, document_id),
            ).fetchall()
            require(rows, "NOT_FOUND", "Document is not indexed")
            for row in rows:
                if permitted(db, pinned, resolved_project, row["rev"],
                             allow_cross_project=allow_cross_project, grantee=grantee):
                    target_rev = row["rev"]
                    break
            require(target_rev is not None, "DENIED", "Target is outside authorized project scope")
        if target_rev is None:
            cleaned_q = _strip_route_words(query, (
                "what depends on ", "dependencies of ", "callers of ", "related to ", "linked to ",
            ))
            found = search(
                db, ws, cleaned_q, limit=1, generation=pinned, project=resolved_project,
                specific=True, current_view=True, allow_cross_project=allow_cross_project, grantee=grantee,
            )
            target_hits = found["hits"]
            if target_hits:
                target_rev = target_hits[0]["revision_id"]
        if target_rev is None:
            return {
                "mode": "related", "requested_mode": mode, "generation": pinned,
                "latest_generation": latest, "project": resolved_project,
                "hits": [], "related": [], "next_cursor": None,
                "gaps": ["no_matching_evidence"], "authorization": "not_evaluated",
            }
        from .scope import permitted
        require(permitted(db, pinned, resolved_project, target_rev,
                          allow_cross_project=allow_cross_project, grantee=grantee),
                "DENIED", "Target is outside authorized project scope")
        rel = safe_neighbors(
            db, target_rev, pinned, direction=direction, max_hops=max_hops,
            limit=limit, project_filter=resolved_project,
            allow_cross_project=allow_cross_project, grantee=grantee,
        )
        return {
            "mode": "related", "requested_mode": mode, "generation": pinned,
            "latest_generation": latest, "project": resolved_project,
            "target_revision_id": target_rev, "hits": target_hits,
            "related": rel["neighbors"], "withheld_obsolete": rel["withheld_obsolete"],
            "next_cursor": None, "gaps": [] if rel["neighbors"] else ["no_active_relationships"],
            "authorization": "not_evaluated",
        }

    if effective_mode == "compare":
        cleaned_q = _strip_route_words(query, ("compare ", "difference between ", "diff "))
        operands = None
        if compare_with is not None:
            require(valid_text(compare_with, 512), "INVALID", "Invalid comparison operand")
            operands = [cleaned_q, compare_with]
        else:
            parts = re.split(r"\s+(?:vs\.?|versus|and)\s+", cleaned_q, maxsplit=1, flags=re.IGNORECASE)
            if len(parts) == 2 and all(part.strip() for part in parts):
                operands = parts
        if operands:
            unique_operands, seen_ops = [], set()
            for operand in operands:
                key = " ".join(words(operand)) or operand.strip().lower()
                if key not in seen_ops:
                    seen_ops.add(key)
                    unique_operands.append(operand)
            single_operand = len(unique_operands) < 2
            operands = unique_operands
            sides = []
            for operand in operands:
                side = search(db, ws, operand.strip(), limit=limit, generation=pinned,
                              project=resolved_project, authority=authority, specific=True,
                              current_view=True, allow_cross_project=allow_cross_project,
                              grantee=grantee)
                sides.append({"query": operand.strip(), "hits": side["hits"], "gaps": side["gaps"]})
            return {"mode": "compare", "requested_mode": mode, "generation": pinned,
                    "latest_generation": latest, "project": resolved_project,
                    "operands": sides, "hits": [h for side in sides for h in side["hits"]][:limit],
                    "next_cursor": None,
                    "gaps": ["missing_comparison_operand"] if (single_operand or any(not side["hits"] for side in sides)) else [],
                    "authorization": "not_evaluated"}
        res = search(
            db, ws, cleaned_q, limit=min(100, max(limit, 10)), generation=pinned,
            project=resolved_project, authority=authority, specific=False, current_view=True,
            per_doc=2, allow_cross_project=allow_cross_project, grantee=grantee,
        )
        comparison_hits = res["hits"][:limit]
        return {
            "mode": "compare", "requested_mode": mode, "generation": pinned,
            "latest_generation": latest, "project": resolved_project,
            "hits": comparison_hits, "next_cursor": None,
            "gaps": sorted(set((list(res["gaps"]) if comparison_hits else ["no_matching_evidence"])
                               + ["missing_comparison_operand"])),
            "authorization": "not_evaluated",
        }

    is_historical = effective_mode == "history"
    res = search(
        db, ws, query, limit=limit, generation=pinned,
        project=resolved_project, authority=authority, specific=(not is_historical),
        current_view=(not is_historical), per_doc=2 if is_historical else 1,
        allow_cross_project=allow_cross_project, grantee=grantee, _all=True, _needed=offset + limit + 1,
    )
    all_hits = res["hits"]
    page = all_hits[offset:offset + limit]
    has_more = len(all_hits) > offset + limit
    next_cursor = _encode_cursor(offset + len(page), "", scope_meta) if has_more else None
    gaps = list(res["gaps"])
    if not page and "no_matching_evidence" not in gaps:
        gaps.append("no_matching_evidence")
    return {
        "mode": effective_mode, "requested_mode": mode, "generation": pinned,
        "latest_generation": latest, "project": resolved_project,
        "hits": page, "next_cursor": next_cursor, "gaps": sorted(set(gaps)),
        **({"supersession": res["supersession"]} if res.get("supersession") else {}),
        "authorization": "not_evaluated",
    }


def reindex(db):
    from . import privacy
    ft = privacy.forgotten_targets(db)
    db.execute("DELETE FROM chunks_fts")
    rows = db.execute("""SELECT c.rowid,r.doc,c.rev,c.heading,c.body,c.sha256,
      (SELECT m.path FROM members m WHERE m.rev=c.rev ORDER BY g DESC LIMIT 1) path,
      r.sha256 AS rev_sha
      FROM chunks c LEFT JOIN revisions r ON r.rev=c.rev ORDER BY c.rowid""").fetchall()
    kept = []
    forgotten_revs = set()
    for r in rows:
        path = r["path"]
        if path is None:
            continue
        owner = project_key(db, path, current(db)) if _has_table(db, "generations") else ""
        if privacy.row_is_forgotten(
            ft, project_id=owner, doc=r["doc"], rev=r["rev"], path=path,
            sha256=r["rev_sha"], chunk_sha256=r["sha256"],
        ):
            forgotten_revs.add(r["rev"])
            continue
        kept.append((r["rowid"], Path(path).stem, r["heading"], r["body"], path))
    if kept:
        db.executemany("INSERT INTO chunks_fts(rowid,title,heading,body,path) VALUES(?,?,?,?,?)", kept)
    if _has_table(db, "symbols") and forgotten_revs:
        db.executemany("DELETE FROM symbols WHERE rev=?", [(rev,) for rev in sorted(forgotten_revs)])
    if _has_table(db, "active_chunks"):
        rebuild_active_chunks(db)
