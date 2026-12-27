"""Revision-scoped project associations, isolation grants, and boundary operations."""
import getpass
import json
import re

from .common import Error, fingerprint, packed, require, uid, utc, valid_text
from .config import relative, workspace_name
from .store import (advance, current, current_policy_epoch, sync_active_chunks, transaction)

ROLE_FOLDERS = {"specs", "drafts", "src", "tests", "docs", "notes", "reports"}
GRANT_SCOPES = frozenset({"read", "reuse", "export", "history"})

_IDENT_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_GEN_EXPR_RE = re.compile(
    r"^(?:\?|:[A-Za-z_][A-Za-z0-9_]*|[A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)?|[0-9]+)$"
)


def _has_table(db, name: str) -> bool:
    return db.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)
    ).fetchone() is not None


def _validate_ident(expr: str) -> str:
    require(isinstance(expr, str) and _IDENT_RE.fullmatch(expr), "INVALID", "Invalid SQL identifier")
    return expr


def _validate_sql_expr(expr) -> str:
    if isinstance(expr, int) and not isinstance(expr, bool) and expr >= 0:
        return str(expr)
    require(isinstance(expr, str) and _GEN_EXPR_RE.fullmatch(expr), "INVALID", "Invalid SQL expression")
    return expr


def normalized(text):
    return " ".join(re.findall(r"[^\W_]+", text.casefold()))


def _covered_by_active_roots(db, g: int) -> set[str]:
    """Return folder prefixes covered by owned component_roots at generation g."""
    covered = set()
    if not _has_table(db, "component_roots"):
        return covered
    for row in db.execute(
        "SELECT path FROM component_roots WHERE ownership='owned' AND from_g<=? AND (to_g IS NULL OR to_g>?)",
        (g, g),
    ):
        covered.add(row[0])
    return covered


def _retired_projects_at(db, g: int) -> set[str]:
    """Return canonical names of projects retired at or before generation g."""
    if not _has_table(db, "projects"):
        return set()
    return {
        row[0] for row in db.execute(
            "SELECT canonical_name FROM projects WHERE status='retired' AND updated_g<=?", (g,)
        )
    }


def canonical_projects(db, g: int) -> set[str]:
    """Return the set of canonical project names visible at generation g."""
    retired = _retired_projects_at(db, g)
    covered = _covered_by_active_roots(db, g)
    whole_owned = "." in covered or "" in covered

    known = set()
    if _has_table(db, "projects"):
        for row in db.execute(
            "SELECT canonical_name, status, created_g, updated_g FROM projects WHERE created_g<=?", (g,)
        ):
            if row["status"] == "active" or row["updated_g"] > g:
                known.add(row["canonical_name"])

    if _has_table(db, "component_roots"):
        for row in db.execute(
            """SELECT DISTINCT p.canonical_name FROM component_roots cr
               JOIN projects p ON p.project_id=cr.project_id
               WHERE cr.from_g<=? AND (cr.to_g IS NULL OR cr.to_g>?)""",
            (g, g),
        ):
            if row[0] not in retired:
                known.add(row[0])

    for row in db.execute("""SELECT DISTINCT json_extract(payload,'$.project')
      FROM handoffs WHERE g<=? UNION SELECT DISTINCT json_extract(a.metadata,'$.project')
      FROM artifacts a JOIN jobs j ON j.id=a.job WHERE EXISTS (
        SELECT 1 FROM visible_members m WHERE m.rev=a.rev AND m.path=a.path
        AND m.g=? AND m.status='indexed')
        AND coalesce(json_extract(j.result,'$.generation'),j.base_g)<=?""", (g, g, g)):
        if row[0] and row[0] not in retired:
            known.add(row[0])

    if not whole_owned:
        for row in db.execute(
            "SELECT p.name FROM generation_files f JOIN manifest_projects p USING(file_g) WHERE f.g=?",
            (g,),
        ):
            name = row[0]
            if name in ROLE_FOLDERS or name in retired:
                continue
            if any(name == c or name.startswith(c + "/") for c in covered):
                continue
            known.add(name)

    for row in db.execute("SELECT project FROM project_roots WHERE g<=?", (g,)):
        if row[0] not in retired:
            known.add(row[0])
    return known


def aliases_at(db, g: int) -> list[tuple[str, str]]:
    """Return (alias, project) pairs that were in force at generation g."""
    return [(row[0], row[1]) for row in db.execute(
        """SELECT alias,project FROM project_alias_spans
           WHERE from_g<=? AND (to_g IS NULL OR to_g>?) ORDER BY alias""", (g, g))]


def project_index(db, g: int) -> dict:
    """Return the project/alias lookup index at generation g."""
    return projects(db, g)


def project_roots_at(db, g: int) -> list[tuple[str, str]]:
    """Return (path, project) pairs for reviewed roots at or before generation g, longest prefix first."""
    seen = {}
    if _has_table(db, "component_roots"):
        for row in db.execute(
            """SELECT cr.path, coalesce(p.canonical_name, cr.project_id)
               FROM component_roots cr LEFT JOIN projects p ON p.project_id=cr.project_id
               WHERE cr.ownership='owned' AND cr.from_g<=? AND (cr.to_g IS NULL OR cr.to_g>?)
               ORDER BY CASE WHEN cr.path IN ('.','') THEN -1 ELSE length(cr.path) END DESC, cr.path""",
            (g, g),
        ):
            seen.setdefault(row[0], row[1])
    for row in db.execute(
        "SELECT path, project FROM project_roots WHERE g<=? ORDER BY length(path) DESC, path", (g,)
    ):
        seen.setdefault(row[0], row[1])
    return sorted(
        seen.items(),
        key=lambda item: (-( -1 if item[0] in (".", "") else len(item[0])), item[0]),
    )


def project_memberships(db, g: int) -> dict:
    """Return revision/path project memberships at generation g, excluding forgotten targets."""
    canonical = canonical_projects(db, g)
    latest_g = current(db)
    memberships = {}

    def add(rev, path, project):
        if not (rev and path and project):
            return
        if is_forgotten(db, project_id=project, rev=rev):
            return
        memberships.setdefault((rev, path), set()).add(project)

    for row in db.execute(
        "SELECT rev, doc, path FROM visible_members WHERE g=? AND status='indexed'", (g,)
    ):
        rev, doc, path = row["rev"], row["doc"], row["path"]
        if is_forgotten(db, doc=doc, rev=rev):
            continue
        owner = project_key(db, path, g)
        if owner in canonical:
            add(rev, path, owner)
        if _has_table(db, "component_roots"):
            for cr in db.execute(
                """SELECT coalesce(p.canonical_name, cr.project_id) AS project, cr.path
                   FROM component_roots cr LEFT JOIN projects p ON p.project_id=cr.project_id
                   WHERE cr.ownership='shared' AND cr.from_g<=? AND (cr.to_g IS NULL OR cr.to_g>?)""",
                (g, g),
            ):
                if path == cr["path"] or path.startswith(cr["path"] + "/") or cr["path"] in (".", ""):
                    if not is_forgotten(db, project_id=cr["project"], doc=doc, rev=rev):
                        add(rev, path, cr["project"])

    for row in db.execute(
        """SELECT json_extract(h.payload,'$.project'),
                  json_extract(j.value,'$.revision_id'),
                  json_extract(j.value,'$.path')
           FROM handoffs h JOIN json_each(h.refs) j WHERE h.g<=?""",
        (g,),
    ):
        if row[2] and not project_key(db, row[2], g):
            add(row[1], row[2], row[0])

    for row in db.execute(
        """SELECT json_extract(a.metadata,'$.project'), a.rev, a.path
           FROM artifacts a JOIN jobs j ON j.id=a.job
           WHERE coalesce(json_extract(j.result,'$.generation'),j.base_g)<=?""",
        (g,),
    ):
        add(row[1], row[2], row[0])

    # Keep parameter referenced for clarity; latest_g checked inside is_forgotten.
    _ = latest_g
    return memberships


