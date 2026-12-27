"""Owner-side selection of reviewed, revision-bound evidence for offline task kits.

This module is intentionally absent from the general MCP tool list. A static packet
is a disclosure, not a live session. Never give worker processes owner CLI access.
"""
from dataclasses import replace
import re
import unicodedata

from . import config, privacy, scope, store
from .common import Error, fingerprint, packed, require, uid, utc

KINDS = ("decision", "attempt", "blocker", "next", "fact", "method")
ROLES = {
    "debugger": {"attempt", "blocker", "method", "fact"},
    "developer": {"decision", "next", "method", "fact"},
    "writer": {"fact", "decision"},
    "myvoice": {"fact", "decision"},
    "verifier": {"fact"},
    "coordinator": {"decision", "next", "blocker"},
}


def _owner_check(db, project):
    """D07: direct local owner operations check project existence and forgotten state
    without requiring a legacy grantee='default' row that onboarding no longer emits."""
    resolved = scope._resolve_project_id(db, project)
    g = store.current(db)
    known = scope.canonical_projects(db, g)
    if resolved not in known and project not in known:
        try:
            resolved = scope.explicit_project(db, g, project)
        except Error as error:
            if error.code == "CONFLICT":
                raise
            raise Error("NOT_FOUND", f"No project named {project!r} in this workspace. "
                        f"Known projects: {', '.join(sorted(known)[:12]) or 'none, run a scan first'}") from None
    require(not scope.is_forgotten(db, project_id=resolved) and not scope.is_forgotten(db, project_id=project),
            "DENIED", "Project was forgotten by privacy policy")
    return project if project in known else resolved


def _permission(db, project, grantee="default", operation="read"):
    result = scope.check_project_grant(db, project, grantee=grantee, scope=operation)
    require(result["allowed"], "DENIED", "No current permission for this operation")
    return result["grant_id"]


def _term(value):
    key = " ".join(unicodedata.normalize("NFKC", value).casefold().split())
    require(re.fullmatch(r"[\w.+/# -]{1,96}", key), "INVALID", "Use a short, non-sensitive lookup alias")
    return key


def _source(db, ws, project, path):
    config.relative(path)
    g = store.current(db)
    require(scope.project_key(db, path, g) == project and not config.is_secret_path(path),
            "DENIED", "Unavailable source")
    member = store.get_member_at(db, g, path)
    require(member and member["status"] == "indexed" and not scope.is_forgotten(
        db, project_id=project, path=path, doc=member["doc"], rev=member["rev"]),
        "STALE", "Source unavailable. Check the registration and rescan.")
    with ws.source() as source:
        from .scan import _managed_exclusions
        _managed_exclusions(db, ws, source)
        _, actual, raw = source.read(path, capture=True)
    require(actual == member["sha256"], "STALE", "Source changed. Rescan and review again.")
    return member["rev"], raw


def _text(db, ws, project, path, line):
    rev, raw = _source(db, ws, project, path)
    try:
        lines = raw.decode("utf-8-sig").splitlines()
    except UnicodeError:
        raise Error("INVALID", "Choose plain UTF-8 text") from None
    require(0 < line <= len(lines), "INVALID", "Choose an existing line")
    text = lines[line-1].strip()
    require(0 < len(text) <= 600, "INVALID", "Choose a nonempty line of up to 600 characters")
    safe, findings = privacy.redact_text(text, db=db, policy=ws.policy, project_id=project)
    require(not findings and safe == text and not privacy.detect_injection(text),
            "DENIED", "Use a reviewed line without credentials or instructions")
    return rev, text


def _active(db, ws, row):
    require(row["epoch"] == store.current_policy_epoch(db), "STALE", "Policy has changed")
    rev, text = _text(db, ws, row["project"], row["source"], row["locator"])
    require(rev == row["revision"], "STALE", "A new source revision needs review")
    if row["target"]:
        target_rev, _ = _source(db, ws, row["project"], row["target"])
        require(target_rev == row["target_rev"], "STALE", "Linked document changed")
    return text


