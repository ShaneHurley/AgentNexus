"""Deterministic, source-cited project context packets."""
import json
import re
import time

from . import graph, obligations, privacy
from .authority import is_superseded, is_unreviewed_obsolete_twin, needs_lineage_review
from .common import Error, digest, fingerprint, packed, require, uid, utc, valid_text
from .extract.text import snippet
from .meter import meter_for
from .search import hit_for, needs_retained_bytes, search, selected_generation, get, verify, TERMS
from .store import assert_reconciled, current_policy_epoch, transaction
from .tasks import CLOSED, events, heads
from .eligibility import decision_summary, next_slot_state
from .freshness import handoff_freshness, input_digest, inventory
from .scope import (ambiguous_names, canonical_projects, explicit_project, match_projects, normalized,
                    permitted, project_index, project_key, require_project_grant)

PARSER_VERSION = "0.3.2-1"
RENDERER_VERSION = "0.3.2-1"

RECIPES = {
    "reuse": ("prior_work", "outcome", "why", "reusable_part", "differences"),
    "continuation": ("next", "checkpoint", "decisions", "blockers", "changes"),
    "current_state": ("goals", "decisions", "implementation", "tests", "open_issues"),
    "onboard": ("purpose", "entry_points", "terms", "constraints"),
    "implement": ("requirements", "interfaces", "dependencies", "tests"),
    "debug": ("symptom", "failing_path", "changes", "prior_fixes"),
    "research": ("prior_findings", "sources", "disagreements", "open_questions"),
    "adversarial_review": ("claims", "counterevidence", "constraints", "tests"),
    "historical": ("snapshot", "decisions", "changes", "missing_history"),
}
STOP = set(("resume where did i leave off on what how many have we already tried the a an is "
            "show me about please context for from of to my can this work continue project "
            "compare approved approval test pass happened and with previously last stop").split())
# Words that ask to resume without saying which task.
GENERIC = set(("next should do am was were me now up pick carry going it that this be doing did "
               "got get back onto task thing things where status today again").split())
BREADTH_RECIPES = ("reuse", "onboard")
INVENTORY_RECIPES = ("current_state", "implement", "continuation", "debug", "reuse")
FIELDS = {
    "continuation": {"next": "next", "done": "checkpoint", "decision": "decisions", "blocker": "blockers"},
    "reuse": {"done": "outcome", "why": "why", "rejected": "differences"},
    "current_state": {"goal": "goals", "decision": "decisions", "blocker": "open_issues"},
    "onboard": {"goal": "purpose", "blocker": "constraints"},
    "debug": {"blocker": "symptom", "rejected": "prior_fixes"},
    "research": {"done": "prior_findings", "blocker": "open_questions"},
    "historical": {"decision": "decisions"},
}
NUMBERS = dict(zip("one two three four five six seven eight nine ten".split(), range(1, 11)))
CLAIM = re.compile(
    r"(?im)^([^\r\n.!?]{1,100}?)\s+proposes?\s+(\d+|one|two|three|four|five|six|seven|eight|nine|ten)\s+"
    r"([^\W_]+)"
)


def _has_table(db, name):
    return db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)).fetchone() is not None


def _check_project_access(db, project, latest, *, grantee: str = "default", scope: str = "read"):
    """Enforce active project_grants via canonical scope.require_project_grant."""
    _ = latest
    if not project or not _has_table(db, "project_grants"):
        return
    require_project_grant(
        db,
        project,
        grantee=grantee,
        scope=scope,
        allow_owner_fallback=True,
    )


def _is_forgotten(db, project, *, doc=None, rev=None, path=None, sha256=None):
    """True if an active forget_events record suppresses this document/revision/path/key."""
    if not _has_table(db, "forget_events"):
        return False
    targets = [(t, v) for t, v in (("doc", doc), ("document", doc), ("rev", rev), ("revision", rev),
                                   ("path", path), ("content_key", sha256)) if v]
    for target_type, target_id in targets:
        row = db.execute(
            """SELECT 1 FROM forget_events
               WHERE (project_id=? OR project_id='')
                 AND ((target_type=? AND target_id=?) OR (? IS NOT NULL AND content_key=?))
               LIMIT 1""",
            (project or "", target_type, target_id, sha256, sha256),
        ).fetchone()
        if row:
            return True
    return False


def _mutation_watermark(db):
    """Compact digest of mutable non-generation state that affects packet compilation."""
    parts = [
        db.execute("SELECT COUNT(*), MAX(sequence), MAX(g) FROM handoffs").fetchone(),
        db.execute("SELECT COUNT(*), MAX(rowid), MAX(g) FROM outcomes").fetchone(),
        db.execute(
            "SELECT COALESCE(GROUP_CONCAT(v, '|'), '') FROM ("
            "SELECT id || ':' || role || ':' || valid_from || ':' || COALESCE(valid_to, '') AS v "
            "FROM assertions ORDER BY id)"
        ).fetchone(),
    ]
    edge_cols = {r[1] for r in db.execute("PRAGMA table_info(edges)")}
    if "revoked_g" in edge_cols:
        parts.append(db.execute(
            "SELECT COALESCE(GROUP_CONCAT(v, '|'), '') FROM ("
            "SELECT id || ':' || relation || ':' || reviewed || ':' || COALESCE(valid_from, '') "
            "|| ':' || COALESCE(revoked_g, '') AS v FROM edges ORDER BY id)"
        ).fetchone())
    else:
        parts.append(db.execute("SELECT COUNT(*), MAX(rowid) FROM edges").fetchone())
    if _has_table(db, "task_events"):
        parts.append(db.execute(
            "SELECT COUNT(*), MAX(sequence), MAX(g), COALESCE(MAX(review), '') FROM task_events"
        ).fetchone())
    if _has_table(db, "obligations"):
        parts.append(db.execute(
            "SELECT COALESCE(GROUP_CONCAT(v, '|'), '') FROM ("
            "SELECT id || ':' || state || ':' || g AS v FROM obligations ORDER BY id)"
        ).fetchone())
    if _has_table(db, "resolution_events"):
        parts.append(db.execute("SELECT COUNT(*), MAX(g) FROM resolution_events").fetchone())
    if _has_table(db, "forget_events"):
        parts.append(db.execute("SELECT COUNT(*), MAX(rowid) FROM forget_events").fetchone())
    return fingerprint([[None if v is None else str(v) for v in row] for row in parts])


def packet_cache_key(*, workspace, project, generation, policy_hash, policy_epoch,
                     recipe, budget, meter, parser_version=PARSER_VERSION,
                     renderer_version=RENDERER_VERSION, is_current=None,
                     mutation_watermark=None):
    """Full cache key mandated by contracts.md §5.3."""
    return fingerprint([
        workspace, project, generation, policy_hash, policy_epoch,
        recipe, budget, meter, parser_version, renderer_version,
        is_current, mutation_watermark,
    ])


