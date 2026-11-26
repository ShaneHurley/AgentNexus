"""Crash-safe manual continuation; unknown outcomes are never automatically replayed."""
from __future__ import annotations
from .inputs import task_inventory,snapshot_hash,selected,envelope_scope,checkpoint_scope

from datetime import datetime
import json
import time

from .authority import Authority
from .contracts import validate
from .errors import require
from .project import inventory
from .resources import resource_hash
from .util import canonical, digest


def checkpoint(store, task_id, next_action, *, auth_pin=None, required_decisions=()):
    store.settle_crashed_reservations(task_id)
    current = store.task(task_id)
    if current["status"] in {"PAUSED", "UNCERTAIN"} and json.loads(current["body"]).get("suspension"):
        from .activation import finalize_pause_checkpoint
        return finalize_pause_checkpoint(store, task_id, next_action=next_action)
    task, body, plan, grant = Authority(store, task_id).records(allow_expired=True)
    require(task["status"] not in {"ACCEPTED", "SIMULATED", "ANSWERED", "CANCELLED", "FAILED"}, "TASK_TERMINAL", "Terminal task does not need a continuation checkpoint")
    with store.connect() as db:
        operations = db.execute("SELECT key,state FROM invocations WHERE task_id=?", (task_id,)).fetchall()
    from .provider_lifecycle import checkpoint_pins
    bindings_ref, observed_pin = checkpoint_pins(store, body)
    if observed_pin:
        require(auth_pin is None or auth_pin == observed_pin, "AUTH_CHANGED", "Checkpoint account pin comes from durable runtime observations")
        auth_pin = observed_pin
    value = {"schema": "checkpoint/v3" if selected(body) else "checkpoint/v2", "provider_bindings_ref": bindings_ref, "task_id": task_id, "project_id": store.project_id, "plan_hash": body["plan_hash"],
             "resource_hash": resource_hash(), "authorization_ref": grant["id"], "workspace_snapshot": snapshot_hash(store,body,task_inventory(store,body,full_inventory=inventory)),
             "original_request_hash": body["original_request_hash"], "steering_version": body["steering_version"], "cancellation_epoch": task["epoch"],
             "state_revision": task["revision"] + 1, "completed_operations": [row["key"] for row in operations if row["state"] == "complete"],
             "uncertain_operations": [row["key"] for row in operations if row["state"] != "complete"], "budget_remaining": task["remaining"],
             "auth_pin": auth_pin, "next_action": next_action, "required_decisions": list(required_decisions)}
    value.update(envelope_scope(body,"checkpoint"))
    validate(value)
    ref = store.artifact(value)
    continuation = {"schema": "continuation/v1", "task_id": task_id, "checkpoint_ref": ref, "scheduler_id": None,
                    "generation": task["revision"] + 1, "cancellation_epoch": task["epoch"], "eligible_at": None,
                    "eligibility_evidence": [], "status": "manual"}
    validate(continuation)
    with store.transaction() as db:
        # A lease owner must stop external dispatch before checkpointing.
        active = db.execute("SELECT 1 FROM leases WHERE task_id=? AND expires>?", (task_id, time.time())).fetchone()
        require(not active, "LEASE_BUSY", "Active owner must release before checkpoint")
        db.execute("UPDATE tasks SET status=?,revision=revision+1 WHERE id=? AND revision=?", ("UNCERTAIN" if value["uncertain_operations"] else "CHECKPOINTED", task_id, task["revision"]))
        require(db.execute("SELECT changes()").fetchone()[0] == 1, "STATE_RACE", "Task changed while checkpointing")
        db.execute("INSERT INTO continuations VALUES(?,?,?)", (ref, task_id, canonical(continuation)))
        store.event(db, task_id, "checkpoint", prior_state=task["status"], artifact=ref)
        from .history import History
        status = "UNCERTAIN" if value["uncertain_operations"] else "CHECKPOINTED"
        History(store).add("Checkpoint: " + next_action[:2800] + "; required decisions: " + "; ".join(required_decisions)[:600], "blocker", {},
                           task_pin={"task_id": task_id, "revision": task["revision"] + 1, "epoch": task["epoch"], "status": status}, evidence_refs=[ref], db=db)
    return {"checkpoint": ref, "provider_bindings_ref": bindings_ref, "auth_pin": auth_pin, "status": "UNCERTAIN" if value["uncertain_operations"] else "CHECKPOINTED",
            "manual_command": "mark2 resume --project " + json.dumps(str(store.root)) + " --task " + task_id + " --checkpoint " + ref,
            "automatic_wake": "unavailable; no scheduler installed"}


