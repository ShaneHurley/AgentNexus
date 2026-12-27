"""Exact local grants intersect plan, role, project restrictions, and current pins."""
from __future__ import annotations
from .inputs import task_inventory,snapshot_hash,require_plan_inputs

from datetime import datetime, timezone
import json

from .contracts import plan_hash, validate
from .errors import require
from .planning import validate_plan
from .project import inventory, KIT_ROOT
from .util import confined, digest


class Authority:
    def __init__(self, store, task_id):
        self.store, self.task_id = store, task_id

    def records(self, *, allow_expired=False):
        task = self.store.task(self.task_id)
        body = json.loads(task["body"])
        with self.store.connect() as db:
            p = db.execute("SELECT body FROM plans WHERE hash=? AND task_id=?", (body["plan_hash"], self.task_id)).fetchone()
            a = db.execute("SELECT body FROM authorizations WHERE id=? AND task_id=?", (body["authorization_ref"], self.task_id)).fetchone()
        require(p and a, "AUTHORIZATION_MISSING", "Exact plan authorization is required")
        plan, grant = json.loads(p[0]), json.loads(a[0])
        from .resources import resource_hash
        require(plan["resource_hash"] == resource_hash(), "TASK_INSTALLATION", "Use mark2 installation --task " + self.task_id + " to select the preserved task runtime", evidence_refs=[body["installation_ref"]] if body.get("installation_ref") else [])
        validate_plan(plan)
        require_plan_inputs(self.store,body,plan)
        from .decisions import frozen_decision
        frozen_decision(self.store, plan)
        require(isinstance(grant, dict) and grant.get("schema") in {"authorization/v1", "authorization/v2"},
                "CONTRACT_VERSION", "Unexpected authorization version")
        validate(grant, grant["schema"])
        require(plan_hash(plan) == grant["plan_hash"] == body["plan_hash"], "PLAN_STALE", "Plan/grant identity mismatch")
        require(plan["project_id"] == grant["project_id"] == self.store.project_id and plan["task_id"] == grant["task_id"] == self.task_id,
                "AUTHORIZATION_IDENTITY", "Grant is bound to another task or project")
        require(grant["scope"] == plan["scope"] and not grant["revoked"], "AUTHORIZATION_REVOKED", "Authorization revoked or scope changed")
        expiry = datetime.fromisoformat(grant["expires_at"])
        is_durable = (grant.get("schema") == "authorization/v2" and
                      grant.get("execution_policy") == "durable_active_budget")
        if not allow_expired:
            if not is_durable:
                require(expiry.tzinfo is not None and expiry > datetime.now(timezone.utc), "AUTHORIZATION_EXPIRED", "Authorization expired")
            else:
                from .state import active_budget_remaining
                abs_dl = body.get("absolute_deadline")
                if abs_dl is not None:
                    abs_dt = datetime.fromisoformat(abs_dl) if isinstance(abs_dl, str) else datetime.fromtimestamp(abs_dl, timezone.utc)
                    require(datetime.now(timezone.utc) < abs_dt, "AUTHORIZATION_EXPIRED", "Absolute task deadline expired")
                require(active_budget_remaining(task, body) > 0, "BUDGET_EXHAUSTED", "Active execution budget exhausted")
        require(body["steering_version"] == plan["steering_version"] and body["original_request_hash"] == plan["original_request_hash"],
                "INTENT_STALE", "Steering or original intent no longer matches the approved plan")
        policy_path = confined(self.store.root, ".mark2/policies.json", private=True)
        require(digest(policy_path.read_bytes()) == body.get("project_policy_hash"), "POLICY_STALE", "Project restrictions changed since authorization; reassess the plan")
        return task, body, plan, grant

    def authorize(self, role, tool, *, path=None, check_id=None, work_item_id=None):
        task, body, plan, grant = self.records()
        require(role in grant["roles"] and tool in grant["tools"], "TOOL_DENIED", "Role/tool is outside the exact grant")
        from .policy import restrictions, denied
        policy = restrictions(self.store, expected_hash=body.get("project_policy_hash"))
        current = task_inventory(self.store,body,full_inventory=inventory)
        before = body["current_inventory"]
        require(current == before, "WORKSPACE_STALE", "Repository changed outside the last recorded operation; replan affected scope")
        item = next((t for t in plan["tasks"] if t["id"] == work_item_id), None)
        if tool == "patch.apply":
            require(role in {"implementer", "test_author", "documenter"} and item and item["role"] == role and path in item["ownership"], "WRITE_DENIED", "Role/work item does not own this exact path")
            require(path in plan["scope"] and path in grant["scope"], "SCOPE_DENIED", "Write exceeds approved scope")
            with self.store.connect() as db:
                completed = {row[0].split(":", 1)[1] for row in db.execute("SELECT id FROM work_items WHERE task_id=? AND status='COMPLETE'", (self.task_id,))}
            require(set(item["dependencies"]) <= completed, "DEPENDENCY_PENDING", "Predecessor work items must be completed before mutation")
        if tool == "filesystem.read":
            readable = set(plan["scope"]) | {p for c in plan["checks"] for p in c["required_inputs"]}
            require(path in readable, "READ_DENIED", "Read path is outside the plan's granted inputs")
        if path:
            target = confined(self.store.root, path)
            if tool == "patch.apply":
                require(not target.resolve().is_relative_to(KIT_ROOT), "RUNTIME_MUTATION_DENIED", "Use a separate versioned installation to change runtime source; active implementation files cannot be mission-owned writes")
            require(not denied(path,policy), "PROJECT_DENIED", "Project restriction denies this path")
        if tool == "tests.run":
            require(role == "test_executor", "ROLE_DENIED", "Only deterministic test execution may run checks")
            check = next((c for c in plan["checks"] if c["id"] == check_id), None)
            require(check is not None, "COMMAND_DENIED", "Command was not frozen in the approved plan")
            for required_path in check["required_inputs"] + ([] if check["cwd"] == "." else [check["cwd"]]):
                require(not denied(required_path,policy),
                        "PROJECT_DENIED", "Check requires a project-denied input or working directory")
            require(check["environment"]["kind"] == grant["execution_mode"], "ENVIRONMENT_DENIED", "Check environment differs from authorization")
            require(check["environment"]["kind"] != "local" or policy["allow_local_checks"], "ISOLATION_REQUIRED", "Local unisolated verification requires explicit project opt-in; prefer pinned Docker")
        return task, body, plan, grant