def verify_citation(db, ws, citation, generation=None, *, strict=False, grantee="default"):
    """Re-verify a citation against live/retained bytes, grants, forget_events, and digests (Q03)."""
    if not isinstance(citation, dict):
        if strict:
            raise Error("INVALID", "Citation must be an object")
        return {"status": "unavailable", "valid": False, "reason": "invalid_citation"}
    doc = citation.get("document_id")
    rev = citation.get("revision_id")
    chunk = citation.get("chunk_id")
    path = citation.get("path")
    claimed_sha = citation.get("sha256")
    claimed_qsha = citation.get("quote_sha256")
    if not (valid_text(doc or "", 64) and valid_text(rev or "", 64) and valid_text(path or "", 512)
            and (chunk is None or valid_text(chunk, 64))):
        if strict:
            raise Error("INVALID", "Citation handle is malformed")
        return {"status": "unavailable", "valid": False, "reason": "invalid_citation"}

    pinned, latest = selected_generation(db, generation)
    proj = project_key(db, path, pinned)
    try:
        _check_project_access(db, proj, latest, grantee=grantee)
    except Error:
        if strict:
            raise
        return {"status": "unavailable", "valid": False, "reason": "access_revoked"}
    if _is_forgotten(db, proj, doc=doc, rev=rev, path=path, sha256=claimed_sha):
        if strict:
            raise Error("DENIED", "Cited content has been forgotten")
        return {"status": "unavailable", "valid": False, "reason": "forgotten"}

    row = db.execute(
        f"""SELECT m.path,m.doc,m.rev,m.status,c.chunk,c.body,c.locator,c.sha256 AS chunk_hash,
                   r.sha256,r.blob,'' AS authority
            FROM visible_members m JOIN revisions r USING(rev) JOIN chunks c
              ON c.rev=m.rev AND c.parser=m.parser
            WHERE m.g=? AND m.doc=? AND m.rev=? AND m.status='indexed'
              AND (? IS NULL OR c.chunk=?)
            ORDER BY c.sequence LIMIT 1""",
        (pinned, doc, rev, chunk, chunk),
    ).fetchone()
    if not row:
        if strict:
            known = db.execute("SELECT 1 FROM revisions WHERE doc=? AND rev=?", (doc, rev)).fetchone()
            if pinned == latest and known:
                raise Error("STALE", "Cited evidence is outside the current generation or unavailable")
            raise Error("NOT_FOUND", "Cited evidence is missing")
        return {"status": "unavailable", "valid": False, "reason": "missing_or_unindexed"}

    historical = needs_retained_bytes(db, pinned, latest)
    with ws.source() as source:
        try:
            verify(ws, source, row, historical)
        except Error as error:
            if strict:
                if pinned == latest or error.code != "STALE":
                    raise
                raise Error("NOT_FOUND", "missing_history") from None
            status = "changed" if error.code == "STALE" else "unavailable"
            return {"status": status, "valid": False, "reason": str(error)}

    live = hit_for(row, pinned)
    if citation.get("trimmed") and isinstance(citation.get("quote"), str):
        expected_quote, expected_locator = snippet(live["quote"], live["locator"], limit=len(citation["quote"]))
    else:
        expected_quote, expected_locator = live["quote"], live["locator"]
    expected_qsha = digest(expected_quote.encode("utf-8"))

    mismatch = (
        row["path"] != path
        or (claimed_sha is not None and row["sha256"] != claimed_sha)
        or (claimed_qsha is not None and expected_qsha != claimed_qsha)
        # Returned packets carry the neutralized form of hostile lines; accept exactly that.
        or ("quote" in citation and citation["quote"] not in
            (expected_quote, privacy.neutralize_injection(expected_quote)))
        or ("locator" in citation and citation["locator"] != expected_locator)
    )
    if mismatch:
        if strict:
            raise Error("INTERNAL", "Citation integrity verification failed")
        return {
            "status": "changed",
            "valid": False,
            "reason": "citation_digest_mismatch",
            "expected_sha256": row["sha256"],
            "expected_quote_sha256": expected_qsha,
        }

    return {
        "status": "verified",
        "valid": True,
        "path": row["path"],
        "sha256": row["sha256"],
        "quote_sha256": expected_qsha,
        "quote": expected_quote,
        "locator": expected_locator,
    }


def subject(task):
    return list(dict.fromkeys([w for w in TERMS.findall(task.lower()) if w not in STOP]))[:20]


def handoff_score(data, terms):
    goal = normalized(data["goal"])
    substantive = set(terms) - set(normalized(data["project"]).split())
    references = normalized(" ".join(data["refs"]))
    return len(substantive & set(goal.split())), len(substantive & set(references.split()))


def matching_handoffs(db, generation, terms, project, recipe):
    """Task events for this request, best first. terms must already be free of project names.

    Only the event that speaks for a task carries anything into a packet. Notes never do, and
    older events are kept for the history views.
    """
    if recipe in ("history", "historical"):
        rows = events(db, generation)
    else:
        rows = list(heads(db, generation).values())
        if recipe == "continuation":
            rows = [entry for entry in rows if entry[0]["status"] not in CLOSED]
        rows.sort(key=lambda entry: entry[0]["sequence"], reverse=True)
    matches = []
    for row, data in rows:
        if project is not None and project != data["project"]:
            continue
        score = handoff_score(data, terms)
        substantive = set(terms) - set(normalized(data["project"]).split())
        if any(score) or recipe == "history" or (recipe == "continuation" and not substantive):
            matches.append((score, row, data))
    return [(row, data) for _, row, data in sorted(matches, key=lambda entry: entry[0], reverse=True)]


def task_key(row, data):
    return data["project"], row["task_id"]


def named_tasks(db, generation, task, project):
    """Tasks whose id is written out in the request, which is how one is picked from a list."""
    found = {}
    for key, (row, data) in heads(db, generation).items():
        if project is not None and key[0] != project:
            continue
        if re.search(r"(?<![\w-])" + re.escape(key[1]) + r"(?![\w-])", task, re.IGNORECASE):
            found[key] = (row, data)
    return found


_PROSE_PATH_RE = re.compile(r"(?<![\w./:@-])((?:[\w.-]+/)+[\w.-]*\w\.[A-Za-z0-9]{1,8})(?![\w/-])")
_SLOT_MARKERS = {
    "goals": re.compile(r"\bgoals?\b|\bobjectives?\b", re.I),
    "decisions": re.compile(r"\bdecisions?\b|\bdecided\b|\bgoverning\b", re.I),
    "changes": re.compile(r"\bchang(?:e|es|ed)\b", re.I),
    "blockers": re.compile(r"\bblock(?:er|ers|ed)\b", re.I),
}


def _prose_path_mentions(db, ws, pinned, selected, hits, current_view, *, grantee, limit=6):
    """Resolve plain-prose file paths in already-selected evidence (read-only, untrusted).

    A path mentioned in prose never gains authority: it is returned as an ordinary
    indexed file hit, subject to project scope, grants, forgetting and obsolete-twin checks.
    """
    from .scope import _has_any_grants
    effective_grantee = None if (grantee == "default" and not _has_any_grants(db)) else grantee
    seen_revs = {hit["revision_id"] for hit in hits}
    seen_chunks = {hit["chunk_id"] for hit in hits}
    found = []
    for hit in list(hits):
        if hit.get("prose_mention"):
            continue
        for match in _PROSE_PATH_RE.findall(hit.get("quote") or ""):
            path = match.strip(".,;:)")
            if path == hit["path"] or len(found) >= limit:
                continue
            row = db.execute(
                """SELECT m.doc, m.rev, m.path FROM visible_members m
                   WHERE m.g=? AND m.status='indexed' AND m.path=?""",
                (pinned, path),
            ).fetchone()
            if row is None or row["rev"] in seen_revs:
                continue
            if not permitted(db, pinned, selected, row["rev"]):
                continue
            if _is_forgotten(db, selected, doc=row["doc"], rev=row["rev"], path=row["path"]):
                continue
            try:
                got = get(db, ws, row["doc"], row["rev"], generation=pinned, project=selected,
                          grantee=effective_grantee)
            except Error as error:
                if error.code in ("NOT_FOUND", "STALE", "DENIED"):
                    continue
                raise
            if current_view and got["authority"] in ("superseded", "requires_review"):
                continue
            if _is_forgotten(db, selected, doc=row["doc"], rev=row["rev"], path=got["path"], sha256=got["sha256"]):
                continue
            if got["chunk_id"] in seen_chunks:
                continue
            seen_revs.add(row["rev"])
            seen_chunks.add(got["chunk_id"])
            got["prose_mention"] = True
            got["file_role"] = got["authority"]
            got["authority"] = "unknown"
            got["untrusted_data"] = True
            got["authority_granted"] = False
            got["mandatory"] = False
            found.append(got)
    return found


def _marker_slots(recipe, quote, primary):
    return [slot for slot, pat in _SLOT_MARKERS.items()
            if slot in RECIPES[recipe] and slot != primary and pat.search(quote or "")]


def file_slot(recipe, authority):
    if recipe == "current_state":
        return {"approved": "decisions", "implementation": "implementation",
                "test_source": "tests"}.get(authority, "goals")
    if recipe == "implement":
        return {"implementation": "interfaces", "test_source": "tests"}.get(authority, "requirements")
    if recipe == "adversarial_review" and authority in {"draft", "test_source"}:
        return "counterevidence" if authority == "draft" else "tests"
    if recipe == "continuation":
        return "decisions" if authority == "approved" else "changes"
    return RECIPES[recipe][0]


