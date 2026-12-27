"""Durable scan queue with fenced lease tokens."""
import json
import sqlite3
import time

from .common import Error, fingerprint, packed, require, uid, utc, valid_text
from .records import replay, record_request, verified_member
from .config import relative, excluded, workspace_name
from .scan import scan
from .store import _has_table, current, lock, transaction

LEASE = 120
DELAYS = (1, 5, 30)


def enqueue(db, name, key, payload):
    sha = fingerprint(payload)
    previous = db.execute("SELECT * FROM jobs WHERE key=?", (key,)).fetchone()
    if previous:
        require(previous["sha256"] == sha, "CONFLICT", "Job key has a different input")
        return previous["id"]
    job = uid()
    db.execute("""INSERT INTO jobs(id,kind,key,sha256,input,base_g,state,due,updated)
      VALUES(?,?,?,?,?,?,'queued',?,?)""", (job, name, key, sha, packed(payload),
                                          current(db), time.time(), utc()))
    db.execute("UPDATE workspace SET dirty=1")
    return job


def lease(db, owner, job=None, now=None):
    now = time.time() if now is None else now
    db.execute("""UPDATE jobs SET state='failed',error='lease-expired',updated=?
      WHERE state='running' AND lease<=? AND attempt>=4""", (utc(), now))
    row = db.execute("""SELECT id FROM jobs WHERE (? IS NULL OR id=?) AND attempt<4 AND
      ((state='queued' AND due<=?) OR (state='running' AND lease<=?))
      ORDER BY due,id LIMIT 1""", (job, job, now, now)).fetchone()
    if not row:
        return None
    token = uid()
    db.execute("""UPDATE jobs SET state='running',owner=?,token=?,lease=?,attempt=attempt+1,
      base_g=?,updated=? WHERE id=?""", (owner, token, now + LEASE, current(db), utc(), row["id"]))
    return db.execute("SELECT * FROM jobs WHERE id=?", (row["id"],)).fetchone()


def fence(db, job, now=None, expected_generation=None):
    now = time.time() if now is None else now
    current_job = db.execute("SELECT * FROM jobs WHERE id=?", (job["id"],)).fetchone()
    require(current_job and current_job["state"] == "running" and current_job["token"] == job["token"]
            and current_job["lease"] > now and current(db) ==
            (job["base_g"] if expected_generation is None else expected_generation),
            "STALE", "Worker lease or base generation changed")


def finish(db, job, data):
    # The publication transaction checked the lease when it began and has held the write lock since,
    # so no other worker can have taken the job. Expiry during a long publication is not a loss.
    fence(db, job, now=0, expected_generation=data["generation"])
    db.execute("""UPDATE jobs SET state='complete',result=?,updated=?,lease=NULL
      WHERE id=?""", (packed(data), utc(), job["id"]))


def job_status(db, identifier):
    row = db.execute("SELECT id,kind,state,attempt,updated,error,result FROM jobs WHERE id=?",
                     (identifier,)).fetchone()
    require(row, "NOT_FOUND", "Job is unknown")
    return {**dict(row), "result": json.loads(row["result"]) if row["result"] else None}


def recover_interrupted(ws) -> dict:
    """Inspect and mark unfinished jobs / refresh_journal entries for full reconciliation."""
    with ws.writer(), ws.database() as db, transaction(db, write=True):
        interrupted_journal = []
        if _has_table(db, "refresh_journal"):
            interrupted_journal = [
                row["op_id"]
                for row in db.execute(
                    "SELECT op_id FROM refresh_journal WHERE state IN ('started', 'staging', 'interrupted')"
                )
            ]
        stale_jobs = [
            row["id"]
            for row in db.execute("SELECT id FROM jobs WHERE state='running'")
        ]
        if stale_jobs:
            db.execute("UPDATE jobs SET state='queued', lease=NULL, due=?, updated=? WHERE state='running'",
                       (time.time(), utc()))
        if interrupted_journal:
            db.execute(
                "UPDATE refresh_journal SET state='interrupted' WHERE state IN ('started', 'staging')"
            )
        if interrupted_journal or stale_jobs:
            db.execute("UPDATE workspace SET dirty=1")
        return {"interrupted_journal": interrupted_journal, "requeued_jobs": stale_jobs}


