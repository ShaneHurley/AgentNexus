"""Task/chat/repository routing scopes and durable deactivation barriers.

Activation routes work; it never supplies plan, tool, billing or spending authority.
Scope changes are serialized in the same SQLite authority used for dispatch.
"""
from __future__ import annotations
from .inputs import task_inventory,snapshot_hash,selected,envelope_scope

import json

from .errors import require
from .project import inventory
from .util import canonical, digest, now

TERMINAL = {"ACCEPTED", "SIMULATED", "ANSWERED", "CANCELLED", "FAILED"}


def scope_key(scope, scope_id):
    require(scope in {"task", "chat", "repository"}, "ACTIVATION_SCOPE", "Unknown activation scope")
    require(isinstance(scope_id, str) and 0 < len(scope_id) <= 512 and "\x00" not in scope_id,
            "ACTIVATION_SCOPE", "Task/chat activation requires a bounded explicit scope ID")
    if scope == "repository":
        require(scope_id == "repository", "ACTIVATION_SCOPE", "Repository scope uses the repository identity")
    return "activation:" + scope + ":" + scope_id


def record(db, scope, scope_id):
    row = db.execute("SELECT value FROM metadata WHERE key=?", (scope_key(scope, scope_id),)).fetchone()
    if row is None:
        return None
    try:
        value = json.loads(row[0])
    except ValueError:
        value = None
    require(isinstance(value, dict) and value.get("schema") == "activation/v1" and
            value.get("scope") == scope and value.get("scope_id") == scope_id and
            type(value.get("generation")) is int and type(value.get("sequence")) is int and type(value.get("active")) is bool,
            "ACTIVATION_VERSION", "Legacy or malformed activation metadata requires explicit activation")
    return value


def set_record(db, project_id, scope, scope_id, active, *, force=False):
    old = record(db, scope, scope_id)
    if not force and old is not None and old["active"] == active:
        return old
    clock = db.execute("SELECT value FROM metadata WHERE key='activation_sequence'").fetchone()
    sequence = int(clock[0]) + 1 if clock else 1
    db.execute("INSERT OR REPLACE INTO metadata VALUES('activation_sequence',?)", (str(sequence),))
    value = {"schema": "activation/v1", "project_id": project_id, "scope": scope, "scope_id": scope_id,
             "generation": (old["generation"] if old else 0) + 1, "sequence": sequence, "active": active, "updated_at": now()}
    db.execute("INSERT OR REPLACE INTO metadata VALUES(?,?)", (scope_key(scope, scope_id), canonical(value)))
    return value


def reference(value):
    return {key: value[key] for key in ("scope", "scope_id", "generation")}


def choose(db, project_id, task_id, *, chat_id=None, activation_id=None, create_default=False):
    """Specific explicit activation can override a broader inactive scope.

    Deactivation also tombstones affected specific scopes, so an old task pointer
    cannot accidentally override a later chat/repository stop instruction.
    """
    candidates = [("task", task_id)]
    if activation_id is not None and activation_id != task_id:
        candidates.append(("task", activation_id))
    if chat_id is not None:
        candidates.append(("chat", chat_id))
    candidates.append(("repository", "repository"))
    values = [value for scope, scope_id in candidates if (value := record(db, scope, scope_id)) is not None]
    require(all(value["project_id"] == project_id for value in values), "ACTIVATION_BINDING", "Scope belongs to another project")
    if activation_id is not None:
        require(record(db, "task", activation_id) is not None, "ACTIVATION_INACTIVE", "Explicit task activation ID is unavailable")
    barrier = max((value["sequence"] for value in values if not value["active"]), default=-1)
    for value in values:
        if value["active"] and value["sequence"] > barrier:
            return reference(value)
    require(not values and create_default, "ACTIVATION_INACTIVE", "No active scope covers this task; explicitly activate before routing/resuming work")
    return reference(set_record(db, project_id, "task", task_id, True))


