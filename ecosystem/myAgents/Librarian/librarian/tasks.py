"""Task state. A handoff is a saved message; only a task event changes what a worker is told."""
import json

from .common import Error, fingerprint, require, uid, valid_text
from .scope import normalized

STATES = ("open", "blocked", "done", "abandoned")
CLOSED = ("done", "abandoned")
EVENTS = ("create", "update", "note", "block", "unblock", "complete", "abandon", "reopen")
_STATUS_AFTER = {"block": "blocked", "unblock": "open", "complete": "done", "abandon": "abandoned",
                 "reopen": "open"}
_FROM_STATUS = {"done": "complete", "abandoned": "abandon", "blocked": "block"}


def derived_id(data):
    return "g-" + fingerprint([data["project"], normalized(data["goal"])])[:16]


def find(db, project, task_id):
    return db.execute("SELECT * FROM tasks WHERE project=? AND task_id=?", (project, task_id)).fetchone()


def _matching(db, data):
    """The task a handoff without a task id is about, if there is one."""
    row = find(db, data["project"], derived_id(data))
    if row:
        return row
    goal = normalized(data["goal"])
    return db.execute("SELECT * FROM tasks WHERE project=? AND goal=? ORDER BY task_id LIMIT 1",
                      (data["project"], goal)).fetchone()


def _non_empty_text(value, maximum=2000):
    return valid_text(value, maximum) and bool(value.strip())


def _head_payload(db, event_id):
    row = db.execute("""SELECT h.payload FROM task_events e JOIN handoffs h ON h.id=e.handoff
      WHERE e.event_id=?""", (event_id,)).fetchone()
    return json.loads(row["payload"]) if row else {}


def present(row, data):
    """Canonical task display summary: blocked and closed tasks withhold next; any task still in play exposes its blocker."""
    status = row["status"]
    withheld = status == "blocked" or status in CLOSED
    blocker = data.get("blocker") if status not in CLOSED else None
    result = {
        "task_id": row["task_id"],
        "event_id": row["event_id"] if "event_id" in row.keys() else row["head"],
        "status": status,
        "blocker": blocker,
        "next": None if withheld else data.get("next"),
        "next_withheld": withheld,
    }
    if "review" in row.keys() and row["review"]:
        result["review"] = row["review"]
    return result


def _apply_result(task_id, event_id, kind, status, head_event, head_payload, review=None):
    result = {
        "task_id": task_id,
        "event_id": event_id,
        "recorded_as": kind,
        "head_event": head_event,
        "status": status,
        "next_withheld": status == "blocked" or status in CLOSED,
    }
    if status == "blocked":
        result["blocker"] = head_payload.get("blocker")
    if review:
        result["review"] = review
    return result


def _transition(db, row, data, requested):
    """The event kind and resulting status for a change to an existing task."""
    status, wanted = row["status"], data.get("status")
    kind = requested or _FROM_STATUS.get(wanted)
    if not kind:
        if wanted == "open":
            kind = {"blocked": "unblock", "done": "reopen", "abandoned": "reopen"}.get(status, "update")
        else:
            kind = "update"
    after = _STATUS_AFTER.get(kind, status)
    require(wanted is None or kind == "note" or wanted == after, "INVALID",
            "The status does not agree with the event")
    if kind == "note":
        require(wanted is None or wanted == status, "INVALID",
                "A note cannot change the task status")
        return kind, status
    if status in CLOSED:
        require(kind == "reopen", "CONFLICT", "The task is closed. Reopen it with a reason first.")
        require(_non_empty_text(data.get("reason"), 2000), "INVALID",
                "Reopening a task needs a reason")
    else:
        require(kind != "reopen", "CONFLICT", "Only a closed task can be reopened")
        require(kind != "unblock" or status == "blocked", "CONFLICT", "The task is not blocked")
        if kind == "unblock":
            require(_non_empty_text(data.get("reason"), 2000), "INVALID",
                    "Unblocking a task needs a resolution reason")
    if after == "blocked":
        require(_non_empty_text(data.get("blocker"), 2000), "INVALID",
                "Blocking a task needs a blocker")
    if status == "blocked" and kind in ("update", "block"):
        require(data["next"] == _head_payload(db, row["head"]).get("next"), "CONFLICT",
                "The task is blocked. Unblock it before giving a new next step.")
    return kind, after


