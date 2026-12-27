"""Reconcile observed file output without replaying an effect or reviving stopped work."""
from __future__ import annotations
from .inputs import task_inventory,snapshot_hash,validate_receipt,receipt_scope_matches,receipt_version,envelope_scope,selected

import json

from .authority import Authority
from .contracts import validate
from .errors import require
from .project import changes, inventory
from .util import canonical, confined, digest, now


def reconcile_provider(store, task_id, operation_key, *, source):
    """Offline accounting of a validated response; quarantine every recovered tool.

    No subprocess, network request, tool execution or budget refund is performed.
    An interrupted process is not evidence of remote rejection.
    """
    from dataclasses import asdict
    from .dispatch import validate_provider_result
    from .installations import require_task_installation
    require(isinstance(source, str) and 0 < len(source.strip()) <= 4000, "PROVIDER_RECOVERY_AUTHORITY", "Record explicit operator authority for this exact offline reconciliation")
    with store.control(task_id):
        task, body, plan, grant = Authority(store, task_id).records(allow_expired=True)
        require_task_installation(store, body)
        with store.connect() as db:
            operation = db.execute("SELECT * FROM invocations WHERE key=? AND task_id=?", (operation_key, task_id)).fetchone()
        require(operation is not None and operation_key.startswith("provider:"), "PROVIDER_RECOVERY_OPERATION", "Select the exact admitted provider key")
        if operation["state"] == "complete":
            record = json.loads(operation["result"])
            require(record.get("status") == "RECOVERED_RESPONSE_ONLY", "PROVIDER_RECOVERY_OPERATION", "Operation is already settled outside this reconciler")
            store.read_artifact(record["reconciliation_ref"])
            return {**record, "already_reconciled": True, "inference_replayed": False, "tools_executed": False}
        from .provider_outcomes import completed_evidence
        captured=completed_evidence(store,task_id,operation_key)
        journal_ref,journal,binding=captured['journal_ref'],captured['journal'],captured['binding']
        request,supplied,packet,result=captured['request'],captured['supplied'],captured['packet'],captured['result']
        calls = validate_provider_result(result, role=request.role, task_id=task_id, body=body, supplied=supplied, store=store, recovery=True,
                                         input_packet=packet, tools=request.tools, context_id=supplied["context_id"])
        response_ref = store.artifact({"output": result.output, "tool_calls": calls, "usage": asdict(result.usage) if result.usage else None,
                                       "observed_provider_identifiers": journal["identifiers"], "status": "QUARANTINED"})
        proof = store.artifact({"operation_key": operation_key, "journal_ref": journal_ref, "binding": binding, "response_ref": response_ref,
                                "source": source.strip(), "observed_at": now(), "admitted_epoch": operation["epoch"], "current_epoch": task["epoch"],
                                "inference_replayed": False, "tools_executed": False, "budget_refunded": False})
        record = {"role": request.role, "status": "RECOVERED_RESPONSE_ONLY", "reconciliation_ref": proof, "provider_journal_ref": journal_ref,
                  "recovered_response_ref": response_ref, "identity_status": "requested_only", "inference_replayed": False, "tools_executed": False}
        with store.transaction() as db:
            current = db.execute("SELECT revision,epoch FROM tasks WHERE id=?", (task_id,)).fetchone()
            require(current["revision"] == task["revision"] and current["epoch"] == task["epoch"], "STATE_RACE", "Task changed during provider reconciliation")
            db.execute("UPDATE invocations SET state='complete',result=? WHERE key=? AND task_id=? AND state!='complete'", (canonical(record), operation_key, task_id))
            require(db.execute("SELECT changes()").fetchone()[0] == 1, "STATE_RACE", "Provider outcome changed during reconciliation")
            db.execute("UPDATE budget_reservations SET status='settled' WHERE operation_key=?", (operation_key,))
            pending = db.execute("SELECT 1 FROM invocations WHERE task_id=? AND state!='complete'", (task_id,)).fetchone()
            status = "UNCERTAIN" if pending else "CANCELLED" if body.get("cancel_requested") else "PAUSED" if body.get("suspension") else "CHECKPOINTED"
            db.execute("UPDATE tasks SET status=?,revision=revision+1 WHERE id=?", (status, task_id))
            store.event(db, task_id, "provider_reconciled", operation_key=operation_key, proof_ref=proof, source=source.strip(), state=status,
                        inference_replayed=False, tools_executed=False, budget_refunded=False)
        if status in {"PAUSED", "CHECKPOINTED"}:
            from .continuation import checkpoint
            try:
                checkpoint(store, task_id, "resume after provider reconciliation")
            except Exception:
                pass
        return {**record, "task_status": status, "budget_refunded": False,
                "required_action": "Inspect the private recovered response; any future inference or gateway effect needs separate explicit authority and a new operation identity"}