def _reuse_grant(db, project, destination):
    # A general read or wildcard grant never releases a method.
    source_id = scope._resolve_project_id(db, project)
    dest_id = scope._resolve_project_id(db, destination)
    require(source_id != dest_id, "INVALID", "Choose another project")
    grant = db.execute("""SELECT grant_id FROM project_grants WHERE project_id=?
        AND grantee=? AND scope='reuse' AND policy_epoch=? AND revoked_g IS NULL
        ORDER BY granted_g DESC LIMIT 1""",
        (source_id, destination, store.current_policy_epoch(db))).fetchone()
    require(grant, "DENIED", "A destination-specific reuse grant is required")
    return grant[0]


def _has_withdraw_cols(db):
    return "withdrawn_at" in {r[1] for r in db.execute("PRAGMA table_info(citations)")}


def _active_citation_sql(db, alias=""):
    prefix = f"{alias}." if alias else ""
    return f" AND {prefix}withdrawn_at IS NULL" if _has_withdraw_cols(db) else ""


def _remember(db, ws, project, source, line, kind, target, destination, aliases, approve):
    rev, text = _text(db, ws, project, source, line)
    target_rev = _source(db, ws, project, target)[0] if target else None
    terms = sorted({_term(a) for a in aliases})
    require(bool(destination) == bool(terms) and len(terms) <= 12, "INVALID", "Supply destination and aliases together")
    grant = None
    if destination:
        require(kind == "method" and destination != "*", "INVALID", "Only reviewed methods can be shared")
        _permission(db, destination)
        grant = _reuse_grant(db, project, destination)
    fields = (project, source, rev, line, kind, target, target_rev, destination, terms,
              grant, store.current_policy_epoch(db))
    approval = fingerprint(fields)
    if not approve:
        return {"preview": text, "kind": kind, "destination": destination,
                "aliases": terms, "approval": approval, "stored": False}
    require(approve == approval, "STALE", "Review the exact selection again")
    key = uid()
    db.execute(
        """INSERT INTO citations(id,project,source,revision,locator,kind,target,target_rev,recorded,epoch)
           VALUES(?,?,?,?,?,?,?,?,?,?)""",
        (key, project, source, rev, line, kind, target, target_rev, utc(), fields[-1]),
    )
    db.executemany("INSERT INTO method_terms VALUES(?,?,?,?)",
                   [(destination, term, key, grant) for term in terms])
    return {"stored": True, "id": key}


def _methods(db, ws, project, query):
    rows = db.execute(
        f"""SELECT c.*, t.grant_id FROM method_terms t
            JOIN citations c ON c.id=t.item
            WHERE destination=? AND term=?{_active_citation_sql(db, 'c')}
            ORDER BY c.recorded DESC, c.id""",
        (project, _term(query)),
    )
    result = []
    for r in rows:
        try:
            _permission(db, r["project"])
            if _reuse_grant(db, r["project"], project) != r["grant_id"]:
                continue
            text = _active(db, ws, r)
        except (Error, OSError):
            continue
        if text not in result:
            result.append(text)
        if len(result) == 3:
            break
    return [{"status": "proposal", "text": text} for text in result]