def resume(store, task_id, checkpoint_ref, *, auth_pin=None, quota_windows=(), scheduler_generation=None, refresh_auth=False, provider_resolver=None):
    store.settle_crashed_reservations(task_id)
    value = validate(json.loads(store.read_artifact(checkpoint_ref)))
    require(value["schema"] in {"checkpoint/v1", "checkpoint/v2", "checkpoint/v3", "pause-checkpoint/v1", "pause-checkpoint/v2"}, "CHECKPOINT_VERSION", "Unsupported continuation contract")
    if value["schema"] in {"pause-checkpoint/v1","pause-checkpoint/v2"}:
        return _resume_pause(store, task_id, checkpoint_ref, value, scheduler_generation=scheduler_generation, refresh_auth=refresh_auth, provider_resolver=provider_resolver)
    require(value["task_id"] == task_id and value["project_id"] == store.project_id, "CHECKPOINT_PROJECT", "Checkpoint belongs to another task/project")
    with store.control(task_id):
        task, body, plan, grant = Authority(store, task_id).records()
        checkpoint_scope(body,value)
        require(not body.get("cancel_requested"), "CANCELLED", "Cancelled work cannot inherit continuation authority")
        require(task["status"] in {"CHECKPOINTED", "PAUSED"}, "RESUME_INELIGIBLE", "Only paused/checkpointed settled tasks can resume")
        from .activation import choose
        with store.connect() as db:
            active = choose(db, store.project_id, task_id, chat_id=body.get("chat_id"), activation_id=body.get("activation_id"))
        require(scheduler_generation is None or active == body.get("activation"), "WAKE_STALE", "Old scheduled work cannot inherit a newly activated scope")
        is_idempotent_resume = (body.get("resumed_from") == checkpoint_ref and task["revision"] >= value["state_revision"])
        require(value["cancellation_epoch"] == task["epoch"] and (value["state_revision"] == task["revision"] or is_idempotent_resume), "CHECKPOINT_STALE", "Checkpoint generation or cancellation epoch changed")
        require(scheduler_generation is None or scheduler_generation == value["state_revision"], "WAKE_STALE", "Stale scheduler generation")
        require(value["plan_hash"] == body["plan_hash"] and value["authorization_ref"] == grant["id"] and value["resource_hash"] == resource_hash() and
                value["steering_version"] == body["steering_version"] and value["original_request_hash"] == body["original_request_hash"], "CHECKPOINT_STALE", "Intent, authority or runtime pins changed")
        require(value["workspace_snapshot"] == snapshot_hash(store,body,task_inventory(store,body,full_inventory=inventory)) == snapshot_hash(store,body,body["current_inventory"]), "WORKSPACE_STALE", "Workspace changed across sessions")
        from .provider_lifecycle import checkpoint_pins, refresh_for_resume
        _, durable_pin = checkpoint_pins(store, body)
        require(value["auth_pin"] == (durable_pin if durable_pin else auth_pin), "AUTH_CHANGED", "Saved account/route assessment changed")
        refreshed = refresh_for_resume(store, task_id, body, bindings_ref=value.get("provider_bindings_ref"), refresh=refresh_auth, resolver=provider_resolver)
        require(not value["required_decisions"], "DECISION_REQUIRED", "Checkpoint has unresolved required decisions")
        for window in quota_windows:
            require(window.get("status") == "available", "QUOTA_UNKNOWN", "Every limiting window must be available; unknown reset is not eligibility")
        with store.transaction() as db:
            pending = db.execute("SELECT key FROM invocations WHERE task_id=? AND state!='complete'", (task_id,)).fetchall()
            require(not pending and not value["uncertain_operations"], "RECONCILIATION_REQUIRED", "Reconcile unknown operations before resuming; no automatic replay")
            from .state import is_durable_execution, active_budget_remaining
            is_durable = is_durable_execution(task, body, grant)
            if is_durable:
                require(task["remaining"] > 0 and active_budget_remaining(task, body) > 0, "BUDGET_EXHAUSTED", "Saved operation/time allowance is exhausted")
                abs_dl = body.get("absolute_deadline")
                if abs_dl is not None:
                    abs_ts = abs_dl if isinstance(abs_dl, (int, float)) else datetime.fromisoformat(abs_dl).timestamp()
                    require(time.time() < abs_ts, "BUDGET_EXHAUSTED", "Absolute task deadline expired")
            else:
                require(task["remaining"] > 0 and task["deadline"] > time.time(), "BUDGET_EXHAUSTED", "Saved operation/time allowance is exhausted")
            body["activation"] = active
            if refreshed:
                body["provider_bindings"] = refreshed
            body.pop("provider_pause_pending", None)
            body["resumed_from"] = checkpoint_ref
            db.execute("UPDATE tasks SET body=?,status='READY_TO_BUILD',revision=revision+1 WHERE id=? AND revision=? AND epoch=?", (canonical(body), task_id, task["revision"], task["epoch"]))
            require(db.execute("SELECT changes()").fetchone()[0] == 1, "STATE_RACE", "Task changed while resuming")
            c_row = db.execute("SELECT body FROM continuations WHERE id=?", (checkpoint_ref,)).fetchone()
            if c_row:
                c_data = json.loads(c_row[0])
                c_data["consumed"] = True
                c_data["status"] = "consumed"
                db.execute("UPDATE continuations SET body=? WHERE id=?", (canonical(c_data), checkpoint_ref))
            store.event(db, task_id, "resumed", prior_state=task["status"], state="READY_TO_BUILD", checkpoint=checkpoint_ref)
        return {"task_id": task_id, "status": "READY_TO_BUILD", "next_action": value["next_action"], "provider_dispatch": False}