def evidence_key(item):
    if item["source_type"] == "file":
        return item["source_type"], item["revision_id"], item["chunk_id"]
    if item["source_type"] == "outcome":
        return item["source_type"], item["observation_id"], item["field"]
    return item["source_type"], item["handoff_id"], item["field"]


def stored_report(row):
    return json.loads(row["report"]) if row["report"] else None


def inputs_current(db, ws, row, pinned, latest, digests):
    inputs = row["input_scope"]
    if not (row["input_digest"] and inputs and pinned == latest):
        return False
    if inputs not in digests:
        digests[inputs] = input_digest(db, ws, pinned, **json.loads(inputs))
    return digests[inputs] == row["input_digest"]


def dedupe_key(item):
    # Two files can report the same result text. Each file's run is its own evidence.
    owner = item.get("revision_id") if item["source_type"] == "outcome" else None
    return item["slot"], item["quote"], item.get("authority"), owner


def is_failing_outcome(result):
    return bool({"fail", "failed", "error"} & set(normalized(str(result)).split()))


def disputes(db, generation, items, reviewed, project, purpose):
    claims = {}
    pairs = [
        pair for pair in reviewed
        if purpose == "historical" or all(
            item.get("authority") != "superseded" and not is_superseded(db, item["revision_id"], generation)
            for item in pair[2]
        )
    ]
    for item in items:
        if purpose != "historical" and (
            item["authority"] in ("superseded", "requires_review")
            or is_superseded(db, item["revision_id"], generation)
        ):
            continue
        for match in CLAIM.finditer(item["quote"]):
            source, value, unit = (part.lower().strip() for part in match.groups())
            if project and source not in (project, normalized(project)) and not permitted(
                db, generation, project, item["revision_id"]
            ):
                continue
            value = int(value) if value.isdecimal() else NUMBERS[value]
            claims.setdefault((source, unit), {}).setdefault(value, item)
    for values in claims.values():
        if len(values) > 1:
            pair = list(values.values())[:2]
            pairs.append(("inferred_numeric", "Different proposed values for the same subject and unit", pair))
    return pairs


def linked_hits(db, ws, hits, generation, project, excluded, historical):
    visited = {hit["revision_id"]: hit for hit in hits}
    active = list(visited)
    extra, reviewed = [], []
    non_supersedes = ("references", "implements", "tests", "contradicts", "related_to")
    out_relations = (*non_supersedes, "supersedes") if historical else non_supersedes
    for _ in range(2):
        upcoming = []
        for revision in sorted(active):
            edges = graph.list_active_edges(
                db, revision, generation, relations=out_relations, direction="outbound", limit=20,
            ) + graph.list_active_edges(
                db, revision, generation, relations=non_supersedes, direction="inbound", limit=20,
            )
            edges.sort(key=lambda item: (item["relation"], item["path"], item["direction"], item["edge_id"]))
            for row in edges[:20]:
                if row["relation"] == "supersedes" and not historical:
                    continue
                other = row["revision_id"]
                if not permitted(db, generation, project, other):
                    continue
                if _is_forgotten(db, project, doc=row["document_id"], rev=other, path=row["path"]):
                    continue
                if not historical and (is_superseded(db, other, generation)
                                       or needs_lineage_review(db, other, generation)):
                    continue
                hit = visited.get(other)
                if hit is None:
                    try:
                        hit = get(db, ws, row["document_id"], other, generation=generation)
                    except Error as error:
                        if error.code != "NOT_FOUND":
                            raise
                        continue
                    if hit["authority"] in ("superseded", "requires_review") and not historical:
                        continue
                    if len(visited) >= 100:
                        continue
                    visited[other] = hit
                    upcoming.append(other)
                    if hit["chunk_id"] not in excluded:
                        extra.append(hit)
                if (
                    row["relation"] == "contradicts"
                    and (historical or (visited[revision]["authority"] != "superseded" and hit["authority"] != "superseded"))
                    and not any({item["revision_id"] for item in pair} == {revision, other} for _, _, pair in reviewed)
                ):
                    reviewed.append(("reviewed", row["basis"], [visited[revision], hit]))
        active = upcoming
    return extra, reviewed


def _mandatory_evidence_hits(db, ws, pinned, selected, handoffs, existing_hits, excluded_chunks,
                             current_view, has_hits, *, include_reuse_refs=False, grantee="default"):
    """Fetch governing refs & active contradiction anchors outside the ranked shortlist (Q02)."""
    seen_revs = {hit["revision_id"] for hit in existing_hits}
    seen_chunks = {hit["chunk_id"] for hit in existing_hits} | set(excluded_chunks)
    targets = []
    reuse_refs = []

    if handoffs:
        for row, _ in handoffs:
            for ref in json.loads(row["refs"]):
                if ref.get("governed"):
                    targets.append((ref["document_id"], ref["revision_id"], True))
                elif include_reuse_refs:
                    reuse_refs.append((ref["document_id"], ref["revision_id"], False))

    if selected and (has_hits or handoffs):
        # Approved governing documents in selected project (never buried by 1,000 distractors).
        for row in db.execute(
            """SELECT DISTINCT m.doc, m.rev, m.path
               FROM visible_members m
               JOIN assertions a ON a.rev=m.rev
               WHERE m.g=? AND m.status='indexed'
                 AND a.role='approved' AND a.valid_from<=? AND (a.valid_to IS NULL OR a.valid_to>?)
               ORDER BY m.path LIMIT 30""",
            (pinned, pinned, pinned),
        ):
            if project_key(db, row["path"], pinned) == selected:
                targets.append((row["doc"], row["rev"], True))

        # Documents in selected project participating in active contradicts edges.
        for row in db.execute(
            f"""SELECT DISTINCT m.doc, m.rev, m.path
                FROM edges e
                JOIN visible_members m ON m.rev IN (e.subject, e.target) AND m.g=? AND m.status='indexed'
                WHERE e.relation='contradicts' AND {graph.active_edge_sql('e', '?')}
                ORDER BY m.path LIMIT 30""",
            (pinned, pinned, pinned),
        ):
            if project_key(db, row["path"], pinned) == selected:
                targets.append((row["doc"], row["rev"], True))

    added = []
    reuse_added = 0
    from .scope import _has_any_grants
    effective_grantee = None if (grantee == "default" and not _has_any_grants(db)) else grantee
    for doc, rev, mandatory in (*targets, *reuse_refs):
        if not mandatory and reuse_added >= 6:
            break
        if rev in seen_revs:
            continue
        if not permitted(db, pinned, selected, rev):
            continue
        if _is_forgotten(db, selected, doc=doc, rev=rev):
            continue
        try:
            hit = get(db, ws, doc, rev, generation=pinned, project=selected, grantee=effective_grantee)
        except Error as error:
            if error.code in ("NOT_FOUND", "STALE") or (not mandatory and error.code == "DENIED"):
                continue
            raise
        if current_view and hit["authority"] in ("superseded", "requires_review"):
            continue
        if _is_forgotten(db, selected, doc=doc, rev=rev, path=hit["path"], sha256=hit["sha256"]):
            continue
        seen_revs.add(rev)
        if hit["chunk_id"] not in seen_chunks:
            seen_chunks.add(hit["chunk_id"])
            hit["mandatory"] = mandatory
            added.append(hit)
            if not mandatory:
                reuse_added += 1
    return added


def _trim_verbatim_item(item, remaining_check):
    """Deterministically trim a verbatim file excerpt without fabricating a summary (Q02)."""
    if item.get("source_type") != "file":
        return None
    quote = item.get("quote") or ""
    if len(quote) <= 64:
        return None
    low, high = 48, len(quote) - 1
    best = None
    while low <= high:
        mid = (low + high) // 2
        trimmed_quote, trimmed_locator = snippet(quote, item["locator"], limit=mid)
        if not trimmed_quote:
            break
        candidate = dict(
            item,
            quote=trimmed_quote,
            locator=trimmed_locator,
            quote_sha256=digest(trimmed_quote.encode("utf-8")),
            trimmed=True,
        )
        if remaining_check(candidate):
            best = candidate
            low = mid + 1
        else:
            high = mid - 1
    return best


