"""Only runtime evidence can certify a change; author completion is insufficient."""
from __future__ import annotations
from .inputs import task_inventory,snapshot_hash,validate_receipt,receipt_scope_matches,historical_receipt_scope_matches,scope_info,selected

import json
import time
from datetime import datetime

from .authority import Authority
from .contracts import validate
from .errors import require
from .planning import validate_plan, review_required
from .project import changes, inventory
from .util import canonical, digest
from .verification import qualifying_observation_indexes

WORKER_ROLES = {"implementer", "test_author", "documenter"}


def live_provider_certified(*, status, execution_mode, local_unisolated, provider_results):
    """True only for an accepted Docker-isolated run with real, non-simulated worker inference."""
    results = list(provider_results or [])
    return (status == "ACCEPTED" and execution_mode == "docker" and not local_unisolated and bool(results)
            and all(not result.get("simulated") for result in results)
            and any(result.get("role") in WORKER_ROLES and result.get("simulated") is False and result.get("provider_observation_ref") for result in results))


def accept(store, task_id, *, review=None, alignment=None):
    with store.control(task_id):
        current = store.task(task_id)
        if current["status"] in {"ACCEPTED", "SIMULATED"}:
            with store.connect() as db:
                events = [json.loads(row[0]) for row in db.execute("SELECT body FROM events WHERE task_id=? ORDER BY seq DESC", (task_id,))]
            recorded = next((event for event in events if event["event"] == "acceptance"), None)
            require(recorded is not None, "ACCEPTANCE_MISSING", "Terminal task lacks its immutable acceptance record")
            report = json.loads(store.read_artifact(recorded["artifact"]))
            return {**report, "artifact": recorded["artifact"], "already_complete": True}
        return _accept(store, task_id, review=review, alignment=alignment)