def path_in_project(path: str, project: str, roots) -> bool:
    """Return True if path falls under project's folder, any reviewed root for project, or workspace root."""
    if project is None:
        return True
    if any(proj == project and (root in (".", "") or path == root or path.startswith(root + "/"))
           for root, proj in roots):
        return True
    if path.startswith(project + "/"):
        return True
    if "/" not in path and not any(
        root not in (".", "") and (path == root or path.startswith(root + "/")) for root, _ in roots
    ):
        return True
    return False


def projects(db, generation):
    known = canonical_projects(db, generation)
    candidates = {}
    for name in sorted(known):
        key = normalized(name)
        if key:
            candidates.setdefault(key, set()).add(name)
    for alias, project in aliases_at(db, generation):
        if project in known:
            key = normalized(alias)
            if key:
                candidates.setdefault(key, set()).add(project)
    return {key: next(iter(targets)) for key, targets in candidates.items() if len(targets) == 1}


def explicit_project(db, g: int, project: str | None) -> str | None:
    if project is None:
        return None
    canonical = canonical_projects(db, g)
    norm = normalized(project)
    alias_targets = {
        target for alias, target in aliases_at(db, g)
        if target in canonical and normalized(alias) == norm
    } if norm else set()
    if project in canonical:
        require(not (alias_targets - {project}), "CONFLICT", "Project alias conflicts with canonical project")
        return project
    norm_canonical = {name for name in canonical if normalized(name) == norm} if norm else set()
    candidates = norm_canonical | alias_targets
    require(len(candidates) <= 1, "CONFLICT", "Ambiguous project or alias in this workspace")
    require(len(candidates) == 1, "INVALID", "Unknown project or alias in this workspace")
    return next(iter(candidates))


def ambiguous_names(db, g: int) -> dict:
    """Return normalized names that two or more projects or aliases share at generation g."""
    known = canonical_projects(db, g)
    candidates = {}
    for name in known:
        candidates.setdefault(normalized(name), set()).add(name)
    for alias, project in aliases_at(db, g):
        if project in known:
            candidates.setdefault(normalized(alias), set()).add(project)
    return {key: sorted(targets) for key, targets in candidates.items() if key and len(targets) > 1}


def match_projects(index: dict, task: str, canonical=(), shared=None) -> tuple[list[str], list[str]]:
    """Return (projects named in task, projects a shared spelling could mean).

    A project written exactly as it is named wins over any normalized reading, and the
    text it covers is not read again. So "alpha-beta" never also means "alpha_beta" or "beta".
    """
    remainder = task.casefold()
    matched, unclear = set(), set()
    spellings = {}
    for name in canonical:
        if name.casefold() != normalized(name):
            spellings.setdefault(name.casefold(), []).append(name)
    for spelling, names in sorted(spellings.items(), key=lambda item: (-len(item[0]), item[0])):
        pattern = r"(?<![\w-])(?<!\w\.)" + re.escape(spelling) + r"(?![\w-])(?!\.\w)"
        remainder, found = re.subn(pattern, " | ", remainder)
        if found:
            (matched if len(names) == 1 else unclear).update(names)
    tokens = re.findall(r"[^\W_]+|\|", remainder)
    entries = [(alias.split(), alias, [project]) for alias, project in index.items() if alias]
    entries.extend((key.split(), key, targets) for key, targets in (shared or {}).items())
    entries.sort(key=lambda item: (-len(item[0]), -len(item[1]), item[1]))
    used = [False] * len(tokens)
    for words, _, targets in entries:
        width = len(words)
        for i in range(len(tokens) - width + 1):
            if not any(used[i:i + width]) and tokens[i:i + width] == words:
                used[i:i + width] = [True] * width
                (matched if len(targets) == 1 else unclear).update(targets)
    return sorted(matched), sorted(unclear - matched)


def named_projects(index: dict, task: str, canonical=()) -> list[str]:
    return match_projects(index, task, canonical)[0]


_ROLE_FOLDERS_SQL = ",".join(f"'{folder}'" for folder in sorted(ROLE_FOLDERS))


def project_key_sql(path, *, components=True):
    """SQL for the project that owns a path: component_roots, else project_roots, else top folder."""
    component_owner = f"""
      (SELECT coalesce(p.canonical_name, cr.project_id)
       FROM component_roots cr LEFT JOIN projects p ON p.project_id=cr.project_id
       WHERE cr.ownership='owned' AND cr.from_g<=m.g AND (cr.to_g IS NULL OR cr.to_g>m.g)
         AND (cr.path IN ('.','') OR {path}=cr.path OR substr({path},1,length(cr.path)+1)=cr.path || '/')
       ORDER BY CASE WHEN cr.path IN ('.','') THEN -1 ELSE length(cr.path) END DESC, cr.path LIMIT 1),"""
    return f"""coalesce({component_owner if components else ''}
      (SELECT pr.project FROM project_roots pr WHERE pr.g<=m.g
        AND ({path}=pr.path OR substr({path},1,length(pr.path)+1)=pr.path || '/')
        ORDER BY length(pr.path) DESC LIMIT 1),
      CASE WHEN instr({path},'/')>0 AND substr({path},1,instr({path},'/')-1) NOT IN ({_ROLE_FOLDERS_SQL})
        THEN substr({path},1,instr({path},'/')-1) ELSE '' END)"""


def project_key(db, path: str, g: int) -> str:
    """The Python twin of project_key_sql."""
    if _has_table(db, "component_roots"):
        rows = db.execute(
            """SELECT cr.path, coalesce(p.canonical_name, cr.project_id) AS project
               FROM component_roots cr LEFT JOIN projects p ON p.project_id=cr.project_id
               WHERE cr.ownership='owned' AND cr.from_g<=? AND (cr.to_g IS NULL OR cr.to_g>?)
               ORDER BY CASE WHEN cr.path IN ('.','') THEN -1 ELSE length(cr.path) END DESC, cr.path""",
            (g, g),
        ).fetchall()
        for root, project in rows:
            if root in (".", "") or path == root or path.startswith(root + "/"):
                return project
    for root, project in db.execute(
        "SELECT path, project FROM project_roots WHERE g<=? ORDER BY length(path) DESC, path", (g,)
    ):
        if path == root or path.startswith(root + "/"):
            return project
    top = path.split("/", 1)[0]
    return top if "/" in path and top not in ROLE_FOLDERS else ""


def active_grant_sql(alias: str = "pg", g: str = ":latest_g", epoch: str = ":policy_epoch") -> str:
    """SQL predicate for an active project grant at current generation and policy epoch."""
    safe_alias = _validate_ident(alias)
    safe_g = _validate_sql_expr(g)
    safe_epoch = _validate_sql_expr(epoch)
    return (
        f"{safe_alias}.granted_g <= {safe_g} "
        f"AND ({safe_alias}.revoked_g IS NULL OR {safe_alias}.revoked_g > {safe_g}) "
        f"AND {safe_alias}.policy_epoch = {safe_epoch}"
    )


def _project_id_or_name_match(col_expr: str, name_expr: str) -> str:
    return (
        f"({col_expr}={name_expr} OR {col_expr} IN "
        f"(SELECT p_id.project_id FROM projects p_id WHERE p_id.canonical_name={name_expr}))"
    )


