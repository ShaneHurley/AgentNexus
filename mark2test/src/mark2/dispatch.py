"""Qualified inference admission; tool requests return through the gateway."""
from __future__ import annotations
from .inputs import task_inventory,snapshot_hash,scope_info

from dataclasses import asdict, replace
from datetime import datetime
import json
import sqlite3
import time
import uuid

from .authority import Authority
from .contracts import validate
from .errors import Mark2Error, require
from .providers.base import Invocation, ProviderError
from .resources import load, read
from .routing import select_task_route
from .util import canonical, digest

ROLE_OUTPUT = {
    "implementer": "implementation-judgment/v1",
    "test_author": "test-authorship/v1",
    "test_executor": "test-evidence/v1",
    "documenter": "documentation/v1",
    "code_reviewer": "review-judgment/v1",
    "researcher": "research-card/v1",
    "planner": "change-plan/v3",
    "sizer": "sizing/v1",
    "alignment_checker": "alignment/v2",
    "brainstormer": "brainstorm/v1",
}


def output_contract(role, packet=None):
    """Legacy assignment contracts retain their original result semantics."""
    if role == 'code_reviewer':
        contract=(packet or {}).get('review_contract',ROLE_OUTPUT[role])
        require(contract in {'review-judgment/v1','code-review/v2'},'REVIEW_CONTRACT','Unsupported requested review contract')
        return contract
    if role == 'implementer' and packet is not None:
        require(packet.get('return_schema') == ('implementation-judgment/v1' if packet.get('schema') == 'worker-task/v5' else 'worker-result/v2' if packet.get('schema') == 'worker-task/v4' else 'worker-result/v1'),
                'PACKET_ROLE_CONTRACT', 'Result version must match the versioned assignment')
        return packet['return_schema']
    return (packet or {}).get('return_schema', ROLE_OUTPUT.get(role, "worker-result/v1"))


def codex_provider(configuration, *, root=None):
    if isinstance(configuration, dict) and configuration.get("provider") in {"mock", "fake"}:
        from .providers.mock import MockWorkerProvider
        return MockWorkerProvider(configuration, root=root)
    from .providers.codex_subscription import CodexCLIProvider
    allowed = {"executable", "expected_version", "model", "expected_executable_sha256", "catalog_path", "expected_catalog_sha256", "reasoning_effort"}
    require(set(configuration) == allowed, "PROVIDER_CONFIG", "Codex route needs explicit executable, catalog, version, model and effort pins")
    require(configuration["reasoning_effort"] in {"low", "medium", "high"}, "EFFORT_UNSUPPORTED", "Mark 2 route intents support low, medium and high")
    return CodexCLIProvider(**configuration)


def invoke_role(store, task_id, role, input_packet, routes, *, provider, route_id, operation_key, context_id=None, tool_results=()):
    try:
        return _invoke_role(store, task_id, role, input_packet, routes, provider=provider, route_id=route_id, operation_key=operation_key, context_id=context_id, tool_results=tool_results)
    except (Mark2Error, ProviderError) as error:
        if getattr(error,'rejected_result',False):
            if store.task(task_id)['status']=='CHECKPOINTED':
                from .continuation import checkpoint
                try:error.continuation=checkpoint(store,task_id,'Inspect the retained rejected completed response; no automatic retry or refund is authorized')
                except (Mark2Error,OSError) as checkpoint_error:error.checkpoint_error=getattr(checkpoint_error,'code',type(checkpoint_error).__name__)
            raise
        category = error.code if isinstance(error, Mark2Error) else error.category
        checkpointable = category in {"QUOTA_LIMITED", "QUOTA_UNKNOWN", "ACCOUNT_UNKNOWN", "AUTH_INTERACTIVE_REQUIRED", "AUTH_CHANGED", "OBSERVATION_EXPIRED", "STATUS_UNAVAILABLE", "STATUS_TIMEOUT", "account_limit", "authorization"}
        if checkpointable and store.task(task_id)["status"] not in {"CANCELLED", "UNCERTAIN", "PAUSED", "ACCEPTED", "ANSWERED", "SIMULATED", "FAILED"}:
            from .continuation import checkpoint
            from .provider_lifecycle import pause_for_status
            try:
                pause_for_status(store, task_id, str(category))
                saved = checkpoint(store, task_id, "refresh the preserved account/route eligibility, then continue the same task")
                error.continuation = saved
                if isinstance(error, Mark2Error):
                    error.evidence_refs.append(saved["checkpoint"])
                    error.required_action += "; preserved task: " + saved["manual_command"]
            except (Mark2Error, OSError) as checkpoint_error:
                error.checkpoint_error = getattr(checkpoint_error,"code",type(checkpoint_error).__name__)
        raise