def _review(db, ws, project, drift):
    current, blockers, decisions, next_steps, pending = [], [], [], [], []
    rows = db.execute(
        f"""SELECT * FROM citations WHERE project=?{_active_citation_sql(db)}
            ORDER BY recorded DESC, rowid DESC""",
        (project,),
    )
    for row in rows:
        try:
            text = _active(db, ws, row)
        except (Error, OSError):
            pending.append({"id": row["id"], "state": "review-required", "kind": row["kind"],
                            "source": f"{row['source']}:{row['locator']}"})
            continue
        if not drift:
            entry = {"id": row["id"], "kind": row["kind"], "text": text,
                     "recorded": row["recorded"]}
            if row["kind"] == "blocker":
                blockers.append(entry)
            elif row["kind"] == "decision":
                decisions.append(entry)
            elif row["kind"] == "next":
                next_steps.append(entry)
            else:
                current.append(entry)
    # Always preserve blockers, decisions, and next steps before applying the display limit.
    priority = blockers + decisions + next_steps
    ordered = priority + current
    limit = max(12, len(priority))
    shown = ordered[:limit]
    omitted = max(0, len(ordered) - len(shown))
    return {"current": shown, "blockers": blockers, "decisions": decisions,
            "next_steps": next_steps, "omitted_count": omitted,
            "review_required": pending,
            "coverage": "explicitly linked evidence only"}


def _project_revision_digest(db, project, g):
    """Compute a real SHA-256 digest over the sorted project inventory at generation g."""
    import hashlib
    h = hashlib.sha256()
    if scope._has_table(db, "member_intervals"):
        rows = db.execute(
            """SELECT path, status, coalesce(sha256, '') AS sha
               FROM member_intervals
               WHERE from_g<=? AND (to_g IS NULL OR to_g>?)
               ORDER BY path""",
            (g, g),
        ).fetchall()
        matched = 0
        for row in rows:
            if scope.project_key(db, row["path"], g) == project:
                entry = f"{len(row['path'])}:{row['path']}|{row['status']}|{row['sha']}\n"
                h.update(entry.encode("utf-8"))
                matched += 1
        if matched:
            return h.hexdigest()
    # Fallback digest binds generation + project id if no inventory rows are present yet.
    h.update(f"empty:{project}:{g}".encode("utf-8"))
    return h.hexdigest()


def _task_and_eligibility(db, ws, project, task_id, g):
    """Resolve real task row, head event id, eligibility decision, obligations,
    and any ambiguous active task ids when task_id is omitted."""
    from . import eligibility, obligations, tasks
    summary = None
    head_event = ""
    resolved_task_id = task_id or ""
    ambiguous_tasks = []
    if scope._has_table(db, "tasks"):
        all_heads = tasks.heads(db, g)
        picked = None
        if task_id:
            if (project, task_id) not in all_heads:
                raise Error("NOT_FOUND", f"No task {task_id!r} in project {project!r}")
            picked = all_heads[(project, task_id)]
        else:
            active = sorted(
                (
                    (tid, pair)
                    for (proj, tid), pair in all_heads.items()
                    if proj == project and pair[0]["status"] in ("blocked", "open")
                ),
                key=lambda item: item[0],
            )
            if len(active) == 1:
                resolved_task_id, picked = active[0]
            elif len(active) > 1:
                ambiguous_tasks = [tid for tid, _ in active]
                resolved_task_id = ""
        if picked is not None:
            row, data = picked
            resolved_task_id = row["task_id"]
            head_event = row["event_id"] if "event_id" in row.keys() else (row["head"] or "")
            summary = eligibility.decision_summary(db, ws, row, data, g, g)
            summary["next"] = privacy.redact_text(data.get("next") or "", db=db, policy=ws.policy,
                                                 project_id=project)[0]
    assessment = None
    if scope._has_table(db, "obligations"):
        assessment = obligations.assess_obligations(db, project)
    return resolved_task_id, head_event, summary, assessment, ambiguous_tasks


def _active_member_for_rev(db, rev, g):
    """Return an indexed visible member row for rev at generation g, or None."""
    if scope._has_table(db, "visible_members"):
        row = db.execute(
            """SELECT doc, rev, path FROM visible_members
               WHERE rev=? AND g=? AND status='indexed'
               ORDER BY path LIMIT 1""",
            (rev, g),
        ).fetchone()
        if row is not None:
            return row
    if scope._has_table(db, "member_intervals"):
        return db.execute(
            """SELECT doc, rev, path FROM member_intervals
               WHERE rev=? AND from_g<=? AND (to_g IS NULL OR to_g>?) AND status='indexed'
               ORDER BY path LIMIT 1""",
            (rev, g, g),
        ).fetchone()
    return None