def _not_forgotten_sql(alias: str = "m", owner_expr: str | None = None, *, has_md_versions: bool = True) -> str:
    safe_alias = _validate_ident(alias)
    owner = owner_expr or project_key_sql(f"{safe_alias}.path")
    parts = [
        f"(fe.target_type='project' AND {_project_id_or_name_match('fe.target_id', owner)})",
        f"(fe.target_type='document' AND fe.target_id={safe_alias}.doc)",
        f"(fe.target_type='revision' AND fe.target_id={safe_alias}.rev)",
        f"(fe.target_type='path' AND fe.target_id={safe_alias}.path "
        f"AND (fe.project_id='' OR {_project_id_or_name_match('fe.project_id', owner)}))",
        f"(fe.target_type='content_key' "
        f"AND (fe.project_id='' OR {_project_id_or_name_match('fe.project_id', owner)}) "
        f"AND EXISTS (SELECT 1 FROM revisions r_fe WHERE r_fe.rev={safe_alias}.rev AND r_fe.sha256=fe.target_id))",
    ]
    if has_md_versions:
        parts.append(
            f"(fe.target_type='version' "
            f"AND EXISTS (SELECT 1 FROM md_versions mv_fe WHERE mv_fe.version_id=fe.target_id "
            f"AND mv_fe.source_rev={safe_alias}.rev "
            f"AND NOT EXISTS (SELECT 1 FROM md_versions mv_act "
            f"WHERE mv_act.source_rev={safe_alias}.rev AND mv_act.policy_state!='forgotten')))"
        )
    return f"NOT EXISTS (SELECT 1 FROM forget_events fe WHERE {' OR '.join(parts)})"


def grant_filter_sql(
    alias: str = "m",
    project_sql: str = ":project",
    latest_g_sql: str = ":latest_g",
    epoch_sql: str = ":policy_epoch",
    grantee_sql: str | None = None,
    scope: str = "read",
    allow_cross_project: bool = False,
) -> str:
    """SQL predicate enforcing current (project_id, grant_state, policy_epoch) and forget_events."""
    require(scope in GRANT_SCOPES, "INVALID", f"Invalid grant scope: {scope!r}")
    safe_alias = _validate_ident(alias)
    safe_project = _validate_sql_expr(project_sql)
    safe_latest = _validate_sql_expr(latest_g_sql)
    safe_epoch = _validate_sql_expr(epoch_sql)
    owner = project_key_sql(f"{safe_alias}.path")
    scope_match = (
        "pg.scope IN ('reuse','read')" if scope == "reuse" else f"pg.scope='{scope}'"
    )
    grant_pred = active_grant_sql("pg", safe_latest, safe_epoch)
    not_forgotten = _not_forgotten_sql(safe_alias, owner)

    if grantee_sql is not None:
        safe_grantee = _validate_sql_expr(grantee_sql)
        grantee_clause = (
            f"({safe_grantee} IS NULL OR EXISTS ("
            f"SELECT 1 FROM project_grants pg WHERE {_project_id_or_name_match('pg.project_id', owner)} "
            f"AND pg.grantee IN ({safe_grantee},'*') AND {scope_match} AND {grant_pred}))"
        )
    else:
        grantee_clause = "1=1"

    cross_clause = (
        f"OR ({owner}!='' AND {owner}!={safe_project} AND EXISTS ("
        f"SELECT 1 FROM project_grants pg WHERE {_project_id_or_name_match('pg.project_id', owner)} "
        f"AND (pg.grantee IN ({safe_project},'*') OR pg.grantee IN "
        f"(SELECT p_gr.project_id FROM projects p_gr WHERE p_gr.canonical_name={safe_project})) "
        f"AND pg.scope IN ('reuse','read') AND {grant_pred}))"
        if allow_cross_project
        else ""
    )

    shared_clause = (
        f"OR EXISTS (SELECT 1 FROM component_roots cr LEFT JOIN projects p ON p.project_id=cr.project_id "
        f"WHERE cr.ownership='shared' AND coalesce(p.canonical_name,cr.project_id)={safe_project} "
        f"AND cr.from_g<={safe_alias}.g AND (cr.to_g IS NULL OR cr.to_g>{safe_alias}.g) "
        f"AND (cr.path IN ('.','') OR {safe_alias}.path=cr.path "
        f"OR substr({safe_alias}.path,1,length(cr.path)+1)=cr.path || '/'))"
    )

    return (
        f"({not_forgotten} AND {grantee_clause} AND ({safe_project} IS NULL OR {owner}={safe_project} "
        f"{shared_clause} {cross_clause} "
        f"OR ({owner}='' AND EXISTS (SELECT 1 FROM handoffs h JOIN json_each(h.refs) j "
        f"WHERE h.g<={safe_alias}.g AND json_extract(h.payload,'$.project')={safe_project} "
        f"AND json_extract(j.value,'$.revision_id')={safe_alias}.rev "
        f"AND json_extract(j.value,'$.path')={safe_alias}.path)) "
        f"OR EXISTS (SELECT 1 FROM artifacts a JOIN jobs j ON j.id=a.job "
        f"WHERE a.rev={safe_alias}.rev AND a.path={safe_alias}.path "
        f"AND json_extract(a.metadata,'$.project')={safe_project} "
        f"AND coalesce(json_extract(j.result,'$.generation'),j.base_g)<={safe_alias}.g)))"
    )


def membership_sql(project_sql=":project"):
    """Files a project may see, enforcing current ownership, shared roots, and active forget events."""
    owner = project_key_sql("m.path")
    shared_clause = (
        f"OR EXISTS (SELECT 1 FROM component_roots cr LEFT JOIN projects p ON p.project_id=cr.project_id "
        f"WHERE cr.ownership='shared' AND coalesce(p.canonical_name,cr.project_id)={project_sql} "
        f"AND cr.from_g<=m.g AND (cr.to_g IS NULL OR cr.to_g>m.g) "
        f"AND (cr.path IN ('.','') OR m.path=cr.path OR substr(m.path,1,length(cr.path)+1)=cr.path || '/'))"
    )
    not_forgotten = _not_forgotten_sql("m", owner)
    return f"""({not_forgotten} AND ({project_sql} IS NULL OR {owner}={project_sql} {shared_clause}
        OR ({owner}='' AND
        EXISTS (SELECT 1 FROM handoffs h JOIN json_each(h.refs) j
          WHERE h.g<=m.g AND json_extract(h.payload,'$.project')={project_sql}
          AND json_extract(j.value,'$.revision_id')=m.rev
          AND json_extract(j.value,'$.path')=m.path))
        OR EXISTS (SELECT 1 FROM artifacts a JOIN jobs j ON j.id=a.job
          WHERE a.rev=m.rev AND a.path=m.path AND json_extract(a.metadata,'$.project')={project_sql}
          AND coalesce(json_extract(j.result,'$.generation'),j.base_g)<=m.g)))"""


def _project_aliases(db, project_ref: str) -> tuple[str, ...]:
    aliases = {project_ref}
    if project_ref and _has_table(db, "projects"):
        row = db.execute(
            "SELECT project_id, canonical_name FROM projects WHERE project_id=? OR canonical_name=?",
            (project_ref, project_ref),
        ).fetchone()
        if row:
            if row["project_id"]:
                aliases.add(row["project_id"])
            if row["canonical_name"]:
                aliases.add(row["canonical_name"])
    return tuple(sorted(aliases))


