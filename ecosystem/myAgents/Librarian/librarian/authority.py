"""Authority, role assignment, and supersession helpers."""
import getpass

from .common import require, uid, utc, valid_text
from .graph import active_edge_sql, edge_neighbors
from .store import advance, current, transaction
from .scope import (ROLE_FOLDERS, _ROLE_FOLDERS_SQL, project_key, project_key_sql as _project_key,
                    project_roots_at)

ROLES = {"unknown", "draft", "implementation", "test_source", "proposal", "approved", "superseded",
         "requires_review"}
FOLDERS = {"drafts": "draft", "src": "implementation", "tests": "test_source", "specs": "proposal"}

def _live(alias, g="m.g"):
    """SQL for a reviewed link that is recorded and not revoked at a generation."""
    return active_edge_sql(alias, g)


_PATH_OF_OLD = "(SELECT was.path FROM members was WHERE was.rev=old.rev AND was.g<=m.g ORDER BY was.g DESC LIMIT 1)"

# Revisions that reviewed links say replace this one. A link also covers this revision when it
# was recorded against identical bytes, in the same project, in a document that has since gone, which
# is what moving the obsolete file looks like. Identical bytes elsewhere prove nothing.
# Callers substitute :rev and :g for m.rev and m.g, so no alias here may end in "m".
def _replacement_sql(*, components=True):
    return f"""
  WITH RECURSIVE anc(rev, since) AS (
    SELECT e.subject, e.valid_from FROM edges e
    WHERE e.relation='supersedes' AND {_live('e')} AND e.target IN (
      SELECT m.rev UNION ALL
      SELECT old.rev FROM revisions cur JOIN revisions old ON old.sha256=cur.sha256 AND old.doc!=cur.doc
      WHERE cur.rev=m.rev AND NOT EXISTS (
        SELECT 1 FROM visible_members gone WHERE gone.doc=old.doc AND gone.g=m.g)
        AND {_project_key(_PATH_OF_OLD, components=components)} = {_project_key("m.path", components=components)})
    UNION
    SELECT e.subject, e.valid_from FROM edges e JOIN anc ON e.target=anc.rev
    WHERE e.relation='supersedes' AND {_live('e')}
  )"""


_REPLACEMENTS = _replacement_sql()

# A replacement that was replaced in turn does not speak for the link's health.
_TERMINAL = f"""NOT EXISTS (SELECT 1 FROM edges later WHERE later.target=anc.rev
  AND later.relation='supersedes' AND {_live('later')})"""

# Superseded stays superseded whatever happens to the replacement's file, and no review revives it.
# The ways back are explicit: revoke the link, or reactivate once the replacement is gone.
def _superseded_sql(replacements):
    return f"""(EXISTS ({replacements} SELECT 1 FROM anc)
  AND NOT EXISTS (SELECT 1 FROM reactivations ra WHERE ra.rev=m.rev AND ra.g<=m.g
    AND ra.g > ({replacements} SELECT max(since) FROM anc)))"""


SUPERSEDED_SQL = _superseded_sql(_REPLACEMENTS)
_LEGACY_SUPERSEDED_SQL = _superseded_sql(_replacement_sql(components=False))

# A later revision of a file that was replaced is neither current nor obsolete until someone reads it.
LINEAGE_SQL = f"""(EXISTS (SELECT 1 FROM revisions cur JOIN revisions prior
      ON prior.doc=cur.doc AND prior.ordinal<cur.ordinal JOIN edges e ON e.target=prior.rev
    WHERE cur.rev=m.rev AND e.relation='supersedes' AND {_live('e')})
  AND NOT EXISTS (SELECT 1 FROM assertions a WHERE a.rev=m.rev AND a.valid_from<=m.g
    AND (a.valid_to IS NULL OR a.valid_to>m.g))
  AND NOT EXISTS (SELECT 1 FROM reactivations ra WHERE ra.rev=m.rev AND ra.g<=m.g))"""