def apply(db, data, handoff_id, generation, actor, created):
    """Record one handoff against its task, inside the caller's write transaction."""
    require(isinstance(data, dict), "INVALID", "Handoff payload must be an object")
    project, explicit = data.get("project"), data.get("task_id")
    require(_non_empty_text(project, 2000), "INVALID", "Project is required")
    require(_non_empty_text(data.get("goal"), 2000), "INVALID", "Goal is required")
    require(_non_empty_text(data.get("next"), 2000), "INVALID", "Next step is required")
    require(explicit is None or _non_empty_text(explicit, 64), "INVALID", "Invalid task_id")
    expected, requested = data.get("expected_event"), data.get("event")
    require(expected is None or _non_empty_text(expected, 200), "INVALID", "Invalid expected_event")
    require(requested in (None, *EVENTS), "INVALID", "Unknown task event")
    wanted = data.get("status")
    require(wanted in (None, *STATES), "INVALID",
            "Task status must be open, blocked, done or abandoned")
    if data.get("blocker") is not None:
        require(valid_text(data["blocker"], 2000), "INVALID", "Invalid blocker")
    if data.get("reason") is not None:
        require(valid_text(data["reason"], 2000), "INVALID", "Invalid reason")
    if expected is not None:
        require(explicit is not None, "INVALID", "Give task_id together with expected_event")
    recorded = db.execute("SELECT * FROM task_events WHERE handoff=?", (handoff_id,)).fetchone()
    if recorded:
        recorded_payload = _head_payload(db, recorded["event_id"])
        require(recorded_payload == data, "CONFLICT", "Handoff was already applied with different data")
        task_row = find(db, recorded["project"], recorded["task_id"])
        head_event = task_row["head"] if task_row else recorded["event_id"]
        head_payload = _head_payload(db, head_event) if recorded["kind"] == "note" else recorded_payload
        return _apply_result(recorded["task_id"], recorded["event_id"], recorded["kind"],
                             recorded["status"], head_event, head_payload, recorded["review"])
    row = find(db, project, explicit) if explicit else _matching(db, data)
    event_id = uid()
    if not row:
        if requested == "create":
            require(expected is None, "INVALID", "Cannot give expected_event when creating a task")
        else:
            require(expected is None and requested is None, "CONFLICT",
                    "There is no such task to change")
        task_id, kind = explicit or derived_id(data), "create"
        status, prior, review = wanted or "open", None, None
        if status == "blocked":
            require(_non_empty_text(data.get("blocker"), 2000), "INVALID",
                    "Creation of a blocked task needs a non-empty blocker")
        db.execute("INSERT INTO tasks VALUES(?,?,?,?,?)",
                   (project, task_id, normalized(data["goal"]), event_id, status))
    else:
        task_id, prior = row["task_id"], row["head"]
        require(requested != "create", "CONFLICT", "The task already exists")
        earlier = db.execute("SELECT review FROM task_events WHERE event_id=?", (prior,)).fetchone()
        review = earlier["review"] if earlier else None
        if expected is None:
            require(requested in (None, "note"), "INVALID",
                    "Give task_id and expected_event to change a task")
            require(wanted is None or wanted == row["status"], "INVALID",
                    "Give task_id and expected_event to change a task")
            kind, status = "note", row["status"]
        else:
            require(expected == row["head"], "CONFLICT",
                    "The task has moved on. Read it again and retry with its current event.")
            kind, status = _transition(db, row, data, requested)
        if kind != "note":
            db.execute("UPDATE tasks SET head=?,status=?,goal=? WHERE project=? AND task_id=?",
                       (event_id, status, normalized(data["goal"]), project, task_id))
    db.execute("""INSERT INTO task_events(event_id,project,task_id,prior,kind,status,handoff,actor,reason,review,g,created)
      VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""", (event_id, project, task_id, prior, kind, status, handoff_id,
                                          actor, data.get("reason"), review, generation, created))
    head_event = prior if kind == "note" else event_id
    head_payload = _head_payload(db, prior) if kind == "note" else data
    return _apply_result(task_id, event_id, kind, status, head_event, head_payload, review)