def _in_project_unforgotten(db, project, member, g):
    if member is None:
        return False
    if scope.project_key(db, member["path"], g) != project:
        return False
    return not scope.is_forgotten(
        db, project_id=project, path=member["path"], doc=member["doc"], rev=member["rev"]
    )


def _disputes_for_project(db, project, g):
    """Return active, reviewed contradiction edges scoped strictly to project.

    Foreign-project endpoints and edge basis text are redacted so cross-project
    information never leaks into this project's brief.
    """
    from . import graph
    disputes = []
    if scope._has_table(db, "edges") and scope._has_table(db, "revisions"):
        edge_cols = {r[1] for r in db.execute("PRAGMA table_info(edges)")}
        if {"reviewed", "valid_from", "revoked_g"} <= edge_cols:
            sql = f"""SELECT e.id, e.subject, e.target, e.basis FROM edges e
                      WHERE e.relation='contradicts' AND {graph.active_edge_sql('e', '?')}
                      ORDER BY e.id"""
            rows = db.execute(sql, (g, g)).fetchall()
        else:
            rows = db.execute(
                """SELECT e.id, e.subject, e.target, e.basis FROM edges e
                   WHERE e.relation='contradicts' AND e.revoked_g IS NULL
                   ORDER BY e.id"""
            ).fetchall()
        for r in rows:
            subj_member = _active_member_for_rev(db, r["subject"], g)
            tgt_member = _active_member_for_rev(db, r["target"], g)
            subj_ok = _in_project_unforgotten(db, project, subj_member, g)
            tgt_ok = _in_project_unforgotten(db, project, tgt_member, g)
            # Item #3: an invisible foreign, unauthorized, or forgotten endpoint must
            # NEVER surface a dispute or alter this project's visible brief answer.
            if not (subj_ok and tgt_ok):
                continue
            disputes.append({
                "src": r["subject"],
                "dst": r["target"],
                "reason": r["basis"] or "contradicts",
            })
            if len(disputes) >= 20:
                break
    return disputes


def _obligation_summary(assessment):
    """Extract deduplicated obligation counts and disputed flags from assess_obligations()."""
    if not assessment:
        return False, 0, 0, 0, []
    relevant = assessment.get("relevant_failures") or []
    unknown = assessment.get("unknown_applicability") or []
    waived = assessment.get("waived") or []
    blocking_ids = {e["obligation_id"] for e in relevant} | {e["obligation_id"] for e in unknown}
    waived_ids = {e["obligation_id"] for e in waived}
    unresolved_ids = blocking_ids | waived_ids
    disputed_entries = []
    seen_disputed = set()
    for e in (*relevant, *unknown, *waived):
        oid = e["obligation_id"]
        if e.get("disputed") and oid not in seen_disputed:
            seen_disputed.add(oid)
            disputed_entries.append({
                "src": f"obligation:{oid}",
                "dst": e.get("suite") or "unknown",
                "reason": "disputed_obligation",
            })
    is_blocking = bool(assessment.get("release_blocked") or blocking_ids)
    return is_blocking, len(unresolved_ids), len(blocking_ids), len(waived_ids), disputed_entries


