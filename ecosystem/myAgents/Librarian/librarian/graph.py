"""Shared active-edge predicate and bounded graph traversal helpers."""
import json
import re

from .common import Error, valid_text
from .scope import (
    _has_table,
    _not_forgotten_sql,
    canonical_projects,
    check_project_grant,
    explicit_project,
    grant_filter_sql,
    membership_sql,
)
from .store import current, current_policy_epoch

RELATIONS = frozenset({"references", "implements", "tests", "contradicts", "supersedes", "related_to"})
DIRECTIONS = frozenset({"outbound", "inbound", "both"})
MAX_HOPS = 10
MAX_LIMIT = 1000

_IDENT_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_GEN_EXPR_RE = re.compile(
    r"^(?:\?|:[A-Za-z_][A-Za-z0-9_]*|[A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)?|[0-9]+)$"
)


class GraphInputError(Error, ValueError):
    """Raised when a graph helper receives an invalid or unsafe argument."""

    def __init__(self, message: str):
        super().__init__("INVALID", message)


def _validate_alias(alias: str) -> str:
    if not isinstance(alias, str) or not _IDENT_RE.fullmatch(alias):
        raise GraphInputError("Invalid SQL table alias")
    return alias


def _validate_g_expr(g) -> str:
    if isinstance(g, int) and not isinstance(g, bool) and g >= 0:
        return str(g)
    if isinstance(g, str) and _GEN_EXPR_RE.fullmatch(g):
        return g
    raise GraphInputError("Invalid SQL generation expression")


def _validate_generation(g: int) -> int:
    if type(g) is not int or g < 0:
        raise GraphInputError("Generation must be a non-negative integer")
    return g


def _validate_relations(relations) -> tuple[str, ...] | None:
    if relations is None:
        return None
    if isinstance(relations, (str, bytes)):
        raise GraphInputError("Relations must be an iterable of relation names")
    items = tuple(dict.fromkeys(relations))
    for rel in items:
        if not isinstance(rel, str) or rel not in RELATIONS:
            raise GraphInputError(f"Unknown edge relation: {rel!r}")
    return items


def _validate_direction(direction: str) -> str:
    if not isinstance(direction, str) or direction not in DIRECTIONS:
        raise GraphInputError(f"Invalid traversal direction: {direction!r}")
    return direction


def active_edge_sql(alias: str = "e", g: str = ":g") -> str:
    """Return the mandatory SQL active-edge predicate at generation g.

    Validates alias and g against SQL injection before formatting.
    """
    safe_alias = _validate_alias(alias)
    safe_g = _validate_g_expr(g)
    return (
        f"{safe_alias}.reviewed = 1 AND {safe_alias}.valid_from <= {safe_g} "
        f"AND ({safe_alias}.revoked_g IS NULL OR {safe_alias}.revoked_g > {safe_g})"
    )


def is_edge_active(row, g: int) -> bool:
    """Return True if an edge row is reviewed, valid at g, and not revoked at or before g."""
    gen = _validate_generation(g)
    valid_from = row["valid_from"]
    revoked_g = row["revoked_g"]
    return bool(
        row["reviewed"] == 1
        and valid_from is not None
        and valid_from <= gen
        and (revoked_g is None or revoked_g > gen)
    )


def _resolve_project_filter(db, g: int, project_filter: str | None, resolve_alias: bool = True) -> str | None:
    if project_filter is None:
        return None
    if not valid_text(project_filter, 128):
        raise GraphInputError("Invalid project filter")
    if not resolve_alias:
        return project_filter
    canonical = canonical_projects(db, g)
    if project_filter in canonical:
        return project_filter
    try:
        return explicit_project(db, g, project_filter)
    except Error as err:
        if err.code == "INVALID":
            return project_filter
        raise


