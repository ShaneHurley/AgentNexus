"""The sole mission execution gateway. Effects have durable admission and receipts."""
from __future__ import annotations
from .inputs import task_inventory,snapshot_hash,receipt_version,envelope_scope,selected

import json
import os
from pathlib import Path
import tempfile
import uuid
import re

from .authority import Authority
from .contracts import validate
from .errors import Mark2Error, require
from .project import inventory, changes
from .util import atomic_write, canonical, confined, digest, now
from .verification import observe
from .workers.base import execute_argv, materialize


class Gateway:
    def __init__(self, store, task_id):
        self.store, self.task_id = store, task_id
        self.authority = Authority(store, task_id)

    def perform(self, key, role, work_item_id, tool, arguments, *, expected_snapshot=None, expected_plan_hash=None, operation_deadline=None, probe_ref=None):
        require(isinstance(key, str) and re.fullmatch(r"[A-Za-z0-9_.:-]{1,200}", key), "OPERATION_KEY", "Operation key must be bounded and stable")
        require(tool in {"filesystem.read", "patch.apply", "tests.run"}, "TOOL_UNKNOWN", "Unknown gateway operation")
        allowed = {"filesystem.read": {"path"}, "patch.apply": {"path", "before_hash", "content"}, "tests.run": {"check_id"}}
        require(isinstance(arguments, dict) and set(arguments) == allowed[tool], "ARGUMENTS_INVALID", "Unexpected operation arguments")
        owner = uuid.uuid4().hex
        op_start = __import__("time").monotonic()
        # One project-wide execution owner prevents independent tasks racing writes.
        workspace_fence = self.store.acquire("__workspace__", owner, seconds=1860)
        fence = None
        admitted = False
        try:
            fence = self.store.acquire(self.task_id, owner, seconds=1860)
            task, body, plan, grant = self.authority.authorize(role, tool, path=arguments.get("path"), check_id=arguments.get("check_id"), work_item_id=work_item_id)
            require(expected_plan_hash is None or expected_plan_hash == body["plan_hash"], "PLAN_STALE", "Tool request belongs to a superseded plan")
            request = {"role": role, "work_item_id": work_item_id, "tool": tool, "arguments": arguments, "plan_hash": body["plan_hash"]}
            if expected_snapshot is not None:
                request["expected_snapshot"] = expected_snapshot
            if tool == "tests.run":
                from .decisions import frozen_decision
                declared=[]
                for ref in frozen_decision(self.store,plan).get("probe_refs",[]):
                    specification=json.loads(self.store.read_artifact(ref))
                    if specification.get("check_id")==arguments["check_id"]:declared.append(ref)
                require(not declared or probe_ref in declared,"PROBE_ATTEMPT","Approved experiment checks require their registered diagnostic execution path")
            probe = None
            if operation_deadline is not None:
                import math
                require(type(operation_deadline) in {int,float} and math.isfinite(operation_deadline), "OPERATION_DEADLINE", "Deadline must be an absolute finite timestamp")
                request["operation_deadline"] = operation_deadline
            if probe_ref is not None:
                require(tool == "tests.run", "PROBE_CHECK", "Probe constraints apply only to the frozen measurement check")
                from .probes import validate_probe
                from .decisions import frozen_decision
                probe = json.loads(self.store.read_artifact(probe_ref))
                validate_probe(probe)
                require(probe["schema"] == "probe/v2" and probe_ref in frozen_decision(self.store,plan).get("probe_refs",[]), "PROBE_APPROVAL", "Probe is not part of the approved frozen decision")
                check = next(item for item in plan["checks"] if item["id"] == arguments["check_id"])
                require(probe["check_id"] == check["id"] and probe["check_hash"] == digest(check) and probe["snapshot_ref"] == snapshot_hash(self.store,body,body["current_inventory"]), "PROBE_STALE", "Probe check/source pins differ from current approved state")
                require(check["environment"]["kind"] == "docker" and not set(probe["permitted_effects"]) & set(body["current_inventory"]), "PROBE_ISOLATION", "Probe inputs must be isolated read-only and outputs fresh disposable files")
                from .probes import registered_attempt, validate_effects
                from .policy import restrictions
                validate_effects(self.store,probe,restrictions(self.store,expected_hash=body["project_policy_hash"]),body["current_inventory"])
                registered_attempt(self.store,self.task_id,probe,probe_ref,key,operation_deadline,body,task["epoch"])
                request["probe_ref"] = probe_ref
            if selected(body):request["input_manifest_ref"]=body["input_manifest_ref"]
            args_hash = digest(request)
            with self.store.connect() as db:
                previous = db.execute("SELECT * FROM invocations WHERE key=?", (key,)).fetchone()
            if previous:
                require(previous["task_id"] == self.task_id and previous["args_hash"] == args_hash, "OPERATION_CONFLICT", "Operation key was used for a different request")
                require(previous["state"] == "complete", "RECONCILIATION_REQUIRED", "Existing operation is unresolved; never replay it")
                saved = json.loads(previous["result"])
                self.store.read_artifact(saved["receipt"])
                return saved
            from .state import is_durable_execution, active_budget_remaining
            from datetime import datetime
            is_durable = is_durable_execution(task, body, grant)
            rem_active = active_budget_remaining(task, body)
            if is_durable:
                abs_dl = body.get("absolute_deadline")
                if abs_dl is not None:
                    abs_ts = abs_dl if isinstance(abs_dl, (int, float)) else datetime.fromisoformat(abs_dl).timestamp()
                    rem_active = min(rem_active, max(0.0, abs_ts - __import__("time").time()))
                require(rem_active > 0, "BUDGET_EXHAUSTED", "Active execution budget is exhausted")
                if operation_deadline is not None:
                    require(__import__("time").time() < operation_deadline, "BUDGET_EXHAUSTED", "Frozen operation deadline is exhausted")
                    if abs_dl is not None:
                        require(operation_deadline <= abs_ts, "BUDGET_EXHAUSTED", "Operation deadline exceeds absolute task ceiling")
            else:
                if operation_deadline is not None:
                    require(__import__("time").time() < operation_deadline <= task["deadline"], "BUDGET_EXHAUSTED", "Frozen operation deadline is exhausted or exceeds the task ceiling")
            if probe is not None:
                require(operation_deadline is not None and operation_deadline <= __import__("time").time()+probe["maximum_duration_seconds"], "PROBE_BOUND", "Probe needs its preserved bounded experiment deadline")
            require(expected_snapshot is None or expected_snapshot == snapshot_hash(self.store,body,body["current_inventory"]), "WORKSPACE_STALE", "Unexecuted tool request was produced against another repository snapshot")
            if tool in {"filesystem.read", "tests.run"}:
                with self.store.connect() as db:
                    repeats = db.execute("SELECT count(*) FROM tool_receipts WHERE task_id=? AND json_extract(body,'$.arguments_hash')=? AND json_extract(body,'$.base_snapshot')=?",
                                         (self.task_id, args_hash, snapshot_hash(self.store,body,body["current_inventory"]))).fetchone()[0]
                require(repeats < 2, "REPETITION_BLOCKED", "Unchanged read/check repeated without new evidence; diagnose before another attempt")
            if tool == "patch.apply":
                path = confined(self.store.root, arguments["path"])
                actual = digest(path.read_bytes()) if path.exists() else None
                require(actual == arguments["before_hash"], "PATCH_STALE", "Patch preimage hash changed")
                content = arguments["content"]
                require(content is None or isinstance(content, str) and len(content.encode()) <= 1_000_000, "PATCH_SIZE", "Patch content must be bounded UTF-8 text or null")
                require(content is None and path.is_file() or isinstance(content, str) and (not path.exists() or path.read_bytes() != content.encode()),
                        "PATCH_NO_CHANGE", "Patch must make its approved observable change; no-op is not an effect")
            if tool != "tests.run":
                require(task["remaining"] >= len(plan["checks"]) + 1, "BUDGET_INSUFFICIENT", "Preserve operation capacity for final verification before another read/write")
            alloc_timeout = 10.0
            if tool == "tests.run":
                c_item = next((c for c in plan["checks"] if c["id"] == arguments.get("check_id")), None)
                if c_item and "timeout_seconds" in c_item:
                    alloc_timeout = float(c_item["timeout_seconds"])
            request_ref = self.store.artifact(request)
            previous = self.store.admit(self.task_id, key, args_hash, owner, fence, task["epoch"], request_ref=request_ref,
                                        expected_plan_hash=body["plan_hash"], expected_authorization=grant["id"], timeout_seconds=alloc_timeout)
            if previous:
                return previous
            admitted = True
            before = task_inventory(self.store,body,full_inventory=inventory)
            started = now()
            details, output_refs, argv = {}, [], []
            outcome, code, truncated = "final", 0, False
            environment, cwd = "gateway/v1", "."
            if tool == "patch.apply":
                path = confined(self.store.root, arguments["path"])
                actual = digest(path.read_bytes()) if path.exists() else None
                require(actual == arguments["before_hash"], "PATCH_STALE", "Patch preimage hash changed")
                content = arguments["content"]
                require(content is None or isinstance(content, str) and len(content.encode()) <= 1_000_000, "PATCH_SIZE", "Patch content must be bounded UTF-8 text or null for an approved deletion")
                if content is None:
                    require(path.is_file(), "PATCH_MISSING", "Cannot delete a missing file")
                    path.unlink()
                else:
                    mode = path.stat().st_mode & 0o777 if path.exists() else 0o644
                    atomic_write(path, content, mode=mode)
                details = {"path": arguments["path"], "before_hash": actual, "after_hash": digest(path.read_bytes()) if path.exists() else None}
            elif tool == "filesystem.read":
                path = confined(self.store.root, arguments["path"])
                require(path.is_file() and path.stat().st_size <= 1_000_000, "READ_BOUND", "Read input missing or exceeds bound")
                output_refs.append(self.store.artifact(path.read_bytes()))
            else:
                check = next(c for c in plan["checks"] if c["id"] == arguments["check_id"])
                argv, cwd = check["argv"], check["cwd"]
                environment = "docker:" + check["environment"]["image"] if check["environment"]["kind"] == "docker" else "local_unisolated"
                with tempfile.TemporaryDirectory(prefix="mark2-check-") as directory:
                    destination = Path(directory)
                    from .policy import restrictions, denied
                    policy = restrictions(self.store, expected_hash=body["project_policy_hash"])
                    allowed_inputs = {name:metadata for name,metadata in before.items() if not denied(name,policy)}
                    materialize(self.store.root, destination, check["required_inputs"], allowed_inputs)
                    if probe is not None:
                        for name in probe["permitted_effects"]:
                            require(not denied(name,policy) and "," not in name,"PROBE_EFFECT","Disposable output path is restricted or unsupported")
                            output = confined(destination,name)
                            output.parent.mkdir(parents=True,exist_ok=True)
                            output.write_bytes(b"")
                    def cancelled():
                        state = self.store.task(self.task_id)
                        return state["epoch"] != task["epoch"] or state["status"] == "CANCELLED"
                    if is_durable:
                        limit = min(__import__("time").time() + rem_active, operation_deadline or (__import__("time").time() + rem_active))
                        remaining = limit - __import__("time").time()
                    else:
                        limit = min(task["deadline"],operation_deadline or task["deadline"])
                        remaining = limit - __import__("time").time()
                    require(remaining > 0,"BUDGET_EXHAUSTED","Operation deadline expired during snapshot preparation")
                    timeout = min(check["timeout_seconds"],remaining)
                    if check["environment"]["kind"] == "docker":
                        from .workers.docker import run
                        if probe is None:
                            result = run({**check, "timeout_seconds": timeout}, destination, cancelled=cancelled)
                        else:
                            result = run({**check, "timeout_seconds": timeout}, destination, cancelled=cancelled,deadline=limit,readonly_inputs=True,output_paths=probe["permitted_effects"])
                    else:
                        workdir = destination if cwd == "." else confined(destination, cwd)
                        result = execute_argv(argv, workdir, timeout, cancelled=cancelled)
                    output_refs = [self.store.artifact(result[stream]) for stream in ("stdout", "stderr")]
                    executed_inventory = inventory(destination)
                    source_changes = [name for name in allowed_inputs if executed_inventory.get(name) != allowed_inputs[name]]
                    details = {"check_id": check["id"], "check_hash": digest(check), "method_refs": check["method_refs"],
                               "verification": observe(check, result, destination), "elapsed_seconds": result["elapsed_seconds"],
                               "snapshot_inputs": sorted(allowed_inputs), "policy_excluded_inputs": sorted(set(before) - set(allowed_inputs)), "required_inputs": check["required_inputs"],
                               "executed_input_changes": source_changes, "executed_output_paths": sorted(set(executed_inventory)-set(allowed_inputs)), "evidence_purpose": "probe" if probe is not None else "verification", "executed_snapshot": digest(executed_inventory)}
                    if source_changes:
                        details["verification"]["passed"] = False
                        details["verification"]["reason"] = "Check changed its source inputs; it cannot certify the project snapshot"
                    code, outcome, truncated = result["exit_code"], result["outcome"], result["truncated"]
                details["workspace_cleanup"] = "removed"
            after = task_inventory(self.store,body,full_inventory=inventory)
            require(tool == "patch.apply" and changes(before, after) == [arguments["path"]] or tool != "patch.apply" and before == after,
                    "UNEXPECTED_EFFECT", "Operation produced unexpected repository changes")
            receipt = {"schema": receipt_version(body), "project_id": self.store.project_id, "task_id": self.task_id, "run_id": body["run_id"],
                       "work_item_id": work_item_id, "plan_hash": body["plan_hash"], "authorization_ref": grant["id"], "role": role,
                       "operation_key": key, "tool": tool, "arguments_hash": args_hash, "argv": argv, "cwd": cwd, "environment": environment,
                       "base_snapshot": snapshot_hash(self.store,body,before), "result_snapshot": snapshot_hash(self.store,body,after), "started_at": started, "ended_at": now(), "exit_code": code,
                       "truncated": truncated, "output_refs": output_refs, "outcome": outcome, "tool_version": "mark2/0.1.0", "simulated": grant["execution_mode"] == "simulated", "details_ref": self.store.artifact(details)}
            receipt.update(envelope_scope(body,"receipt"))
            validate(receipt)
            elapsed = max(0.0, __import__("time").monotonic() - op_start)
            result = self.store.finish(self.task_id, key, receipt, owner, fence, task["epoch"], current_inventory=after, elapsed_seconds=elapsed)
            return {**result, "details": details}
        except BaseException:
            if admitted:
                elapsed = max(0.0, __import__("time").monotonic() - op_start)
                self.store.uncertain(self.task_id, key, elapsed_seconds=elapsed)
            raise
        finally:
            if fence is not None:
                self.store.release(self.task_id, owner, fence)
            self.store.release("__workspace__", owner, workspace_fence)