def build_brief(db, ws, project, *, task_id=None, budget=4096):
    """Build a canonical BriefV1 decision record bound to real revision, task head,
    eligibility, obligations, changes, and disputes, enforcing the serialized byte budget."""
    from .contracts import BriefV1
    require(type(budget) is int and budget >= 1, "INVALID", "Budget must be a positive integer")
    g = store.current(db)
    epoch = store.current_policy_epoch(db)
    resolved_pid = scope._resolve_project_id(db, project)
    project_key = f"{ws.name}:{resolved_pid}"
    project_rev = _project_revision_digest(db, resolved_pid, g)
    resolved_task_id, head_event, summary, assessment, ambiguous_tasks = _task_and_eligibility(
        db, ws, resolved_pid, task_id, g
    )
    reviewed = _review(db, ws, project, drift=False)
    blockers = list(reviewed["blockers"])
    pending = list(reviewed["review_required"])
    attempts = [e for e in reviewed["current"] if e["kind"] == "attempt"]
    decisions = reviewed["decisions"]
    next_steps = reviewed["next_steps"]
    disputes = _disputes_for_project(db, resolved_pid, g)
    changes = [dict(p) for p in pending]

    if summary and summary.get("blocker"):
        blockers.insert(0, {"id": f"task:{resolved_task_id}", "kind": "task_blocker", "text": summary["blocker"]})

    (
        unresolved_obligations,
        unresolved_count,
        blocking_count,
        waived_count,
        disputed_obligations,
    ) = _obligation_summary(assessment)
    if disputed_obligations:
        disputes.extend(disputed_obligations)
    if unresolved_count:
        changes.append({"kind": "unresolved_obligations", "count": unresolved_count})
    if waived_count:
        changes.append({"kind": "waived_obligations", "count": waived_count})
    if ambiguous_tasks:
        changes.append({"kind": "ambiguous_tasks", "task_ids": ambiguous_tasks})

    if pending:
        next_or_gap = "gap:review_required"
        rationale = "stale citations require review"
    elif blockers:
        next_or_gap = "gap:blocker_open"
        rationale = "open blocker withholds next action"
    elif unresolved_obligations:
        next_or_gap = "gap:obligation_open"
        rationale = "unresolved test obligation withholds action"
    elif disputes:
        next_or_gap = "gap:dispute_open"
        rationale = "active contradiction or disputed obligation withholds action"
    elif ambiguous_tasks:
        next_or_gap = "gap:ambiguous_task"
        rationale = "multiple active tasks require explicit --task selection"
    elif summary and summary.get("deliver") and not summary.get("next_withheld"):
        next_or_gap = f"action:{resolved_task_id}:{head_event}"
        rationale = f"eligibility:{summary.get('eligibility', 'candidate')}"
    elif summary and summary.get("next_withheld"):
        next_or_gap = "gap:task_withheld"
        rationale = ",".join(summary.get("reasons") or ["next_withheld"])
    elif next_steps:
        next_or_gap = "gap:missing_task"
        rationale = "next citation exists without confirmed task head"
    else:
        next_or_gap = "gap:missing_next_step"
        rationale = "no eligible next action"

    # The words of the next step, so a new agent does not need a second lookup.
    next_text = ""
    if next_or_gap.startswith("action:"):
        next_text = summary.get("next") or ""
    elif next_or_gap == "gap:missing_task":
        next_text = next_steps[0]["text"]
    decision_text = decisions[0]["text"] if decisions else ""
    omitted_list = [{"count": reviewed["omitted_count"]}] if reviewed["omitted_count"] else []
    coverage = {
        "examined": len(reviewed["current"]),
        "review_required": len(pending),
        "obligations_unresolved": unresolved_count,
        "obligations_blocking": blocking_count,
        "obligations_waived": waived_count,
    }
    if ambiguous_tasks:
        coverage["active_tasks"] = len(ambiguous_tasks)
    brief = BriefV1(
        project_key=project_key,
        member=resolved_pid,
        project_revision=project_rev,
        policy_epoch=epoch,
        task_id=resolved_task_id,
        head=head_event,
        decision=decision_text,
        rationale=rationale,
        changes=changes,
        attempts=attempts,
        blockers=blockers,
        disputes=disputes,
        next_or_gap=next_or_gap,
        citations=[e["id"] for e in reviewed["current"]],
        coverage=coverage,
        omitted=omitted_list,
        next_text=next_text,
    )
    if len(brief.to_json().encode("utf-8")) <= budget:
        return brief

    # Fallback 1: collapse attempts/changes/disputes/non-blocker citations, keep blockers & decision.
    collapsed = BriefV1(
        project_key=project_key,
        member=resolved_pid,
        project_revision=project_rev,
        policy_epoch=epoch,
        task_id=resolved_task_id,
        head=head_event,
        decision=decision_text,
        rationale="budget_collapsed",
        changes=[],
        attempts=[],
        blockers=blockers,
        disputes=[],
        next_or_gap="gap:budget_exceeded",
        citations=[e["id"] for e in blockers],
        coverage=coverage,
        omitted=[{"reason": "budget", "count": max(0, len(reviewed["current"]) - len(blockers))}],
    )
    if len(collapsed.to_json().encode("utf-8")) <= budget:
        return collapsed
    # Shortened blocker text beats bare ids: an agent must be able to see what is in the way.
    for width in (160, 60):
        short = replace(collapsed, citations=[], blockers=[
            {"id": b["id"], "text": b["text"] if len(b["text"]) <= width else b["text"][:width] + "..."}
            for b in blockers])
        if len(short.to_json().encode("utf-8")) <= budget:
            return short

    # Fallback 2: minimal safe gap envelope preserving blocker IDs only.
    minimal = BriefV1(
        project_key=project_key,
        member=resolved_pid,
        project_revision=project_rev,
        policy_epoch=epoch,
        task_id=resolved_task_id,
        head=head_event,
        decision="",
        rationale="budget_collapsed",
        changes=[],
        attempts=[],
        blockers=[{"id": b["id"]} for b in blockers],
        disputes=[],
        next_or_gap="gap:budget_exceeded",
        citations=[],
        coverage={"examined": len(reviewed["current"]), "review_required": len(pending)},
        omitted=[{"reason": "budget", "count": len(reviewed["current"])}],
    )
    if len(minimal.to_json().encode("utf-8")) <= budget:
        return minimal

    # Fallback 3: absolute smallest gap record, or fail with INVALID if budget is impossible.
    tiny = BriefV1(
        project_key=project_key,
        member=resolved_pid,
        project_revision=project_rev[:16],
        policy_epoch=epoch,
        task_id=resolved_task_id,
        head=head_event[:16],
        decision="",
        rationale="",
        changes=[],
        attempts=[],
        blockers=[],
        disputes=[],
        next_or_gap="gap:budget_exceeded",
        citations=[],
        coverage={"blockers": len(blockers)},
        omitted=[{"count": len(reviewed["current"])}],
    )
    size = len(tiny.to_json().encode("utf-8"))
    require(size <= budget, "INVALID",
            f"Budget {budget} bytes is too small for minimal safe brief ({size} bytes)")
    return tiny