def _single_hop_rows(
    db,
    rev: str,
    g: int,
    *,
    rel_list: tuple[str, ...] | None,
    direction: str,
    project_filter: str | None,
    visited: set[str] | None,
    limit: int | None,
    include_unindexed: bool,
    allow_cross_project: bool = False,
    grantee: str | None = None,
    exclude_superseded: bool = False,
):
    params: dict = {"rev": rev, "g": g}
    rel_clause = ""
    if rel_list is not None:
        placeholders = ", ".join(f":rel_{i}" for i in range(len(rel_list)))
        rel_clause = f" AND e.relation IN ({placeholders})"
        for i, rel in enumerate(rel_list):
            params[f"rel_{i}"] = rel

    project_clause = ""
    if not include_unindexed:
        if project_filter is not None:
            params["project"] = project_filter
            if _has_table(db, "project_grants"):
                params["latest_g"] = current(db)
                params["policy_epoch"] = current_policy_epoch(db)
                grantee_sql = None
                if grantee is not None:
                    params["grantee"] = grantee
                    grantee_sql = ":grantee"
                project_clause = " AND " + grant_filter_sql(
                    alias="m",
                    project_sql=":project",
                    latest_g_sql=":latest_g",
                    epoch_sql=":policy_epoch",
                    grantee_sql=grantee_sql,
                    scope="read",
                    allow_cross_project=allow_cross_project,
                )
            else:
                project_clause = f" AND {membership_sql(':project')}"
        elif _has_table(db, "forget_events"):
            project_clause = f" AND {_not_forgotten_sql('m')}"

    sup_clause = ""
    if exclude_superseded and not include_unindexed:
        from .authority import LINEAGE_SQL, SUPERSEDED_SQL

        sup_clause = f" AND NOT {SUPERSEDED_SQL} AND NOT {LINEAGE_SQL}"

    visited_clause = ""
    if visited:
        params["visited"] = json.dumps(sorted(visited))
        visited_clause = " AND r.rev NOT IN (SELECT value FROM json_each(:visited))"

    active_sql = active_edge_sql("e", ":g")

    def branch(edge_dir: str) -> str:
        other_col = "e.target" if edge_dir == "outbound" else "e.subject"
        match_col = "e.subject" if edge_dir == "outbound" else "e.target"
        if include_unindexed:
            member_join = (
                f"LEFT JOIN visible_members m ON m.rev = {other_col} AND m.g = :g"
            )
            status_clause = ""
        else:
            member_join = (
                f"JOIN visible_members m ON m.rev = {other_col} "
                f"AND m.g = :g AND m.status = 'indexed'"
            )
            status_clause = ""
        return (
            f"SELECT e.id AS edge_id, e.subject, e.target, e.relation, e.basis, "
            f"e.reviewed, e.valid_from, e.revoked_g, '{edge_dir}' AS direction, "
            f"m.doc AS doc, r.rev AS rev, coalesce(m.path, '') AS path, "
            f"m.status AS status, r.sha256 AS sha256, r.blob AS blob "
            f"FROM edges e "
            f"JOIN revisions r ON r.rev = {other_col} "
            f"{member_join} "
            f"WHERE {match_col} = :rev AND {active_sql}"
            f"{rel_clause}{project_clause}{sup_clause}{visited_clause}{status_clause}"
        )

    if direction == "outbound":
        body = branch("outbound")
    elif direction == "inbound":
        body = branch("inbound")
    else:
        body = f"{branch('outbound')} UNION ALL {branch('inbound')}"

    sql = f"SELECT * FROM ({body}) ORDER BY path, relation, direction, edge_id"
    if limit is not None:
        params["limit"] = limit
        sql += " LIMIT :limit"
    return db.execute(sql, params).fetchall()


def _row_to_edge_dict(row, hop: int | None = None) -> dict:
    item = {
        "edge_id": row["edge_id"],
        "relationship_id": row["edge_id"],
        "subject": row["subject"],
        "target": row["target"],
        "relation": row["relation"],
        "basis": row["basis"],
        "valid_from": row["valid_from"],
        "direction": row["direction"],
        "document_id": row["doc"],
        "revision_id": row["rev"],
        "path": row["path"],
        "status": row["status"],
        "sha256": row["sha256"],
        "blob": row["blob"],
    }
    if hop is not None:
        item["hop"] = hop
    return item


