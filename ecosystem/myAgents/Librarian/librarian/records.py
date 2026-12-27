"""Human-supplied handoffs and revision-bound review records."""
import getpass
import json
import os
from pathlib import Path
import stat
import time

from .common import Error, fingerprint, packed, require, uid, utc, valid_text
from . import tasks
from .config import relative, workspace_name
from .observations import ingest_observation, validate_observation
from .search import verify
from .scope import project_key
from .store import assert_reconciled, advance, current, transaction

REQUIRED = {"project", "goal", "next", "refs"}
OPTIONAL = {"done", "decision", "rejected", "why", "blocker", "revisit_when", "task_id", "status",
            "event", "expected_event", "reason", "governed_by", "task_kind", "kind"}
RELATIONS = {"references", "implements", "tests", "contradicts", "supersedes", "related_to"}


def local_json(path, limit=65536):
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, "rb") as stream:
            require(stat.S_ISREG(os.fstat(stream.fileno()).st_mode), "INVALID", "Expected a regular JSON file")
            raw = stream.read(limit + 1)
        require(len(raw) <= limit, "INVALID", "JSON file exceeds limit")
        def no_duplicate_keys(pairs):
            result = {}
            for key, value in pairs:
                require(key not in result, "INVALID", "Duplicate JSON key")
                result[key] = value
            return result
        return json.loads(raw.decode("utf-8"), object_pairs_hook=no_duplicate_keys)
    except (ValueError, OSError, RecursionError):
        raise Error("INVALID", "Cannot read the supplied UTF-8 JSON file") from None


def replay(db, kind, key, sha):
    require(valid_text(key, 128), "INVALID", "Invalid idempotency key")
    row = db.execute("SELECT * FROM requests WHERE kind=? AND key=?", (kind, key)).fetchone()
    if row:
        require(row["sha256"] == sha, "CONFLICT", "Idempotency key was used with different input")
        return json.loads(row["result"])
    return None


def record_request(db, kind, key, sha, result):
    db.execute("INSERT INTO requests VALUES(?,?,?,?)", (kind, key, sha, packed(result)))
    return result


def verified_member(db, ws, path, generation, source):
    relative(path)
    row = db.execute("""SELECT m.*,r.sha256,r.blob FROM visible_members m JOIN revisions r USING(rev)
      WHERE m.g=? AND m.path=? AND m.status='indexed'""", (generation, path)).fetchone()
    require(row, "NOT_FOUND", "Reference is outside the indexed generation")
    verify(ws, source, row)
    return row


def handoff(ws, data, key):
    require(isinstance(data, dict) and REQUIRED <= data.keys() <= REQUIRED | OPTIONAL,
            "INVALID", "Handoff fields are incomplete or unknown")
    workspace_name(data["project"])
    for field in REQUIRED - {"refs"} | OPTIONAL - {"governed_by"}:
        value = data.get(field)
        require(valid_text(value, 2000) or (value is None and field in OPTIONAL), "INVALID",
                "Handoff contains an invalid field")
    for kind_field in ("task_kind", "kind"):
        require(data.get(kind_field) in (None, "repair", "release"), "INVALID",
                "Task kind must be repair or release")
    require(data.get("event") in (None, *tasks.EVENTS), "INVALID", "Unknown task event")
    require(data.get("status") in (None, *tasks.STATES), "INVALID",
            "Task status must be open, blocked, done or abandoned")
    require(data.get("task_id") is None or len(data["task_id"]) <= 64, "INVALID", "Task id is too long")
    refs = data["refs"]
    require(isinstance(refs, list) and len(refs) <= 20, "INVALID", "Invalid handoff references")
    governing = data.get("governed_by") or []
    require(isinstance(governing, list) and len(governing) <= 20, "INVALID", "Invalid governing references")
    for path in [*refs, *governing]:
        relative(path)
    sha = fingerprint(data)
    with ws.writer(), ws.database() as db, transaction(db, write=True), ws.source() as source:
        assert_reconciled(db)
        cached = replay(db, "handoff", key, sha)
        if cached:
            return cached
        base = current(db)
        from .scope import normalized
        alias_row = db.execute(
            "SELECT project FROM project_aliases WHERE alias=? AND g<=?",
            (normalized(data["project"]), base),
        ).fetchone()
        require(not alias_row or alias_row["project"] == data["project"], "CONFLICT",
                "Project name collides with an existing alias")
        bindings = []
        for path in dict.fromkeys([*refs, *governing]):
            row = verified_member(db, ws, path, base, source)
            bindings.append({"path": path, "document_id": row["doc"], "revision_id": row["rev"],
                             "sha256": row["sha256"], "governed": path in governing})
        generation = advance(db, ws, "handoff", copy=True)
        record, author, created = uid(), getpass.getuser(), utc()
        db.execute("""INSERT INTO handoffs(id,g,payload,refs,sha256,author,created)
          VALUES(?,?,?,?,?,?,?)""", (record, generation, packed(data), packed(bindings),
                                     sha, author, created))
        event = tasks.apply(db, data, record, generation, author, created)
        return record_request(db, "handoff", key, sha,
                              {"handoff_id": record, "generation": generation, **event})