def ensure_active(db, project_id, task_id, body):
    selected = body.get("activation")
    require(isinstance(selected, dict), "ACTIVATION_BINDING", "Task lacks a runtime activation binding")
    value = record(db, selected["scope"], selected["scope_id"])
    require(value and value["project_id"] == project_id and value["active"] and
            value["generation"] == selected["generation"], "ACTIVATION_INACTIVE", "Task activation is inactive or superseded")
    resolved = choose(db, project_id, task_id, chat_id=body.get("chat_id"), activation_id=body.get("activation_id"))
    require(resolved == selected, "ACTIVATION_INACTIVE", "Activation selection changed; resume through the current routing scope")


def activate(store, scope, scope_id):
    with store.transaction() as db:
        value = set_record(db, store.project_id, scope, scope_id, True, force=True)
        # Explicit task activation is also the migration boundary for early
        # candidate tasks without an activation binding. No plan grant is added.
        if scope == "task":
            row = db.execute("SELECT body FROM tasks WHERE id=?", (scope_id,)).fetchone()
            if row:
                body = json.loads(row[0])
                if "activation" not in body:
                    body.update(activation=reference(value), chat_id=None, activation_id=None)
                    db.execute("UPDATE tasks SET body=?,revision=revision+1 WHERE id=?", (canonical(body), scope_id))
        for row in db.execute("SELECT id,body,status FROM tasks").fetchall():
            body = json.loads(row["body"])
            selected = body.get("activation", {})
            affected = scope == "repository" or scope == "chat" and body.get("chat_id") == scope_id or scope == "task" and (
                row["id"] == scope_id or body.get("activation_id") == scope_id or selected.get("scope") == "task" and selected.get("scope_id") == scope_id)
            if affected and row["status"] not in TERMINAL | {"PAUSED", "CHECKPOINTED", "UNCERTAIN"}:
                body["activation"] = choose(db, store.project_id, row["id"], chat_id=body.get("chat_id"), activation_id=body.get("activation_id"))
                db.execute("UPDATE tasks SET body=?,revision=revision+1 WHERE id=?", (canonical(body), row["id"]))
        store.event(db, scope_id if scope == "task" else "__activation__", "scope_activated", activation=reference(value))
    return {"status": "ACTIVATED", **value, "authority": "routing only; existing task remains paused until explicit resume"}


def deactivate(store, scope, scope_id):
    from .errors import Mark2Error
    results = []
    # Persist stop/epoch barriers before any scan or checkpoint I/O. An
    # unreadable/oversized workspace must never prevent the stop instruction.
    with store.transaction() as db:
        value = set_record(db, store.project_id, scope, scope_id, False, force=True)
        tasks = db.execute("SELECT * FROM tasks ORDER BY id").fetchall()
        for row in tasks:
            body = json.loads(row["body"])
            binding = body.get("activation", {})
            affected = scope == "repository" or (scope == "chat" and body.get("chat_id") == scope_id) or (
                scope == "task" and (row["id"] == scope_id or body.get("activation_id") == scope_id or binding.get("scope") == "task" and binding.get("scope_id") == scope_id))
            if not affected or row["status"] in TERMINAL:
                continue
            # Exact task barriers ensure old narrower pointers cannot survive a
            # broader stop instruction. Other chats/projects are untouched.
            set_record(db, store.project_id, "task", row["id"], False)
            operations = db.execute("SELECT key,state FROM invocations WHERE task_id=?", (row["id"],)).fetchall()
            uncertain = [op["key"] for op in operations if op["state"] != "complete"]
            status = "UNCERTAIN" if uncertain or row["status"] == "UNCERTAIN" else "PAUSED"
            epoch, revision = row["epoch"] + 1, row["revision"] + 1
            body["suspension"] = {"scope": scope, "scope_id": scope_id, "generation": value["generation"]}
            body.pop("pause_checkpoint", None)
            body["pause_checkpoint_pending"] = True
            db.execute("UPDATE tasks SET body=?,status=?,epoch=?,revision=? WHERE id=?", (canonical(body), status, epoch, revision, row["id"]))
            store.event(db, row["id"], "scope_deactivated", prior_state=row["status"], state=status,
                        epoch=epoch, activation=reference(value))
            results.append({"task_id": row["id"], "status": status, "cancellation_epoch": epoch, "checkpoint": None})
        if scope == "repository":
            # Future starts must not be routed by stale chat/task activations.
            for row in db.execute("SELECT key,value FROM metadata WHERE key LIKE 'activation:%'").fetchall():
                old = json.loads(row["value"])
                set_record(db, store.project_id, old["scope"], old["scope_id"], False)
    for item in results:
        try:
            saved = finalize_pause_checkpoint(store, item["task_id"], expected_epoch=item["cancellation_epoch"])
            item.update(saved)
        except (Mark2Error, OSError) as error:
            item["checkpoint_error"] = error.code if isinstance(error, Mark2Error) else type(error).__name__
            item["manual_command"] = "mark2 checkpoint --project " + json.dumps(str(store.root)) + " --task " + item["task_id"] + ' --next-action "resume after resolving checkpoint prerequisite"'
    return {"status": "DEACTIVATED", "scope": scope, "scope_id": scope_id, "tasks": results,
            "pending_wakes": "inert by activation generation and cancellation epoch"}