def _accept(store, task_id, *, review=None, alignment=None):
    task = store.task(task_id)
    body = json.loads(task["body"])
    with store.connect() as db:
        a = db.execute("SELECT body FROM authorizations WHERE id=? AND task_id=?", (body["authorization_ref"], task_id)).fetchone()
    require(a is not None, "AUTHORIZATION_MISSING", "Exact plan authorization is required")
    current_grant = json.loads(a[0])
    is_v2 = (current_grant.get("schema") == "authorization/v2" and
             current_grant.get("closeout_policy", "preserve_delayed_closeout") != "strict_execution_window")
    task, body, plan, grant = Authority(store, task_id).records(allow_expired=is_v2)
    from .activation import ensure_active
    with store.connect() as db:
        ensure_active(db, store.project_id, task_id, body)
    require(task["status"] not in {"CANCELLED", "UNCERTAIN", "PAUSED", "CHECKPOINTED", "FAILED"}, "ACCEPTANCE_BLOCKED", "Task is not eligible for acceptance")
    current = task_inventory(store,body,full_inventory=inventory)
    require(current == body["current_inventory"], "WORKSPACE_STALE", "Unreceipted repository changes invalidate completion")
    final_snapshot = snapshot_hash(store,body,current)
    changed = changes(body["base_inventory"], current)
    require(changed and set(changed) <= set(plan["scope"]) and set(plan["required_writes"]) <= set(changed), "SCOPE_INCOMPLETE", "Actual changes must satisfy required writes and remain inside approved scope")
    with store.connect() as db:
        rows = db.execute("SELECT body,hash FROM tool_receipts WHERE task_id=? ORDER BY rowid", (task_id,)).fetchall()
        unresolved = db.execute("SELECT key FROM invocations WHERE task_id=? AND state!='complete'", (task_id,)).fetchall()
        incomplete_items = db.execute("SELECT id FROM work_items WHERE task_id=? AND status NOT IN ('COMPLETE','SUPERSEDED')", (task_id,)).fetchall()
        prior_grants = {row["id"]: json.loads(row["body"]) for row in db.execute("SELECT id,body FROM authorizations WHERE task_id=?", (task_id,))}
        prior_plans = {row["hash"]: json.loads(row["body"]) for row in db.execute("SELECT hash,body FROM plans WHERE task_id=?", (task_id,))}
        provider_results = [json.loads(row[0]) for row in db.execute("SELECT result FROM invocations WHERE task_id=? AND state='complete' AND key LIKE 'provider:%'", (task_id,))]
    require(not unresolved, "RECONCILIATION_REQUIRED", "Unresolved operations prevent acceptance")
    require(not incomplete_items, "WORK_ITEM_INCOMPLETE", "Every planned work item must be completed before final acceptance")
    # Versioned judgments never authorize completion without their exact durable proof.
    for call in provider_results:
        if (call.get('output') or {}).get('schema') == 'implementation-judgment/v1':
            from .handoff import latest_submission, validate_saved
            admitted = json.loads(store.read_artifact(call['input_ref']))
            reference = latest_submission(store,task_id,admitted['input']['packet']['work_item_id'],body['plan_hash'])
            require(reference is not None, 'WORKER_HANDOFF_REQUIRED', 'Implementation judgment needs a verified runtime submission')
            validate_saved(store,task_id,reference,allow_expired=is_v2)
    receipts, historical_writes = [], []
    for row in rows:
        receipt = json.loads(row["body"])
        validate_receipt(receipt)
        require(store.read_artifact(row["hash"]) == canonical(receipt).encode(), "RECEIPT_CORRUPT", "Receipt does not match its immutable artifact")
        original = prior_grants.get(receipt["authorization_ref"])
        if (receipt_scope_matches(body,receipt) and receipt["plan_hash"] == body["plan_hash"] and original and original["plan_hash"] == body["plan_hash"] and
                original["project_id"] == store.project_id and original["task_id"] == task_id and not original["revoked"] and
                original["scope"] == plan["scope"] and receipt["role"] in original["roles"] and receipt["tool"] in original["tools"] and receipt["started_at"] < original["expires_at"]):
            receipts.append((receipt, row["hash"]))
        if receipt["tool"] == "patch.apply":
            prior = prior_grants.get(receipt["authorization_ref"])
            original_plan=prior_plans.get(receipt["plan_hash"])
            details=json.loads(store.read_artifact(receipt["details_ref"]))
            require(prior and original_plan and prior["plan_hash"] == receipt["plan_hash"] and prior["project_id"] == store.project_id and prior["task_id"]==task_id and
                    prior["scope"]==original_plan["scope"] and receipt["role"] in prior["roles"] and receipt["tool"] in prior["tools"] and not prior["revoked"] and
                    details.get("path") in original_plan["scope"] and (not selected(body) or original_plan["schema"]=="change-plan/v3" and original_plan["input_manifest_ref"]==receipt.get("input_manifest_ref")) and
                    historical_receipt_scope_matches(store,body,receipt) and receipt["outcome"] == "final" and receipt["started_at"] < prior["expires_at"], "WRITE_EVIDENCE", "Historical write lacks its original exact admitted authorization")
            historical_writes.append((receipt, row["hash"]))
    writes = historical_writes
    written = {json.loads(store.read_artifact(r["details_ref"]))["path"] for r, _ in writes}
    require(set(changed) <= written, "WRITE_EVIDENCE", "Every actual changed path needs a gateway write receipt")
    methods = {m["id"]: m for m in plan["methods"]}
    evidence = {}
    local = False
    for check in plan["checks"]:
        candidates = []
        for receipt, ref in receipts:
            if receipt["tool"] != "tests.run":
                continue
            details = json.loads(store.read_artifact(receipt["details_ref"]))
            if details.get("check_id") == check["id"] and details.get("evidence_purpose") != "probe":
                candidates.append((receipt, ref, details))
        require(candidates, "CHECK_MISSING", "Missing required check: " + check["id"])
        # Retained failure cannot be hidden by rerunning until green on same snapshot.
        current_attempts = [(r, ref, d) for r, ref, d in candidates if r["base_snapshot"] == final_snapshot and all(r["started_at"] >= write["ended_at"] for write, _ in writes)]
        require(current_attempts and all(d["verification"]["passed"] for _, _, d in current_attempts), "CHECK_FAILED", "Failed/flaky or stale required check: " + check["id"])
        receipt, ref, details = current_attempts[-1]
        require(receipt["result_snapshot"] == final_snapshot and receipt["argv"] == check["argv"] and receipt["cwd"] == check["cwd"] and details["check_hash"] == digest(check), "CHECK_STALE", "Verification command, environment or final snapshot differs")
        require(receipt["outcome"] == "final" and not receipt["truncated"] and receipt["exit_code"] == 0 and not receipt["simulated"], "CHECK_UNVERIFIED", "Nonfinal/simulated/failed checks cannot certify execution")
        require(all(receipt["started_at"] >= write["ended_at"] for write, _ in writes), "CHECK_STALE", "Check predates a later approved write")
        for output in receipt["output_refs"]:
            store.read_artifact(output)
        local |= receipt["environment"] == "local_unisolated"
        if bool(qualifying_observation_indexes(check)):
            for method_id in check["method_refs"]:
                method = methods[method_id]
                require(method["oracle_source"]["kind"] != "implementation_output" and bool(method["counterexample_or_negative_control"]), "INSUFFICIENT_EVIDENCE", "Missing independent oracle or negative control")
                evidence.setdefault(method["criterion_id"], []).append(ref)
    require(set(evidence) == {c["id"] for c in plan["criteria"]}, "CRITERION_COVERAGE", "Some criteria lack current method evidence")
    if review_required(plan, body):
        if review is None:
            for call in provider_results:
                if call.get("role") == "code_reviewer" and call.get("bound_review_ref"):
                    review = json.loads(store.read_artifact(call["bound_review_ref"]))
                    break
        require(review is not None, "REVIEW_REQUIRED", "Current independent review is required")
        from .review import resolve_review
        bound_review,judgment=resolve_review(store,task_id,review,allow_expired=is_v2)
        require(judgment['verdict']=='APPROVE' and all(finding['resolved'] for finding in judgment['findings']),
                'REVIEW_FAILED','Independent judgment requires resolved findings and approval')
    require(alignment is not None, "ALIGNMENT_REQUIRED", "Completion needs explicit original-intent alignment")
    from .alignment import validate_alignment
    validated_alignment = validate_alignment(store, task_id, alignment, evidence, allow_expired=is_v2)
    alignment_ref = validated_alignment["judgment_ref"]
    alignment_packet_ref = validated_alignment["packet_ref"]
    from .usage import aggregate
    episode_usage = aggregate(store,task_id)
    provider_tokens = episode_usage['totals']['total_tokens']
    from .telemetry import observations
    phase_usage=observations(store,task_id)
    runtime_started=body.get("runtime_started_at")
    wall_span=max(0,time.time()-datetime.fromisoformat(runtime_started).timestamp()) if runtime_started else None
    status = "SIMULATED" if grant["execution_mode"] == "simulated" or any(call.get("simulated") for call in provider_results) else "ACCEPTED"
    gate_version = "mark2-acceptance/v3" if is_v2 else "mark2-acceptance/v1"
    limitations = [
        "Method semantics require the plan owner's review; runtime enforces bindings and recorded observations.",
        "Negative-control descriptions are planned challenges; execution is established only by retained experiment/check receipts.",
    ]
    if status == "SIMULATED":
        limitations.append("Simulation finished; no real-task acceptance is claimed.")
    report = {"gate_version": gate_version, "task_id": task_id, "status": status,
              "evidence_tier": "OFFLINE_VERIFIED_LOCAL_UNISOLATED" if local else "ISOLATED_EXECUTION_VERIFIED",
              "provider_live_certified": live_provider_certified(status=status, execution_mode=grant["execution_mode"], local_unisolated=local, provider_results=provider_results),
              "plan_hash": body["plan_hash"], "snapshot": final_snapshot, "changed_paths": changed,
              "criteria": evidence, "verification_policy": "criterion-observations/v1",
              "alignment_ref": alignment_ref, "alignment_packet_ref": alignment_packet_ref,
              "limitations": limitations,
              "usage": {"provider_tokens": provider_tokens, "additional_cash_usd": episode_usage["totals"]["cost_usd"], "additional_cash_policy_allowance_usd": grant["additional_cash_allowance_usd"], "provider_attempts": episode_usage["provider_attempts"], "status": episode_usage["status"], "episode": episode_usage}}
    if review_required(plan, body):
        report['bound_review_ref']=digest(bound_review);report['review_judgment_ref']=bound_review['judgment_ref']
    report['input_scope']=scope_info(store,body)
    if body.get('candidate_evaluation_ref'):
        from .candidates import frozen
        eval_record = json.loads(store.read_artifact(body['candidate_evaluation_ref']))
        cand_v2 = (eval_record.get('schema') == 'candidate-evaluation/v2' and
                   eval_record.get('closeout_policy', 'preserve_delayed_closeout') != 'strict_execution_window')
        frozen(store, body, allow_expired=cand_v2)
        report['candidate_evaluation_ref']=body['candidate_evaluation_ref']
        report['candidate_execution_verified']=report['provider_live_certified']
        report['provider_live_certified']=False
        report['limitations'].append('Candidate fixture evidence only; production route promotion requires separate explicit authority.')
    if selected(body):
        report['evidence_tier']='ISOLATED_EXECUTION_SELECTED_INPUTS_VERIFIED'
        report['limitations'].append('Selected declared inputs only; semantic dependency closure and outside preservation are not exhaustively observed. Own gateway writes remain exact-scoped.')
    report["runtime_timing"]={"wall_seconds_since_intake":wall_span,"basis":"Persisted UTC span including possible human/idle waits; host work before runtime start is unknown",
                              "observed_phase_totals_seconds":phase_usage["totals_seconds"],"observation_count":phase_usage["record_count"],"observation_refs":[item["ref"] for item in phase_usage["observations"]],
                              "unfinished_observations":phase_usage["unfinished_observations"],"aggregation":phase_usage["aggregation"]}
    ref = store.artifact(report)
    with store.transaction() as db:
        db.execute("UPDATE tasks SET status=?,revision=revision+1 WHERE id=? AND revision=?", (report["status"], task_id, task["revision"]))
        require(db.execute("SELECT changes()").fetchone()[0] == 1, "STATE_RACE", "Task changed before acceptance")
        store.event(db, task_id, "acceptance", prior_state=task["status"], state=report["status"], artifact=ref)
        if changed and report["status"] == "ACCEPTED":
            from .history import History
            sources = {name: current[name]["hash"] for name in changed if name in current and "hash" in current[name]}
            absent = [name for name in changed if name not in current]
            History(store).add((body["interpretation"][:3000] + " — accepted; inspect the recorded criterion evidence"), "accepted_summary", sources,
                               absent_paths=absent, evidence_refs=[ref], evidence_status="offline_verified", input_scope=scope_info(store,body) if selected(body) else None, db=db)
    return {**report, "artifact": ref}