def review(ws, document, revision, authority, reason="Local operator review"):
    require(authority in {"approved", "superseded", "proposal", "draft", "unknown",
                          "implementation", "test_source"} and valid_text(reason, 2000),
            "INVALID", "Invalid review fields")
    with ws.writer(), ws.database() as db, transaction(db, write=True), ws.source() as source:
        assert_reconciled(db)
        base = current(db)
        row = db.execute("SELECT path FROM visible_members WHERE g=? AND doc=? AND rev=? AND status='indexed'",
                         (base, document, revision)).fetchone()
        require(row, "STALE", "Only a current revision can be reviewed")
        verified_member(db, ws, row["path"], base, source)
        gen = advance(db, ws, "review", copy=True)
        db.execute("UPDATE assertions SET valid_to=? WHERE rev=? AND valid_to IS NULL", (gen, revision))
        decision_id = uid()
        db.execute("INSERT INTO assertions VALUES(?,?,?,NULL,?,?,?,NULL)",
                   (decision_id, revision, authority, getpass.getuser(), reason, gen))
        return {"decision_id": decision_id, "generation": gen}


def relate(ws, subject, target, relation, basis):
    require(relation in RELATIONS and subject != target and valid_text(basis, 2000),
            "INVALID", "Invalid relationship")
    with ws.writer(), ws.database() as db, transaction(db, write=True), ws.source() as source:
        assert_reconciled(db)
        base = current(db)
        for rev in (subject, target):
            entry = db.execute("SELECT path FROM visible_members WHERE g=? AND rev=?", (base, rev)).fetchone()
            require(entry, "STALE", "Relationship requires current revisions")
            verified_member(db, ws, entry["path"], base, source)
        existing = db.execute("""SELECT id FROM edges WHERE subject=? AND target=? AND relation=?
                              AND revoked_g IS NULL""",
                              (subject, target, relation)).fetchone()
        if existing:
            return {"relationship_id": existing["id"], "generation": base}
        if relation == "supersedes":
            cycle = db.execute("""WITH RECURSIVE trail(rev) AS (
              SELECT ? UNION SELECT e.target FROM edges e JOIN trail ON e.subject=trail.rev
              WHERE e.relation='supersedes' AND e.revoked_g IS NULL
            ) SELECT 1 FROM trail WHERE rev=?""", (target, subject)).fetchone()
            require(not cycle, "CONFLICT", "Supersession cycle")
        gen = advance(db, ws, "relate", copy=True)
        edge = uid()
        db.execute("""INSERT INTO edges(id,subject,target,relation,basis,reviewed,valid_from)
          VALUES(?,?,?,?,?,1,?)""", (edge, subject, target, relation, basis, gen))
        return {"relationship_id": edge, "generation": gen}


def observe(ws, document, revision, command, environment, result, dependencies=None, report=None, log=None):
    """Record an operator-supplied observation. This operation never runs the command."""
    require(valid_text(command, 2000) and valid_text(environment, 1000)
            and valid_text(result, 1000), "INVALID", "Observation fields are malformed")
    require(report is not None or log is None, "INVALID", "A run log needs a run report")
    stored = validate_observation(ws, document, revision, command, environment, result,
                                  report=report, log=log)
    report_digest = fingerprint([revision, command, environment, stored]) if stored else None
    with ws.writer(), ws.database() as db, transaction(db, write=True), ws.source() as source:
        assert_reconciled(db)
        base = current(db)
        row = db.execute("SELECT path FROM visible_members WHERE g=? AND doc=? AND rev=? AND status='indexed'",
                         (base, document, revision)).fetchone()
        require(row, "STALE", "Observation must reference a current revision")
        verified_member(db, ws, row["path"], base, source)
        from .freshness import input_digest

        project = project_key(db, row["path"], base) or None
        owner = project or ""
        if stored and not stored.get("conflict_reasons"):
            exec_id = stored.get("execution_id")
            repeated = (db.execute("SELECT report_digest FROM executions WHERE project=? AND execution_id=?",
                                   (owner, exec_id)).fetchone() if exec_id else None)
            repeated = repeated or db.execute(
                "SELECT report_digest FROM executions WHERE project=? AND report_digest=?",
                (owner, report_digest),
            ).fetchone()
            if repeated and repeated["report_digest"] == report_digest:
                return ingest_observation(
                    db, ws, generation=base, project=project, revision=revision,
                    command=command, environment=environment, result=result,
                    stored=stored, report_digest=report_digest, tested=None, dependencies=dependencies,
                )
        if dependencies is not None:
            require(isinstance(dependencies, (list, tuple)) and len(dependencies) <= 1000,
                    "INVALID", "Invalid observed-test dependencies")
            dependencies = sorted(set(dependencies) | {row["path"]})
            for path in dependencies:
                relative(path)
        newest = []
        tested = input_digest(db, ws, base, dependencies, project, newest=newest)
        if stored:
            stored["inputs_predate_run"] = bool(tested) and max(newest, default=0) / 1e9 <= stored["started_at"]
        generation = advance(db, ws, "observed-result", copy=True)
        return ingest_observation(
            db, ws, generation=generation, project=project, revision=revision,
            command=command, environment=environment, result=result,
            stored=stored, report_digest=report_digest, tested=tested, dependencies=dependencies,
        )