LINK_BROKEN = ("replacement_missing", "replacement_unreadable")

_REMAINDER_SQL = f"""coalesce(
  (SELECT substr(m.path, length(pr.path)+2)
   FROM project_roots pr
   WHERE pr.g<=m.g AND substr(m.path, 1, length(pr.path)+1)=pr.path || '/'
   ORDER BY length(pr.path) DESC LIMIT 1),
  CASE WHEN instr(m.path, '/')>0
        AND substr(m.path, 1, instr(m.path, '/')-1) NOT IN ({_ROLE_FOLDERS_SQL})
       THEN substr(m.path, instr(m.path, '/')+1)
       ELSE m.path END
)"""

_DEFAULT_ROLE_SQL = f"""CASE WHEN instr({_REMAINDER_SQL}, '/')=0 THEN 'unknown'
  ELSE CASE substr({_REMAINDER_SQL}, 1, instr({_REMAINDER_SQL}, '/')-1)
    WHEN 'drafts' THEN 'draft'
    WHEN 'src' THEN 'implementation'
    WHEN 'tests' THEN 'test_source'
    WHEN 'specs' THEN 'proposal'
    ELSE 'unknown'
  END
END"""

ROLE_SQL = f"""CASE WHEN {SUPERSEDED_SQL} THEN 'superseded'
  WHEN {LINEAGE_SQL} THEN 'requires_review'
  ELSE coalesce(
    (SELECT a.role FROM assertions a WHERE a.rev=m.rev AND a.valid_from<=m.g
      AND (a.valid_to IS NULL OR a.valid_to>m.g) ORDER BY a.valid_from DESC LIMIT 1),
    {_DEFAULT_ROLE_SQL}
  )
END"""


def default_role(path: str, roots=()) -> str:
    """Return the default role for path given optional reviewed project roots."""
    root_paths = [(r[0] if isinstance(r, (tuple, list)) else r) for r in (roots or ())]
    matches = [prefix for prefix in root_paths if path.startswith(prefix + "/")]
    if matches:
        longest = max(matches, key=len)
        rem = path[len(longest) + 1:]
    elif "/" in path:
        first, rest = path.split("/", 1)
        rem = rest if first not in ROLE_FOLDERS else path
    else:
        rem = path
    if "/" not in rem:
        return "unknown"
    return FOLDERS.get(rem.split("/", 1)[0], "unknown")


def _bound(sql):
    """Point a per-member SQL fragment at one revision (:rev) and generation (:g)."""
    return (sql.replace("m.rev", ":rev").replace("m.g", ":g")
            .replace("m.path", "(SELECT mine.path FROM visible_members mine "
                               "WHERE mine.g=:g AND mine.rev=:rev LIMIT 1)"))


def is_superseded(db, rev: str, g: int, *, legacy_schema=False) -> bool:
    """Return True if revision rev is superseded at or before generation g."""
    sql = _LEGACY_SUPERSEDED_SQL if legacy_schema else SUPERSEDED_SQL
    return db.execute(f"SELECT 1 WHERE {_bound(sql)}", {"rev": rev, "g": g}).fetchone() is not None