def reconcile_patch(store, task_id, operation_key):
    with store.control(task_id):
        # Reconciliation audits historical authority; it grants no new effect.
        task, body, plan, grant = Authority(store, task_id).records(allow_expired=True)
        with store.connect() as db:
            operation = db.execute("SELECT * FROM invocations WHERE key=? AND task_id=?", (operation_key, task_id)).fetchone()
            events = [json.loads(row[0]) for row in db.execute("SELECT body FROM events WHERE task_id=? ORDER BY seq", (task_id,))]
            existing = db.execute("SELECT hash,body FROM tool_receipts WHERE operation_key=?", (operation_key,)).fetchone()
        require(operation is not None, "RECONCILIATION_REQUIRED", "Exact durable operation is unavailable")
        if operation["state"] == "complete":
            result = json.loads(operation["result"])
            require(result.get("reconciliation_ref"), "RECONCILIATION_REQUIRED", "Operation is already settled outside this reconciler")
            store.read_artifact(result["reconciliation_ref"])
            return {**result, "status": "ALREADY_RECONCILED", "effect_repeated": False}
        admission = next((event for event in events if event["event"] == "operation_admitted" and event["key"] == operation_key), None)
        require(admission and admission.get("request_ref"), "RECONCILIATION_REQUIRED", "Exact durable request is unavailable; no inferred replay")
        request = json.loads(store.read_artifact(admission["request_ref"]))
        require(digest(request) == operation["args_hash"] and request["tool"] == "patch.apply" and request["plan_hash"] == body["plan_hash"], "RECONCILIATION_REQUIRED", "Request is not the current exact patch")
        require(not selected(body) or request.get("input_manifest_ref")==body["input_manifest_ref"],"RECONCILIATION_REQUIRED","Admitted source coverage changed")
        name = request["arguments"]["path"]
        path = confined(store.root, name)
        content = request["arguments"]["content"]
        before = body["current_inventory"]
        require(request.get("expected_snapshot", snapshot_hash(store,body,before)) == snapshot_hash(store,body,before), "RECONCILIATION_REQUIRED", "Admitted tool source snapshot does not match the preserved preimage")
        require(before.get(name, {}).get("hash") == request["arguments"]["before_hash"], "RECONCILIATION_REQUIRED", "Saved preimage does not match the admitted patch")
        require((content is None and not path.exists()) or (isinstance(content, str) and path.is_file() and path.read_bytes() == content.encode()), "RECONCILIATION_REQUIRED", "Current file does not prove the intended output committed")
        after = task_inventory(store,body,full_inventory=inventory)
        require(changes(before, after) == [name], "RECONCILIATION_REQUIRED", "Other input changes prevent narrow reconciliation")
        if existing:
            receipt = validate_receipt(json.loads(existing["body"]))
            require(receipt_scope_matches(body,receipt) and receipt["arguments_hash"] == operation["args_hash"] and receipt["tool"] == "patch.apply" and
                    receipt["plan_hash"] == body["plan_hash"] and receipt["authorization_ref"] == grant["id"] and
                    receipt["base_snapshot"] == snapshot_hash(store,body,before) and receipt["result_snapshot"] == snapshot_hash(store,body,after) and
                    receipt["outcome"] == "final" and receipt["exit_code"] == 0, "RECONCILIATION_REQUIRED", "Retained receipt does not prove this exact file output")
            receipt_ref = existing["hash"]
            store.read_artifact(receipt_ref)
        else:
            receipt = {"schema": receipt_version(body), "project_id": store.project_id, "task_id": task_id, "run_id": body["run_id"],
                       "work_item_id": request["work_item_id"], "plan_hash": body["plan_hash"], "authorization_ref": grant["id"], "role": request["role"],
                       "operation_key": operation_key, "tool": "patch.apply", "arguments_hash": operation["args_hash"], "argv": [], "cwd": ".",
                       "environment": "gateway/v1:reconciled-file-output", "base_snapshot": snapshot_hash(store,body,before), "result_snapshot": snapshot_hash(store,body,after),
                       "started_at": admission["at"], "ended_at": now(), "exit_code": 0, "truncated": False, "output_refs": [], "outcome": "final",
                       "tool_version": "mark2/0.1.0", "simulated": grant["execution_mode"] == "simulated", "details_ref": store.artifact({"path": name, "reconciled": True, "proof": "exact output bytes and unchanged other baseline inputs"})}
            receipt.update(envelope_scope(body,"receipt"))
            validate(receipt)
            receipt_ref = store.artifact(receipt)
        proof = store.artifact({"operation_key": operation_key, "receipt": receipt_ref, "admitted_epoch": operation["epoch"], "current_epoch": task["epoch"],
                                "before": snapshot_hash(store,body,before), "after": snapshot_hash(store,body,after), "observed_at": now(), "effect_repeated": False})
        result = {"receipt": receipt_ref, "reconciliation_ref": proof}
        with store.transaction() as db:
            current = db.execute("SELECT revision,epoch FROM tasks WHERE id=?", (task_id,)).fetchone()
            require(current["revision"] == task["revision"] and current["epoch"] == task["epoch"], "STATE_RACE", "Task changed during reconciliation")
            if not existing:
                db.execute("INSERT INTO tool_receipts VALUES(?,?,?,?)", (receipt_ref, operation_key, task_id, canonical(receipt)))
            db.execute("UPDATE invocations SET state='complete',result=? WHERE key=? AND task_id=?", (canonical(result), operation_key, task_id))
            db.execute("UPDATE budget_reservations SET status='settled' WHERE operation_key=?", (operation_key,))
            body["current_inventory"] = after
            pending = db.execute("SELECT 1 FROM invocations WHERE task_id=? AND state!='complete'", (task_id,)).fetchone()
            status = "UNCERTAIN" if pending else "CANCELLED" if body.get("cancel_requested") else "PAUSED" if body.get("suspension") else "CHECKPOINTED" if operation["epoch"] != task["epoch"] else "READY_TO_BUILD"
            if body.get("suspension"):
                body["pause_checkpoint_pending"] = True
            db.execute("UPDATE tasks SET body=?,status=?,revision=revision+1 WHERE id=?", (canonical(body), status, task_id))
            store.event(db, task_id, "operation_reconciled", operation_key=operation_key, proof_ref=proof, receipt=receipt_ref, state=status, effect_repeated=False)
        if status in {"PAUSED", "CHECKPOINTED"}:
            from .continuation import checkpoint
            try:
                checkpoint(store, task_id, "resume after patch reconciliation")
            except Exception:
                pass
        return {**result, "status": "RECONCILED", "task_status": status, "effect_repeated": False}