def _resume_pause(store, task_id, checkpoint_ref, value, *, scheduler_generation=None, refresh_auth=False, provider_resolver=None):
    """Resume either intake or approved work after an explicit scope reactivation."""
    store.settle_crashed_reservations(task_id)
    from .activation import choose
    require(value["task_id"] == task_id and value["project_id"] == store.project_id, "CHECKPOINT_PROJECT", "Pause checkpoint belongs to another task/project")
    with store.control(task_id):
        task = store.task(task_id)
        require(task["status"] == "PAUSED", "RESUME_INELIGIBLE", "Uncertain/cancelled/terminal work cannot resume as an ordinary scope pause")
        require(value["state_revision"] == task["revision"] and value["cancellation_epoch"] == task["epoch"], "CHECKPOINT_STALE", "Pause checkpoint epoch or revision changed")
        body = json.loads(task["body"])
        checkpoint_scope(body,value)
        from .installations import require_task_installation
        require_task_installation(store, body)
        require(not body.get("cancel_requested"), "CANCELLED", "Cancelled work cannot resume as a scope pause")
        body.pop("pause_checkpoint", None)
        require(body == json.loads(store.read_artifact(value["task_body_ref"])), "CHECKPOINT_STALE", "Preserved intent/plan/authority changed after scope pause")
        require(value["workspace_snapshot"] == snapshot_hash(store,body,task_inventory(store,body,full_inventory=inventory)) == snapshot_hash(store,body,body["current_inventory"]), "WORKSPACE_STALE", "Workspace changed while the scope was paused")
        if body.get("plan_hash") and body.get("authorization_ref"):
            Authority(store, task_id).records()
        from .state import is_durable_execution, active_budget_remaining
        grant_val = None
        if body.get("authorization_ref"):
            with store.connect() as db:
                a_row = db.execute("SELECT body FROM authorizations WHERE id=? AND task_id=?", (body["authorization_ref"], task_id)).fetchone()
            if a_row:
                grant_val = json.loads(a_row[0])
        is_durable = is_durable_execution(task, body, grant_val)
        if is_durable:
            require(task["remaining"] > 0 and active_budget_remaining(task, body) > 0, "BUDGET_EXHAUSTED", "Saved allowance expired; renew exact continuation authority before resuming")
            abs_dl = body.get("absolute_deadline")
            if abs_dl is not None:
                abs_ts = abs_dl if isinstance(abs_dl, (int, float)) else datetime.fromisoformat(abs_dl).timestamp()
                require(time.time() < abs_ts, "BUDGET_EXHAUSTED", "Absolute task deadline expired")
        else:
            require(task["remaining"] > 0 and task["deadline"] > time.time(), "BUDGET_EXHAUSTED", "Saved allowance expired; renew exact continuation authority before resuming")
        from .provider_lifecycle import refresh_for_resume
        refreshed = refresh_for_resume(store, task_id, body, refresh=refresh_auth, resolver=provider_resolver)
        with store.transaction() as db:
            active = choose(db, store.project_id, task_id, chat_id=body.get("chat_id"), activation_id=body.get("activation_id"))
            require(scheduler_generation is None or (scheduler_generation == value["state_revision"] and active == value["activation"]), "WAKE_STALE", "Old scheduled work cannot inherit reactivation")
            pending = db.execute("SELECT key FROM invocations WHERE task_id=? AND state!='complete'", (task_id,)).fetchall()
            require(not pending and not value["uncertain_operations"], "RECONCILIATION_REQUIRED", "Reconcile unresolved effects before resuming a paused scope")
            body.pop("suspension", None)
            if refreshed:
                body["provider_bindings"] = refreshed
            body.pop("provider_pause_pending", None)
            body["activation"] = active
            status = "READY_TO_BUILD" if body.get("authorization_ref") else "WAITING_APPROVAL" if body.get("plan_hash") else "READY"
            db.execute("UPDATE tasks SET body=?,status=?,revision=revision+1 WHERE id=? AND revision=? AND epoch=?",
                       (canonical(body), status, task_id, task["revision"], task["epoch"]))
            require(db.execute("SELECT changes()").fetchone()[0] == 1, "STATE_RACE", "Task changed while resuming its scope")
            store.event(db, task_id, "scope_resumed", prior_state=task["status"], state=status, checkpoint=checkpoint_ref, activation=active)
        return {"task_id": task_id, "status": status, "activation": active, "next_action": value["next_action"], "provider_dispatch": False}


def eligible_time(windows):
    """No invented fixed reset; latest evidence-backed blocking window wins."""
    resets = []
    for window in windows:
        if window.get("status") == "available":
            continue
        require(window.get("status") == "limited" and window.get("reset_at") and window.get("evidence_ref"), "QUOTA_UNKNOWN", "Unknown quota window needs a supported status check or manual continuation")
        reset = datetime.fromisoformat(window["reset_at"])
        require(reset.tzinfo is not None, "QUOTA_UNKNOWN", "Reset evidence must include timezone")
        resets.append(reset)
    return max(resets).isoformat() if resets else None