def supersession(db, rev: str, g: int):
    """Describe the recorded replacements of rev at generation g, or None when there are none.

    status is one of: intact, relocation_candidate, replacement_changed, replacement_unreadable,
    replacement_missing. Only "intact" needs no review. Identical bytes under another name are a
    candidate for a move, never proof of one.
    """
    rows = db.execute(
        _bound(f"{_REPLACEMENTS} SELECT DISTINCT sr.rev, sr.doc, sr.sha256 FROM anc "
               f"JOIN revisions sr ON sr.rev=anc.rev WHERE {_TERMINAL}"),
        {"rev": rev, "g": g}).fetchall()
    if not rows:
        return None
    mine = db.execute("SELECT path FROM visible_members WHERE g=? AND rev=?", (g, rev)).fetchone()
    scope = project_key(db, mine["path"], g) if mine else ""
    order = ("intact", "relocation_candidate", "replacement_changed", "replacement_unreadable",
             "replacement_missing")
    states, replacements = [], []
    for row in rows:
        held = db.execute("""SELECT m.path,m.rev,m.status,r.sha256 FROM visible_members m
          JOIN revisions r ON r.rev=m.rev WHERE m.g=? AND m.doc=?""", (g, row["doc"])).fetchone()
        entry = {"revision_id": row["rev"], "document_id": row["doc"]}
        twin = None
        for other in db.execute("""SELECT m.path,m.rev FROM revisions r JOIN visible_members m
          ON m.rev=r.rev AND m.g=? WHERE r.sha256=? AND r.doc!=? AND m.status='indexed'
          ORDER BY m.path""", (g, row["sha256"], row["doc"])):
            if project_key(db, other["path"], g) == scope:
                twin = other
                break
        if held and held["status"] == "indexed" and held["sha256"] == row["sha256"]:
            state = "intact"
        elif twin and not held:
            state = "relocation_candidate"
        elif held and held["status"] == "indexed":
            state = "replacement_changed"
        elif held:
            state = "replacement_unreadable"
        else:
            state = "replacement_missing"
        if state == "relocation_candidate":
            entry["candidate_path"] = twin["path"]
        elif held:
            entry["path"] = held["path"]
            entry["current_revision_id"] = held["rev"]
        states.append(state)
        replacements.append(entry)
    links = [row[0] for row in db.execute(f"""SELECT e.id FROM edges e WHERE e.target=:rev
      AND e.relation='supersedes' AND {_live('e', ':g')} ORDER BY e.valid_from""", {"rev": rev, "g": g})]
    result = {"status": min(states, key=order.index), "replacements": replacements[:5], "link_ids": links[:5]}
    if states.count("intact") > 1:
        result["competing"] = True
    return result


def possible_lineage(db, path: str, doc: str, g: int):
    """A different document that once sat at this path was replaced. Say so; never assume it is new."""
    row = db.execute(f"""SELECT m.doc,m.rev FROM members m JOIN edges e ON e.target=m.rev
      WHERE m.path=:path AND m.doc!=:doc AND m.g<=:g AND e.relation='supersedes' AND {_live('e', ':g')}
      LIMIT 1""", {"path": path, "doc": doc, "g": g}).fetchone()
    return {"document_id": row["doc"], "revision_id": row["rev"]} if row else None


def obsolete_twin(db, rev: str, path: str, g: int):
    """Return the path of a superseded revision with these exact bytes in the same project, if any.

    A copy keeps its own identity and authority. This only says what it is a copy of.
    """
    rows = db.execute(f"""SELECT DISTINCT old.rev FROM revisions cur
      JOIN revisions old ON old.sha256=cur.sha256 AND old.doc!=cur.doc
      JOIN edges e ON e.target=old.rev AND e.relation='supersedes' AND {_live('e', ':g')}
      WHERE cur.rev=:rev""", {"g": g, "rev": rev}).fetchall()
    mine, found = project_key(db, path, g), None
    for row in rows:
        if not is_superseded(db, row["rev"], g):
            continue
        was = db.execute(
            "SELECT path FROM members WHERE rev=? AND g<=? ORDER BY g DESC LIMIT 1",
            (row["rev"], g),
        ).fetchone()
        if not was:
            continue
        entry = {"path": was["path"], "revision_id": row["rev"],
                 "same_project": project_key(db, was["path"], g) == mine}
        if entry["same_project"]:
            return entry
        found = found or entry
    return found


def is_unreviewed_obsolete_twin(db, rev: str, path: str, g: int):
    """Return the same-project obsolete twin dict if rev is an unreviewed copy of a superseded revision.

    Matches context.py filtering: an unreviewed file (no active assertion in assertions at g) whose
    sha256 matches a superseded revision in the same project, and is not itself superseded.
    """
    if is_superseded(db, rev, g) or reviewed_role(db, rev, g) is not None:
        return None
    twin = obsolete_twin(db, rev, path, g)
    if twin and twin["same_project"]:
        return twin
    return None