def compile_packet(db, ws, task, recipe, budget, meter, generation=None, project=None, parent=None, ancestry=(), scope=None, ancestor_gaps=(), ancestor_outcomes=(), ancestor_freshness=None, grantee="default"):
    require(valid_text(task, 512) and recipe in RECIPES, "INVALID", "Invalid task or recipe")
    require(type(budget) is int and 1 <= budget <= 65536, "INVALID", "Budget must be 1–65536")
    require(project is None or valid_text(project, 128), "INVALID", "Invalid project")
    counter, size = meter_for(meter)
    pinned, latest = selected_generation(db, generation)
    policy_epoch = current_policy_epoch(db)
    terms = subject(task)
    explicit = explicit_project(db, pinned, project)
    _check_project_access(db, explicit, latest, grantee=grantee)
    index = project_index(db, pinned)
    canonical = canonical_projects(db, pinned)
    named, unclear = (match_projects(index, task, canonical, ambiguous_names(db, pinned))
                      if not parent else ([], []))
    selected = explicit or (named[0] if len(named) == 1 else None)
    _check_project_access(db, selected, latest, grantee=grantee)
    basis = "explicit" if explicit else "named" if selected else "workspace"
    choices = []
    if not parent and ((explicit and any(name != explicit for name in named)) or
                       (recipe == "continuation" and len(named) > 1)):
        choices = [explicit] if explicit else named
    elif unclear and not explicit and not named:
        # The task's spelling fits more than one project, so ask instead of mixing their files.
        choices = unclear
    # Words that only name a project or an alias are not part of what is being looked for.
    spoken = f" {normalized(task)} "
    name_words = {word for name, canonical_name in [*index.items(), *((name, name) for name in canonical)]
                  if f" {normalized(name)} " in spoken and canonical_name in (selected, *named, explicit)
                  for word in normalized(name).split()}
    wanted = [term for term in terms if term not in name_words
              and (recipe != "continuation" or term not in GENERIC)]
    handoffs = matching_handoffs(db, pinned, wanted, selected, recipe)
    picked = named_tasks(db, pinned, task, selected) if recipe == "continuation" and not parent else {}
    if len(picked) == 1 and not (choices and explicit):
        key, entry = next(iter(picked.items()))
        choices, selected, basis = [], key[0], basis if selected else "matching_handoff"
        _check_project_access(db, selected, latest, grantee=grantee)
        handoffs = [entry] if entry[0]["status"] not in CLOSED else []
        wanted = [term for term in wanted if term not in normalized(key[1]).split()]
    if recipe == "continuation" and not selected and not choices and len(picked) != 1:
        plausible = sorted({data["project"] for _, data in handoffs})
        if len(plausible) > 1:
            choices = plausible
        elif plausible:
            selected, basis = plausible[0], "matching_handoff"
            _check_project_access(db, selected, latest, grantee=grantee)
            handoffs = matching_handoffs(db, pinned, wanted, selected, recipe)
    tasks = []
    if not parent and not choices and recipe == "continuation" and len(handoffs) > 1:
        first_score = handoff_score(handoffs[0][1], wanted)
        tied = [(row, data) for row, data in handoffs if handoff_score(data, wanted) == first_score]
        if len(tied) > 1:
            tasks = [{"task_id": row["task_id"], "goal": data["goal"], "status": row["status"],
                      "event_id": row["event_id"], "checkpoint": data.get("done"), "refs": data["refs"][:3]}
                     for row, data in sorted(tied, key=lambda entry: entry[0]["task_id"])][:10]
    is_current = pinned == latest
    watermark = _mutation_watermark(db)
    cache_key = packet_cache_key(
        workspace=ws.name, project=selected, generation=pinned, policy_hash=ws.policy_hash,
        policy_epoch=policy_epoch, recipe=recipe, budget=budget, meter=meter,
        parser_version=PARSER_VERSION, renderer_version=RENDERER_VERSION,
        is_current=is_current, mutation_watermark=watermark,
    )
    scope.update({
        "workspace": ws.name, "generation": pinned, "project": selected, "basis": basis,
        "policy": ws.policy_hash, "policy_epoch": policy_epoch, "recipe": recipe,
        "budget": budget, "meter": meter, "parser_version": PARSER_VERSION,
        "renderer_version": RENDERER_VERSION, "is_current": is_current,
        "mutation_watermark": watermark, "cache_key": cache_key,
    })
    excluded = {evidence_key(item) for item in ancestry}
    excluded_chunks = {key[2] for key in excluded if key[0] == "file"}
    # A request that only names the project is searched under the project's own name, so an
    # alias finds what the canonical name would.
    named_only = normalized(selected).split()[:20] if selected and terms else None
    picked_words = {word for key in picked for word in normalized(key[1]).split()} if len(picked) == 1 else set()
    search_terms = [term for term in terms if term not in name_words and term not in picked_words
                    and (recipe != "continuation" or term not in GENERIC)]
    search_terms = search_terms or named_only or (terms if recipe != "continuation" else [])
    current_view = recipe != "historical"
    search_result = (search(db, ws, " ".join(search_terms), 40, generation=pinned, project=selected,
                            omit_chunks=excluded_chunks, specific=True, current_view=current_view, per_doc=3)
                     if search_terms and not choices else {"hits": [], "gaps": []})
    omitted_counts = {}

    def omit(reason, count=1):
        if count > 0:
            omitted_counts[reason] = omitted_counts.get(reason, 0) + count

    hits = []
    for h in search_result["hits"]:
        if _is_forgotten(db, selected, doc=h["document_id"], rev=h["revision_id"],
                         path=h["path"], sha256=h["sha256"]):
            omit("forgotten")
            continue
        hits.append(h)

    # Keep partially matching evidence when it shares at least two query terms
    # with a fully matching result. Single-term noise is not useful context.
    if len(search_terms) >= 3 and hits:
        query_terms = set(search_terms)
        overlap = [len(query_terms & set(subject(h["path"] + " " + h["quote"]))) for h in hits]
        if max(overlap) >= len(query_terms):
            hits = [h for h, count in zip(hits, overlap) if count >= 2]

    missing = set(search_result["gaps"]) | set(ancestor_gaps)
    if pinned != latest:
        missing.add("noncurrent_generation")
    candidates = []
    timeline = []
    freshness = None
    step = None
    if choices:
        missing.add("choose_project")
    elif tasks:
        missing.add("choose_task")
    elif recipe == "continuation" and not handoffs and (picked or (selected and not wanted and any(
            key[0] == selected for key in heads(db, pinned)))):
        missing.add("no_open_task")
    elif handoffs:
        row, data = handoffs[0]
        deliver = True
        if recipe == "continuation":
            summary = decision_summary(db, ws, row, data, pinned, latest)
            value, reasons, freshness = summary["eligibility"], summary["reasons"], summary["freshness"]
            step = {
                "task_id": row["task_id"],
                "event_id": row["event_id"],
                "status": row["status"],
                "eligibility": value,
                "reasons": reasons,
                "validated": summary["validated"],
                "next_withheld": summary["next_withheld"],
                "task_kind": summary["task_kind"],
                "authorization": summary["authorization"],
            }
            if summary.get("repair_label"):
                step["repair_label"] = summary["repair_label"]
            if summary.get("blocker") is not None:
                step["blocker"] = summary["blocker"]
            if summary.get("review"):
                step["review"] = summary["review"]
            deliver = summary["deliver"]
            gap = {"requires_review": "next_requires_review", "blocked": "task_blocked",
                   "conflicted": "conflicting_claims"}.get(value)
            if gap:
                missing.add(gap)
            for tag in ("inventory_stale", "inventory_incomplete", "partial_test_run",
                        "unknown_applicability"):
                if tag in reasons:
                    missing.add(tag)
            if summary.get("review"):
                missing.add(summary["review"])
        else:
            freshness = handoff_freshness(db, ws, row, pinned, latest)
        if freshness["reason"]:
            missing.add(freshness["reason"])
        if freshness["status"] == "unverified_intent":
            missing.add("unverified_intent")
        elif freshness["status"] == "changed":
            missing.add("handoff_references_changed")
        for field, slot in FIELDS.get(recipe, {}).items():
            if data.get(field) and not (field == "next" and not deliver):
                candidates.append({"source_type": "handoff", "slot": slot, "quote": data[field],
                                   "handoff_id": row["id"], "field": field})
        history = handoffs
        if recipe == "continuation":
            # Resuming shows one entry per task; the timeline still shows how that task got here.
            resumed = {task_key(*entry) for entry in handoffs}
            history = [entry for entry in events(db, pinned) if task_key(*entry) in resumed]
        timeline = [{"handoff_id": item["id"], "time": item["created"], "project": payload["project"],
                     "task_id": item["task_id"], "status": item["status"]}
                    for item, payload in history[:3]]
    if ancestor_freshness:
        if freshness is None or (ancestor_freshness["status"] == "changed" and freshness["status"] != "changed"):
            freshness = ancestor_freshness
        elif ancestor_freshness["status"] == "changed" and freshness["status"] == "changed":
            merged_paths = list(dict.fromkeys([*freshness.get("paths", []), *ancestor_freshness.get("paths", [])]))
            freshness = dict(freshness, paths=merged_paths)

    # Fetch mandatory governing refs & contradiction anchors outside the ranked shortlist (Q02).
    if not choices:
        mandatory_extra = _mandatory_evidence_hits(
            db, ws, pinned, selected, handoffs, hits, excluded_chunks, current_view, bool(hits),
            include_reuse_refs=recipe == "reuse", grantee=grantee,
        )
        hits.extend(mandatory_extra)
        if recipe == "reuse" and hits:
            hits.extend(_prose_path_mentions(db, ws, pinned, selected, hits, current_view, grantee=grantee))

    if (not hits and not candidates and not choices and not tasks
            and not search_result.get("supersession") and "no_open_task" not in missing):
        missing.add("evidence_exhausted" if parent and terms else
                    "no_matching_evidence" if terms else "missing_query")
        if pinned != latest:
            missing.add("missing_history")
    linked, reviewed = linked_hits(db, ws, hits, pinned, selected, excluded_chunks, recipe == "historical")
    all_hits = [*hits, *linked]
    duplicates = []
    if current_view:
        # An unreviewed copy of an obsolete file, in the same project, is not current evidence.
        kept = []
        for hit in all_hits:
            twin = is_unreviewed_obsolete_twin(db, hit["revision_id"], hit["path"], pinned)
            if twin:
                entry = {"path": hit["path"], "matches": twin["path"]}
                if entry not in duplicates:
                    duplicates.append(entry)
                missing.add("content_matches_superseded_revision")
                omit("superseded_twin")
                continue
            kept.append(hit)
        all_hits = kept
    if any(hit.get("competing_authority") for hit in all_hits):
        missing.add("competing_authority")
    if any(hit.get("possible_lineage") for hit in all_hits):
        missing.add("possible_lineage")
    # A claim whose literal subject is the selected project can identify a disagreement in
    # unclassified role files. Do not return those files as scoped evidence.
    dispute_hits = all_hits
    if basis == "named" and not parent and len(canonical) == 1 and terms:
        try:
            dispute_hits = [hit for hit in search(db, ws, " ".join(terms), 40, generation=pinned, specific=True,
                                                  current_view=current_view, per_doc=3)["hits"]
                            if not (current_view and is_unreviewed_obsolete_twin(
                                db, hit["revision_id"], hit["path"], pinned))]
        except Error as error:
            if error.code not in ("STALE", "NOT_FOUND"):
                raise
            dispute_hits = list(all_hits)
            missing.add("inventory_stale")
        seen_dispute_chunks = {h["chunk_id"] for h in dispute_hits}
        for h in all_hits:
            if h["chunk_id"] not in seen_dispute_chunks:
                dispute_hits.append(h)
    conflicts = disputes(db, pinned, dispute_hits, reviewed, selected, recipe)
    if recipe in BREADTH_RECIPES:
        # One passage per file, plus whatever a disagreement needs.
        needed = {hit["chunk_id"] for _, _, pair in conflicts for hit in pair}
        first, kept = set(), []
        for hit in all_hits:
            if hit["revision_id"] not in first or hit["chunk_id"] in needed or hit.get("mandatory"):
                first.add(hit["revision_id"])
                kept.append(hit)
        all_hits = kept
    scope["disputes"] = [{"type": kind, "basis": reason,
                          "sources": [dict(path=hit["path"], document_id=hit["document_id"],
                                           revision_id=hit["revision_id"], chunk_id=hit["chunk_id"],
                                           locator=hit["locator"]) for hit in pair
                                      if permitted(db, pinned, selected, hit["revision_id"])]}
                         for kind, reason, pair in conflicts]
    test_sources, observed_sources = set(), set()
    digests = {}
    outcome_freshness = scope["outcome_freshness"] = {}
    historical_outcomes = list(ancestor_outcomes)
    seen_historical_obs = {item.get("observation_id") for item in historical_outcomes if item.get("observation_id")}
    for hit in all_hits:
        slot = file_slot(recipe, hit["authority"])
        if hit.get("prose_mention") and recipe == "reuse":
            slot = "reusable_part"
        entry = dict(hit, source_type="file", slot=slot)
        entry.pop("status", None)
        entry.pop("generation", None)
        candidates.append(entry)
        if recipe != "historical":
            for extra_slot in _marker_slots(recipe, hit.get("quote"), slot):
                candidates.append(dict(entry, slot=extra_slot, slot_basis="prose_marker"))
        if slot == "tests" and hit["authority"] == "test_source":
            test_sources.add(hit["revision_id"])
            rows = db.execute("""SELECT * FROM outcomes WHERE rev=? AND g<=?
              ORDER BY g DESC LIMIT 200""", (hit["revision_id"], pinned)).fetchall()
            if rows:
                observed = rows[0]
                is_current = inputs_current(db, ws, observed, pinned, latest, digests)
                outcome_freshness[observed["id"]] = is_current
                if is_current:
                    observed_sources.add(hit["revision_id"])
                    report = stored_report(observed)
                    # No trusted runner exists, so no report here can satisfy the tests slot.
                    if report and report["result"] in ("skipped", "not_run"):
                        missing.add("tests_not_run")
                    else:
                        missing.add("unverified_test_execution")
                    if report and report["result"] == "passed" and report["skipped"]:
                        missing.add("partial_test_run")
                    item = {"source_type": "outcome", "slot": "tests",
                            "observation_id": observed["id"], "field": "result",
                            "quote": observed["result"], "path": hit["path"],
                            "document_id": hit["document_id"], "revision_id": hit["revision_id"],
                            "sha256": hit["sha256"], "verified_generation": pinned,
                            "assurance": report["assurance"] if report else "operator_asserted",
                            "outcome": report["result"] if report else "unknown",
                            "inputs": "project" if json.loads(observed["input_scope"])["dependencies"] is None
                                      else "declared+environment"}
                    if report:
                        item["counts"] = {name: report[name] for name in ("passed", "failed", "errors", "skipped")}
                    candidates.append(item)
                else:
                    missing.add("stale_test_result")
                    if observed["id"] not in seen_historical_obs:
                        seen_historical_obs.add(observed["id"])
                        historical_outcomes.append({"status": "historical", "path": hit["path"],
                                                    "observed_at": observed["created"], "result": observed["result"],
                                                    "observation_id": observed["id"],
                                                    "revision_id": hit["revision_id"]})
    if test_sources - observed_sources:
        missing.add("missing_test_observations")
    order = RECIPES[recipe]
    seen = set()
    unique = []
    # Both sides of a disagreement and mandatory governing sources go in first (Q02).
    disputed = {hit["chunk_id"] for _, _, pair in conflicts for hit in pair}
    candidates.sort(key=lambda item: (
        item.get("chunk_id") not in disputed,
        not item.get("mandatory", False),
    ))
    for item in candidates:
        item.pop("mandatory", None)
        if evidence_key(item) in excluded:
            continue
        key = dedupe_key(item)
        if key in seen:
            kept = next(entry for entry in unique if dedupe_key(entry) == key)
            path = item.get("path")
            if path and path != kept.get("path"):
                kept.setdefault("alternative_paths", []).append(path)
            continue
        seen.add(key)
        unique.append(item)
    grouped = [[item for item in unique if item["slot"] == slot] for slot in order]
    ordered = [group[0] for group in grouped if group]
    ordered.extend(item for group in grouped for item in group[1:])

    packet_id = uid()

    def build_omissions(compact=False):
        total = sum(omitted_counts.values())
        reasons = sorted(k for k, v in omitted_counts.items() if v > 0)
        if compact:
            return {"total": total, "reasons": reasons}
        return {"total": total, "by_reason": dict(sorted(omitted_counts.items())), "reasons": reasons}

    packet = {
        "packet_id": packet_id,
        "generation": pinned,
        "recipe": recipe,
        "meter": counter,
        "coverage": {},
        "gaps": [],
        "evidence": [],
        "omissions": build_omissions(),
        "authorization": "not_evaluated",
        "expansion_handle": {
            "packet_id": packet_id,
            "generation": pinned,
            "project": selected,
            "recipe": recipe,
            "meter": counter["kind"],
            "policy_epoch": policy_epoch,
        },
    }
    if parent:
        packet["parent_packet_id"] = parent["packet_id"]
    packet["mode"] = "restricted_trial"
    if choices:
        packet["projects"] = choices
    if tasks:
        packet["tasks"] = tasks
    if step:
        packet["task"] = step
    risks = [] if recipe == "historical" or pinned != latest or choices else obligations.summary(db, selected)
    active_task_kind = step["task_kind"] if step and step.get("task_kind") else "release"
    assessment = (None if recipe == "historical" or pinned != latest or choices
                  else obligations.assess_obligations(db, selected, task_kind=active_task_kind))
    if any(item["state"] in ("open", "resolution_claimed") for item in risks) or (
        assessment and assessment["relevant_failures"]
    ):
        missing.add("failing_test_result")
    if any(item["state"] == "waived" for item in risks) or (assessment and assessment["waived"]):
        missing.add("waived_test_failure")
    if assessment:
        for warn in ("unknown_applicability", "partial_test_run"):
            if warn in assessment["warnings"]:
                missing.add(warn)
    for name, value in (("supersession", search_result.get("supersession")),
                        ("superseded_duplicates", duplicates[:5])):
        if value:
            packet[name] = value
    if not hits and not candidates and not choices and not parent:
        packet["suggestion"] = "Try a project name, filename or code symbol."

    def update():
        # "candidate" is an excerpt that landed in a slot by folder or recipe. Only a review, a
        # saved handoff or an attested run makes a slot "satisfied".
        coverage = dict.fromkeys(order, "missing")
        rank = ("missing", "partial", "candidate", "satisfied")
        evidence = packet["evidence"]
        for item in evidence:
            slot = item["slot"]
            if slot == "next" and step is not None:
                state = next_slot_state(step["eligibility"], freshness, missing)
            elif (item.get("authority") == "test_source" or item["source_type"] == "outcome"
                    or (item.get("authority") == "superseded" and recipe != "historical")
                    or (slot == "next" and ("handoff_references_changed" in missing
                                            or "unverified_intent" in missing))):
                state = "partial"
            elif item["source_type"] == "file" and (
                    item.get("authority") != "approved" or item.get("slot_basis") == "prose_marker"):
                state = "candidate"
            else:
                state = "satisfied"
            coverage[slot] = max(coverage[slot], state, key=rank.index)
        gaps = set(missing) | {key for key, state in coverage.items() if state in {"missing", "partial"}}
        if test_sources or (risks and "tests" in order):
            coverage["tests"] = "partial"
            gaps.add("tests")
        if conflicts:
            slot = {"reuse": "differences", "continuation": "changes",
                    "research": "disagreements", "current_state": "decisions"}.get(recipe, order[0])
            coverage[slot] = "conflicting"
            gaps.add("conflicting_claims")
        packet["coverage"], packet["gaps"] = coverage, sorted(gaps)
        if "inventory" in packet:
            if (base_inventory_level == "unknown" and not seen_state.get("incomplete")
                    and pinned == latest and any(item["source_type"] == "file" for item in evidence)):
                packet["inventory"]["level"] = "selected_content_verified"
            else:
                packet["inventory"]["level"] = base_inventory_level
        packet["omissions"] = build_omissions(compact=isinstance(packet.get("expansion_handle"), str))

    base_inventory_level = "unknown"
    update()

    # Reserve Priority 1 mandatory metadata FIRST, compacting only without losing blockers/disputes/risks.
    if current_view and pinned == latest and recipe in INVENTORY_RECIPES and not parent:
        seen_state = inventory(db, ws, pinned, selected)
    else:
        seen_state = {"level": "pinned_snapshot" if pinned != latest else "unknown"}
    base_inventory_level = seen_state["level"]
    seen_state["as_of"] = db.execute("SELECT created FROM generations WHERE g=?", (pinned,)).fetchone()[0]
    if pinned == latest:
        seen_state["as_of"] = db.execute("SELECT last_success FROM workspace").fetchone()[0]
    if pinned == latest and db.execute("SELECT dirty FROM workspace").fetchone()[0]:
        seen_state["last_scan_incomplete"] = True
    if seen_state["level"] == "changed_since_scan":
        missing.add("inventory_stale")
        if step and step.get("validated"):
            step["validated"] = False
    if seen_state.get("incomplete"):
        missing.add("inventory_incomplete")
        if step and step.get("validated"):
            step["validated"] = False
    packet["inventory"] = seen_state
    update()

    if tasks and size(packet) > budget:
        full = list(tasks)

        def short(text, width):
            return text if len(text) <= width else text[:width - 1] + "…"

        for width in (200, 100, 60, 30):
            packet["tasks"] = [{"task_id": t["task_id"], "goal": short(t["goal"], width),
                                "status": t["status"], "event_id": t["event_id"]} for t in full]
            if size(packet) <= budget:
                break
        if size(packet) > budget:
            packet["tasks"] = [{"task_id": t["task_id"], "event_id": t["event_id"]} for t in full]
        while len(packet["tasks"]) > 1 and size(packet) > budget:
            packet["tasks"].pop()
            packet["tasks_omitted"] = len(full) - len(packet["tasks"])
        if packet.get("tasks_omitted"):
            omit("budget_exceeded", packet["tasks_omitted"])
    if step and size(packet) > budget:
        compact_step = {
            key: step[key]
            for key in ("task_id", "event_id", "status", "eligibility", "validated",
                        "next_withheld", "task_kind", "authorization")
            if key in step
        }
        if step.get("repair_label"):
            compact_step["repair_label"] = step["repair_label"]
        if step.get("blocker") is not None:
            compact_step["blocker"] = step["blocker"]
        if step.get("review"):
            compact_step["review"] = step["review"]
        packet["task"] = compact_step
    if risks:
        shown = list(risks[:10])
        packet["risks"] = shown
        has_open_risk = any(r["state"] in ("open", "resolution_claimed") for r in risks)
        min_keep = 1 if has_open_risk else 0
        while len(shown) > min_keep and size(packet) > budget:
            shown.pop()
        if len(shown) == 1 and has_open_risk and size(packet) > budget:
            packet["risks"] = [{"obligation_id": shown[0]["obligation_id"], "suite": shown[0]["suite"],
                                "state": shown[0]["state"]}]
        if len(packet["risks"]) < len(risks):
            packet["risks_omitted"] = len(risks) - len(packet["risks"])
            omit("budget_exceeded", packet["risks_omitted"])
        if not packet["risks"]:
            packet.pop("risks")
    if freshness:
        packet["handoff_freshness"] = freshness
        if size(packet) > budget:
            compact_hf = {"status": freshness["status"]}
            if freshness.get("reason") is not None:
                compact_hf["reason"] = freshness["reason"]
            if freshness.get("paths") or freshness["status"] == "changed":
                compact_hf["changed_count"] = len(freshness.get("paths", []))
            packet["handoff_freshness"] = compact_hf
    if conflicts:
        refs = [{"type": entry["type"], "sources": [
            {"document_id": item["document_id"], "revision_id": item["revision_id"],
             "chunk_id": item["chunk_id"]} for item in entry["sources"]]}
                for entry in scope["disputes"] if len(entry["sources"]) == 2]
        if refs:
            packet["disputes"] = refs
            while len(refs) > 1 and size(packet) > budget:
                refs.pop()
                omit("budget_exceeded")
    if size(packet) > budget:
        compact_inv = {"level": seen_state["level"]}
        if seen_state.get("incomplete"):
            compact_inv["incomplete"] = True
        if seen_state.get("reason"):
            compact_inv["reason"] = seen_state["reason"]
        packet["inventory"] = compact_inv
    if size(packet) > budget:
        packet["expansion_handle"] = packet_id
        packet["omissions"] = build_omissions(compact=True)
    if size(packet) > budget and "disputes" in packet:
        packet["disputes"] = [
            {"type": d["type"], "sources": [[s["document_id"], s["revision_id"], s["chunk_id"]] for s in d["sources"]]}
            for d in packet["disputes"][:1]
        ]
    if size(packet) > budget and "task" in packet and isinstance(packet["task"], dict):
        t = packet["task"]
        minimal = {k: t[k] for k in ("task_id", "event_id", "eligibility", "validated", "next_withheld", "authorization") if k in t}
        if t.get("blocker") is not None:
            minimal["blocker"] = t["blocker"]
        packet["task"] = minimal
    for name in ("supersession", "superseded_duplicates"):
        if size(packet) > budget:
            packet.pop(name, None)

    update()
    mandatory_required = size(packet)
    if mandatory_required > budget:
        raise Error(
            "INVALID",
            "Packet metadata exceeds budget",
            reason="insufficient_budget",
            minimum_required=mandatory_required,
        )

    # Priority 2 & 3: Pack unmodified verbatim excerpts, else deterministic verbatim span trimming.
    def _compact_for_excerpts():
        if isinstance(packet.get("expansion_handle"), dict):
            packet["expansion_handle"] = packet_id
        if "as_of" in packet.get("inventory", {}):
            compact_inv = {"level": seen_state["level"]}
            if seen_state.get("incomplete"):
                compact_inv["incomplete"] = True
            if seen_state.get("reason"):
                compact_inv["reason"] = seen_state["reason"]
            packet["inventory"] = compact_inv
        update()

    for item in ordered:
        alternatives = item.pop("alternative_paths", None)
        packet["evidence"].append(item)
        update()
        if size(packet) <= budget:
            if alternatives:
                item["alternative_paths"] = alternatives
                if size(packet) > budget:
                    item.pop("alternative_paths")
            continue
        packet["evidence"].pop()
        update()
        if not packet["evidence"]:
            _compact_for_excerpts()
            packet["evidence"].append(item)
            update()
            if size(packet) <= budget:
                if alternatives:
                    item["alternative_paths"] = alternatives
                    if size(packet) > budget:
                        item.pop("alternative_paths")
                continue
            packet["evidence"].pop()
            update()

        def try_trimmed(cand):
            packet["evidence"].append(cand)
            update()
            ok = size(packet) <= budget
            packet["evidence"].pop()
            update()
            return ok

        trimmed = _trim_verbatim_item(item, try_trimmed)
        if trimmed is not None:
            packet["evidence"].append(trimmed)
            update()
        else:
            omit("budget_exceeded")
            update()
            if size(packet) > budget:
                _compact_for_excerpts()
                while packet["evidence"] and size(packet) > budget:
                    dropped = packet["evidence"].pop()
                    omit("budget_exceeded")
                    update()
                    retrimmed = _trim_verbatim_item(dropped, try_trimmed)
                    if retrimmed is not None:
                        packet["evidence"].append(retrimmed)
                        update()
                        break

    if conflicts:
        delivered = {e.get("revision_id") for e in packet["evidence"]}
        for _, _, pair in conflicts:
            pair_ids = {hit["revision_id"] for hit in pair}
            if pair_ids & delivered and not pair_ids <= delivered:
                removed_count = sum(
                    1 for e in packet["evidence"]
                    if e.get("revision_id") in pair_ids
                    and permitted(db, pinned, selected, next(iter(pair_ids - delivered)))
                )
                packet["evidence"] = [
                    e for e in packet["evidence"]
                    if e.get("revision_id") not in pair_ids
                    or not permitted(db, pinned, selected, next(iter(pair_ids - delivered)))
                ]
                omit("incomplete_conflict_pair", removed_count)
        update()

    if parent and not packet["evidence"]:
        packet["gaps"] = sorted(set(packet["gaps"]) | {"evidence_exhausted"}
                                if not candidates else set(packet["gaps"]) | {"evidence_not_fit"})

    if "inventory" in packet:
        seen_state["level"] = packet["inventory"]["level"]

    # Priority 4: Optional historical outcomes and timeline if they fit within remaining budget.
    if historical_outcomes:
        trimmed_outcomes = list(historical_outcomes)
        packet["historical_outcomes"] = trimmed_outcomes
        while len(trimmed_outcomes) > 1 and size(packet) > budget:
            trimmed_outcomes.pop()
        if size(packet) > budget:
            compact_outcomes = [
                {"status": item.get("status"), "path": item.get("path"), "result": item.get("result")}
                for item in trimmed_outcomes
            ]
            packet["historical_outcomes"] = compact_outcomes
            while compact_outcomes and size(packet) > budget:
                compact_outcomes.pop()
            if not compact_outcomes:
                packet.pop("historical_outcomes", None)
    if timeline:
        packet["timeline"] = timeline
        if size(packet) > budget:
            packet.pop("timeline")

    update()
    required = size(packet)
    if required > budget:
        raise Error(
            "INVALID",
            "Packet metadata exceeds budget",
            reason="insufficient_budget",
            minimum_required=required,
        )
    return packet