def is_forgotten(db, *, project_id: str | None = None, doc: str | None = None,
                 rev: str | None = None, path: str | None = None,
                 version: str | None = None, content_key: str | None = None) -> bool:
    """Return True if any active forget_event suppresses the given target."""
    if not _has_table(db, "forget_events"):
        return False
    checks = []
    params = []
    aliases = _project_aliases(db, project_id) if project_id else ()
    alias_ph = ",".join("?" for _ in aliases)
    if project_id:
        checks.append(f"(target_type='project' AND target_id IN ({alias_ph}))")
        params.extend(aliases)
    if doc:
        checks.append("(target_type='document' AND target_id=?)")
        params.append(doc)
    if rev:
        checks.append("(target_type='revision' AND target_id=?)")
        params.append(rev)
    if path:
        if aliases:
            checks.append(f"(target_type='path' AND target_id=? AND (project_id='' OR project_id IN ({alias_ph})))")
            params.extend([path, *aliases])
        else:
            checks.append("(target_type='path' AND target_id=?)")
            params.append(path)
    if version:
        checks.append("(target_type='version' AND target_id=?)")
        params.append(version)
    if content_key:
        if aliases:
            checks.append(f"(target_type='content_key' AND target_id=? AND (project_id='' OR project_id IN ({alias_ph})))")
            params.extend([content_key, *aliases])
            checks.append(f"(project_id IN ({alias_ph}) AND content_key=?)")
            params.extend([*aliases, content_key])
        else:
            checks.append("(target_type='content_key' AND target_id=?)")
            params.append(content_key)
            checks.append("(content_key=?)")
            params.append(content_key)
    if not checks:
        return False
    return db.execute(
        f"SELECT 1 FROM forget_events WHERE {' OR '.join(checks)} LIMIT 1", params
    ).fetchone() is not None


def _resolve_project_id(db, project_ref: str) -> str:
    if _has_table(db, "projects"):
        row = db.execute(
            "SELECT project_id FROM projects WHERE project_id=? OR canonical_name=?",
            (project_ref, project_ref),
        ).fetchone()
        if row:
            return row["project_id"]
    return project_ref


def check_project_grant(
    db,
    project_id: str,
    *,
    grantee: str | None = None,
    scope: str = "read",
    generation: int | None = None,
    allow_cross_project: bool = False,
    caller_project: str | None = None,
) -> dict:
    """Evaluate (project_id, grant_state, policy_epoch) against current grants and forget_events.

    Historical generation queries NEVER restore a revoked grant or forgotten content because
    grant and policy_epoch evaluation always uses current(db) and current_policy_epoch(db).
    """
    require(scope in GRANT_SCOPES, "INVALID", f"Invalid grant scope: {scope!r}")
    _ = generation  # Historical generation never overrides current grant state.
    latest_g = current(db)
    epoch = current_policy_epoch(db)
    resolved_id = _resolve_project_id(db, project_id)

    if is_forgotten(db, project_id=resolved_id) or is_forgotten(db, project_id=project_id):
        return {
            "allowed": False, "project_id": resolved_id, "grantee": grantee,
            "scope": scope, "policy_epoch": epoch, "current_g": latest_g,
            "reason": "project_forgotten", "grant_id": None,
        }

    def _lookup_grant(target_grantee: str, allowed_scopes: tuple[str, ...]):
        if not _has_table(db, "project_grants"):
            return None, "grants_table_unavailable"
        placeholders = ",".join("?" for _ in allowed_scopes)
        rows = db.execute(
            f"""SELECT * FROM project_grants
                WHERE project_id IN (?,?) AND grantee=? AND scope IN ({placeholders})
                ORDER BY granted_g DESC, rowid DESC""",
            (resolved_id, project_id, target_grantee, *allowed_scopes),
        ).fetchall()
        if not rows:
            return None, "missing_project_grant"
        for row in rows:
            if row["granted_g"] <= latest_g and (row["revoked_g"] is None or row["revoked_g"] > latest_g):
                if row["policy_epoch"] == epoch:
                    return row["grant_id"], "granted"
        if any(row["revoked_g"] is not None and row["revoked_g"] <= latest_g for row in rows):
            return None, "grant_revoked"
        if any(row["policy_epoch"] != epoch for row in rows):
            return None, "policy_epoch_mismatch"
        return None, "grant_inactive"

    if caller_project is not None:
        caller_id = _resolve_project_id(db, caller_project)
        if caller_id != resolved_id and caller_project != project_id:
            if not allow_cross_project:
                return {
                    "allowed": False, "project_id": resolved_id, "grantee": caller_project,
                    "scope": scope, "policy_epoch": epoch, "current_g": latest_g,
                    "reason": "cross_project_opt_in_required", "grant_id": None,
                }
            allowed_scopes = ("reuse",) if scope == "reuse" else (scope,)
            grant_id, reason = _lookup_grant(caller_project, allowed_scopes)
            if grant_id is None and caller_id != caller_project:
                grant_id, reason = _lookup_grant(caller_id, allowed_scopes)
            return {
                "allowed": grant_id is not None, "project_id": resolved_id, "grantee": caller_project,
                "scope": scope, "policy_epoch": epoch, "current_g": latest_g,
                "reason": reason if grant_id is not None else (
                    reason if reason != "missing_project_grant" else "cross_project_denied"
                ),
                "grant_id": grant_id,
            }

    if grantee is not None:
        allowed_scopes = ("reuse",) if scope == "reuse" else (scope,)
        grant_id, reason = _lookup_grant(grantee, allowed_scopes)
        return {
            "allowed": grant_id is not None, "project_id": resolved_id, "grantee": grantee,
            "scope": scope, "policy_epoch": epoch, "current_g": latest_g,
            "reason": reason, "grant_id": grant_id,
        }

    return {
        "allowed": True, "project_id": resolved_id, "grantee": None,
        "scope": scope, "policy_epoch": epoch, "current_g": latest_g,
        "reason": "project_owner", "grant_id": None,
    }


def _has_any_grants(db) -> bool:
    return (
        _has_table(db, "project_grants")
        and db.execute("SELECT 1 FROM project_grants LIMIT 1").fetchone() is not None
    )


def has_active_grant(
    db,
    project_id: str,
    *,
    grantee: str = "default",
    scope: str = "read",
    allow_owner_fallback: bool = False,
) -> bool:
    """Canonical grant predicate delegating to check_project_grant.

    Fails closed whenever project_grants has rows (or when allow_owner_fallback is False).
    """
    if not project_id:
        return True
    require(scope in GRANT_SCOPES, "INVALID", f"Invalid grant scope: {scope!r}")
    if not _has_table(db, "project_grants"):
        return allow_owner_fallback
    if allow_owner_fallback and not _has_any_grants(db):
        resolved_id = _resolve_project_id(db, project_id)
        return not (is_forgotten(db, project_id=resolved_id) or is_forgotten(db, project_id=project_id))
    return check_project_grant(db, project_id, grantee=grantee, scope=scope)["allowed"]


def require_project_grant(
    db,
    project_id: str,
    *,
    grantee: str = "default",
    scope: str = "read",
    allow_owner_fallback: bool = False,
) -> dict:
    """Canonical grant gate enforcing grantee, scope, policy_epoch, and forget_events."""
    require(scope in GRANT_SCOPES, "INVALID", f"Invalid grant scope: {scope!r}")
    if not _has_table(db, "project_grants"):
        if allow_owner_fallback:
            return {
                "allowed": True, "project_id": _resolve_project_id(db, project_id),
                "grantee": grantee, "scope": scope, "policy_epoch": current_policy_epoch(db),
                "current_g": current(db), "reason": "grants_table_unavailable", "grant_id": None,
            }
        raise Error("DENIED", "Project grants are unavailable")
    if allow_owner_fallback and not _has_any_grants(db):
        resolved_id = _resolve_project_id(db, project_id)
        require(
            not (is_forgotten(db, project_id=resolved_id) or is_forgotten(db, project_id=project_id)),
            "DENIED",
            "Project was forgotten by privacy policy",
        )
        return {
            "allowed": True, "project_id": resolved_id, "grantee": grantee,
            "scope": scope, "policy_epoch": current_policy_epoch(db),
            "current_g": current(db), "reason": "legacy_no_grants", "grant_id": None,
        }
    result = check_project_grant(db, project_id, grantee=grantee, scope=scope)
    if not result["allowed"]:
        raise Error("DENIED", f"Access denied by current project grant ({result['reason']})")
    return result