def authority_assessment(db, rev: str, path: str, g: int, roots=None) -> dict:
    """Return unified authority assessment for a revision/path at generation g."""
    role = effective_role(db, rev, path, g, roots)
    reviewed = reviewed_role(db, rev, g)
    twin = obsolete_twin(db, rev, path, g)
    unreviewed_twin = bool(twin and twin["same_project"] and role != "superseded" and reviewed is None)
    return {
        "authority": role,
        "reviewed_role": reviewed,
        "content_matches_superseded_revision": twin,
        "requires_review": role == "requires_review" or unreviewed_twin,
        "unreviewed_obsolete_twin": unreviewed_twin,
    }


def reviewed_role(db, rev: str, g: int):
    row = db.execute("""SELECT role FROM assertions WHERE rev=? AND valid_from<=?
      AND (valid_to IS NULL OR valid_to>?) ORDER BY valid_from DESC LIMIT 1""", (rev, g, g)).fetchone()
    return row["role"] if row else None


def needs_lineage_review(db, rev: str, g: int) -> bool:
    return db.execute(f"SELECT 1 WHERE {_bound(LINEAGE_SQL)}", {"rev": rev, "g": g}).fetchone() is not None


def effective_role(db, rev: str, path: str, g: int, roots=None) -> str:
    """Return the effective role for revision/path at generation g."""
    if is_superseded(db, rev, g):
        return "superseded"
    if needs_lineage_review(db, rev, g):
        return "requires_review"
    approval = db.execute(
        """SELECT role FROM assertions WHERE rev=? AND valid_from<=?
           AND (valid_to IS NULL OR valid_to>?) ORDER BY valid_from DESC LIMIT 1""",
        (rev, g, g),
    ).fetchone()
    if approval:
        return approval["role"]
    if roots is None:
        roots = project_roots_at(db, g)
    return default_role(path, roots)


def reactivate(ws, document, revision, reason):
    """Bring a replaced revision back, only once its replacement is gone. Operator command only."""
    require(valid_text(reason, 2000), "INVALID", "Reactivation needs a reason")
    with ws.writer(), ws.database() as db, transaction(db, write=True):
        g = current(db)
        require(db.execute("SELECT 1 FROM visible_members WHERE g=? AND doc=? AND rev=? AND status='indexed'",
                           (g, document, revision)).fetchone(), "STALE", "Only a current revision can be reactivated")
        require(is_superseded(db, revision, g), "CONFLICT", "That revision is not superseded")
        link = supersession(db, revision, g)
        require(link and link["status"] == "replacement_missing", "CONFLICT",
                "Its replacement still exists. Revoke the link first.")
        g = advance(db, ws, "reactivate", copy=True)
        identifier = uid()
        db.execute("INSERT INTO reactivations VALUES(?,?,?,?,?,?,?)",
                   (identifier, document, revision, g, getpass.getuser(), reason, utc()))
        return {"reactivation_id": identifier, "generation": g}


def revoke_link(ws, identifier, reason):
    """Withdraw a recorded relationship. The record and its history stay. Operator command only."""
    require(valid_text(reason, 2000) and valid_text(identifier, 64), "INVALID", "Revoking a link needs a reason")
    with ws.writer(), ws.database() as db, transaction(db, write=True):
        require(db.execute("SELECT 1 FROM edges WHERE id=? AND revoked_g IS NULL", (identifier,)).fetchone(),
                "NOT_FOUND", "Unknown or already revoked relationship")
        g = advance(db, ws, "revoke-link", copy=True)
        db.execute("UPDATE edges SET revoked_g=?,revoked_by=?,revoke_reason=? WHERE id=?",
                   (g, getpass.getuser(), reason, identifier))
        return {"relationship_id": identifier, "generation": g}