def finalize_pause_checkpoint(store, task_id, *, expected_epoch=None, next_action="reactivate the intended scope, then resume this preserved task"):
    from .contracts import validate
    with store.control(task_id):
        row = store.task(task_id)
        body = json.loads(row["body"])
        require(row["status"] in {"PAUSED", "UNCERTAIN"} and body.get("suspension"), "PAUSE_MISSING", "Task has no preserved scope pause")
        require(expected_epoch is None or row["epoch"] == expected_epoch, "PAUSE_SUPERSEDED", "A newer stop instruction supersedes this checkpoint request")
        snapshot = snapshot_hash(store,body,task_inventory(store,body,full_inventory=inventory))
        with store.connect() as db:
            operations = db.execute("SELECT key,state FROM invocations WHERE task_id=?", (task_id,)).fetchall()
        uncertain = [op["key"] for op in operations if op["state"] != "complete"]
        require(row["status"] == "UNCERTAIN" or not uncertain and snapshot == snapshot_hash(store,body,body["current_inventory"]),
                "WORKSPACE_STALE", "Settled pause snapshot changed; preserve the stop and inspect before checkpointing")
        body.pop("pause_checkpoint", None)
        body.pop("pause_checkpoint_pending", None)
        checkpoint = {"schema": "pause-checkpoint/v2" if selected(body) else "pause-checkpoint/v1", "task_id": task_id, "project_id": store.project_id,
                      "task_body_ref": store.artifact(body), "workspace_snapshot": snapshot, "prior_status": row["status"],
                      "cancellation_epoch": row["epoch"], "state_revision": row["revision"] + 1, "activation": body.get("activation"),
                      "uncertain_operations": uncertain, "next_action": next_action}
        checkpoint.update(envelope_scope(body,"checkpoint"))
        validate(checkpoint)
        checkpoint_ref = store.artifact(checkpoint)
        body["pause_checkpoint"] = checkpoint_ref
        continuation = {"schema": "continuation/v1", "task_id": task_id, "checkpoint_ref": checkpoint_ref, "scheduler_id": None,
                        "generation": checkpoint["state_revision"], "cancellation_epoch": row["epoch"], "eligible_at": None,
                        "eligibility_evidence": [], "status": "blocked" if row["status"] == "UNCERTAIN" else "manual"}
        validate(continuation)
        with store.transaction() as db:
            db.execute("UPDATE tasks SET body=?,revision=revision+1 WHERE id=? AND epoch=? AND revision=?",
                       (canonical(body), task_id, row["epoch"], row["revision"]))
            require(db.execute("SELECT changes()").fetchone()[0] == 1, "STATE_RACE", "Task changed during pause checkpoint capture")
            db.execute("INSERT INTO continuations VALUES(?,?,?)", (checkpoint_ref, task_id, canonical(continuation)))
            store.event(db, task_id, "scope_pause_checkpoint", artifact=checkpoint_ref, state=row["status"])
            from .history import History
            History(store).add("Scope paused: " + next_action[:3000], "blocker", {},
                               task_pin={"task_id": task_id, "revision": row["revision"] + 1, "epoch": row["epoch"], "status": row["status"]}, evidence_refs=[checkpoint_ref], db=db)
        return {"checkpoint": checkpoint_ref, "status": row["status"],
                "manual_command": "mark2 resume --project " + json.dumps(str(store.root)) + " --task " + task_id + " --checkpoint " + checkpoint_ref}