def _task(db, ws, project, role, items, reuse, goal):
    require(1 <= len(items) <= 8 and len(set(items)) == len(items),
            "INVALID", "Select one to eight distinct records")
    require(0 < len(goal.strip()) <= 300 and not privacy.detect_injection(goal) and not privacy.redact_text(
            goal, db=db, policy=ws.policy, project_id=project)[1], "INVALID", "Check the task description")
    fields = []
    for i, item in enumerate(items, 1):
        row = db.execute(
            f"SELECT * FROM citations WHERE project=? AND id=?{_active_citation_sql(db)}",
            (project, item),
        ).fetchone()
        require(row and row["kind"] in ROLES[role], "DENIED", "Selection outside the assigned role")
        fields.append({"ref": f"E{i}", "kind": row["kind"], "text": _active(db, ws, row)})
    methods = []
    if reuse:
        require("method" in ROLES[role], "DENIED", "Role cannot request methods")
        methods = _methods(db, ws, project, reuse)
    packet = {"schema":"nexus.task.v1", "role":role, "goal":goal, "evidence":fields,
              "suggestions":methods, "status":"snapshot-only", "created":utc()}
    require(len(packed(packet).encode()) <= 8192, "INVALID", "Narrow the evidence selection")
    return packet


def run(ws, action, project, **options):
    if action in ("check-links", "reuse", "task-kit", "resume", "drift"):
        with ws.database() as db, store.transaction(db):
            store.assert_reconciled(db)
            if action in ("resume", "drift", "check-links"):
                project = _owner_check(db, project)
            else:
                _permission(db, project)
            if action == "check-links":
                from .claim_links import inspect_links
                return inspect_links(db, ws, project)
            if action == "reuse":
                return {"methods": _methods(db, ws, project, options["query"])}
            if action == "task-kit":
                from . import backup
                backup.require_not_quarantined(ws, "task-kit")
                return _task(db, ws, project, **options)
            if action == "resume":
                return build_brief(
                    db, ws, project,
                    task_id=options.get("task"),
                    budget=options.get("budget", 4096),
                ).to_dict()
            return _review(db, ws, project, action == "drift")
    with ws.writer(), ws.database() as db, store.transaction(db, write=True):
        store.assert_reconciled(db)
        if action in ("remember", "withdraw"):
            _owner_check(db, project)
        else:
            _permission(db, project)
        if action == "review-export":
            from . import backup
            backup.require_not_quarantined(ws, "review-export")
            from .delivery import prepare
            return prepare(db, ws, project, **options)
        if action == "remember":
            return _remember(db, ws, project, **options)
        if action == "withdraw":
            from . import ledger
            reason = options.get("reason") or "owner_withdrawn"
            row = db.execute(
                f"SELECT id FROM citations WHERE project=? AND id=?{_active_citation_sql(db)}",
                (project, options["item"]),
            ).fetchone()
            require(row is not None, "NOT_FOUND", "No such selection")
            # D15: advance RestrictionLedger first before recording the tombstone.
            ledger.workspace_ledger(ws).record_restriction(
                "withdraw", f"citation:{options['item']}", scope=project
            )
            if _has_withdraw_cols(db):
                db.execute(
                    "UPDATE citations SET withdrawn_at=?, withdrawn_reason=? WHERE project=? AND id=? AND withdrawn_at IS NULL",
                    (utc(), reason, project, options["item"]),
                )
                db.execute("DELETE FROM method_terms WHERE item=?", (options["item"],))
            else:
                db.execute("DELETE FROM citations WHERE project=? AND id=?", (project, options["item"]))
            return {"withdrawn": True, "tombstoned": _has_withdraw_cols(db), "reason": reason}
        raise Error("INVALID", "Unknown operation")