def request_scan(ws, wait, full, lock_timeout=5):
    with lock(ws.directory / "writer.lock", timeout=lock_timeout), ws.database() as db, transaction(db, write=True):
        job = enqueue(db, "scan", "scan:" + uid(), {"full": full})
    return run_job(ws, job, lock_timeout=lock_timeout) if wait else {"job_id": job, "state": "queued"}


def run_job(ws, identifier=None, lock_timeout=5):
    with lock(ws.directory / "writer.lock", timeout=lock_timeout), ws.database() as db:
        interrupted_ops = []
        with transaction(db, write=True):
            job = lease(db, f"local:{uid()}", identifier)
            if not job:
                return job_status(db, identifier) if identifier else None
            op_id = None
            if _has_table(db, "refresh_journal"):
                interrupted_ops = [
                    row["op_id"]
                    for row in db.execute(
                        "SELECT op_id FROM refresh_journal WHERE state IN ('started', 'staging', 'interrupted') ORDER BY started_at"
                    )
                ]
                op_id = uid()
                db.execute(
                    """INSERT INTO refresh_journal(op_id, base_g, target_g, kind, state, summary, started_at, finished_at)
                       VALUES(?,?,NULL,?,'started','{}',?,NULL)""",
                    (op_id, current(db), job["kind"], utc()),
                )
        last_heartbeat = time.monotonic()

        def heartbeat():
            nonlocal last_heartbeat
            if time.monotonic() - last_heartbeat >= 30:
                with transaction(db, write=True):
                    fence(db, job)
                    db.execute("UPDATE jobs SET lease=?,updated=? WHERE id=?",
                               (time.time() + LEASE, utc(), job["id"]))
                last_heartbeat = time.monotonic()

        payload = json.loads(job["input"])
        run_full = payload.get("full", False) or bool(interrupted_ops)

        def publish(catalog, data):
            if job["kind"] == "register":
                if payload.get("grantee") is not None:
                    require_registration_grants(catalog, payload["path"], payload["metadata"],
                                                payload["grantee"])
                with ws.source() as source:
                    row = verified_member(catalog, ws, payload["path"], data["generation"], source)
                    require(row["sha256"] == payload["sha256"], "CONFLICT",
                            "Artifact bytes changed after registration")
                    references = payload.get("references")
                    require(references is not None, "CONFLICT", "Old registration needs a fresh key")
                    for original in references:
                        try:
                            ref = verified_member(catalog, ws, original["path"], data["generation"], source)
                        except Error as error:
                            raise Error("CONFLICT", "Registered source reference is no longer current") from error
                        require((ref["doc"], ref["rev"], ref["sha256"]) ==
                                (original["document_id"], original["revision_id"], original["sha256"]),
                                "CONFLICT", "Registered source reference changed")
                    catalog.execute("INSERT INTO artifacts VALUES(?,?,?,?,?,?,?)",
                                    (uid(), job["id"], row["rev"], row["path"],
                                     packed(payload["metadata"]), packed(references), utc()))
                    data.update(document_id=row["doc"], revision_id=row["rev"])
            finish(catalog, job, data)

        try:
            result = scan(ws, run_full, writer=False,
                          lease_check=lambda catalog: fence(catalog, job),
                          finish_job=publish, heartbeat=heartbeat,
                          journal_op_id=op_id, recovered_ops=interrupted_ops)
            return dict(result, job_id=job["id"])
        except (Error, OSError, sqlite3.Error) as error:
            code = error.code if isinstance(error, Error) else "UNAVAILABLE"
            with transaction(db, write=True):
                if op_id and _has_table(db, "refresh_journal"):
                    db.execute(
                        "UPDATE refresh_journal SET state='interrupted', summary=?, finished_at=? WHERE op_id=? AND state='started'",
                        (packed({"error": code, "message": str(error)[:400]}), utc(), op_id),
                    )
                row = db.execute("SELECT token FROM jobs WHERE id=?", (job["id"],)).fetchone()
                if row and row["token"] == job["token"]:
                    retry = code in ("STALE", "UNAVAILABLE") and job["attempt"] <= len(DELAYS)
                    due = time.time() + (DELAYS[job["attempt"] - 1] if retry else 0)
                    db.execute("UPDATE jobs SET state=?,error=?,due=?,lease=NULL,updated=? WHERE id=?",
                               ("queued" if retry else "failed", code, due, utc(), job["id"]))
            if isinstance(error, sqlite3.Error):
                raise Error("UNAVAILABLE", "Catalog database is temporarily busy") from error
            raise
        except BaseException as error:
            # Unexpected failures (and interrupts) must never leave a job stuck in 'running'.
            with transaction(db, write=True):
                if op_id and _has_table(db, "refresh_journal"):
                    db.execute(
                        "UPDATE refresh_journal SET state='interrupted', summary=?, finished_at=? WHERE op_id=? AND state IN ('started','staging')",
                        (packed({"error": type(error).__name__}), utc(), op_id),
                    )
                row = db.execute("SELECT token FROM jobs WHERE id=?", (job["id"],)).fetchone()
                if row and row["token"] == job["token"]:
                    db.execute("UPDATE jobs SET state='failed',error=?,lease=NULL,updated=? WHERE id=?",
                               ("INTERNAL", utc(), job["id"]))
            raise


