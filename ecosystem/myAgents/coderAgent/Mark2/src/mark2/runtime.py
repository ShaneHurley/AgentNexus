"""Project-scoped task lifecycle and immutable plan admission."""
from __future__ import annotations
from .inputs import MODE,approve_selection,capture,manifest,observe_paths,selected,selection,selection_approval,task_inventory,snapshot_hash,require_plan_inputs

from datetime import datetime, timedelta, timezone
import json
import time
import uuid
from functools import wraps

from .authority import Authority
from .contracts import plan_hash, validate
from .errors import require
from .intake import brief, steer
from .planning import validate_plan
from .project import inventory
from .routing import assess
from .util import canonical, digest
from .telemetry import phase_method


def controlled(method):
    @wraps(method)
    def call(self, task_or_plan, *args, **kwargs):
        task_id = task_or_plan["task_id"] if isinstance(task_or_plan, dict) else task_or_plan
        with self.store.control(task_id):
            if method.__name__ != "cancel":
                from .installations import require_task_installation
                require_task_installation(self.store, json.loads(self.store.task(task_id)["body"]))
            return method(self, task_or_plan, *args, **kwargs)
    return call


class Runtime:
    def __init__(self, store):
        self.store = store

    def start(self, objective, criteria, *, max_operations=100, max_seconds=18000, paths=(), size=None, risk="low", request_type="change", chat_id=None, activation_id=None, input_selection=None, input_selection_source=None, execution_policy="durable_active_budget", absolute_deadline=None):
        entered=time.time();preparation_started=time.monotonic();intake_phase_id=uuid.uuid4().hex
        require(type(max_operations) is int and 1 <= max_operations <= 10000 and type(max_seconds) is int and 1 <= max_seconds <= 18000,
                "BUDGET_INVALID", "Explicit bounded operation/time ceilings are required")
        require(execution_policy in {"durable_active_budget", "strict_execution_window", "strict_wall_clock"}, "POLICY_INVALID", "Unsupported execution policy")
        if absolute_deadline is not None:
            require(isinstance(absolute_deadline, (int, float, str)), "DEADLINE_INVALID", "Absolute deadline must be timestamp or ISO string")
        from .installations import current_installation
        installation = current_installation()
        from .project import binding
        require(binding(self.store.root)["resource_hash"] == installation["resource_hash"], "INSTALLATION_SELECTION", "Start new work with the selected installation; request mark2 installation for its exact launcher")
        installation_ref = self.store.artifact(installation)
        task = brief(self.store.project_id, objective, criteria, request_type=request_type)
        if input_selection is None:
            require(input_selection_source is None,"INPUT_APPROVAL","Selected-input authority requires an exact selection")
            route_paths=paths
        else:
            validate(input_selection,"input-selection/v1")
            require(input_selection["dependency_status"]=="owner_reviewed" and not input_selection["unresolved_inputs"],"INPUT_COVERAGE_INCOMPLETE","Selected inputs require explicit owner review with no unresolved paths")
            require(isinstance(input_selection_source,str) and 0<len(input_selection_source.strip())<=4000,"INPUT_APPROVAL_REQUIRED","Record explicit authority for the exact selected paths before source capture")
            require(set(paths)<=set(input_selection["paths"]),"UNSELECTED_INPUT","Route blast-radius paths must be inside selected coverage")
            route_paths=paths or input_selection["paths"]
        route = assess(task, paths=route_paths, size=size, risk=risk)
        run_id = str(uuid.uuid4())
        selected_state={}
        if input_selection is None:
            baseline = inventory(self.store.root)
            next_contract="change-plan/v2"
        else:
            manifest_ref,manifest_value,baseline,_=capture(self.store,task,input_selection)
            approval_ref,_=approve_selection(self.store,task,input_selection,manifest_ref,manifest_value,input_selection_source)
            selected_state={"input_mode":MODE,"input_manifest_ref":manifest_ref,"input_selection_approval_ref":approval_ref,"input_approval_lineage":[approval_ref]}
            next_contract="change-plan/v3"
        from .context import snapshot_profile
        profile_ref = self.store.artifact(snapshot_profile(self.store, baseline))
        state = {**task, "run_id": run_id, "route": route, "base_inventory": baseline,
                 "current_inventory": baseline, "runtime_started_at": datetime.fromtimestamp(entered,timezone.utc).isoformat(), "plan_hash": None, "authorization_ref": None, "chat_id": chat_id, "activation_id": activation_id, "project_profile_ref": profile_ref, "installation_ref": installation_ref,
                 "execution_policy": execution_policy, "active_seconds_budget": float(max_seconds), "active_seconds_consumed": 0.0, "absolute_deadline": absolute_deadline, **selected_state}
        with self.store.transaction() as db:
            from .activation import choose
            state["activation"] = choose(db, self.store.project_id, task["task_id"], chat_id=chat_id, activation_id=activation_id, create_default=True)
            db.execute("INSERT INTO tasks(id,body,status,remaining,deadline) VALUES(?,?,'READY',?,?)",
                       (task["task_id"], canonical(state), max_operations, entered + max_seconds))
            db.execute("INSERT INTO runs VALUES(?,?,?)", (run_id, task["task_id"], canonical({"engine": "mark2/0.1.0", "resource_hash": __import__("mark2.resources", fromlist=["resource_hash"]).resource_hash()})))
            self.store.event(db, task["task_id"], "intake", prior_state=None, state="READY", request_hash=task["original_request_hash"])
            self.store.event(db,task["task_id"],"phase_started",phase_id=intake_phase_id,phase="intake_preparation")
        from .telemetry import record
        timing_warning=None
        try:record(self.store,task["task_id"],"intake_preparation",identity=intake_phase_id,started_at=entered,elapsed_seconds=max(0,time.monotonic()-preparation_started),status="complete")
        except Exception as error:
            timing_warning={"phase_id":intake_phase_id,"failure":type(error).__name__,"meaning":"Task was created; intake timing is unrecorded"}
            from .telemetry import note_failure
            note_failure(self.store,task["task_id"],intake_phase_id,"intake_preparation",error)
        result={"task_id": task["task_id"], "run_id": run_id, "telemetry_warning":timing_warning, "brief": task, "route": route, "activation": state["activation"], "chat_id": chat_id, "base_snapshot": snapshot_hash(self.store,state,state["base_inventory"]),
                "next_action": "submit an exact "+next_contract+"; documents and model proposals do not confer execution authority"}
        if input_selection is not None:result.update(input_manifest_ref=state["input_manifest_ref"],input_selection_approval_ref=state["input_selection_approval_ref"])
        return result

    @controlled
    def expand_inputs(self, task_id, input_selection, *, source):
        task=self.store.task(task_id);body=json.loads(task["body"])
        eligible={"READY","WAITING_APPROVAL","READY_TO_BUILD","EXECUTING","VERIFYING","REVIEWING","REPAIR"}
        require(selected(body),"INPUT_MODE","Only selected-input tasks can expand selected coverage")
        require(task["status"] in eligible and not body.get("cancel_requested"),"INPUT_EXPANSION_INELIGIBLE","Cancelled, terminal, paused, checkpointed or uncertain work cannot expand inputs")
        validate(input_selection,"input-selection/v1")
        require(input_selection["dependency_status"]=="owner_reviewed" and not input_selection["unresolved_inputs"],"INPUT_COVERAGE_INCOMPLETE","Selected inputs require explicit owner review with no unresolved paths")
        require(isinstance(source,str) and 0<len(source.strip())<=4000,"INPUT_APPROVAL_REQUIRED","Record explicit authority for the exact expanded paths before source capture")
        previous=manifest(self.store,body,intent=True);prior=selection(self.store,previous);selection_approval(self.store,body,previous,prior)
        require(previous["project_policy_hash"]==digest((self.store.directory/"policies.json").read_bytes()),"INPUT_MANIFEST_STALE","Reassess selected coverage after policy changes")
        old_paths=set(prior["paths"]);new_paths=set(input_selection["paths"])
        require(old_paths<new_paths,"INPUT_EXPANSION","Expansion must retain all earlier paths and add at least one new exact path")
        require(observe_paths(self.store,prior["paths"])==body["current_inventory"],"WORKSPACE_STALE","Earlier selected inputs changed outside recorded gateway effects")
        with self.store.connect() as db:
            pending=db.execute("SELECT 1 FROM invocations WHERE task_id=? AND state!='complete'",(task_id,)).fetchone()
            uncertain=db.execute("SELECT 1 FROM budget_reservations WHERE task_id=? AND status='uncertain'",(task_id,)).fetchone()
        require(not pending and not uncertain,"RECONCILIATION_REQUIRED","Reconcile unknown effects and budget exposure before expanding selected inputs")
        manifest_ref,value,current,observations=capture(self.store,body,input_selection,previous=previous,previous_ref=body["input_manifest_ref"])
        require({name:item for name,item in current.items() if name in old_paths}==body["current_inventory"],"WORKSPACE_STALE","Earlier selected inputs changed during expansion capture")
        approval_ref,approval=approve_selection(self.store,body,input_selection,manifest_ref,value,source,action="expand",previous_paths=prior["paths"])
        baseline={name:{"hash":item["hash"],"executable":item["executable"]} for name,item in observations.items() if item["presence"]=="file"}
        require({name:item for name,item in baseline.items() if name in old_paths}==body["base_inventory"],"INPUT_BASELINE_STALE","Earlier selected baseline differs from its immutable first observations")
        old_manifest=body["input_manifest_ref"];old_plan=body.get("plan_hash");old_authorization=body.get("authorization_ref")
        with self.store.transaction() as db:
            row=db.execute("SELECT * FROM tasks WHERE id=?",(task_id,)).fetchone()
            require(row is not None and row["revision"]==task["revision"] and row["epoch"]==task["epoch"] and row["status"]==task["status"],"STATE_RACE","Task changed during input expansion")
            current_body=json.loads(row["body"])
            require(current_body["input_manifest_ref"]==old_manifest and not current_body.get("cancel_requested") and row["status"] in eligible,"INPUT_EXPANSION_INELIGIBLE","Task input authority or eligibility changed during expansion")
            require({name:item for name,item in current.items() if name in old_paths}==current_body["current_inventory"],"WORKSPACE_STALE","Earlier selected inputs changed before expansion commit")
            pending=db.execute("SELECT 1 FROM invocations WHERE task_id=? AND state!='complete'",(task_id,)).fetchone()
            uncertain=db.execute("SELECT 1 FROM budget_reservations WHERE task_id=? AND status='uncertain'",(task_id,)).fetchone()
            require(not pending and not uncertain,"RECONCILIATION_REQUIRED","Effect state changed during selected-input expansion")
            current_body.update(input_manifest_ref=manifest_ref,input_selection_approval_ref=approval_ref,
                                input_approval_lineage=[*current_body["input_approval_lineage"],approval_ref],
                                base_inventory=baseline,current_inventory=current,plan_hash=None,authorization_ref=None)
            db.execute("UPDATE tasks SET body=?,status='READY',revision=revision+1 WHERE id=? AND revision=? AND epoch=?",
                       (canonical(current_body),task_id,task["revision"],task["epoch"]))
            require(db.execute("SELECT changes()").fetchone()[0]==1,"STATE_RACE","Task changed while committing input expansion")
            db.execute("UPDATE work_items SET status='SUPERSEDED' WHERE task_id=? AND status NOT IN ('COMPLETE','SUPERSEDED')",(task_id,))
            self.store.event(db,task_id,"input_expanded",prior_state=task["status"],state="READY",previous_manifest_ref=old_manifest,
                             input_manifest_ref=manifest_ref,input_selection_approval_ref=approval_ref,added_paths=approval["added_paths"],
                             prior_plan_hash=old_plan,prior_authorization_ref=old_authorization)
        return {"task_id":task_id,"status":"READY","input_manifest_ref":manifest_ref,"input_selection_approval_ref":approval_ref,
                "capture_generation":value["capture_generation"],"added_paths":approval["added_paths"],
                "base_snapshot":snapshot_hash(self.store,current_body,current)}

    @controlled
    @phase_method("plan_validation")
    def submit_plan(self, plan):
        validation = validate_plan(plan)
        require(plan["project_id"] == self.store.project_id, "PROJECT_BINDING", "Plan belongs to another project")
        task = self.store.task(plan["task_id"])
        body = json.loads(task["body"])
        require_plan_inputs(self.store,body,plan)
        from .activation import ensure_active
        with self.store.connect() as db:
            ensure_active(db, self.store.project_id, plan["task_id"], body)
        require(task["status"] not in {"CANCELLED", "ACCEPTED", "SIMULATED", "ANSWERED", "FAILED", "UNCERTAIN"} and not body.get("cancel_requested"),
                "TASK_INELIGIBLE", "Cannot replace a terminal, cancelled or uncertain task plan")
        require(plan["original_request_hash"] == body["original_request_hash"] and plan["steering_version"] == body["steering_version"] and plan["criteria"] == body["criteria"],
                "INTENT_STALE", "Plan cannot change approved intent or acceptance criteria")
        require(plan["base_snapshot"] == snapshot_hash(self.store,body,task_inventory(self.store,body,full_inventory=inventory)) == snapshot_hash(self.store,body,body["current_inventory"]), "WORKSPACE_STALE", "Plan baseline is stale")
        require(not any(str(self.store.root) in argument for check in plan["checks"] for argument in check["argv"][1:]),
                "HOST_PATH_IN_CHECK", "Verification must execute copied inputs, not an absolute original project path")
        require(plan["risk"] == body["route"]["risk"] and plan["size"] == body["route"]["size"], "ROUTE_DOWNGRADE", "Plan may not weaken intake risk or size")
        from .decisions import frozen_decision
        frozen_decision(self.store, plan)
        original_changes = __import__("mark2.project", fromlist=["changes"]).changes(body["base_inventory"], body["current_inventory"])
        require(set(original_changes) <= set(plan["scope"]), "REPLAN_SCOPE", "Replacement plan must retain ownership/evidence for preserved task changes")
        baseline_contents = body.setdefault("baseline_contents", {})
        from .util import confined
        from .policy import restrictions, denied
        policy = restrictions(self.store)
        for path in plan["scope"]:
            require(not denied(path, policy), "PROJECT_DENIED", "Scoped baseline input is project-denied")
            target = confined(self.store.root, path)
            if path not in baseline_contents:
                require(not target.exists() or target.is_file() and target.stat().st_size <= 1_000_000, "REVIEW_INPUT_BOUND", "Scoped baseline content exceeds bound; split the task")
                baseline_contents[path] = self.store.artifact(target.read_bytes()) if target.exists() else None
        with self.store.transaction() as db:
            db.execute("INSERT OR IGNORE INTO plans VALUES(?,?,?)", (validation["plan_hash"], plan["task_id"], canonical(plan)))
            body.update(plan_hash=validation["plan_hash"], authorization_ref=None)
            db.execute("UPDATE tasks SET body=?,status='WAITING_APPROVAL',revision=revision+1 WHERE id=? AND revision=?",
                       (canonical(body), plan["task_id"], task["revision"]))
            require(db.execute("SELECT changes()").fetchone()[0] == 1, "STATE_RACE", "Task changed during planning")
            self.store.event(db, plan["task_id"], "plan_submitted", prior_state=task["status"], state="WAITING_APPROVAL", plan_hash=validation["plan_hash"])
        return validation

    @controlled
    def authorize(self, task_id, expected_plan_hash, *, source, execution_mode="docker", expires_hours=8, schema="authorization/v2", closeout_policy=None, execution_policy=None):
        require(source.strip() and execution_mode in {"local", "docker", "simulated"} and 0 < expires_hours <= 24 and schema in {"authorization/v1", "authorization/v2"}, "AUTHORIZATION_INVALID", "Explicit authority source, execution mode, valid schema and expiry are required")
        if closeout_policy is not None:
            require(schema == "authorization/v2", "CONTRACT_INVALID", "closeout_policy requires authorization/v2")
            require(closeout_policy in {"preserve_delayed_closeout", "strict_execution_window"}, "CONTRACT_INVALID", "Invalid closeout_policy")
        if execution_policy is not None:
            require(schema == "authorization/v2", "CONTRACT_INVALID", "execution_policy requires authorization/v2")
            require(execution_policy in {"durable_active_budget", "strict_execution_window", "strict_wall_clock"}, "CONTRACT_INVALID", "Invalid execution_policy")
            if execution_policy == "strict_wall_clock":
                execution_policy = "strict_execution_window"
        task = self.store.task(task_id)
        body = json.loads(task["body"])
        from .activation import ensure_active
        with self.store.connect() as db:
            ensure_active(db, self.store.project_id, task_id, body)
        require(task["status"] == "WAITING_APPROVAL" and body["plan_hash"] == expected_plan_hash, "PLAN_STALE", "Approve the exact current plan hash")
        with self.store.connect() as db:
            row = db.execute("SELECT body FROM plans WHERE hash=?", (expected_plan_hash,)).fetchone()
        plan = json.loads(row[0])
        require_plan_inputs(self.store,body,plan)
        require(task["remaining"] >= len(plan["required_writes"]) + len(plan["checks"]), "BUDGET_INSUFFICIENT", "Reserve capacity for required changes and final checks before authorizing work")
        require(plan["base_snapshot"] == snapshot_hash(self.store,body,task_inventory(self.store,body,full_inventory=inventory)), "WORKSPACE_STALE", "Workspace changed since plan review")
        from .decisions import frozen_decision
        diagnostic=bool(frozen_decision(self.store,plan).get("probe_refs"))
        grant = {"schema": schema, "id": str(uuid.uuid4()), "project_id": self.store.project_id, "task_id": task_id,
                 "plan_hash": expected_plan_hash, "source": source, "scope": plan["scope"], "roles": sorted({t["role"] for t in plan["tasks"]} | {"test_executor"}),
                 "tools": ["filesystem.read", "tests.run"] if diagnostic else ["filesystem.read", "patch.apply", "tests.run"], "expires_at": (datetime.now(timezone.utc) + timedelta(hours=expires_hours)).isoformat(),
                 "max_operations": task["remaining"], "max_seconds": max(1, int(task["deadline"] - time.time())), "additional_cash_allowance_usd": 0,
                 "execution_mode": execution_mode, "revoked": False}
        if schema == "authorization/v2":
            if execution_policy is not None:
                grant["execution_policy"] = execution_policy
                if execution_policy == "durable_active_budget":
                    from .state import active_budget_remaining
                    grant["max_seconds"] = max(1, int(active_budget_remaining(task, body)))
        if closeout_policy is not None:
            grant["closeout_policy"] = closeout_policy
        validate(grant)
        with self.store.transaction() as db:
            db.execute("INSERT INTO authorizations VALUES(?,?,?)", (grant["id"], task_id, canonical(grant)))
            body["authorization_ref"] = grant["id"]
            body["authorization_lineage"] = [*(body.get("authorization_lineage",[]) if selected(body) else []),grant["id"]]
            body["project_policy_hash"] = digest((self.store.directory / "policies.json").read_bytes())
            db.execute("UPDATE tasks SET body=?,status='READY_TO_BUILD',revision=revision+1 WHERE id=? AND revision=?",
                       (canonical(body), task_id, task["revision"]))
            require(db.execute("SELECT changes()").fetchone()[0] == 1, "STATE_RACE", "Task changed during authorization")
            db.execute("UPDATE work_items SET status='SUPERSEDED' WHERE task_id=?", (task_id,))
            for item in plan["tasks"]:
                db.execute("INSERT OR REPLACE INTO work_items VALUES(?,?,?,'READY')", (task_id + ":" + item["id"], task_id, canonical(item)))
            self.store.event(db, task_id, "plan_authorized", prior_state=task["status"], state="READY_TO_BUILD", grant=grant["id"], plan_hash=expected_plan_hash)
        return grant

    def cancel(self, task_id):
        with self.store.transaction() as db:
            row = db.execute("SELECT * FROM tasks WHERE id=?", (task_id,)).fetchone()
            require(row is not None, "TASK_MISSING", "Task does not exist")
            require(row["status"] not in {"ACCEPTED", "SIMULATED", "ANSWERED"}, "TASK_TERMINAL", "Accepted/answered history cannot be cancelled retroactively")
            uncertain = db.execute("SELECT 1 FROM invocations WHERE task_id=? AND state!='complete'", (task_id,)).fetchone()
            status = "UNCERTAIN" if uncertain else "CANCELLED"
            from .activation import set_record
            set_record(db, self.store.project_id, "task", task_id, False)
            body = json.loads(row["body"])
            body["cancel_requested"] = True
            db.execute("UPDATE tasks SET body=?,epoch=epoch+1,status=?,revision=revision+1 WHERE id=?", (canonical(body), status, task_id))
            self.store.event(db, task_id, "cancelled", prior_state=row["status"], state=status, epoch=row["epoch"] + 1)
        return {"status": status, "task_id": task_id, "pending_wakes": "inert by cancellation epoch"}

    @controlled
    def complete_item(self, task_id, work_item_id, *, handoff_ref=None):
        task, body, plan, grant = Authority(self.store, task_id).records()
        item = next((t for t in plan["tasks"] if t["id"] == work_item_id), None)
        require(item is not None, "WORK_ITEM_MISSING", "Unknown work item")
        if item['role'] == 'implementer':
            from .handoff import latest_submission
            latest = latest_submission(self.store,task_id,work_item_id,body['plan_hash'])
            with self.store.connect() as db:
                pending = db.execute('SELECT status FROM work_items WHERE id=? AND task_id=?',(task_id+':'+work_item_id,task_id)).fetchone()
            require(not pending or pending['status']!='READY_FOR_VERIFICATION' or latest is not None,
                    'WORKER_HANDOFF_REQUIRED','A pending submission cannot fall back to unbound legacy completion')
            require(handoff_ref is None or handoff_ref == latest,'WORKER_HANDOFF_BINDING','Completion must use the latest admitted implementation submission')
            handoff_ref = latest
        handoff = None
        if handoff_ref is not None:
            from .handoff import validate_saved
            handoff, output = validate_saved(self.store, task_id, handoff_ref)
            require((handoff['work_item_id'] if handoff.get('schema')=='bound-submission/v1' else output['work_item_id']) == work_item_id, 'WORKER_HANDOFF_BINDING', 'Handoff belongs to another work item')
        with self.store.transaction() as db:
            completed = {row[0].split(":", 1)[1] for row in db.execute("SELECT id FROM work_items WHERE task_id=? AND status='COMPLETE'", (task_id,))}
            require(set(item["dependencies"]) <= completed, "DEPENDENCY_PENDING", "Predecessors are not complete")
            receipts = [json.loads(row[0]) for row in db.execute("SELECT body FROM tool_receipts WHERE task_id=?", (task_id,))]
            written = {json.loads(self.store.read_artifact(r["details_ref"]))["path"] for r in receipts if r["tool"] == "patch.apply" and r["work_item_id"] == work_item_id and r["outcome"] == "final"}
            require(set(item["ownership"]) & set(plan["required_writes"]) <= written, "WORK_ITEM_INCOMPLETE", "Required writes are missing gateway evidence")
            from .evidence import check_states
            evidence = check_states(self.store, task_id, body, plan)
            for check_id in item["checks"]:
                require(evidence[check_id]["status"] == "passed", "WORK_ITEM_CHECK", "Assigned checks need valid current-snapshot evidence before dependent work")
            db.execute("UPDATE work_items SET status='COMPLETE' WHERE id=? AND task_id=?", (task_id + ":" + work_item_id, task_id))
            self.store.event(db, task_id, "work_item_completed", work_item=work_item_id,
                             **({'handoff_ref':handoff_ref,'output_ref':handoff['output_ref'],'plan_hash':body['plan_hash'],
                                 'snapshot':handoff['snapshot'],'verification_refs':[evidence[key]['receipt'] for key in item['checks']]} if handoff else {}))
        return {"work_item_id": work_item_id, "status": "COMPLETE"}

    @controlled
    def steering(self, task_id, interpretation, criteria):
        task = self.store.task(task_id)
        require(task["status"] not in {"ACCEPTED", "SIMULATED", "ANSWERED", "FAILED", "CANCELLED", "UNCERTAIN", "EXECUTING"}, "TASK_INELIGIBLE", "Checkpoint/reconcile active work before steering")
        body = json.loads(task["body"])
        from .activation import ensure_active
        with self.store.connect() as db:
            ensure_active(db, self.store.project_id, task_id, body)
        minimal = {k: body[k] for k in ("schema", "task_id", "project_id", "original_request", "original_request_hash", "interpretation", "criteria", "request_type", "constraints", "exclusions", "critical_unknowns", "steering_version")}
        updated = steer(minimal, interpretation, criteria)
        body.update(updated)
        body.update(plan_hash=None, authorization_ref=None)
        prior_route = body["route"]
        body["route"] = assess(updated, paths=prior_route["blast_radius"], size=prior_route["size"],
                               risk=prior_route["risk"], uncertainty=prior_route["uncertainty"], evidence=prior_route["repository_evidence"])
        with self.store.transaction() as db:
            db.execute("UPDATE tasks SET body=?,status='READY',revision=revision+1 WHERE id=? AND revision=?", (canonical(body), task_id, task["revision"]))
            require(db.execute("SELECT changes()").fetchone()[0] == 1, "STATE_RACE", "Task changed during steering")
            self.store.event(db, task_id, "steering", prior_state=task["status"], state="READY", steering_version=updated["steering_version"])
        return {"task_id": task_id, "steering_version": updated["steering_version"], "status": "READY"}

    @controlled
    def record_answer(self, task_id, answer):
        """Read-only source-bound outcome, with no execution or change claim."""
        from .util import confined
        task = self.store.task(task_id)
        body = json.loads(task["body"])
        from .inputs import selected,manifest,selection,scope_info
        selected_mode=selected(body)
        validate(answer, "answer/v2" if selected_mode else "answer/v1")
        require(body["request_type"] in {"question", "review", "diagnosis"} and task["status"] == "READY", "ANSWER_MODE", "Only a fresh read-only request may use answer completion")
        require(answer["original_request_hash"] == body["original_request_hash"] and answer["steering_version"] == body["steering_version"] and
                {item["criterion_id"] for item in answer["criterion_sources"]} == {item["id"] for item in body["criteria"]}, "ANSWER_INTENT", "Answer must map the current original/steered criteria")
        selected_paths=None;current=None
        if selected_mode:
            value=manifest(self.store,body,intent=True);selected_paths=set(selection(self.store,value)["paths"])
            current=task_inventory(self.store,body)
            require(current==body["current_inventory"] and answer["input_manifest_ref"]==body["input_manifest_ref"] and answer["input_snapshot_ref"]==snapshot_hash(self.store,body,current),"INPUT_MANIFEST_STALE","Selected answer authority or snapshot is stale")
        available = {}
        for source in answer["sources"]:
            require(selected_paths is None or source["path"] in selected_paths and source["path"] in current,"UNSELECTED_INPUT","Answer source is outside current selected observations")
            path = confined(self.store.root, source["path"])
            require(path.is_file() and digest(path.read_bytes()) == source["hash"], "ANSWER_SOURCE", "Answer source is missing or stale")
            available[source["path"]] = source["hash"]
        require(available and all(item["paths"] and set(item["paths"]) <= set(available) for item in answer["criterion_sources"]), "ANSWER_SOURCE", "Each answer criterion requires actual source support")
        ref = self.store.artifact(answer)
        with self.store.transaction() as db:
            db.execute("UPDATE tasks SET status='ANSWERED',revision=revision+1 WHERE id=? AND revision=?", (task_id, task["revision"]))
            require(db.execute("SELECT changes()").fetchone()[0] == 1, "STATE_RACE", "Task changed while recording the answer")
            self.store.event(db, task_id, "answer_recorded", prior_state=task["status"], state="ANSWERED", artifact=ref)
            from .history import History
            excerpt = answer["answer"][:2400]
            omitted = len(answer["answer"]) > len(excerpt)
            summary = ("Source-bound answer excerpt (incomplete; read the full evidence before relying on it): " if omitted or answer["unknowns"] else "Source-bound answer: ") + excerpt
            summary += "\nUnresolved qualifications: " + str(len(answer["unknowns"])) + "; complete answer and all qualifications are in evidence " + ref
            History(self.store).add(summary,
                                    "answer_summary", available, evidence_status="observed", evidence_refs=[ref], input_scope=scope_info(self.store,body) if selected_mode else None, db=db)
        return {"status": "ANSWERED", "evidence_tier": "SOURCE_BOUND_ANSWER", "artifact": ref, "execution_verified": False, "answer": answer["answer"], "unknowns": answer["unknowns"]}