def is_cross_project_allowed(
    db,
    source_project: str,
    target_project: str,
    *,
    scope: str = "reuse",
    allow_cross_project: bool = False,
) -> bool:
    """Return True only when cross-project reuse is explicitly opted-in and granted at current(db)."""
    if not source_project or not target_project:
        return False
    if _resolve_project_id(db, source_project) == _resolve_project_id(db, target_project):
        return not is_forgotten(db, project_id=_resolve_project_id(db, source_project))
    return check_project_grant(
        db,
        source_project,
        scope=scope,
        allow_cross_project=allow_cross_project,
        caller_project=target_project,
    )["allowed"]


def cross_project_reuse_label(source_project: str | None, target_project: str | None, authority: str) -> dict:
    """Label cross-project reuse candidates without inheriting source approvals."""
    if source_project and target_project and source_project != target_project:
        safe_auth = "proposal" if authority == "approved" else authority
        return {
            "ownership": "cross_project_candidate",
            "authority": safe_auth,
            "inherited_approval": False,
        }
    return {"ownership": "owned", "authority": authority, "inherited_approval": False}


def grant_project(
    ws,
    project_id: str,
    grantee: str,
    *,
    scope: str = "read",
    reason: str = "Operator grant",
    actor: str | None = None,
) -> dict:
    """Grant a grantee/project explicit access to project_id bound to current policy epoch."""
    require(scope in GRANT_SCOPES, "INVALID", f"Invalid grant scope: {scope!r}")
    require(valid_text(project_id, 128) and valid_text(grantee, 128) and valid_text(reason, 2000),
            "INVALID", "Invalid project grant parameters")
    with ws.writer(), ws.database() as db, transaction(db, write=True):
        require(_has_table(db, "project_grants"), "UNAVAILABLE", "Project grants require schema 8+")
        resolved_id = _resolve_project_id(db, project_id)
        if _has_table(db, "projects"):
            proj = db.execute("SELECT status FROM projects WHERE project_id=?", (resolved_id,)).fetchone()
            if not proj:
                base_g = current(db)
                require(project_id in canonical_projects(db, base_g), "NOT_FOUND", "Unknown project")
                ensure_project(db, resolved_id, canonical_name=project_id, generation=base_g)
            else:
                require(proj["status"] == "active", "CONFLICT", "Cannot grant access to a retired project")
        epoch = current_policy_epoch(db)
        g_now = current(db)
        existing = db.execute(
            """SELECT grant_id, granted_g FROM project_grants
               WHERE project_id=? AND grantee=? AND scope=? AND policy_epoch=?
                 AND granted_g<=? AND revoked_g IS NULL""",
            (resolved_id, grantee, scope, epoch, g_now),
        ).fetchone()
        if existing:
            return {
                "grant_id": existing["grant_id"], "project_id": resolved_id, "grantee": grantee,
                "scope": scope, "policy_epoch": epoch, "generation": existing["granted_g"],
            }
        g_new = advance(db, ws, "grant", copy=True)
        grant_id = uid()
        who = actor or getpass.getuser()
        db.execute(
            "INSERT INTO project_grants VALUES(?,?,?,?,?,?,NULL,?,?,?)",
            (grant_id, resolved_id, grantee, scope, epoch, g_new, reason, who, utc()),
        )
        db.execute("UPDATE packets SET expiry=0")
        return {
            "grant_id": grant_id, "project_id": resolved_id, "grantee": grantee,
            "scope": scope, "policy_epoch": epoch, "generation": g_new,
        }


def revoke_project_grant(ws, grant_id: str, *, reason: str = "Operator revoked grant") -> dict:
    """Revoke an active project grant so current and historical queries immediately lose access."""
    require(valid_text(grant_id, 64) and valid_text(reason, 2000), "INVALID", "Invalid grant revocation")
    with ws.writer(), ws.database() as db, transaction(db, write=True):
        require(_has_table(db, "project_grants"), "UNAVAILABLE", "Project grants require schema 8+")
        row = db.execute(
            "SELECT project_id, grantee, scope FROM project_grants WHERE grant_id=? AND revoked_g IS NULL",
            (grant_id,),
        ).fetchone()
        require(row, "NOT_FOUND", "Unknown or already revoked project grant")
        g_new = advance(db, ws, "revoke-grant", copy=True)
        db.execute("UPDATE project_grants SET revoked_g=? WHERE grant_id=?", (g_new, grant_id))
        db.execute("UPDATE packets SET expiry=0")
        return {
            "grant_id": grant_id, "project_id": row["project_id"], "grantee": row["grantee"],
            "scope": row["scope"], "revoked_g": g_new, "generation": g_new, "reason": reason,
        }


def list_project_grants(
    db, *, project_id: str | None = None, grantee: str | None = None, include_revoked: bool = False
) -> list[dict]:
    """List recorded project grants."""
    if not _has_table(db, "project_grants"):
        return []
    g_now = current(db)
    clauses, params = [], []
    if project_id is not None:
        resolved = _resolve_project_id(db, project_id)
        clauses.append("project_id IN (?,?)")
        params.extend([resolved, project_id])
    if grantee is not None:
        clauses.append("grantee=?")
        params.append(grantee)
    if not include_revoked:
        clauses.append("(revoked_g IS NULL OR revoked_g>?)")
        params.append(g_now)
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    return [dict(row) for row in db.execute(
        f"SELECT * FROM project_grants {where} ORDER BY granted_g, grant_id", params
    )]


def permitted(
    db,
    generation,
    project,
    revision,
    *,
    allow_cross_project: bool = False,
    grantee: str | None = None,
    scope: str = "read",
):
    """Return True if revision is visible to project/grantee at generation under current grants."""
    rows = db.execute(
        """SELECT m.path, m.doc, m.rev FROM visible_members m
           WHERE m.g=? AND m.rev=? AND m.status='indexed' ORDER BY m.path""",
        (generation, revision),
    ).fetchall()
    if not rows:
        return False
    if project is not None and is_forgotten(db, project_id=project):
        return False
    shared_roots = []
    if project is not None and _has_table(db, "component_roots"):
        shared_roots = [
            cr["path"] for cr in db.execute(
                """SELECT cr.path FROM component_roots cr LEFT JOIN projects p ON p.project_id=cr.project_id
                   WHERE cr.ownership='shared' AND coalesce(p.canonical_name, cr.project_id)=?
                     AND cr.from_g<=? AND (cr.to_g IS NULL OR cr.to_g>?)""",
                (project, generation, generation),
            )
        ]

    def _row_ok(row) -> bool:
        owner = project_key(db, row["path"], generation)
        if is_forgotten(db, project_id=owner or None, doc=row["doc"], rev=row["rev"], path=row["path"]):
            return False
        if project is None:
            if grantee is not None:
                return bool(owner and check_project_grant(
                    db, owner, grantee=grantee, scope=scope, generation=generation
                )["allowed"])
            return True
        if grantee is not None:
            in_shared = owner != project and any(
                cr_path in (".", "") or row["path"] == cr_path or row["path"].startswith(cr_path + "/")
                for cr_path in shared_roots
            )
            target_for_grantee = project if in_shared else (owner or project)
            if not check_project_grant(
                db, target_for_grantee, grantee=grantee, scope=scope, generation=generation
            )["allowed"]:
                return False
        if owner == project:
            return True
        for cr_path in shared_roots:
            if cr_path in (".", "") or row["path"] == cr_path or row["path"].startswith(cr_path + "/"):
                return True
        if owner == "":
            return db.execute(
                f"""SELECT 1 FROM visible_members m WHERE m.g=:g AND m.rev=:rev AND m.path=:path
                    AND m.status='indexed' AND {membership_sql()}""",
                {"g": generation, "rev": revision, "path": row["path"], "project": project},
            ).fetchone() is not None
        return is_cross_project_allowed(
            db, owner, project, scope="reuse", allow_cross_project=allow_cross_project
        )

    return any(_row_ok(row) for row in rows)