def list_active_edges(
    db,
    rev: str,
    g: int,
    *,
    relations=None,
    direction: str = "both",
    project_filter: str | None = None,
    limit: int | None = None,
    include_unindexed: bool = False,
    allow_cross_project: bool = False,
    grantee: str | None = None,
    exclude_superseded: bool = False,
    exclude_obsolete_twins: bool = False,
    resolve_alias: bool = True,
) -> list[dict]:
    """Return active single-hop edges incident to rev at generation g."""
    if not valid_text(rev, 64):
        raise GraphInputError("Invalid revision id")
    gen = _validate_generation(g)
    rel_list = _validate_relations(relations)
    safe_dir = _validate_direction(direction)
    if limit is not None and (type(limit) is not int or not (1 <= limit <= MAX_LIMIT)):
        raise GraphInputError(f"Limit must be 1-{MAX_LIMIT}")
    resolved_project = _resolve_project_filter(db, gen, project_filter, resolve_alias=resolve_alias)
    if resolved_project is not None and not include_unindexed:
        grant = check_project_grant(db, resolved_project, grantee=grantee, scope="read", generation=gen)
        if not grant["allowed"]:
            return []
    if rel_list is not None and not rel_list:
        return []
    sql_limit = None if exclude_obsolete_twins else limit
    rows = _single_hop_rows(
        db,
        rev,
        gen,
        rel_list=rel_list,
        direction=safe_dir,
        project_filter=resolved_project,
        visited=None,
        limit=sql_limit,
        include_unindexed=include_unindexed,
        allow_cross_project=allow_cross_project,
        grantee=grantee,
        exclude_superseded=exclude_superseded,
    )
    items = [_row_to_edge_dict(row) for row in rows]
    if exclude_obsolete_twins and not include_unindexed:
        from .authority import is_unreviewed_obsolete_twin

        items = [
            item for item in items
            if not item["path"] or not is_unreviewed_obsolete_twin(db, item["revision_id"], item["path"], gen)
        ]
        if limit is not None:
            items = items[:limit]
    return items


def active_edges_between(
    db,
    rev_a: str,
    rev_b: str,
    g: int,
    *,
    relations=None,
    directed: bool = False,
) -> list[dict]:
    """Return all active edges connecting rev_a and rev_b at generation g."""
    if not valid_text(rev_a, 64) or not valid_text(rev_b, 64):
        raise GraphInputError("Invalid revision id")
    gen = _validate_generation(g)
    rel_list = _validate_relations(relations)
    if rel_list is not None and not rel_list:
        return []
    params: dict = {"a": rev_a, "b": rev_b, "g": gen}
    rel_clause = ""
    if rel_list is not None:
        placeholders = ", ".join(f":rel_{i}" for i in range(len(rel_list)))
        rel_clause = f" AND e.relation IN ({placeholders})"
        for i, rel in enumerate(rel_list):
            params[f"rel_{i}"] = rel
    pair_clause = (
        "e.subject = :a AND e.target = :b"
        if directed
        else "((e.subject = :a AND e.target = :b) OR (e.subject = :b AND e.target = :a))"
    )
    sql = (
        f"SELECT e.id AS edge_id, e.subject, e.target, e.relation, e.basis, "
        f"e.reviewed, e.valid_from, e.revoked_g "
        f"FROM edges e WHERE {pair_clause} AND {active_edge_sql('e', ':g')}{rel_clause} "
        f"ORDER BY e.relation, e.valid_from, e.id"
    )
    return [
        {
            "edge_id": row["edge_id"],
            "relationship_id": row["edge_id"],
            "subject": row["subject"],
            "target": row["target"],
            "relation": row["relation"],
            "basis": row["basis"],
            "valid_from": row["valid_from"],
        }
        for row in db.execute(sql, params).fetchall()
    ]


