"""Audited replay of an isolated, approved verification after a worker outage.

This administrative recovery never settles an uncertain model call or a write.
The original unknown worker outcome remains explicit in append-only evidence;
only a newly executed PolicyGateway receipt supplies the recovered result.
"""
from __future__ import annotations

import json
import os
import subprocess
import time

from agent_core.contracts import ContractDenied
from agent_core.lifecycle import RunLock


def _inspect(supervisor, run_id):
    row = supervisor.store.get_run(run_id)
    if row["engine"] != "daily-coder" or not row["live"] or row["legacy_id"] != run_id:
        raise ContractDenied("isolated verification recovery requires a linked live Daily Coder run")
    snapshot, registry = supervisor._current(row)
    supervisor.store.check_pin(run_id, snapshot, registry)
    engine = supervisor.adapters["daily-coder"]._engine(row)
    state = engine.state
    native = state.get(run_id)
    plan = engine.artifacts.load(run_id, "plan") or {}
    from daily_coder.util import canonical_json, sha256_text
    from daily_coder.execution_evidence import command_spec
    if (not native.get("plan_hash") or native["plan_hash"] != sha256_text(canonical_json(plan))
            or state.approval_state(run_id, "plan", native["plan_hash"]) != "approved"):
        raise ContractDenied("recovery requires the unchanged approved plan")
    operations = state.pending_tool_operations(run_id)
    previous = engine.artifacts.load(run_id, "isolated_verification_recovery") or {}
    original = state.tool_operation(previous["original_operation_id"]) if previous else None
    already = bool(original and original["state"] == "completed" and
                   json.loads(original["result"]).get("recovery", {}).get("replacement_operation_id") == previous.get("replacement_operation_id"))
    if not original and len(operations) == 1:
        original = operations[0]
    invocations = state.invocations(run_id, limit=100000)
    reservations = state.active_budget_reservations(run_id)
    unresolved_model = (any(item["status"] != "ok" for item in invocations)
                        or reservations["calls"] or state.unreceipted_settlements(run_id)["calls"])
    calls = supervisor.store.pending_calls(run_id)
    predicates = {
        "unchanged_execution_pins": True,
        "approved_plan": True,
        "no_unresolved_model_call": not unresolved_model,
        "no_active_native_job": not state.jobs(run_id, active_only=True),
        "not_cancelled": not row["cancel_requested"] and native["status"] not in {"CANCELLED", "CANCEL_REQUESTED"},
        "only_isolated_verification": bool(original and original["tool"] == "tests.run"
            and original["plan_hash"] == native["plan_hash"]
            and set(json.loads(original["arguments"])) <= {"argv", "timeout"}
            and json.loads(original["arguments"]).get("argv") in
                [command_spec(command)["argv"] for command in plan.get("verification_commands", [])]),
        "no_other_pending_operation": not operations or (len(operations) == 1 and original is not None
            and operations[0]["operation_id"] == original["operation_id"]),
        "supervisor_segment_is_known": len(calls) <= 1,
    }
    # A running container cannot be mistaken for a stopped verification. Do not
    # interrupt containers owned by another workflow to satisfy this check.
    image = engine.policies["execution_policy"]["image"]
    env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin")}
    socket = __import__("pathlib").Path.home() / ".docker/run/docker.sock"
    if socket.exists():
        env["DOCKER_HOST"] = "unix://" + str(socket)
    probe = subprocess.run(["docker", "ps", "--filter", "ancestor=" + image, "--format", "{{.ID}}"],
                           capture_output=True, text=True, timeout=15, env=env)
    predicates["worker_available_and_idle"] = probe.returncode == 0 and not probe.stdout.strip()
    tokens = sum(item["input_tokens"] + item["output_tokens"] for item in invocations if item["status"] == "ok")
    report = {"run_id": run_id, "kind": "isolated-verification", "already_closed": already,
              "eligible": all(predicates.values()) and not already,
              "predicates": predicates, "reported_tokens": tokens,
              "original_operation_id": original["operation_id"] if original else None,
              "argv": json.loads(original["arguments"]).get("argv") if original else None,
              "disposition": "repeat_approved_isolated_verification_with_new_receipt",
              "original_outcome": "unknown", "pending_provider_exposure": bool(unresolved_model)}
    return report, row, engine, original