def import_legacy(db, row):
    """Replay one handoff written by an earlier release, assuming nothing it did not say."""
    data = json.loads(row["payload"])
    project, task_id = data["project"], data.get("task_id") or derived_id(data)
    wanted, known = data.get("status"), find(db, project, task_id)
    event_id, review, prior = uid(), None, None
    if not known:
        kind, status = "create", wanted or "open"
        if status == "blocked" and not _non_empty_text(data.get("blocker"), 2000):
            review = "blocked_without_a_blocker"
        db.execute("INSERT INTO tasks VALUES(?,?,?,?,?)",
                   (project, task_id, normalized(data["goal"]), event_id, status))
    else:
        prior, status, kind = known["head"], known["status"], "update"
        if status in CLOSED:
            if wanted == "open":
                kind, status = "reopen", "open"
                if not _non_empty_text(data.get("reason"), 2000):
                    review = "reopened_without_a_reason"
            else:
                kind = "note"
        elif status == "blocked" and wanted is None:
            review = "new_step_while_blocked"
        elif wanted:
            status = wanted
            kind = _FROM_STATUS.get(wanted, "unblock" if known["status"] == "blocked" else "update")
            if kind == "unblock" and not _non_empty_text(data.get("reason"), 2000):
                review = "unblocked_without_a_reason"
            elif status == "blocked" and not _non_empty_text(data.get("blocker"), 2000):
                review = "blocked_without_a_blocker"
        if kind != "note":
            # A doubt stays on the task until someone records a new event against it.
            earlier = db.execute("SELECT review FROM task_events WHERE event_id=?", (prior,)).fetchone()
            review = review or (earlier["review"] if earlier else None)
            db.execute("UPDATE tasks SET head=?,status=?,goal=? WHERE project=? AND task_id=?",
                       (event_id, status, normalized(data["goal"]), project, task_id))
    db.execute("""INSERT INTO task_events(event_id,project,task_id,prior,kind,status,handoff,actor,review,g,created)
      VALUES(?,?,?,?,?,?,?,?,?,?,?)""", (event_id, project, task_id, prior, kind, status, row["id"],
                                        row["author"], review, row["g"], row["created"]))


def flag_ambiguous(db):
    """Two ids for one goal where one was only derived: nobody can say which is current."""
    pairs = db.execute("""SELECT project, goal FROM tasks WHERE status NOT IN ('done','abandoned')
      GROUP BY project, goal HAVING count(*)>1
      AND sum(CASE WHEN task_id LIKE 'g-%' AND length(task_id)=18 THEN 1 ELSE 0 END)>0""").fetchall()
    for project, goal in pairs:
        db.execute("""UPDATE task_events SET review='ambiguous_task_identity' WHERE event_id IN
          (SELECT head FROM tasks WHERE project=? AND goal=?)""", (project, goal))


def events(db, generation, notes=False):
    """Every task event visible at a generation, newest first, with its handoff."""
    rows = db.execute("""SELECT e.event_id,e.task_id,e.kind,e.status,e.review,e.reason AS event_reason,
      h.id,h.payload,h.refs,h.created,h.sequence,h.g FROM task_events e JOIN handoffs h ON h.id=e.handoff
      WHERE e.g<=? ORDER BY e.sequence DESC""", (generation,))
    return [(row, json.loads(row["payload"])) for row in rows if notes or row["kind"] != "note"]


def heads(db, generation):
    """The event that speaks for each task at a generation."""
    latest = {}
    for row, data in events(db, generation):
        latest.setdefault((data["project"], row["task_id"]), (row, data))
    return latest