def require_registration_grants(db, path, metadata, grantee):
    """A host principal may only register into, and from, projects it can read now."""
    from . import scope
    g = current(db)
    owners = {scope.project_key(db, item, g) for item in (path, *metadata.get("refs", []))}
    if "project" in metadata:
        try:
            owners.add(scope.explicit_project(db, g, metadata["project"]))
        except Error as error:
            if error.code != "INVALID":
                raise
            raise Error("DENIED", "Access denied by current project grant") from None
    owners.discard("")
    require(owners and all(scope.check_project_grant(db, owner, grantee=grantee)["allowed"]
                           for owner in owners), "DENIED", "Access denied by current project grant")


def registration(ws, path, metadata, key, grantee=None):
    parts = relative(path)
    require(not any(excluded(part) for part in parts), "DENIED", "Artifact path is excluded")
    require(isinstance(metadata, dict) and metadata.keys() <= {"project", "producer", "task", "status",
                                                               "refs", "artifact_id"},
            "INVALID", "Invalid registration fields")
    for field, value in metadata.items():
        if field == "refs":
            require(isinstance(value, list) and len(value) <= 20, "INVALID", "Invalid artifact references")
            for ref in value:
                require(not any(excluded(part) for part in relative(ref)), "DENIED", "Artifact reference excluded")
        else:
            require(valid_text(value, 1000), "INVALID", "Invalid registration metadata")
    require(metadata.get("status") not in {"approved", "superseded", "verified", "passed"},
            "DENIED", "Registration cannot approve or verify claims")
    if "project" in metadata:
        workspace_name(metadata["project"])
    with ws.writer(), ws.database() as db, transaction(db, write=True), ws.source() as source:
        if "project" in metadata:
            from .scope import normalized
            alias_row = db.execute(
                "SELECT project FROM project_aliases WHERE alias=? AND g<=?",
                (normalized(metadata["project"]), current(db)),
            ).fetchone()
            require(not alias_row or alias_row["project"] == metadata["project"], "CONFLICT",
                    "Project name collides with an existing alias")
        if grantee is not None:
            require_registration_grants(db, path, metadata, grantee)
        try:
            _, sha, _ = source.read(path)
        except OSError:
            raise Error("NOT_FOUND", "Artifact cannot be opened") from None
        existing = db.execute("SELECT result FROM requests WHERE kind='artifact' AND key=?", (key,)).fetchone()
        if existing:
            previous = json.loads(existing["result"])
            state = job_status(db, previous["job_id"])
            require(state["error"] not in {"restore-invalidated", "migration-invalidated"}, "CONFLICT",
                    "Previous registration was invalidated. Submit a fresh registration key.")
        references = []
        for path_ref in dict.fromkeys(metadata.get("refs", [])):
            ref = verified_member(db, ws, path_ref, current(db), source)
            references.append({"path": path_ref, "document_id": ref["doc"], "revision_id": ref["rev"],
                               "sha256": ref["sha256"]})
        data = {"path": path, "sha256": sha, "metadata": metadata, "references": references}
        if grantee is not None:
            data["grantee"] = grantee
        request_hash = fingerprint(data)
        cached = replay(db, "artifact", key, request_hash)
        if cached:
            return cached
        job = enqueue(db, "register", "artifact:" + key, data)
        row = db.execute("""SELECT m.doc,m.rev FROM visible_members m JOIN revisions r USING(rev)
          WHERE m.g=? AND m.path=? AND r.sha256=? AND m.status='indexed'""",
                         (current(db), path, sha)).fetchone()
        result = {"job_id": job, "document_id": row["doc"] if row else None,
                  "revision_id": row["rev"] if row else None}
        return record_request(db, "artifact", key, request_hash, result)