def ensure_project(
    db,
    project_id: str,
    *,
    canonical_name: str | None = None,
    kind: str = "single",
    generation: int | None = None,
    metadata: dict | None = None,
) -> dict:
    """Create or reactivate a logical project row inside caller's write transaction."""
    require(_has_table(db, "projects"), "UNAVAILABLE", "Projects require schema 8+")
    require(kind in {"single", "component_group", "multi"}, "INVALID", f"Invalid project kind: {kind!r}")
    name = canonical_name or project_id
    g = generation if generation is not None else current(db)
    epoch = current_policy_epoch(db)
    meta_json = packed(metadata or {})
    existing = db.execute("SELECT * FROM projects WHERE project_id=?", (project_id,)).fetchone()
    if existing:
        db.execute(
            """UPDATE projects SET canonical_name=?, kind=?, status='active', updated_g=?,
               policy_epoch=?, metadata=? WHERE project_id=?""",
            (name, kind, g, epoch, meta_json, project_id),
        )
    else:
        conflict = db.execute("SELECT project_id FROM projects WHERE canonical_name=?", (name,)).fetchone()
        if conflict:
            raise Error("CONFLICT", f"Project canonical name '{name}' already belongs to {conflict['project_id']}")
        db.execute(
            "INSERT INTO projects VALUES(?,?,?,'active',?,?,?,?)",
            (project_id, name, kind, g, g, epoch, meta_json),
        )
    return {"project_id": project_id, "canonical_name": name, "kind": kind, "status": "active", "updated_g": g}


def list_projects(db, g: int | None = None, *, include_retired: bool = False) -> list[dict]:
    if not _has_table(db, "projects"):
        return []
    gen = current(db) if g is None else g
    rows = db.execute("SELECT * FROM projects WHERE created_g<=? ORDER BY canonical_name", (gen,)).fetchall()
    result = []
    for row in rows:
        active_at = row["status"] == "active" or row["updated_g"] > gen
        if include_retired or active_at:
            item = dict(row)
            item["metadata"] = json.loads(item["metadata"]) if item["metadata"] else {}
            result.append(item)
    return result


def list_components(db, project_id: str | None = None, g: int | None = None) -> list[dict]:
    if not _has_table(db, "components"):
        return []
    gen = current(db) if g is None else g
    clauses = ["valid_from<=?", "(valid_to IS NULL OR valid_to>?)"]
    params = [gen, gen]
    if project_id is not None:
        clauses.append("project_id=?")
        params.append(_resolve_project_id(db, project_id))
    return [dict(row) for row in db.execute(
        f"SELECT * FROM components WHERE {' AND '.join(clauses)} ORDER BY root_path, name", params
    )]


def project_roots_detail(db, project_id: str | None = None, g: int | None = None) -> list[dict]:
    if not _has_table(db, "component_roots"):
        return []
    gen = current(db) if g is None else g
    clauses = ["from_g<=?", "(to_g IS NULL OR to_g>?)"]
    params = [gen, gen]
    if project_id is not None:
        clauses.append("project_id=?")
        params.append(_resolve_project_id(db, project_id))
    return [dict(row) for row in db.execute(
        f"SELECT * FROM component_roots WHERE {' AND '.join(clauses)} ORDER BY path, project_id", params
    )]


def _snapshot_boundaries(db) -> dict:
    return {
        "projects": [dict(r) for r in db.execute("SELECT * FROM projects ORDER BY project_id")],
        "components": [dict(r) for r in db.execute(
            "SELECT * FROM components WHERE valid_to IS NULL ORDER BY component_id"
        )],
        "component_roots": [dict(r) for r in db.execute(
            "SELECT * FROM component_roots WHERE to_g IS NULL ORDER BY id"
        )],
        "project_roots": [dict(r) for r in db.execute("SELECT * FROM project_roots ORDER BY path")],
    }


def _record_boundary_op(db, g_new: int, op: str, snapshot: dict) -> None:
    db.execute(
        "INSERT INTO requests VALUES(?,?,?,?)",
        ("boundary_op", f"{g_new:012d}", uid(), packed({"op": op, "g": g_new, "before": snapshot})),
    )


def _sync_intervals_and_chunks(db, g_new: int) -> bool:
    """Propagate project_id changes into active member_intervals and active_chunks at g_new."""
    db.execute("UPDATE packets SET expiry=0")
    reindexed = False
    if _has_table(db, "member_intervals") and db.execute("SELECT 1 FROM member_intervals LIMIT 1").fetchone():
        active_rows = db.execute(
            """SELECT interval_id, path, doc, rev, device, inode, mtime_ns, ctime_ns,
                      size, sha256, status, reason, parser, project_id
               FROM member_intervals WHERE to_g IS NULL"""
        ).fetchall()
        to_close, to_insert = [], []
        for row in active_rows:
            new_pid = project_key(db, row["path"], g_new)
            if new_pid != row["project_id"]:
                reindexed = True
                to_close.append((g_new, row["interval_id"]))
                to_insert.append((
                    row["path"], row["doc"], row["rev"], row["device"], row["inode"],
                    row["mtime_ns"], row["ctime_ns"], row["size"], row["sha256"],
                    row["status"], row["reason"], row["parser"], new_pid, g_new,
                ))
        if to_close:
            db.executemany("UPDATE member_intervals SET to_g=? WHERE interval_id=?", to_close)
            db.executemany(
                """INSERT INTO member_intervals
                   (path,doc,rev,device,inode,mtime_ns,ctime_ns,size,sha256,status,reason,parser,project_id,from_g,to_g)
                   VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,NULL)""",
                to_insert,
            )
    if _has_table(db, "active_chunks") and db.execute("SELECT 1 FROM active_chunks LIMIT 1").fetchone():
        sync_active_chunks(db, g_new, project_resolver=lambda p: project_key(db, p, g_new))
        reindexed = True
    return reindexed


def _normalize_root_path(path: str) -> str:
    if path in ("", "."):
        return "."
    relative(path)
    return path


def rebind_root(
    ws,
    path: str,
    new_project: str,
    *,
    reason: str = "Operator rebind",
    component_name: str | None = None,
) -> dict:
    """Reassign a root path to new_project with generation-interval history (no silent CONFLICT)."""
    norm_path = _normalize_root_path(path)
    workspace_name(new_project)
    require(valid_text(reason, 2000), "INVALID", "Rebind requires a reason")
    with ws.writer(), ws.database() as db, ws.source() as source, transaction(db, write=True):
        if norm_path != ".":
            try:
                with source.parent(norm_path + "/probe"):
                    pass
            except OSError as error:
                raise Error("DENIED", "Project root must be an accessible source directory") from error
        require(_has_table(db, "component_roots"), "UNAVAILABLE", "Rebind requires schema 8+")
        snapshot = _snapshot_boundaries(db)
        g_new = advance(db, ws, "rebind-root", copy=True)
        ensure_project(db, new_project, canonical_name=new_project, generation=g_new)
        db.execute(
            "UPDATE component_roots SET to_g=? WHERE path=? AND ownership='owned' AND to_g IS NULL",
            (g_new, norm_path),
        )
        db.execute(
            "UPDATE components SET valid_to=? WHERE root_path=? AND valid_to IS NULL",
            (g_new, norm_path),
        )
        comp_id = uid()
        comp_label = component_name or (new_project if norm_path == "." else norm_path.rsplit("/", 1)[-1])
        db.execute(
            "INSERT INTO components VALUES(?,?,?,?,?,?,?,NULL)",
            (comp_id, new_project, comp_label, norm_path, "component", packed({"reason": reason}), g_new),
        )
        db.execute(
            "INSERT INTO component_roots VALUES(?,?,?,?,'owned',?,NULL)",
            (uid(), new_project, comp_id, norm_path, g_new),
        )
        if norm_path != ".":
            db.execute("INSERT OR REPLACE INTO project_roots VALUES(?,?,?)", (norm_path, new_project, g_new))
        _record_boundary_op(db, g_new, "rebind", snapshot)
        reindexed = _sync_intervals_and_chunks(db, g_new)
        return {
            "project": new_project, "path": norm_path, "effective_generation": g_new,
            "generation": g_new, "reindex_required": reindexed, "reversible": True,
        }