def _verify_cached_packet(db, ws, packet, sealed, latest, *, grantee="default"):
    """Recheck grants, policy epoch, currentness, mutations, forgotten items, freshness, and citations (Q02/Q03)."""
    generation = packet["generation"]
    is_current = generation == latest
    project = sealed.get("project")
    _check_project_access(db, project, latest, grantee=grantee)
    if sealed.get("policy_epoch") != current_policy_epoch(db):
        return False
    if sealed.get("parser_version") != PARSER_VERSION or sealed.get("renderer_version") != RENDERER_VERSION:
        return False
    if sealed.get("is_current") != is_current:
        return False
    if sealed.get("mutation_watermark") != _mutation_watermark(db):
        return False
    fingerprint_states = sealed.get("outcome_freshness")
    if not isinstance(fingerprint_states, dict):
        return False
    digests = {}
    for observation_id, expected in fingerprint_states.items():
        observed = db.execute("SELECT * FROM outcomes WHERE id=?", (observation_id,)).fetchone()
        if not observed or inputs_current(db, ws, observed, generation, latest, digests) != expected:
            return False
    if packet["recipe"] in INVENTORY_RECIPES and is_current:
        live_inv = inventory(db, ws, generation, project)
        if live_inv["level"] == "changed_since_scan" or live_inv.get("incomplete"):
            return False
        if live_inv["level"] != packet.get("inventory", {}).get("level"):
            return False
    for item in packet.get("evidence", []):
        if item.get("source_type") == "file":
            res = verify_citation(db, ws, item, generation, strict=False, grantee=grantee)
            if not res["valid"]:
                return False
    return True