def _invoke_role(store, task_id, role, input_packet, routes, *, provider, route_id, operation_key, context_id=None, tool_results=()):
    require(role in ROLE_OUTPUT, "ROLE_UNKNOWN", "This execution adapter admits worker, document/test author, and independent reviewer roles")
    task, body, plan, grant = Authority(store, task_id).records()
    require(role == "code_reviewer" or role in grant["roles"], "ROLE_DENIED", "Role is outside this task's exact grant")
    original_input = {"packet": input_packet, "tool_results": list(tool_results)}
    original_input_hash = digest(original_input)
    # Retrieve a completed call before constructing mutable current context.
    key = "provider:" + operation_key
    with store.connect() as db:
        saved = db.execute("SELECT task_id,state,result FROM invocations WHERE key=?", (key,)).fetchone()
    if saved:
        require(saved["task_id"] == task_id and saved["state"] == "complete", "RECONCILIATION_REQUIRED", "Existing provider outcome cannot be replayed")
        record = json.loads(saved["result"])
        require(record.get("status") not in {"REJECTED_PROPOSAL","REJECTED_RESULT","REJECTED_BEFORE_REMOTE_ACCEPTANCE"}, "PROVIDER_RESULT_REJECTED", "This known response was rejected; diagnose it rather than replay its requests")
        require(record.get("status") != "RECOVERED_RESPONSE_ONLY", "PROVIDER_RESULT_QUARANTINED", "Recovered response is quarantined; no automatic inference or tool replay")
        require(record.get("input_ref"), "RECONCILIATION_REQUIRED", "Saved response lacks its admitted intent lineage")
        admitted_input = json.loads(store.read_artifact(record["input_ref"]))
        require(admitted_input["plan_hash"] == body["plan_hash"] and admitted_input["steering_version"] == body["steering_version"] and admitted_input["original_request"] == body["original_request"],
                "PLAN_STALE", "Saved provider response belongs to superseded intent; it cannot supply new tool requests")
        require(record.get("original_input_hash") == original_input_hash and record.get("role") == role and record.get("route_id") == route_id, "OPERATION_CONFLICT", "Provider key belongs to another exact request")
        if (record.get('output') or {}).get('schema')=='implementation-judgment/v1' and record['output']['status']=='READY_FOR_VERIFICATION':
            from .handoff import validate_saved
            require(record.get('handoff_ref'), 'WORKER_HANDOFF_REQUIRED', 'Cached judgment lacks its exact bound submission')
            submission,_=validate_saved(store,task_id,record['handoff_ref'])
            require(submission['operation_key']==key and submission['context_id']==record['context_id'] and
                    submission['response_ref']==record['output_ref'] and submission['output_ref']==digest(record['output']),
                    'SUBMISSION_BINDING', 'Cached judgment must refer to its own exact completed invocation')
        return {"output": record.get("output"), "tool_calls": record.get("tool_calls", []), "record": record, "replayed": False, "already_complete": True,
                **({'bound_review':json.loads(store.read_artifact(record['bound_review_ref']))} if record.get('bound_review_ref') else {}),
                "status": "SIMULATED" if record.get("simulated") else "PROPOSAL_UNVERIFIED"}
    require(task["status"] in {"READY_TO_BUILD", "EXECUTING", "VERIFYING", "REVIEWING", "REPAIR"} and not body.get("cancel_requested"), "TASK_INELIGIBLE", "Resume/reconcile stopped work before a new provider assessment")
    effort = effort_for(body, role)
    chosen = select_task_route(store, body, routes, role=role, size=plan["size"], risk=plan["risk"], effort=effort,
                          context_tokens=(len(canonical(input_packet)) + 3) // 4, allowance_usd=grant["additional_cash_allowance_usd"])["chosen"]
    require(chosen["id"] == route_id and chosen["provider"] == getattr(provider, "name", None), "ROUTE_PIN", "Selected route does not match the transport")
    require(getattr(provider, "model", chosen["model"]) == chosen["model"] and getattr(provider, "reasoning_effort", effort) == effort,
            "ROUTE_PIN", "Actual transport model/effort differs from the selected route")
    from .candidates import require_provider
    require_provider(store, body, chosen, provider)
    qual = chosen.get("qualification", {})
    if qual.get("schema") == "qualification-evidence/v1" and not body.get("candidate_evaluation_ref"):
        require(callable(getattr(provider, "configuration", None)), "QUALIFICATION_PIN_MISMATCH", "Provider configuration is required")
        prov_config = provider.configuration()
        require(digest(prov_config) == qual.get("configuration_hash"), "QUALIFICATION_PIN_MISMATCH", "Provider configuration does not match qualification pin")
        require(getattr(provider, "model", None) == chosen.get("model") and getattr(provider, "reasoning_effort", None) == effort and chosen.get("efforts") == [effort],
                "QUALIFICATION_PIN_MISMATCH", "Provider model and reasoning effort must equal the route")
        from .resources import resource_hash
        require(resource_hash() == qual.get("resource_hash"), "QUALIFICATION_PIN_MISMATCH", "Resource hash does not match qualification pin")
        transport_pin_val = None
        if callable(getattr(provider, "transport_pin", None)):
            transport_pin_val = provider.transport_pin()
        else:
            try:
                from .providers.account_status import transport_pin
                transport_pin_val = transport_pin(prov_config)
            except Exception:
                transport_pin_val = None
        if qual.get("transport_hash") is not None:
            require(transport_pin_val == qual["transport_hash"], "QUALIFICATION_PIN_MISMATCH", "Provider transport pin does not match qualification")
        elif not getattr(provider, "simulated", False):
            require(False, "QUALIFICATION_PIN_MISMATCH", "Real provider dispatch requires a live transport pin")
    contract = output_contract(role,input_packet)
    schema_name, version = contract.split("/")
    schema = load("schemas/" + schema_name + "." + version + ".json")
    context_id = context_id or uuid.uuid5(uuid.NAMESPACE_URL, task_id + ":" + operation_key).hex
    supplied = {}
    owner = uuid.uuid4().hex
    workspace_fence = store.acquire("__workspace__", owner, seconds=240)
    fence = None
    admitted = False
    from .usage import best_effort as observe_usage
    usage_configuration_ref = None
    journal = None
    rejected_result = False
    invoke_start = time.monotonic()
    try:
        usage_configuration_ref = store.artifact(provider.configuration()) if callable(getattr(provider,"configuration",None)) else digest(chosen)
        fence = store.acquire(task_id, owner, seconds=240)
        # Revalidate state after obtaining both execution leases.
        task, body, plan, grant = Authority(store, task_id).records()
        if role == "code_reviewer":
            from .review import review_packet
            input_packet = review_packet(store, task_id,contract=contract)
        else:
            from .context import compile_packet
            require(isinstance(input_packet, dict) and input_packet.get("schema") in {"worker-task/v1", "worker-task/v2", "worker-task/v3", "worker-task/v4", "worker-task/v5"}, "PACKET_REQUIRED", "Tool-free workers require a compiled versioned worker-task")
            with store.connect() as db:
                reference_grants = {row["key"].split(":", 1)[1]: json.loads(row["value"]) for row in db.execute("SELECT key,value FROM metadata WHERE key LIKE 'reference-grant:%'")}
            input_packet = compile_packet(store, input_packet, reference_grants)
            assigned = next(item for item in plan["tasks"] if item["id"] == input_packet["packet"]["work_item_id"])
            require(assigned["role"] == role, "ROLE_DENIED", "Provider responsibility differs from the approved work-item role")
            pin = input_packet["packet"]["route_pin"]
            require(pin["provider"] == chosen["provider"] and pin["requested_model"] == chosen["model"] and pin["requested_effort"] == effort and
                    pin["capability_manifest_hash"] == digest(chosen), "ROUTE_PIN", "Worker packet must pin the actual effective qualified route")
        supplied = compose_input(store, task_id, body, plan, role, input_packet, context_id,contract=contract)
        tools = [] if role == "code_reviewer" else tool_requests(input_packet["packet"]["tools"])
        if role != "code_reviewer":
            # Inference consumes the same finite operation allowance as effects.
            # Reserve required writes, final checks and a consequential review.
            from .planning import validate_plan
            with store.connect() as db:
                writes = [json.loads(row[0]) for row in db.execute("SELECT body FROM tool_receipts WHERE task_id=? AND json_extract(body,'$.tool')='patch.apply'", (task_id,))]
            written = {json.loads(store.read_artifact(receipt["details_ref"]))["path"] for receipt in writes if receipt["outcome"] == "final"}
            reserve = len(set(plan["required_writes"]) - written) + len(plan["checks"]) + int(validate_plan(plan)["required_independent_review"])
            require(task["remaining"] >= reserve + 1, "BUDGET_INSUFFICIENT", "Preserve operation capacity for required writes, final checks and independent review before inference")
        from .provider_lifecycle import assess_before_dispatch
        provider_binding = assess_before_dispatch(store, task_id, provider, chosen, role, effort)
        if provider_binding:
            supplied["provider_observation_ref"] = provider_binding["observation_ref"]
            supplied["provider_binding_key"] = provider_binding["key"]
        if contract == 'implementation-judgment/v1':
            supplied['admitted_revision'] = store.task(task_id)['revision'] + 1
        from .state import is_durable_execution, active_budget_remaining
        from datetime import datetime
        is_durable = is_durable_execution(task, body, grant)
        if is_durable:
            rem_active = active_budget_remaining(task, body)
            abs_dl = body.get("absolute_deadline")
            if abs_dl is not None:
                abs_ts = abs_dl if isinstance(abs_dl, (int, float)) else datetime.fromisoformat(abs_dl).timestamp()
                rem_active = min(rem_active, max(0.0, abs_ts - time.time()))
            inv_timeout = min(180.0, max(0.0, rem_active))
            inv_deadline = time.time() + inv_timeout
        else:
            inv_deadline = min(task["deadline"], time.time() + 180)
            inv_timeout = 180.0
        request = Invocation(
            run_id=body["run_id"],
            role=role,
            prompt=read("roles/" + role.replace("_", "-") + ".md"),
            input_packet=supplied,
            model_tier="qualified",
            max_output_tokens=8192,
            idempotency_key=key,
            model=chosen["model"],
            tools=tuple(tools),
            tool_results=tuple(tool_results),
            output_schema=schema,
            deadline=inv_deadline,
        )
        if callable(getattr(provider, "prepare_wire", None)):
            prepared = provider.prepare_wire(request)
        else:
            from .providers.base import Provider
            prepared = Provider.prepare_wire(provider, request)
        request = replace(request, prepared_wire=prepared)
        if callable(getattr(provider, "measure_envelope", None)):
            measurement = provider.measure_envelope(request, context_limit=chosen["context_tokens"])
            require(
                measurement.fits,
                "ROUTE_CONTEXT",
                f"Compiled evidence, schemas, tools and output reserve exceed the qualified route context; {measurement.diagnostic}",
                measurement=asdict(measurement) if hasattr(measurement, '__dataclass_fields__') else measurement,
            )
        else:
            require(context_tokens(supplied, role, tools, tool_results) + 8192 <= chosen["context_tokens"], "ROUTE_CONTEXT", "Compiled evidence, schemas, tools and output reserve exceed the qualified route context")
        previous = store.admit(task_id, key, digest({"role": role, "input": supplied, "route": chosen}), owner, fence, task["epoch"], request_ref=store.artifact(supplied),
                               expected_plan_hash=body["plan_hash"], expected_authorization=grant["id"], provider_binding=provider_binding, timeout_seconds=inv_timeout)
        if previous:
            require(previous.get("status") not in {"REJECTED_PROPOSAL", "REJECTED_RESULT", "REJECTED_BEFORE_REMOTE_ACCEPTANCE"}, "PROVIDER_RESULT_REJECTED", "This known response was rejected; diagnose it rather than replay its requests")
            return previous
        admitted = True
        observe_usage(store,task_id,key,configuration_ref=usage_configuration_ref,source_event='admitted',disposition='admitted_not_invoked',requested_model=chosen['model'])
        if getattr(provider, "journal_supported", False):
            from .provider_journal import create
            try:
                journal = create(store, task, body, request, supplied=supplied, route=chosen, provider=provider,
                                 grant=grant, original_input=original_input, input_packet=input_packet)
            except Exception as persistence:
                error = ProviderError("Provider evidence persistence failed before invocation", category="evidence", remote_acceptance="unknown")
                error.evidence_persistence_error = type(persistence).__name__
                raise error from None
            request = replace(request, evidence_journal=journal)
        # Configuration pin is stable across admission, journal and recovery.
        if journal is not None:usage_configuration_ref=journal.binding['configuration_ref']
        observe_usage(store,task_id,key,configuration_ref=usage_configuration_ref,source_event='invoke_started',disposition='provider_acceptance_unknown',requested_model=chosen['model'],prompt_bytes=len(canonical(__import__('mark2.provider_journal',fromlist=['serialize_request']).serialize_request(request)).encode('utf-8')),estimated_input_tokens=context_tokens(supplied,role,tools,tool_results))
        invoke_start = time.monotonic()
        result = provider.invoke(request)
        observe_usage(store,task_id,key,configuration_ref=usage_configuration_ref,source_event='invocation_result',disposition='returned_pending_validation',usage=result.usage,requested_model=chosen['model'])
        try:
            calls = validate_provider_result(result, role=role, task_id=task_id, body=body, supplied=supplied, store=store,
                                             input_packet=input_packet, tools=tools, context_id=context_id)
        except Mark2Error as invalid:
            # Only this explicit post-response validation phase can establish a
            # known invalid completion. Generic/process/persistence errors cannot.
            if journal is not None and not journal.failure:
                from .provider_outcomes import reject_completed_response
                try:
                    rejected=reject_completed_response(store,task_id,key,result,journal,invalid,owner=owner,fence=fence,simulated=bool(getattr(provider,'simulated',False)),elapsed_seconds=max(0.0, time.monotonic() - invoke_start))
                except (Mark2Error,ProviderError,OSError,sqlite3.Error) as proof_error:
                    invalid.completion_proof_error=getattr(proof_error,'code',type(proof_error).__name__)
                    if isinstance(proof_error,(OSError,sqlite3.Error)):invalid.evidence_persistence_error=type(proof_error).__name__
                else:
                    rejected_result=True;invalid.rejected_result=True
                    invalid.evidence_refs.extend([rejected['rejection_ref'],rejected['provider_journal_ref']])
                    invalid.required_action='Inspect the rejected completed response; consumed allowance is settled without refund. No automatic retry or acceptance is authorized.'
            raise
        handoff = None
        if not calls and role == 'implementer' and result.output.get('schema') == 'worker-result/v2' and result.output['status'] == 'READY_FOR_VERIFICATION':
            from .handoff import prepare
            handoff = prepare(store,task_id,result.output,input_packet['packet'])
        output_ref = store.artifact({"output": result.output, "tool_calls": calls})
        record = {"role": role, "context_id": context_id, "output_hash": digest(result.output), "output_ref": output_ref,
                  "input_ref": store.artifact(supplied), "simulated": bool(getattr(provider, "simulated", False)),
                  "offline": bool(getattr(provider, "offline", False) or getattr(provider, "name", None) in {"mock", "fake"}),
                  "original_input_hash": original_input_hash, "route_id": route_id,'route_ref':store.artifact(chosen),
                  "original_input_ref": store.artifact(original_input), "output": result.output, "tool_calls": calls,
                  "review_packet_ref": store.artifact(input_packet) if role == "code_reviewer" else None,
                  "requested_model": chosen["model"], "confirmed_model": None, "requested_effort": effort, "confirmed_effort": None,
                  "provider_observation_ref": provider_binding["observation_ref"] if provider_binding else None,
                  "provider_binding_key": provider_binding["key"] if provider_binding else None,
                  "identity_status": "requested_only", "usage": asdict(result.usage) if result.usage else None,
                  "provider_request_id": result.provider_request_id,
                  "provider_journal_ref": journal.ref if journal else None}
        if not calls and role == 'implementer' and result.output.get('schema') == 'implementation-judgment/v1' and result.output['status'] == 'READY_FOR_VERIFICATION':
            from .submission import bind
            handoff = bind(store,task,body,record,key,input_packet['packet'],supplied)
        if handoff:record['handoff_ref'] = handoff[0]
        bound = None
        if role=='code_reviewer':
            from .review import bind_review
            record['judgment_ref']=store.artifact(result.output)
            bound,bound_ref=bind_review(store,task,body,record,key,input_packet)
            record['bound_review_ref']=bound_ref
        with store.transaction() as db:
            current = db.execute("SELECT epoch,body,revision FROM tasks WHERE id=?", (task_id,)).fetchone()
            lease = db.execute("SELECT fence,owner,expires FROM leases WHERE task_id=?", (task_id,)).fetchone()
            require(current["epoch"] == task["epoch"] and lease["fence"] == fence and lease["owner"] == owner and lease["expires"] > __import__("time").time(), "STALE_OWNER", "Provider result arrived after cancellation or ownership change")
            current_body = json.loads(current["body"])
            if contract == 'implementation-judgment/v1':
                workspace_lease=db.execute('SELECT * FROM leases WHERE task_id=?',('__workspace__',)).fetchone()
                require(current['revision']==supplied['admitted_revision'] and workspace_lease['owner']==owner and workspace_lease['fence']==workspace_fence and workspace_lease['expires']>__import__('time').time(), 'STALE_OWNER', 'Submission revision or workspace lease changed')
                from .project import inventory
                require(task_inventory(store,current_body,full_inventory=inventory)==current_body['current_inventory'], 'SUBMISSION_SNAPSHOT', 'Source changed before submission commit')
            require(current_body["plan_hash"] == body["plan_hash"] and current_body["authorization_ref"] == grant["id"], "PLAN_STALE", "Provider result belongs to a superseded plan")
            db.execute("UPDATE invocations SET state='complete',result=? WHERE key=?", (canonical(record), key))
            db.execute("UPDATE budget_reservations SET status='settled' WHERE operation_key=?", (key,))
            elapsed = max(0.0, time.monotonic() - invoke_start)
            current_body["active_seconds_consumed"] = current_body.get("active_seconds_consumed", 0.0) + elapsed
            if "active_reservations" in current_body:
                current_body["active_reservations"].pop(key, None)
            if handoff:
                from .handoff import persist
                persist(store,db,task_id,result.output,*handoff)
            if role in {"implementer", "test_author", "documenter", "test_executor", "researcher", "planner", "sizer", "alignment_checker", "brainstormer"}:
                prior_authors = set(current_body.get("author_context_ids", []))
                if current_body.get("author_context_id"):
                    prior_authors.add(current_body["author_context_id"])
                prior_authors.add(context_id)
                current_body["author_context_ids"] = sorted(prior_authors)
                current_body["author_context_id"] = context_id
            db.execute("UPDATE tasks SET body=?,revision=revision+1 WHERE id=?", (canonical(current_body), task_id))
            store.event(db, task_id, "provider_result", output_ref=output_ref, context_id=context_id, role=role,
                        operation_key=key,**({'handoff_ref':handoff[0],'invocation_ref':handoff[1]['invocation_ref']} if handoff and handoff[1].get('schema')=='bound-submission/v1' else {}),**({'bound_review_ref':record['bound_review_ref'],'invocation_ref':bound['invocation_ref']} if bound else {}))
        observe_usage(store,task_id,key,configuration_ref=usage_configuration_ref,source_event='validated',disposition='completed',usage=result.usage,requested_model=chosen['model'])
        return {"output": result.output, "tool_calls": calls, "record": record,**({'bound_review':bound} if bound else {}), "status": "SIMULATED" if record["simulated"] else "GATEWAY_REQUESTS" if calls else "PROPOSAL_UNVERIFIED"}
    except ProviderError as error:
        elapsed = max(0.0, time.monotonic() - invoke_start) if admitted else 0.0
        if admitted:
            observe_usage(store,task_id,key,configuration_ref=usage_configuration_ref,source_event='error:'+error.category,disposition='rejected_before_acceptance' if error.remote_acceptance=='rejected' else 'outcome_unknown',usage=getattr(getattr(error,'response',None),'usage',None),requested_model=chosen['model'])
        if admitted and error.remote_acceptance == "rejected":
            journal_ref = journal.ref if journal else getattr(error, "journal_ref", None)
            record = {"role": role, "status": "REJECTED_BEFORE_REMOTE_ACCEPTANCE", "category": error.category, "simulated": bool(getattr(provider, "simulated", False))}
            if journal_ref:
                record["provider_journal_ref"] = journal_ref
            with store.transaction() as db:
                current_task = db.execute("SELECT body FROM tasks WHERE id=?", (task_id,)).fetchone()
                current_body = json.loads(current_task[0]) if current_task else {}
                current_body["active_seconds_consumed"] = current_body.get("active_seconds_consumed", 0.0) + elapsed
                if "active_reservations" in current_body:
                    current_body["active_reservations"].pop(key, None)
                db.execute("UPDATE invocations SET state='complete',result=? WHERE key=?", (canonical(record), key))
                db.execute("UPDATE budget_reservations SET status='settled' WHERE operation_key=?", (key,))
                db.execute("UPDATE tasks SET body=?,status='READY_TO_BUILD',revision=revision+1 WHERE id=? AND epoch=?", (canonical(current_body), task_id, task["epoch"]))
                store.event(db, task_id, "provider_rejected", operation_key=key, category=error.category, elapsed_seconds=elapsed, **({"journal_ref": journal_ref} if journal_ref else {}))
            if journal_ref:
                error.journal_ref = journal_ref
        elif admitted:
            details = {"role": role, "status": "OUTCOME_UNKNOWN", "category": error.category,
                       "provider_journal_ref": journal.ref if journal else getattr(error, "journal_ref", None),
                       "evidence_persistence_error": getattr(error, "evidence_persistence_error", None)}
            store.uncertain(task_id, key, result=details, elapsed_seconds=elapsed)
            error.journal_ref = details["provider_journal_ref"]
        raise
    except BaseException as error:
        elapsed = max(0.0, time.monotonic() - invoke_start) if admitted else 0.0
        if admitted:
            observe_usage(store,task_id,key,configuration_ref=usage_configuration_ref,source_event='error:'+getattr(error,'code',type(error).__name__),disposition='rejected_completed_output' if rejected_result else 'outcome_unknown',requested_model=chosen['model'])
        if admitted and not rejected_result:
            ref = journal.ref if journal else None
            store.uncertain(task_id, key, result={"role": role, "status": "OUTCOME_UNKNOWN", "provider_journal_ref": ref,
                                                "evidence_persistence_error": getattr(error,'evidence_persistence_error',None) or (journal.failure if journal else None) or (type(error).__name__ if isinstance(error,(OSError,sqlite3.Error)) else None),
                                                'completion_proof_error':getattr(error,'completion_proof_error',None)},
                            elapsed_seconds=elapsed)
            if ref and hasattr(error, "evidence_refs"):error.evidence_refs.append(ref)
        raise
    finally:
        if fence is not None:
            store.release(task_id, owner, fence)
        store.release("__workspace__", owner, workspace_fence)


def effort_for(body, role):
    return body["route"]["effort_intent"] if role == "code_reviewer" else "medium" if body["route"]["risk"] == "high" else "low"


def compose_input(store, task_id, body, plan, role, compiled_input, context_id, *, contract=None):
    authors = sorted(set(body.get("author_context_ids", [])) | ({body["author_context_id"]} if body.get("author_context_id") else set()))
    if role == "code_reviewer":
        require(context_id not in authors and context_id != body.get("author_context_id", "host-native-unobserved"),
                "REVIEW_PROVENANCE", "Reviewer context must differ from every known author context")
    from .prompt_rendering import render_semantic_context
    contract_name = contract or output_contract(role, compiled_input.get('packet') if role != 'code_reviewer' else None)
    if isinstance(compiled_input, dict) and "rendered_context" in compiled_input and compiled_input["rendered_context"].get("output_contract") == contract_name and compiled_input["rendered_context"].get("role") == role:
        rendered = compiled_input["rendered_context"]
    else:
        rendered = render_semantic_context(
            store,
            task_id,
            role,
            compiled_input,
            body=body,
            plan=plan,
            context_id=context_id,
            contract=contract_name,
            tools=[] if role == "code_reviewer" else None,
        )
    is_legacy = contract_name in {"worker-result/v1", "worker-result/v2", "code-review/v2"}
    supplied = {
        "input_scope": scope_info(store, body),
        "input": compiled_input,
        "context_id": context_id,
        "author_context_id": body.get("author_context_id", "host-native-unobserved"),
        "project_id": store.project_id,
        "task_id": task_id,
        "plan_hash": body["plan_hash"],
        "snapshot": snapshot_hash(store, body, body["current_inventory"]),
        "original_request": body["original_request"],
        "steering_version": body["steering_version"],
        "output_contract": contract_name,
        "tools": "No native tools. Return either declarative gateway requests or the assigned role output; requests do not execute tools by themselves.",
        "rendered_context": rendered,
        "component_hashes": rendered["component_hashes"],
        "rendered_hash": rendered["rendered_hash"],
    }
    if is_legacy:
        supplied["criteria"] = plan["criteria"]
        supplied["constraints"] = body["constraints"]
        supplied["exclusions"] = body["exclusions"]
        supplied["interpretation"] = body["interpretation"]
    if role == "code_reviewer":
        from .context import profile_context
        supplied["conventions"] = profile_context(store, body)
        supplied["author_contexts_hash"] = digest(authors)
        supplied["known_author_context_count"] = len(authors)
    return supplied


def context_tokens(supplied, role, tools, tool_results=()):
    name, version = supplied['output_contract'].split("/")
    from .prompt_rendering import compact_tool_results, deduplicate_model_input
    model_view = deduplicate_model_input(supplied)
    compacted_results = compact_tool_results(list(tool_results)) if tool_results else tool_results
    size = sum(len(value.encode()) for value in (canonical(model_view), canonical(list(compacted_results)), canonical(tools),
                canonical(load("schemas/" + name + "." + version + ".json")), read("roles/" + role.replace("_", "-") + ".md")))
    # Explicit estimate, including schemas/tool declarations and a small metadata
    # envelope allowance. Observed usage is never replaced by this estimate.
    return (size + 3) // 4 + 128


def tool_requests(allowed):
    result = []
    if "filesystem.read" in allowed:
        result.append({"name": "filesystem.read", "parameters": {"type": "object", "properties": {"path": {"type": "string"}}, "required": ["path"], "additionalProperties": False}})
    if "patch.apply" in allowed:
        result.append({"name": "patch.apply", "parameters": {"type": "object", "properties": {"path": {"type": "string"}, "before_hash": {"type": ["string", "null"]}, "content": {"type": ["string", "null"]}}, "required": ["path", "before_hash", "content"], "additionalProperties": False}})
    return result


def validate_provider_result(result, *, role, task_id, body, supplied, input_packet, tools, context_id, store=None, recovery=False):
    """Same response/provenance validation for live results and offline recovery."""
    contract = supplied['output_contract'] if role=='code_reviewer' else output_contract(role,input_packet['packet'])
    require(role!='code_reviewer' or contract in {'review-judgment/v1','code-review/v2'},'REVIEW_CONTRACT','Unsupported admitted review contract')
    require(supplied['output_contract'] == contract, 'PROVIDER_CONTRACT', 'Admitted result contract differs from the assignment')
    require(not (result.tool_calls and result.output is not None), "PROVIDER_CONTRACT", "Return an output or declarative gateway requests, never both")
    calls = [asdict(call) for call in result.tool_calls]
    if calls:
        require(role != "code_reviewer" and len(calls) <= 16 and {call["name"] for call in calls} <= {tool["name"] for tool in tools} and
                len({call["call_id"] for call in calls}) == len(calls), "NATIVE_TOOLS_DENIED", "Only bounded declarative requests for advertised gateway tools are accepted")
    else:
        validate(result.output, contract)
    if role == "code_reviewer":
        from .review import validate_judgment
        validate_judgment(result.output,input_packet,context_id=context_id,supplied=supplied,contract=contract)
    if not calls and role != "code_reviewer":
        ownership = set(input_packet["packet"]["ownership"])
        require(set(result.output["changed_paths"]) <= ownership, "WORKER_RESULT_SCOPE", "Worker result reports paths outside its assigned ownership")
        if role == "implementer":
            if contract == 'implementation-judgment/v1':
                if result.output['status'] == 'READY_FOR_VERIFICATION':
                    from .submission import evidence
                    require(store is not None, 'SUBMISSION_BINDING', 'Runtime evidence is required')
                    evidence(store,task_id,result.output,input_packet['packet'],supplied=supplied,recovery=recovery)
            else:
                require(result.output["task_id"] == task_id, "WORKER_RESULT_TASK", "Worker result belongs to another task")
            if result.output['schema'] == 'worker-result/v2':
                from .handoff import validate_bindings, validate_handoff
                validate_bindings(result.output, input_packet['packet'], body)
                if result.output['status'] == 'READY_FOR_VERIFICATION':
                    require(store is not None, 'WORKER_HANDOFF_BINDING', 'Handoff validation requires authoritative gateway evidence')
                    validate_handoff(store, task_id, result.output, input_packet['packet'], expected_snapshot=supplied['snapshot'], recovery=recovery)
    return calls