def split_project(
    ws,
    source_project: str,
    partitions: dict[str, list[str]],
    *,
    reason: str = "Operator split",
    retire_source: bool = True,
) -> dict:
    """Split source_project into explicit child projects/paths while preserving history."""
    require(isinstance(partitions, dict) and len(partitions) >= 1, "INVALID", "Split requires target partitions")
    require(valid_text(reason, 2000), "INVALID", "Split requires a reason")
    seen_paths = set()
    normalized_parts = {}
    for target, paths in partitions.items():
        workspace_name(target)
        require(isinstance(paths, (list, tuple)) and paths, "INVALID", f"Partition {target} needs paths")
        norm_list = []
        for p in paths:
            np = _normalize_root_path(p)
            require(np not in seen_paths, "CONFLICT", f"Overlapping path in split: {np}")
            seen_paths.add(np)
            norm_list.append(np)
        normalized_parts[target] = norm_list

    with ws.writer(), ws.database() as db, transaction(db, write=True):
        require(_has_table(db, "component_roots"), "UNAVAILABLE", "Split requires schema 8+")
        src_id = _resolve_project_id(db, source_project)
        base_g = current(db)
        require(
            src_id in canonical_projects(db, base_g)
            or db.execute("SELECT 1 FROM projects WHERE project_id=?", (src_id,)).fetchone(),
            "NOT_FOUND",
            "Unknown source project",
        )
        snapshot = _snapshot_boundaries(db)
        g_new = advance(db, ws, "split-project", copy=True)
        db.execute(
            "UPDATE component_roots SET to_g=? WHERE project_id=? AND ownership='owned' AND to_g IS NULL",
            (g_new, src_id),
        )
        db.execute(
            "UPDATE components SET valid_to=? WHERE project_id=? AND valid_to IS NULL",
            (g_new, src_id),
        )
        db.execute("DELETE FROM project_roots WHERE project=?", (source_project,))
        if retire_source and src_id not in normalized_parts:
            db.execute(
                "UPDATE projects SET status='retired', updated_g=? WHERE project_id=?",
                (g_new, src_id),
            )
        for target, paths in normalized_parts.items():
            ensure_project(db, target, canonical_name=target, kind="single", generation=g_new,
                           metadata={"split_from": src_id, "reason": reason})
            for np in paths:
                comp_id = uid()
                db.execute(
                    "INSERT INTO components VALUES(?,?,?,?,?,?,?,NULL)",
                    (comp_id, target, np.rsplit("/", 1)[-1], np, "component",
                     packed({"split_from": src_id, "reason": reason}), g_new),
                )
                db.execute(
                    "INSERT INTO component_roots VALUES(?,?,?,?,'owned',?,NULL)",
                    (uid(), target, comp_id, np, g_new),
                )
                if np != ".":
                    db.execute("INSERT OR REPLACE INTO project_roots VALUES(?,?,?)", (np, target, g_new))
        _record_boundary_op(db, g_new, "split", snapshot)
        reindexed = _sync_intervals_and_chunks(db, g_new)
        return {
            "source_project": src_id, "projects": sorted(normalized_parts),
            "effective_generation": g_new, "generation": g_new,
            "reindex_required": reindexed, "reversible": True,
        }


def merge_projects(
    ws,
    source_projects: list[str],
    target_project: str,
    *,
    reason: str = "Operator merge",
    kind: str = "component_group",
) -> dict:
    """Merge multiple projects into one target logical project while preserving history."""
    require(isinstance(source_projects, (list, tuple)) and len(source_projects) >= 1,
            "INVALID", "Merge requires source projects")
    workspace_name(target_project)
    require(valid_text(reason, 2000), "INVALID", "Merge requires a reason")
    with ws.writer(), ws.database() as db, transaction(db, write=True):
        require(_has_table(db, "component_roots"), "UNAVAILABLE", "Merge requires schema 8+")
        base_g = current(db)
        canonical = canonical_projects(db, base_g)
        snapshot = _snapshot_boundaries(db)
        g_new = advance(db, ws, "merge-projects", copy=True)
        ensure_project(db, target_project, canonical_name=target_project, kind=kind, generation=g_new,
                       metadata={"merged_from": list(source_projects), "reason": reason})
        moved_paths = []
        for src in source_projects:
            src_id = _resolve_project_id(db, src)
            require(
                src in canonical or db.execute("SELECT 1 FROM projects WHERE project_id=?", (src_id,)).fetchone(),
                "NOT_FOUND",
                f"Unknown source project: {src}",
            )
            roots = [
                r["path"] for r in db.execute(
                    "SELECT path FROM component_roots WHERE project_id=? AND ownership='owned' AND to_g IS NULL",
                    (src_id,),
                )
            ]
            if not roots:
                roots = [r["path"] for r in db.execute("SELECT path FROM project_roots WHERE project=?", (src,))]
            if not roots and src not in ROLE_FOLDERS:
                roots = [src]
            db.execute(
                "UPDATE component_roots SET to_g=? WHERE project_id=? AND to_g IS NULL",
                (g_new, src_id),
            )
            db.execute(
                "UPDATE components SET valid_to=? WHERE project_id=? AND valid_to IS NULL",
                (g_new, src_id),
            )
            if src_id != target_project:
                db.execute(
                    "UPDATE projects SET status='retired', updated_g=? WHERE project_id=?",
                    (g_new, src_id),
                )
                db.execute("DELETE FROM project_roots WHERE project=?", (src,))
            for np in roots:
                comp_id = uid()
                db.execute(
                    "INSERT INTO components VALUES(?,?,?,?,?,?,?,NULL)",
                    (comp_id, target_project, np.rsplit("/", 1)[-1], np, "component",
                     packed({"merged_from": src_id, "reason": reason}), g_new),
                )
                db.execute(
                    "INSERT INTO component_roots VALUES(?,?,?,?,'owned',?,NULL)",
                    (uid(), target_project, comp_id, np, g_new),
                )
                if np != ".":
                    db.execute("INSERT OR REPLACE INTO project_roots VALUES(?,?,?)", (np, target_project, g_new))
                moved_paths.append(np)
        _record_boundary_op(db, g_new, "merge", snapshot)
        reindexed = _sync_intervals_and_chunks(db, g_new)
        return {
            "target_project": target_project, "merged_paths": sorted(set(moved_paths)),
            "effective_generation": g_new, "generation": g_new,
            "reindex_required": reindexed, "reversible": True,
        }


def share_root(ws, path: str, project_ids: list[str], *, reason: str = "Operator shared root") -> dict:
    """Explicitly grant shared-reference visibility of path to specific projects (never implicit)."""
    norm_path = _normalize_root_path(path)
    require(isinstance(project_ids, (list, tuple)) and project_ids, "INVALID", "Need project_ids to share with")
    require(valid_text(reason, 2000), "INVALID", "Sharing a root requires a reason")
    with ws.writer(), ws.database() as db, transaction(db, write=True):
        require(_has_table(db, "component_roots"), "UNAVAILABLE", "Shared roots require schema 8+")
        snapshot = _snapshot_boundaries(db)
        g_new = advance(db, ws, "share-root", copy=True)
        db.execute(
            "UPDATE component_roots SET to_g=? WHERE path=? AND ownership='shared' AND to_g IS NULL",
            (g_new, norm_path),
        )
        for proj in project_ids:
            workspace_name(proj)
            pid = _resolve_project_id(db, proj)
            ensure_project(db, pid, canonical_name=proj, generation=g_new)
            db.execute(
                "INSERT INTO component_roots VALUES(?,?,NULL,?,'shared',?,NULL)",
                (uid(), pid, norm_path, g_new),
            )
        _record_boundary_op(db, g_new, "share", snapshot)
        db.execute("UPDATE packets SET expiry=0")
        return {
            "path": norm_path, "shared_with": list(project_ids),
            "effective_generation": g_new, "generation": g_new,
            "reindex_required": False, "reversible": True,
        }