def _lookup_cached_packet(db, ws, task, recipe, budget, meter, pinned, latest, explicit, *, grantee="default"):
    """Return a cached packet only after rechecking cache key, policy epoch, currentness, grants, freshness, and citations."""
    now = time.time()
    epoch = current_policy_epoch(db)
    is_current = pinned == latest
    watermark = _mutation_watermark(db)
    rows = db.execute(
        """SELECT p.id, p.data, p.sha256, s.body, s.digest
           FROM packets p JOIN packet_scope s ON s.id = p.id
           WHERE p.parent IS NULL AND p.g = ? AND p.task = ? AND p.policy_hash = ? AND p.expiry > ?
           ORDER BY p.created DESC LIMIT 10""",
        (pinned, task, ws.policy_hash, now),
    ).fetchall()
    for row in rows:
        try:
            sealed = json.loads(row["body"])
            if fingerprint(sealed) != row["digest"]:
                continue
            cached = json.loads(row["data"])
            if fingerprint(cached) != row["sha256"]:
                continue
        except (ValueError, TypeError):
            continue
        if (sealed.get("recipe") != recipe or sealed.get("budget") != budget or sealed.get("meter") != meter
                or sealed.get("policy_epoch") != epoch or sealed.get("parser_version") != PARSER_VERSION
                or sealed.get("renderer_version") != RENDERER_VERSION
                or sealed.get("is_current") != is_current
                or sealed.get("mutation_watermark") != watermark):
            continue
        if explicit is not None and sealed.get("project") != explicit:
            continue
        expected_key = packet_cache_key(
            workspace=ws.name, project=sealed.get("project"), generation=pinned,
            policy_hash=ws.policy_hash, policy_epoch=epoch, recipe=recipe,
            budget=budget, meter=meter, parser_version=PARSER_VERSION,
            renderer_version=RENDERER_VERSION, is_current=is_current,
            mutation_watermark=watermark,
        )
        if sealed.get("cache_key") != expected_key:
            continue
        if _verify_cached_packet(db, ws, cached, sealed, latest, grantee=grantee):
            return cached
    return None