def add_commands(parsers, commands):
    for action in ("remember","withdraw","resume","drift","reuse","task-kit","review-export","check-links","task-pipe"):
        p = parsers[action] = commands.add_parser(action)
        p.add_argument("--project", required=True)
        p.set_defaults(brief_action=action)
    p = parsers["review-export"]
    p.add_argument("--file",action="append",dest="files",required=True)
    p.add_argument("--output", required=True)
    p.add_argument("--audience", choices=("review","public-preview"), required=True)
    p.add_argument("--approve")
    p = parsers["remember"]
    p.add_argument("source")
    p.add_argument("--line", type=int, required=True)
    p.add_argument("--kind", choices=KINDS, required=True)
    p.add_argument("--target")
    p.add_argument("--destination")
    p.add_argument("--alias", action="append", dest="aliases", default=[])
    p.add_argument("--approve")
    parsers["withdraw"].add_argument("item")
    parsers["withdraw"].add_argument("--reason", default="owner_withdrawn")
    parsers["resume"].add_argument("--task")
    parsers["resume"].add_argument("--budget", type=int, default=4096)
    parsers["reuse"].add_argument("query")
    parsers["task-pipe"].add_argument("--ttl",type=int,default=300)
    for p in (parsers["task-kit"],parsers["task-pipe"]):
        p.add_argument("--role", choices=sorted(ROLES), required=True)
        p.add_argument("--item", action="append", dest="items", required=True)
        p.add_argument("--reuse")
        p.add_argument("--goal", required=True)
