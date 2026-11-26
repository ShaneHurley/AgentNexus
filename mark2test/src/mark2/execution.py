"""Bounded worker tool loop; model requests cross the same durable gateway."""
from __future__ import annotations
from .inputs import task_inventory,snapshot_hash,selected

import json

from .contracts import validate
from .dispatch import invoke_role
from .errors import require
from .tools import Gateway
from .util import digest


def run_worker(store, packet, routes, *, provider, route_id, operation_key, max_turns=6, heartbeat=None):
    validate(packet)
    require(packet["schema"] in {"worker-task/v1", "worker-task/v2", "worker-task/v3", "worker-task/v4", "worker-task/v5"}, "PACKET_VERSION", "Unsupported worker packet")
    require(1 <= max_turns <= 8, "WORKER_BOUND", "Worker inference turns must be explicitly bounded")
    task_id = packet["task_id"]
    role = None
    with store.connect() as db:
        work = db.execute("SELECT body FROM work_items WHERE id=? AND task_id=?", (task_id + ":" + packet["work_item_id"], task_id)).fetchone()
    require(work is not None, "WORK_ITEM_MISSING", "Worker has no admitted work item")
    role = json.loads(work[0])["role"]
    tool_results, receipts = [], []
    maximum_tools = packet["budgets"]["max_tool_calls"]
    require(0 < maximum_tools <= 100, "WORKER_BOUND", "Worker needs a bounded tool-call allowance")
    for turn in range(max_turns):
        if heartbeat:heartbeat()
        key = operation_key + ":turn" + str(turn)
        current_packet = json.loads(json.dumps(packet))
        body = json.loads(store.task(task_id)["body"])
        current_packet["workspace"]["baseline_hash"] = snapshot_hash(store,body,body["current_inventory"])
        current_packet["workspace"]["expected_revision"] = snapshot_hash(store,body,body["current_inventory"])
        if selected(body):current_packet['input_snapshot_ref']=snapshot_hash(store,body,body['current_inventory'])
        # A saved response precedes its effects. On restart reconstruct its exact
        # input, then replay only durable gateway receipts for completed tools.
        with store.connect() as db:
            saved = db.execute("SELECT state,result FROM invocations WHERE key=? AND task_id=?", ("provider:" + key, task_id)).fetchone()
        call_results = tool_results
        if saved and saved["state"] == "complete":
            record = json.loads(saved["result"])
            require(record.get("original_input_ref"), "RECONCILIATION_REQUIRED", "Saved provider result lacks exact input lineage")
            original = json.loads(store.read_artifact(record["original_input_ref"]))
            current_packet, call_results = original["packet"], original["tool_results"]
        from .prompt_rendering import compact_tool_results
        result = invoke_role(store, task_id, role, current_packet, routes, provider=provider, route_id=route_id, operation_key=key, tool_results=compact_tool_results(call_results))
        calls = result.get("tool_calls", [])
        if not calls:
            return {"status": result["status"], "worker_result": result["output"], "tool_receipts": receipts,
                    **({'handoff_ref':result['record']['handoff_ref']} if result['record'].get('handoff_ref') else {}),
                    "next_action": "run assigned checks, complete the work item, and use deterministic acceptance; worker output is not overall completion"}
        require(len(receipts) + len(calls) <= maximum_tools, "WORKER_BOUND", "Worker tool allowance exhausted; checkpoint before further inference")
        admitted_input = json.loads(store.read_artifact(result["record"]["input_ref"]))
        expected_snapshot = admitted_input["snapshot"]
        require(admitted_input["plan_hash"] == packet["plan_hash"], "PLAN_STALE", "Worker request intent changed before execution")
        for call in calls:
            if heartbeat:heartbeat()
            key_hash = digest({"root": operation_key, "turn": turn, "call_id": call["call_id"]})[7:]
            performed = Gateway(store, task_id).perform("worker:" + key_hash, role, packet["work_item_id"], call["name"], call["arguments"], expected_snapshot=expected_snapshot, expected_plan_hash=packet["plan_hash"])
            receipt_ref = performed["receipt"]
            receipt = json.loads(store.read_artifact(receipt_ref))
            require(receipt["base_snapshot"] == expected_snapshot, "RECEIPT_CHAIN", "Worker tool receipts do not form the admitted ordered snapshot chain")
            expected_snapshot = receipt["result_snapshot"]
            result_body = {"receipt": receipt_ref, "base_snapshot": receipt["base_snapshot"], "result_snapshot": receipt["result_snapshot"],
                           "details": json.loads(store.read_artifact(receipt["details_ref"]))}
            if call["name"] == "filesystem.read":
                result_body["content"] = [store.read_artifact(ref).decode("utf-8") for ref in receipt["output_refs"]]
                result_body.setdefault("details", {})["path"] = call["arguments"]["path"]
            require(len(json.dumps(result_body).encode()) <= 48000, "WORKER_CONTEXT_OVERFLOW", "Required tool result exceeds bound; split the task instead of truncating evidence")
            receipts.append(receipt_ref)
            tool_results.append({"call_id": call["call_id"], "tool": call["name"], "result": result_body})
    return {"status": "PARTIAL", "tool_receipts": receipts, "next_action": "inference-turn allowance reached; checkpoint or resolve the remaining specific blocker"}