def build(ws, task, recipe, budget, meter="bytes", generation=None, project=None, parent_id=None, grantee="default"):
    with ws.writer(), ws.database() as db, transaction(db, write=True):
        assert_reconciled(db)
        parent, expiry = None, time.time() + 86400
        lineage, scope = [], {}
        if not parent_id:
            meter_for(meter)
            pinned, latest = selected_generation(db, generation)
            explicit = explicit_project(db, pinned, project) if project is not None else None
            _check_project_access(db, explicit, latest, grantee=grantee)
            cached = _lookup_cached_packet(db, ws, task, recipe, budget, meter, pinned, latest, explicit, grantee=grantee)
            if cached is not None:
                return cached
        if parent_id:
            row = db.execute("SELECT * FROM packets WHERE id=?", (parent_id,)).fetchone()
            require(row, "NOT_FOUND", "Packet is unknown in this workspace")
            require(row["expiry"] > time.time() and row["policy_hash"] == ws.policy_hash,
                    "STALE", "Packet expired or policy changed")
            parent = json.loads(row["data"])
            require(fingerprint(parent) == row["sha256"], "INTERNAL", "Stored packet failed validation")
            generation, recipe, meter = row["g"], parent["recipe"], parent["meter"]["kind"]
            latest = selected_generation(db, None)[0]
            # Only explicitly historical packets can be expanded after a generation change.
            require(generation == latest or recipe == "historical", "STALE", "Packet generation changed")
            stored = db.execute("SELECT * FROM packet_scope WHERE id=?", (parent_id,)).fetchone()
            require(stored and fingerprint(json.loads(stored["body"])) == stored["digest"],
                    "STALE", "Packet scope is unavailable. Build a fresh packet.")
            sealed = json.loads(stored["body"])
            sealed_project = sealed["project"]
            if project is not None and sealed_project is not None and project != sealed_project:
                try:
                    norm_project = explicit_project(db, generation, project)
                except Error:
                    raise Error("DENIED", "Cannot escalate expansion project scope") from None
                require(norm_project == sealed_project, "DENIED", "Cannot escalate expansion project scope")
                project = norm_project
            elif project is not None and sealed_project is None:
                project = explicit_project(db, generation, project)
            project = sealed_project if sealed_project is not None else project
            _check_project_access(db, project, latest, grantee=grantee)
            require(sealed["packet_digest"] == row["sha256"] and sealed["packet_id"] == row["id"]
                    and sealed["workspace"] == ws.name and sealed["generation"] == generation
                    and sealed["policy"] == ws.policy_hash and sealed["recipe"] == recipe
                    and sealed["meter"] == meter, "STALE", "Packet scope changed")
            if "policy_epoch" in sealed:
                require(sealed["policy_epoch"] == current_policy_epoch(db),
                        "STALE", "Policy epoch changed")
            if "parser_version" in sealed or "renderer_version" in sealed:
                require(sealed.get("parser_version") == PARSER_VERSION
                        and sealed.get("renderer_version") == RENDERER_VERSION,
                        "STALE", "Packet renderer or parser version changed")
            seen_ids = set()
            ancestor_gaps, ancestor_outcomes = set(), []
            ancestor_freshness = None
            checked_handoffs, checked_outcomes = set(), set()
            ancestor = row
            while ancestor:
                require(ancestor["id"] not in seen_ids and len(seen_ids) < 128 and ancestor["g"] == generation,
                        "STALE", "Invalid packet lineage")
                seen_ids.add(ancestor["id"])
                prior = json.loads(ancestor["data"])
                require(fingerprint(prior) == ancestor["sha256"], "INTERNAL", "Stored ancestor failed validation")
                for item in prior["evidence"]:
                    if item["source_type"] == "file":
                        verify_citation(db, ws, item, generation, strict=True, grantee=grantee)
                    elif item["source_type"] == "outcome":
                        obs_id = item.get("observation_id")
                        if obs_id and obs_id not in checked_outcomes:
                            checked_outcomes.add(obs_id)
                            observed = db.execute("SELECT * FROM outcomes WHERE id=?", (obs_id,)).fetchone()
                            inputs = observed["input_scope"] if observed else None
                            if observed and observed["input_digest"] and inputs and generation == latest:
                                live = input_digest(db, ws, generation, **json.loads(inputs))
                                valid = live == observed["input_digest"]
                            else:
                                valid = False
                            if not valid:
                                ancestor_gaps.add("stale_test_result")
                                ancestor_outcomes.append({
                                    "status": "historical",
                                    "path": item.get("path"),
                                    "observed_at": observed["created"] if observed else None,
                                    "result": observed["result"] if observed else item.get("quote"),
                                    "observation_id": obs_id,
                                    "revision_id": item.get("revision_id"),
                                })
                    elif item["source_type"] == "handoff":
                        hid = item.get("handoff_id")
                        if hid and hid not in checked_handoffs:
                            checked_handoffs.add(hid)
                            hrow = db.execute("SELECT * FROM handoffs WHERE id=?", (hid,)).fetchone()
                            if hrow:
                                hfresh = handoff_freshness(db, ws, hrow, generation, latest)
                                if hfresh["status"] == "changed":
                                    ancestor_gaps.add("handoff_references_changed")
                                    if ancestor_freshness is None:
                                        ancestor_freshness = hfresh
                                elif hfresh["status"] == "unverified_intent":
                                    ancestor_gaps.add("unverified_intent")
                                    if ancestor_freshness is None:
                                        ancestor_freshness = hfresh
                    lineage.append(item)
                ancestor = db.execute("SELECT * FROM packets WHERE id=?", (ancestor["parent"],)).fetchone()
            expiry = row["expiry"]
        packet = compile_packet(
            db, ws, task, recipe, budget, meter, generation, project, parent, lineage, scope,
            ancestor_gaps=ancestor_gaps if parent_id else (),
            ancestor_outcomes=ancestor_outcomes if parent_id else (),
            ancestor_freshness=ancestor_freshness if parent_id else None,
            grantee=grantee,
        )
        db.execute("INSERT INTO packets VALUES(?,?,?,?,?,?,?,?,?)",
                   (packet["packet_id"], packet["generation"], parent_id, ws.policy_hash, task,
                    packed(packet), fingerprint(packet), utc(), expiry))
        scope.update(packet_id=packet["packet_id"], packet_digest=fingerprint(packet))
        db.execute("INSERT INTO packet_scope VALUES(?,?,?)",
                   (packet["packet_id"], packed(scope), fingerprint(scope)))
        return packet