def edge_neighbors(
    db,
    rev: str,
    g: int,
    *,
    relations=None,
    direction: str = "both",
    max_hops: int = 2,
    limit: int | None = None,
    project_filter: str | None = None,
    allow_cross_project: bool = False,
    grantee: str | None = None,
    exclude_superseded: bool = False,
    exclude_obsolete_twins: bool = False,
    resolve_alias: bool = True,
) -> list[dict]:
    """Traverse active edges from rev at generation g within explicit hop and result bounds.

    Active-edge bounds, relation filters, indexed membership, visited exclusion, and
    project_filter are enforced in SQL before ORDER BY, LIMIT, or hop expansion.
    """
    if not valid_text(rev, 64):
        raise GraphInputError("Invalid revision id")
    gen = _validate_generation(g)
    rel_list = _validate_relations(relations)
    safe_dir = _validate_direction(direction)
    if type(max_hops) is not int or not (1 <= max_hops <= MAX_HOPS):
        raise GraphInputError(f"max_hops must be 1-{MAX_HOPS}")
    if limit is not None and (type(limit) is not int or not (1 <= limit <= MAX_LIMIT)):
        raise GraphInputError(f"Limit must be 1-{MAX_LIMIT}")
    resolved_project = _resolve_project_filter(db, gen, project_filter, resolve_alias=resolve_alias)
    if resolved_project is not None:
        grant = check_project_grant(db, resolved_project, grantee=grantee, scope="read", generation=gen)
        if not grant["allowed"]:
            return []
    if rel_list is not None and not rel_list:
        return []

    is_twin_fn = None
    if exclude_obsolete_twins:
        from .authority import is_unreviewed_obsolete_twin as is_twin_fn

    visited: set[str] = {rev}
    frontier: list[str] = [rev]
    results: list[dict] = []
    emitted: set[tuple[str, str, str]] = set()

    for hop in range(1, max_hops + 1):
        if not frontier or (limit is not None and len(results) >= limit):
            break
        queued: set[str] = set()
        upcoming: list[str] = []
        for current_rev in sorted(frontier):
            if limit is not None and len(results) >= limit:
                break
            remaining = None if (limit is None or exclude_obsolete_twins) else (limit - len(results))
            rows = _single_hop_rows(
                db,
                current_rev,
                gen,
                rel_list=rel_list,
                direction=safe_dir,
                project_filter=resolved_project,
                visited=visited,
                limit=remaining,
                include_unindexed=False,
                allow_cross_project=allow_cross_project,
                grantee=grantee,
                exclude_superseded=exclude_superseded,
            )
            for row in rows:
                other_rev = row["rev"]
                if is_twin_fn is not None and row["path"] and is_twin_fn(db, other_rev, row["path"], gen):
                    continue
                key = (other_rev, row["relation"], row["direction"])
                if key in emitted:
                    continue
                emitted.add(key)
                results.append(_row_to_edge_dict(row, hop=hop))
                if other_rev not in queued:
                    queued.add(other_rev)
                    upcoming.append(other_rev)
                if limit is not None and len(results) >= limit:
                    break
        visited.update(queued)
        frontier = upcoming

    return results


def safe_neighbors(
    db,
    rev: str,
    g: int,
    *,
    relations=None,
    direction: str = "both",
    max_hops: int = 2,
    limit: int | None = None,
    project_filter: str | None = None,
    allow_cross_project: bool = False,
    grantee: str | None = None,
) -> dict:
    """Return non-superseded, non-obsolete-twin neighbors while counting withheld obsolete ones."""
    safe = edge_neighbors(
        db,
        rev,
        g,
        relations=relations,
        direction=direction,
        max_hops=max_hops,
        limit=limit,
        project_filter=project_filter,
        allow_cross_project=allow_cross_project,
        grantee=grantee,
        exclude_superseded=True,
        exclude_obsolete_twins=True,
    )
    all_edges = edge_neighbors(
        db,
        rev,
        g,
        relations=relations,
        direction=direction,
        max_hops=max_hops,
        limit=None,
        project_filter=project_filter,
        allow_cross_project=allow_cross_project,
        grantee=grantee,
        exclude_superseded=False,
        exclude_obsolete_twins=False,
    )
    safe_revs = {item["revision_id"] for item in safe}
    withheld = [item for item in all_edges if item["revision_id"] not in safe_revs]
    return {"neighbors": safe, "withheld_obsolete": withheld}