def undo_boundary_change(ws, *, reason: str = "Operator undo boundary change") -> dict:
    """Reverse the most recent boundary operation (rebind/split/merge/share) cleanly."""
    require(valid_text(reason, 2000), "INVALID", "Undo requires a reason")
    with ws.writer(), ws.database() as db, transaction(db, write=True):
        require(_has_table(db, "component_roots"), "UNAVAILABLE", "Undo requires schema 8+")
        undone_keys = {
            row[0] for row in db.execute("SELECT key FROM requests WHERE kind='boundary_op_undone'")
        }
        ops = db.execute(
            "SELECT key, result FROM requests WHERE kind='boundary_op' ORDER BY key DESC"
        ).fetchall()
        target = next((row for row in ops if row["key"] not in undone_keys), None)
        require(target, "NOT_FOUND", "No reversible boundary operation to undo")
        payload = json.loads(target["result"])
        before = payload["before"]
        g_undo = advance(db, ws, "undo-boundary", copy=True)

        db.execute("UPDATE component_roots SET to_g=? WHERE to_g IS NULL", (g_undo,))
        db.execute("UPDATE components SET valid_to=? WHERE valid_to IS NULL", (g_undo,))
        db.execute("DELETE FROM project_roots")

        active_ids = {p["project_id"] for p in before["projects"] if p["status"] == "active"}
        for proj in before["projects"]:
            existing = db.execute("SELECT 1 FROM projects WHERE project_id=?", (proj["project_id"],)).fetchone()
            if existing:
                db.execute(
                    "UPDATE projects SET status=?, updated_g=?, metadata=? WHERE project_id=?",
                    (proj["status"], g_undo, proj["metadata"], proj["project_id"]),
                )
        for p_row in db.execute("SELECT project_id FROM projects").fetchall():
            if p_row["project_id"] not in active_ids and p_row["project_id"] not in {
                p["project_id"] for p in before["projects"]
            }:
                db.execute(
                    "UPDATE projects SET status='retired', updated_g=? WHERE project_id=?",
                    (g_undo, p_row["project_id"]),
                )

        comp_id_map = {}
        for comp in before["components"]:
            new_cid = uid()
            comp_id_map[comp["component_id"]] = new_cid
            db.execute(
                "INSERT INTO components VALUES(?,?,?,?,?,?,?,NULL)",
                (new_cid, comp["project_id"], comp["name"], comp["root_path"],
                 comp["kind"], comp["evidence"], g_undo),
            )
        for cr in before["component_roots"]:
            mapped_cid = comp_id_map.get(cr["component_id"]) if cr["component_id"] else None
            db.execute(
                "INSERT INTO component_roots VALUES(?,?,?,?,?,?,NULL)",
                (uid(), cr["project_id"], mapped_cid, cr["path"], cr["ownership"], g_undo),
            )
        for pr in before["project_roots"]:
            db.execute(
                "INSERT OR REPLACE INTO project_roots VALUES(?,?,?)",
                (pr["path"], pr["project"], g_undo),
            )
        db.execute(
            "INSERT INTO requests VALUES('boundary_op_undone', ?, ?, ?)",
            (target["key"], uid(), packed({"undone_g": g_undo, "reason": reason})),
        )
        reindexed = _sync_intervals_and_chunks(db, g_undo)
        return {
            "undone_op": payload["op"], "undone_from_g": payload["g"],
            "effective_generation": g_undo, "generation": g_undo,
            "reindex_required": reindexed,
        }


def review_alias(ws, alias, project):
    require(isinstance(alias, str) and 0 < len(alias) <= 128 and normalized(alias),
            "INVALID", "Invalid project alias")
    alias_key = normalized(alias)
    with ws.writer(), ws.database() as db, transaction(db, write=True):
        generation = current(db)
        canonical = canonical_projects(db, generation)
        require(project in canonical, "NOT_FOUND", "Unknown canonical project")
        canonical_norms = {normalized(name) for name in canonical}
        require(alias_key not in canonical_norms, "CONFLICT", "Alias collides with a canonical project")
        existing = db.execute("SELECT project FROM project_aliases WHERE alias=?", (alias_key,)).fetchone()
        require(not existing or existing["project"] == project, "CONFLICT", "Alias already belongs to a project")
        if not existing:
            generation = advance(db, ws, "alias", copy=True)
            db.execute("INSERT INTO project_aliases VALUES(?,?,?)", (alias_key, project, generation))
            db.execute("INSERT INTO project_alias_spans VALUES(?,?,?,NULL)", (alias_key, project, generation))
        return {"alias": alias_key, "project": project, "generation": generation}


def remove_alias(ws, alias: str):
    """Remove a previously reviewed project alias."""
    require(isinstance(alias, str) and 0 < len(alias) <= 128 and normalized(alias),
            "INVALID", "Invalid project alias")
    alias_key = normalized(alias)
    with ws.writer(), ws.database() as db, transaction(db, write=True):
        generation = current(db)
        existing = db.execute(
            "SELECT alias, project FROM project_aliases WHERE alias=? AND g<=?",
            (alias_key, generation),
        ).fetchone()
        require(existing, "NOT_FOUND", "Unknown project alias")
        generation = advance(db, ws, "remove-alias", copy=True)
        db.execute("UPDATE project_alias_spans SET to_g=? WHERE alias=? AND to_g IS NULL",
                   (generation, alias_key))
        db.execute("DELETE FROM project_aliases WHERE alias=?", (alias_key,))
        return {"alias": alias_key, "project": existing["project"], "generation": generation}


def review_root(ws, path, project, *, rebind=False):
    if rebind:
        return rebind_root(ws, path, project)
    # "." names the whole workspace. Without it a folder with no project subfolders
    # could never be granted to the MCP host.
    if path != ".":
        relative(path)
    workspace_name(project)
    with ws.writer(), ws.database() as db, ws.source() as source, transaction(db, write=True):
        try:
            with source.parent("probe" if path == "." else path + "/probe"):
                pass
        except OSError as error:
            raise Error("DENIED", "Project root must be an accessible source directory") from error
        generation = current(db)
        alias_row = db.execute(
            "SELECT project FROM project_aliases WHERE alias=? AND g<=?",
            (normalized(project), generation),
        ).fetchone()
        require(not alias_row or alias_row["project"] == project, "CONFLICT",
                "Project name collides with an existing alias")
        known = db.execute("SELECT project FROM project_roots WHERE path=?", (path,)).fetchone()
        require(not known or known["project"] == project, "CONFLICT", "Project root is already assigned")
        if not known:
            generation = advance(db, ws, "project-root", copy=True)
            db.execute("INSERT INTO project_roots VALUES(?,?,?)", (path, project, generation))
            if _has_table(db, "projects") and _has_table(db, "component_roots"):
                ensure_project(db, project, canonical_name=project, generation=generation)
                comp_id = uid()
                db.execute(
                    "INSERT INTO components VALUES(?,?,?,?,?,?,?,NULL)",
                    (comp_id, project, path.rsplit("/", 1)[-1], path, "component", "{}", generation),
                )
                db.execute(
                    "INSERT INTO component_roots VALUES(?,?,?,?,'owned',?,NULL)",
                    (uid(), project, comp_id, path, generation),
                )
        return {"project": project, "path": path, "generation": generation}
