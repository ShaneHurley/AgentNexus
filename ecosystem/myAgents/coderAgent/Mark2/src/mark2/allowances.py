"""Explicit continuation allowances append authority without rewriting history."""
from __future__ import annotations
from .inputs import task_inventory,snapshot_hash

from datetime import datetime, timedelta, timezone
import json
import time
import uuid

from .authority import Authority
from .contracts import validate
from .errors import Mark2Error, require
from .project import inventory
from .util import canonical, digest


def renew(store, task_id, expected_plan_hash, *, source, additional_operations, max_seconds, expires_hours=8):
    require(isinstance(source, str) and source.strip() and len(source) <= 4000, "ALLOWANCE_AUTHORITY", "Explicit current continuation authority is required")
    require(type(additional_operations) is int and 0 <= additional_operations <= 10000 and
            type(max_seconds) is int and 1 <= max_seconds <= 18000 and
            isinstance(expires_hours, (int, float)) and 0 < expires_hours <= 24,
            "ALLOWANCE_INVALID", "Continuation operation/time ceilings must be explicit and bounded")
    with store.control(task_id):
        task, body, plan, old = Authority(store, task_id).records(allow_expired=True)
        require(task["status"] not in {"ACCEPTED", "SIMULATED", "ANSWERED", "CANCELLED", "FAILED", "UNCERTAIN"} and
                not body.get("cancel_requested"), "ALLOWANCE_INELIGIBLE", "Cancelled, terminal or uncertain work cannot receive a continuation allowance")
        require(body["plan_hash"] == expected_plan_hash, "PLAN_STALE", "Continuation must bind the exact existing plan")
        require(task_inventory(store,body,full_inventory=inventory) == body["current_inventory"], "WORKSPACE_STALE", "Inspect changed inputs before renewing existing authority")
        with store.connect() as db:
            pending = db.execute("SELECT key FROM invocations WHERE task_id=? AND state!='complete'", (task_id,)).fetchall()
            uncertain = db.execute("SELECT operation_key FROM budget_reservations WHERE task_id=? AND status='uncertain'", (task_id,)).fetchall()
        require(not pending and not uncertain, "RECONCILIATION_REQUIRED", "Unknown effects/exposure must be reconciled before an allowance is renewed")
        remaining = task["remaining"] + additional_operations
        require(1 <= remaining <= 10000, "ALLOWANCE_INVALID", "Renewed remaining operation allowance is out of bounds")
        grant = {**old, "id": str(uuid.uuid4()), "source": source, "max_operations": remaining, "max_seconds": max_seconds,
                 "expires_at": (datetime.now(timezone.utc) + timedelta(hours=expires_hours)).isoformat()}
        if grant.get("schema") == "authorization/v2":
            if grant.get("execution_policy") == "durable_active_budget":
                body["active_seconds_budget"] = float(body.get("active_seconds_budget", 0.0) + max_seconds)
        validate(grant, grant.get("schema", "authorization/v1"))
        deadline = time.time() + max_seconds
        renewal = {"schema": "allowance-renewal/v1", "task_id": task_id, "project_id": store.project_id,
                   "plan_hash": expected_plan_hash, "previous_authorization": old["id"], "new_authorization": grant["id"],
                   "previous_deadline": task["deadline"], "new_deadline": deadline,
                   "previous_remaining": task["remaining"], "additional_operations": additional_operations,
                   "new_remaining": remaining, "source": source, "workspace_snapshot": snapshot_hash(store,body,body["current_inventory"])}
        validate(renewal)
        ref = store.artifact(renewal)
        body["authorization_ref"] = grant["id"]
        body["authorization_lineage"] = sorted(set(body.get("authorization_lineage", [old["id"]])) | {old["id"], grant["id"]})
        body.setdefault("allowance_renewals", []).append(ref)
        status = "PAUSED" if body.get("suspension") else "CHECKPOINTED"
        with store.transaction() as db:
            db.execute("INSERT INTO authorizations VALUES(?,?,?)", (grant["id"], task_id, canonical(grant)))
            db.execute("UPDATE tasks SET body=?,status=?,remaining=?,deadline=?,revision=revision+1 WHERE id=? AND revision=? AND epoch=?",
                       (canonical(body), status, remaining, deadline, task_id, task["revision"], task["epoch"]))
            require(db.execute("SELECT changes()").fetchone()[0] == 1, "STATE_RACE", "Task changed during explicit allowance renewal")
            store.event(db, task_id, "allowance_renewed", prior_state=task["status"], state=status, artifact=ref,
                        previous_authorization=old["id"], new_authorization=grant["id"])
    from .continuation import checkpoint
    result = {"task_id": task_id, "status": status, "authorization_ref": grant["id"], "renewal_ref": ref,
              "remaining_operations": remaining, "deadline": deadline, "scope_changed": False, "billing_changed": False}
    try:
        result.update(checkpoint(store, task_id, "resume the preserved task under its explicit continuation allowance"))
    except (Mark2Error, OSError) as error:
        result["status"] = store.task(task_id)["status"]
        result["checkpoint_error"] = error.code if isinstance(error, Mark2Error) else type(error).__name__
        result["next_action"] = "task remains stopped; retry explicit checkpoint after resolving its diagnostic"
    return result