def recover(supervisor, run_id, *, commit=False):
    from daily_coder.util import canonical_json, sha256_text
    report, row, engine, original = _inspect(supervisor, run_id)
    if not commit or report["already_closed"]:
        return report
    state = engine.state
    with RunLock(supervisor.directory / "locks", row["root_id"]):
        with RunLock(state.path.parent / "run-locks", str(state.path.resolve()) + ":" + run_id):
            report, row, engine, original = _inspect(supervisor, run_id)
            if report["already_closed"]:
                return report
            if not report["eligible"]:
                raise ContractDenied("isolated verification recovery predicates failed: " + json.dumps(report["predicates"]))
            state = engine.state
            replacement_id = original["operation_id"] + ":isolated-recovery:1"
            evidence = {**report, "replacement_operation_id": replacement_id,
                        "original_created": original["created"], "actor": "owner-authorized Codex maintenance"}
            engine.artifacts.put(run_id, "isolated_verification_recovery", "runtime_recovery", evidence)
            # Record an unknown original outcome before dispatch. A crash here
            # remains blocked; it cannot turn into a successful receipt.
            with state._lock, state._connect() as connection:
                connection.execute("BEGIN IMMEDIATE")
                if connection.execute("SELECT state FROM tool_operations WHERE operation_id=?", (original["operation_id"],)).fetchone()[0] != "pending":
                    raise ContractDenied("pending operation changed during recovery")
                now = time.time()
                connection.execute("UPDATE tool_operations SET state='recovery_pending',updated=? WHERE operation_id=?", (now, original["operation_id"]))
                connection.execute("UPDATE runs SET status='ACTIVE',updated=? WHERE run_id=?", (now, run_id))
                connection.execute("INSERT INTO events(run_id,old_phase,new_phase,kind,payload,idem_key,created) VALUES(?,?,?,?,?,?,?)",
                    (run_id, state.get(run_id)["phase"], state.get(run_id)["phase"], "isolated_verification_recovery_started",
                     json.dumps(evidence, sort_keys=True), replacement_id + ":started", now))
            from agent_core.runtime_authority import RuntimeAuthority
            from daily_coder.tool_broker import ToolBroker
            from daily_coder.policy import PolicyGateway
            authority = RuntimeAuthority("dc", row["workspace"], snapshot=engine.registry_snapshot,
                                         task_layers=engine.config.get("task_grants"))
            broker = ToolBroker(row["workspace"], engine.tools_config, engine.policies, authority=authority)
            gateway = PolicyGateway(broker, state, engine.policies, True, deadline=engine.resource_limits.get("deadline"))
            plan = engine.artifacts.load(run_id, "plan")
            try:
                result = gateway.execute(run_id, original["role"], original["phase"], "tests.run",
                    json.loads(original["arguments"]), plan_allowlist=plan["file_allowlist"],
                    plan_hash=original["plan_hash"], operation_id=replacement_id)
            except BaseException:
                state.set_status(run_id, "RECONCILIATION_REQUIRED")
                raise
            recovered = {**result, "recovery": {"original_outcome": "unknown",
                         "replacement_operation_id": replacement_id, "executed_at": time.time()}}
            with state._lock, state._connect() as connection:
                connection.execute("BEGIN IMMEDIATE")
                replacement = connection.execute("SELECT state,result FROM tool_operations WHERE operation_id=?", (replacement_id,)).fetchone()
                if not replacement or replacement["state"] != "completed":
                    raise ContractDenied("replacement execution has no durable receipt")
                now = time.time()
                connection.execute("UPDATE tool_operations SET state='completed',result=?,updated=? WHERE operation_id=? AND state='recovery_pending'",
                                   (json.dumps(recovered, sort_keys=True), now, original["operation_id"]))
                connection.execute("INSERT INTO events(run_id,old_phase,new_phase,kind,payload,idem_key,created) VALUES(?,?,?,?,?,?,?)",
                    (run_id, state.get(run_id)["phase"], state.get(run_id)["phase"], "isolated_verification_recovered",
                     json.dumps({**evidence, "replacement_result_hash": sha256_text(canonical_json(result))}, sort_keys=True), replacement_id + ":completed", now))
            # Every model invocation was independently receipted. Reconcile only
            # the known segment delta; never infer usage for an unknown call.
            for call in supervisor.store.pending_calls(run_id):
                with supervisor.store.connect() as connection:
                    settled = connection.execute("SELECT COALESCE(SUM(tokens),0) FROM calls WHERE run_id=? AND state='settled'", (run_id,)).fetchone()[0]
                supervisor.store.finish_call(call["call_id"], "confirmed", tokens=report["reported_tokens"] - settled,
                                             usd=0.0, usage_status="reported")
            supervisor.store.update(run_id, "READY", payload={"recovery": "isolated-verification", "receipt": replacement_id})
            engine.checkpoint(run_id, "audited_isolated_verification_recovery")
            return {**report, "already_closed": True, "replacement_operation_id": replacement_id,
                    "returncode": result.get("returncode"), "stdout": result.get("stdout")}
