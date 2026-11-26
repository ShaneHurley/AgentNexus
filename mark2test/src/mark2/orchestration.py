"""Runtime-owned assignments and bounded serial work on one approved logical task."""
from __future__ import annotations
from .inputs import task_inventory,snapshot_hash,selected

from datetime import datetime, timezone
import json
import os
import re
import time
import uuid

from .authority import Authority
from .contracts import validate
from .context import compile_packet, grant_reference
from .decisions import frozen_decision
from .dispatch import ROLE_OUTPUT, compose_input, context_tokens, effort_for, invoke_role, tool_requests
from .errors import Mark2Error, require
from .providers.base import ProviderError
from .evidence import check_states
from .planning import validate_plan, review_required
from .project import inventory
from .routing import select_task_route
from .util import canonical, digest
from .telemetry import observe_call,phase_function

ELIGIBLE = {'READY_TO_BUILD','EXECUTING','VERIFYING','REVIEWING','REPAIR'}


def ready_work(store, task_id):
    task = store.task(task_id)
    if task['status'] in {'ACCEPTED','SIMULATED','ANSWERED','CANCELLED','FAILED'}:
        return {'task_id':task_id,'stage':'TERMINAL','task_status':task['status'],'ready_items':[],'checks':{},'state_revision':task['revision']}
    task,body,plan,grant = Authority(store,task_id).records(allow_expired=True)
    with store.connect() as db:
        rows = db.execute('SELECT id,status FROM work_items WHERE task_id=?',(task_id,)).fetchall()
        pending = [row[0] for row in db.execute("SELECT key FROM invocations WHERE task_id=? AND state!='complete'",(task_id,))]
    statuses = {row['id'].split(':',1)[1]:row['status'] for row in rows}
    require(all(item['id'] in statuses for item in plan['tasks']),'WORK_ITEM_MISSING','Approved plan is missing durable work-item state')
    complete = {key for key,value in statuses.items() if value == 'COMPLETE'}
    remaining = [item for item in plan['tasks'] if item['id'] not in complete]
    ready = [item['id'] for item in remaining if set(item['dependencies']) <= complete]
    checks = check_states(store,task_id,body,plan)
    with store.connect() as db:
        rev_rows = db.execute("SELECT result FROM invocations WHERE task_id=? AND state='complete' AND key LIKE 'provider:%' ORDER BY rowid DESC", (task_id,)).fetchall()
    has_bound_review = any(row[0] and json.loads(row[0]).get('role') == 'code_reviewer' and json.loads(row[0]).get('bound_review_ref') for row in rev_rows)
    needs_review = review_required(plan, body)
    all_done = not remaining and bool(checks) and all(state['status'] == 'passed' for state in checks.values()) and (not needs_review or has_bound_review)
    is_v2 = (grant.get('schema') == 'authorization/v2' and
             grant.get('closeout_policy', 'preserve_delayed_closeout') != 'strict_execution_window')
    is_durable = (grant.get('schema') == 'authorization/v2' and
                  grant.get('execution_policy') == 'durable_active_budget')
    blockers = []
    if pending:blockers.append('RECONCILIATION_REQUIRED')
    if task['status'] not in ELIGIBLE or body.get('cancel_requested'):blockers.append('TASK_INELIGIBLE')
    if not (is_v2 and all_done):
        if not is_durable:
            if datetime.fromisoformat(grant['expires_at']) <= datetime.now(timezone.utc):blockers.append('AUTHORIZATION_EXPIRED')
            if task['remaining'] <= 0 or task['deadline'] <= time.time():blockers.append('BUDGET_EXHAUSTED')
        else:
            from .state import active_budget_remaining
            if task['remaining'] <= 0 or active_budget_remaining(task, body) <= 0:
                blockers.append('BUDGET_EXHAUSTED')
            abs_dl = body.get('absolute_deadline')
            if abs_dl is not None:
                abs_ts = abs_dl if isinstance(abs_dl, (int, float)) else datetime.fromisoformat(abs_dl).timestamp()
                if time.time() >= abs_ts:
                    blockers.append('BUDGET_EXHAUSTED')
    if task_inventory(store,body,full_inventory=inventory) != body['current_inventory']:blockers.append('WORKSPACE_STALE')
    from .activation import ensure_active
    try:
        with store.connect() as db:ensure_active(db,store.project_id,task_id,body)
    except Mark2Error as error:blockers.append(error.code)
    stage = 'BLOCKED' if blockers else 'VERIFY_WORK_ITEM' if any(statuses[key]=='READY_FOR_VERIFICATION' for key in ready) else 'BUILD' if remaining else 'DIAGNOSE' if any(state['status']=='failed' for state in checks.values()) else 'VERIFY' if any(state['status']=='missing' for state in checks.values()) else 'AWAITING_ALIGNMENT' if all_done else 'REVIEW' if needs_review else 'ALIGNMENT'
    return {'task_id':task_id,'project_id':store.project_id,'plan_hash':body['plan_hash'],'authorization_ref':grant['id'],
            'stage':stage,'task_status':task['status'],'state_revision':task['revision'],'cancellation_epoch':task['epoch'],
            'snapshot':snapshot_hash(store,body,body['current_inventory']),'ready_items':ready,'remaining_items':[item['id'] for item in remaining],
            'completed_items':sorted(complete),'checks':checks,'blockers':blockers,'uncertain_operations':pending,
            'submitted_items':[key for key,value in statuses.items() if value=='READY_FOR_VERIFICATION'],
            'remaining_operations':task['remaining'],'deadline':task['deadline'],'decision_ref':plan['decision_ref'],
            'authority':'Derived readiness only; every execution revalidates the current plan, grants, leases and source.'}


def _reference_grants(store):
    with store.connect() as db:
        return {row['key'].split(':',1)[1]:json.loads(row['value']) for row in db.execute("SELECT key,value FROM metadata WHERE key LIKE 'reference-grant:%'")}


@phase_function("context_preparation")
def build_packet(store, task_id, work_item_id, routes, *, references=(), max_tool_calls=16, max_attempts=2):
    require(type(max_tool_calls) is int and 1 <= max_tool_calls <= 100 and type(max_attempts) is int and 1 <= max_attempts <= 4,
            'WORKER_BOUND','Assignment limits must be explicitly bounded')
    with store.control(task_id):
        task,body,plan,grant = Authority(store,task_id).records()
        view = ready_work(store,task_id)
        require(not view['blockers'],'TASK_INELIGIBLE','Resolve readiness blockers before building a worker assignment')
        require(work_item_id in view['ready_items'],'DEPENDENCY_PENDING','Assign only a pending dependency-ready work item')
        item = next(item for item in plan['tasks'] if item['id'] == work_item_id)
        require(item['role'] in {'implementer','test_author','documenter','test_executor','researcher','planner','sizer','alignment_checker','brainstormer'},'ROLE_DENIED','This assignment builder is for approved writing responsibilities')
        decision = frozen_decision(store,plan)
        require(len(references) <= 16,'REFERENCE_BOUND','Use bounded essential references')
        expiry = grant['expires_at']
        refs = []
        for artifact in references:
            key,value = grant_reference(store,task_id,work_item_id,artifact,expiry)
            refs.append({'id':artifact,'hash':value['hash'],'access_grant':key,'essential':True})
        checks = [check for check in plan['checks'] if check['id'] in item['checks']]
        base = {'schema':'worker-task/v5' if item['role']=='implementer' else 'worker-task/v3' if selected(body) else 'worker-task/v2','project_id':store.project_id,'task_id':task_id,'run_id':body['run_id'],'work_item_id':work_item_id,
                'plan_ref':body['plan_hash'],'plan_hash':body['plan_hash'],'authorization_ref':grant['id'],'objective':item['objective'],
                'why':'Own only the assigned responsibility. The coordinator owns declared verification. Never invent check results. The protected original intent and frozen decision remain authoritative.' + (' Report only implementation judgment: runtime binds identities, snapshots and write evidence. Submit finished implementation as READY_FOR_VERIFICATION with pending_verification criteria; genuine unfinished implementation or unresolved design remains PARTIAL/BLOCKED.' if item['role']=='implementer' else ''),
                'acceptance_criteria':plan['criteria'],'workspace':{'workspace_id':store.project_id+':'+body['run_id'],'expected_revision':view['snapshot'],'baseline_hash':view['snapshot']},
                'context':{'inline_critical':canonical({'current_owned_inputs':{name:body['current_inventory'].get(name) for name in item['ownership']},'preserved_partial_work':'Read current sources and receipts; do not restart or overwrite earlier work.','decision_ref':plan['decision_ref']}),'refs':refs},
                'dependencies':item['dependencies'],'ownership':item['ownership'],'allowed_changes':[item['objective']],
                'invariants':decision['invariants'],'exclusions':body['exclusions'],'allowed_local_choices':decision['allowed_local_choices'],
                'style_refs':['agent-communication/v1',body['project_profile_ref']] if body.get('project_profile_ref') else ['agent-communication/v1'],
                'tools':[name for name in ('filesystem.read','patch.apply') if name in grant['tools']], 'verification':checks,
                'budgets':{'max_attempts':max_attempts,'max_tool_calls':min(max_tool_calls,task['remaining']),'deadline_ref':'task:'+task_id},
                'stop_conditions':['Cancellation or changed epoch','Missing essential evidence','Source or plan changed','Consequential design is unresolved','Assignment/tool/time allowance reached'],
                'return_schema':ROLE_OUTPUT[item['role']]}
        if selected(body):base.update(input_manifest_ref=body['input_manifest_ref'],input_snapshot_ref=view['snapshot'])
        elif item['role']=='implementer':base.update(input_manifest_ref=None,input_snapshot_ref=None)
        effort = effort_for(body,item['role'])
        candidates = list(routes)
        excluded = []
        while candidates:
            route = select_task_route(store,body,candidates,role=item['role'],size=plan['size'],risk=plan['risk'],effort=effort,context_tokens=0,allowance_usd=grant['additional_cash_allowance_usd'])['chosen']
            packet = {**base,'route_pin':{'provider':route['provider'],'requested_model':route['model'],'confirmed_model':None,'requested_effort':effort,'confirmed_effort':None,
                       'confirmation_source':None,'identity_status':'requested_only','capability_manifest_hash':digest(route)}}
            compiled = compile_packet(store,packet,_reference_grants(store))
            supplied = compose_input(store,task_id,body,plan,item['role'],compiled,'0'*32)
            estimated = context_tokens(supplied,item['role'],tool_requests(packet['tools']))+8192
            if estimated <= route['context_tokens']:
                return {'packet':packet,'packet_ref':store.artifact(packet),'route':route,'estimated_context_with_output_reserve':estimated,'excluded_routes':excluded}
            excluded.append({'id':route['id'],'reason':'compiled_context_with_output_reserve'})
            candidates = [candidate for candidate in candidates if candidate['id'] != route['id']]
        raise Mark2Error('NO_QUALIFIED_ROUTE','No qualified route can hold the protected assignment',required_action='split the coherent task or qualify a sufficient context route')


def _save_flow(store, key, value):
    with store.transaction() as db:
        db.execute('INSERT OR REPLACE INTO metadata VALUES(?,?)',(key,canonical(value)))


def _current_checks(store, task_id):
    _,body,plan,_ = Authority(store,task_id).records()
    return body,plan,check_states(store,task_id,body,plan)


def _run_checks(store, task_id, ids, operation_key, heartbeat):
    if not ids:return []
    return observe_call(store,task_id,'integration_verification',lambda:_execute_checks(store,task_id,ids,operation_key,heartbeat),operation_key=operation_key)


def _execute_checks(store, task_id, ids, operation_key, heartbeat):
    from .tools import Gateway
    refs = []
    for check_id in ids:
        heartbeat()
        body,_,checks = _current_checks(store,task_id)
        state = checks[check_id]
        require(state['status'] != 'failed','CHECK_FAILED','Retained failure on this snapshot requires diagnosis/source correction; no rerun-until-green')
        if state['status'] == 'passed':refs.append(state['receipt']);continue
        key = 'serial-check:'+digest({'root':operation_key,'plan':body['plan_hash'],'check':check_id,'snapshot':snapshot_hash(store,body,body['current_inventory']),'write_generation':state['write_generation']})[7:]
        result = Gateway(store,task_id).perform(key,'test_executor','verification','tests.run',{'check_id':check_id},expected_snapshot=snapshot_hash(store,body,body['current_inventory']),expected_plan_hash=body['plan_hash'])
        refs.append(result['receipt'])
        _,_,after = _current_checks(store,task_id)
        require(after[check_id]['status'] == 'passed','CHECK_FAILED','Assigned verification failed or produced incomplete evidence')
    return refs


def _pause(store, task_id, reason):
    from .continuation import checkpoint
    status = store.task(task_id)['status']
    if status in {'UNCERTAIN','CANCELLED','FAILED','ACCEPTED','SIMULATED','ANSWERED'}:
        return {'task_status':status,'next_action':'reconcile unknown effects or inspect terminal evidence; no automatic replay'}
    return observe_call(store,task_id,'checkpoint',lambda:checkpoint(store,task_id,reason))


def _fallback_ide_assisted(store, task_id, item_id, error, flow, flow_key, operation_key, heartbeat, completed=()):
    from .authority import Authority
    _, body, plan, _ = Authority(store, task_id).records()
    item = next((item for item in plan['tasks'] if item['id'] == item_id), None)
    if item:
        checks = [check['id'] for check in plan.get('checks', []) if check['id'] in item.get('checks', [])]
        if checks:
            try:
                _run_checks(store, task_id, checks, operation_key, heartbeat)
            except Exception:
                pass
    quota_window = getattr(error, 'quota_window', None) or getattr(error, 'details', {}).get('quota_window') or 'codex:primary'
    flow['provider_fallback'] = {
        'status': 'IDE_ASSISTED',
        'reason': 'QUOTA_LIMITED',
        'quota_window': quota_window,
        'work_item_id': item_id,
    }
    _save_flow(store, flow_key, flow)
    saved = _pause(store, task_id, f'External provider quota limited ({quota_window}); fallback to IDE-assisted mode / local offline verification')
    view = ready_work(store, task_id)
    milestone = None
    if completed:
        from .milestones import boundary
        try:
            milestone = boundary(store, task_id, completed)
        except Exception:
            milestone = None
    res = {
        'task_id': task_id,
        'stage': 'IDE_ASSISTED',
        'fallback_reason': 'QUOTA_LIMITED',
        'quota_window': quota_window,
        'work_item_id': item_id,
        'completed_items': list(completed),
        'snapshot': view.get('snapshot'),
        'checks': view.get('checks'),
        'required_action': f'External provider quota limited ({quota_window}); resume in IDE-assisted mode or offline verification',
        **saved,
    }
    if milestone:
        res['milestone'] = milestone
    return res


def _fallback_ide_review(store, task_id, error, flow, flow_key, view):
    quota_window = getattr(error, 'quota_window', None) or getattr(error, 'details', {}).get('quota_window') or 'codex:primary'
    flow['review_fallback'] = {
        'status': 'IDE_ASSISTED_REVIEW',
        'reason': 'QUOTA_LIMITED',
        'quota_window': quota_window,
    }
    _save_flow(store, flow_key, flow)
    saved = _pause(store, task_id, f'External reviewer quota limited ({quota_window}); fallback to IDE-assisted review')
    return {
        'task_id': task_id,
        'stage': 'AWAITING_REVIEW',
        'fallback_reason': 'QUOTA_LIMITED',
        'quota_window': quota_window,
        'snapshot': view.get('snapshot'),
        'checks': ready_work(store, task_id).get('checks'),
        'required_action': f'External reviewer quota limited ({quota_window}); conduct independent IDE-assisted review to satisfy the judgment gate',
        **saved,
    }


def run_serial(store, task_id, routes, *, provider_factory, operation_key, max_items=16, max_turns=6, max_attempts=2, alignment=None):
    """Advance approved units serially; alignment remains a separate supplied judgment."""
    require(isinstance(operation_key,str) and re.fullmatch(r'[A-Za-z0-9_.:-]{1,120}',operation_key),'OPERATION_KEY','Coordinator operation key must be bounded and stable')
    require(type(max_items) is int and 1 <= max_items <= 16 and type(max_turns) is int and 1 <= max_turns <= 8 and type(max_attempts) is int and 1 <= max_attempts <= 4,
            'WORKER_BOUND','Serial item/turn/attempt limits must be explicit and bounded')
    owner = uuid.uuid4().hex
    lease_key = '__serial__:'+task_id
    serial_lease_seconds = int(os.environ.get("MARK2_SERIAL_LEASE_SECONDS", os.environ.get("MARK2_LEASE_SECONDS", 3600)))
    fence = store.acquire(lease_key,owner,seconds=serial_lease_seconds)
    def heartbeat():store.renew_lease(lease_key,owner,fence,seconds=serial_lease_seconds)
    flow_key = 'serial-run:'+task_id+':'+operation_key
    try:
        view = ready_work(store,task_id)
        if view['stage'] == 'TERMINAL':return view
        require(not view['blockers'],'TASK_INELIGIBLE','Resume/reconcile the same task before serial execution')
        with store.connect() as db:row = db.execute('SELECT value FROM metadata WHERE key=?',(flow_key,)).fetchone()
        flow = json.loads(row[0]) if row else {'schema':'serial-run/v1','task_id':task_id,'plan_hash':view['plan_hash'],'operation_key':operation_key,'max_turns':max_turns,'max_attempts':max_attempts,'items':{},'review':None}
        require(flow['schema'] == 'serial-run/v1' and flow['task_id'] == task_id and flow['plan_hash'] == view['plan_hash'] and flow['max_turns'] == max_turns and flow['max_attempts'] == max_attempts,
                'SERIAL_RUN_STALE','Coordinator key belongs to different intent or bounds; do not reinterpret its saved attempts')
        _save_flow(store,flow_key,flow)
        from .execution import run_worker
        from .runtime import Runtime
        runtime = Runtime(store)
        completed = []
        for _ in range(max_items):
            heartbeat();view = ready_work(store,task_id)
            require(not view['blockers'],'TASK_INELIGIBLE','Task became ineligible during serial progress')
            if not view['remaining_items']:break
            require(view['ready_items'],'DEPENDENCY_PENDING','No dependency-ready approved work remains')
            item_id = view['ready_items'][0]
            attempt = flow['items'].get(item_id)
            if attempt and attempt['status'] == 'PARTIAL':
                require(attempt['attempt'] < max_attempts,'WORKER_ATTEMPTS','Worker attempt limit reached; diagnose or replan without discarding preserved work')
                number = attempt['attempt']+1
                attempt = None
            else:number = attempt['attempt'] if attempt else 1
            if attempt is None and item_id in view['submitted_items']:
                from .handoff import latest_submission, validate_saved
                reference = latest_submission(store,task_id,item_id,view['plan_hash'])
                require(reference,'WORKER_HANDOFF_REQUIRED','Pending work item lacks a terminal admitted submission')
                value,output = validate_saved(store,task_id,reference)
                result = {'status':'SUBMISSION_PENDING_VERIFICATION','worker_result':output,'handoff_ref':reference,'adopted_submission':True}
                attempt = {'attempt':1,'packet_ref':value['packet_ref'],'result_ref':store.artifact(result),
                           'handoff_ref':reference,'status':'READY_FOR_VERIFICATION','adopted_submission':True}
                flow['items'][item_id] = attempt;_save_flow(store,flow_key,flow)
            if attempt is None:
                try:
                    built = build_packet(store,task_id,item_id,routes,max_attempts=max_attempts)
                except (Mark2Error, ProviderError) as error:
                    code = error.code if isinstance(error, Mark2Error) else getattr(error, 'category', None)
                    if code in {'QUOTA_LIMITED', 'account_limit'}:
                        return _fallback_ide_assisted(store, task_id, item_id, error, flow, flow_key, operation_key, heartbeat, completed=completed)
                    raise
                worker_key = 'serial-worker:'+digest({'root':operation_key,'plan':view['plan_hash'],'item':item_id,'attempt':number})[7:]
                attempt = {'attempt':number,'worker_key':worker_key,'packet_ref':built['packet_ref'],'route_ref':store.artifact(built['route']),'status':'STARTED'}
                flow['items'][item_id] = attempt;_save_flow(store,flow_key,flow)
            packet = json.loads(store.read_artifact(attempt['packet_ref']))
            if attempt['status'] == 'READY_FOR_VERIFICATION':
                from .handoff import validate_saved
                validate_saved(store,task_id,attempt['handoff_ref'])
                result = json.loads(store.read_artifact(attempt['result_ref']))
            else:
                route = json.loads(store.read_artifact(attempt['route_ref']))
                try:
                    result = observe_call(store,task_id,'worker_execution',lambda:run_worker(store,packet,[route],provider=provider_factory(route),route_id=route['id'],operation_key=attempt['worker_key'],max_turns=max_turns,heartbeat=heartbeat),operation_key=attempt['worker_key'])
                except (Mark2Error, ProviderError) as error:
                    code = error.code if isinstance(error, Mark2Error) else getattr(error, 'category', None)
                    if code in {'QUOTA_LIMITED', 'account_limit'}:
                        return _fallback_ide_assisted(store, task_id, item_id, error, flow, flow_key, operation_key, heartbeat, completed=completed)
                    raise
                attempt['result_ref'] = store.artifact(result)
                output = result.get('worker_result',{})
                if output.get('schema') in {'worker-result/v2','implementation-judgment/v1'} and output.get('status') == 'READY_FOR_VERIFICATION':
                    from .handoff import validate_saved
                    require(result.get('handoff_ref'),'WORKER_HANDOFF_REQUIRED','Submission lacks an admitted provider handoff')
                    attempt['handoff_ref'] = result['handoff_ref']
                    validate_saved(store,task_id,attempt['handoff_ref'])
                    attempt['status'] = 'READY_FOR_VERIFICATION'
                    _save_flow(store,flow_key,flow)
            output = result.get('worker_result',{})
            successful_submission = (
                (output.get('schema') in {'worker-result/v2','implementation-judgment/v1'} and output.get('status') == 'READY_FOR_VERIFICATION') or
                (output.get('schema') == 'worker-result/v1' and output.get('status') == 'COMPLETE') or
                (output.get('schema') in {
                    'test-authorship/v1', 'documentation/v1', 'research-card/v1',
                    'change-plan/v3', 'sizing/v1', 'test-evidence/v1',
                    'alignment/v1', 'alignment/v2', 'brainstorm/v1'
                })
            )
            if not successful_submission:
                attempt['status'] = 'PARTIAL';_save_flow(store,flow_key,flow)
                saved = _pause(store,task_id,'inspect the preserved partial assignment, then resume with its remaining bounded attempt')
                return {'task_id':task_id,'stage':'PARTIAL','work_item_id':item_id,'worker_result_ref':attempt['result_ref'],**saved}
            checks = [check['id'] for check in packet['verification']]
            _run_checks(store,task_id,checks,operation_key,heartbeat)
            runtime.complete_item(task_id,item_id,**({'handoff_ref':attempt['handoff_ref']} if attempt.get('handoff_ref') else {}))
            attempt['status'] = 'COMPLETE';_save_flow(store,flow_key,flow)
            completed.append(item_id)
        view = ready_work(store,task_id)
        if view['remaining_items']:
            from .milestones import boundary
            milestone=boundary(store,task_id,completed)
            saved = _pause(store,task_id,'continue remaining approved units after the explicit serial item bound; inspect boundary '+milestone['artifact'])
            return {'task_id':task_id,'stage':'PARTIAL','completed_items':completed,'milestone':milestone,**saved}
        task_rec = store.task(task_id)
        task_body = json.loads(task_rec["body"])
        with store.connect() as db:
            a_row = db.execute("SELECT body FROM authorizations WHERE id=? AND task_id=?", (task_body["authorization_ref"], task_id)).fetchone()
        grant_data = json.loads(a_row[0]) if a_row else {}
        grant_is_v2 = bool(grant_data.get("schema") == "authorization/v2" and
                           grant_data.get("closeout_policy", "preserve_delayed_closeout") != "strict_execution_window")
        _,body,plan,grant = Authority(store,task_id).records(allow_expired=grant_is_v2)
        existing_checks = check_states(store, task_id, body, plan)
        needed_checks = [c['id'] for c in plan['checks'] if existing_checks.get(c['id'], {}).get('status') != 'passed']
        if needed_checks:
            _run_checks(store,task_id,needed_checks,operation_key,heartbeat)
        needs_review = review_required(plan, body)
        review = None
        if needs_review:
            from .review import review_packet
            actual = review_packet(store,task_id,allow_expired=grant_is_v2)
            cached = flow.get('review')
            if cached and cached['packet_ref'] == digest(actual) and not cached['simulated']:
                review = json.loads(store.read_artifact(cached['artifact']))
            else:
                with store.connect() as db:
                    rev_rows = db.execute("SELECT result FROM invocations WHERE task_id=? AND state='complete' AND key LIKE 'provider:%' ORDER BY rowid DESC", (task_id,)).fetchall()
                for row in rev_rows:
                    if row[0]:
                        rec = json.loads(row[0])
                        if rec.get('role') == 'code_reviewer' and rec.get('bound_review_ref') and not rec.get('simulated'):
                            review = json.loads(store.read_artifact(rec['bound_review_ref']))
                            flow['review'] = {'artifact': rec['bound_review_ref'], 'judgment_ref': rec['judgment_ref'], 'packet_ref': rec.get('review_packet_ref', digest(actual)), 'simulated': False}
                            _save_flow(store, flow_key, flow)
                            break
            if review is None:
                effort = effort_for(body,'code_reviewer')
                try:route = select_task_route(store,body,routes,role='code_reviewer',size=plan['size'],risk=plan['risk'],effort=effort,context_tokens=0)['chosen']
                except (Mark2Error, ProviderError) as error:
                    code = error.code if isinstance(error, Mark2Error) else getattr(error, 'category', None)
                    if code in {'QUOTA_LIMITED', 'account_limit'}:
                        return _fallback_ide_review(store, task_id, error, flow, flow_key, view)
                    if isinstance(error, Mark2Error) and error.code != 'NO_QUALIFIED_ROUTE':raise
                    return {'task_id':task_id,'stage':'AWAITING_REVIEW','snapshot':view['snapshot'],'checks':ready_work(store,task_id)['checks'],'required_action':'qualify a distinct reviewer with access to the actual frozen decision/diff/sources'}
                heartbeat()
                review_key = 'serial-review:'+digest({'root':operation_key,'plan':body['plan_hash'],'packet':digest(actual)})[7:]
                try:
                    proposed = observe_call(store,task_id,'independent_review',lambda:invoke_role(store,task_id,'code_reviewer',{'review_packet_ref':digest(actual)},routes,provider=provider_factory(route),route_id=route['id'],operation_key=review_key),operation_key=review_key)
                except (Mark2Error, ProviderError) as error:
                    code = error.code if isinstance(error, Mark2Error) else getattr(error, 'category', None)
                    if code in {'QUOTA_LIMITED', 'account_limit'}:
                        return _fallback_ide_review(store, task_id, error, flow, flow_key, view)
                    raise
                review = proposed['bound_review']
                flow['review'] = {'artifact':proposed['record']['bound_review_ref'],'judgment_ref':proposed['record']['judgment_ref'],'packet_ref':digest(actual),'simulated':proposed['record']['simulated']}
                _save_flow(store,flow_key,flow)
                if proposed['record']['simulated']:
                    return {'task_id':task_id,'stage':'AWAITING_REVIEW','simulated_review_ref':flow['review']['artifact'],'required_action':'a simulated reviewer cannot satisfy the independent judgment gate'}
            from .review import verify_bound_review
            judgment=verify_bound_review(store,task_id,review,allow_expired=grant_is_v2)
            require(judgment['verdict'] == 'APPROVE' and all(finding['resolved'] for finding in judgment['findings']),'REVIEW_FAILED','Resolve independent findings before alignment/acceptance')
        if alignment is None:
            return {'task_id':task_id,'stage':'AWAITING_ALIGNMENT','snapshot':snapshot_hash(store,body,body['current_inventory']),'checks':ready_work(store,task_id)['checks'],
                    'review_ref':flow['review']['artifact'] if flow.get('review') else None,'required_action':'supply a separate original/steered-intent alignment judgment using the actual criterion receipts'}
        from .acceptance import accept
        return observe_call(store,task_id,'acceptance_closeout',lambda:accept(store,task_id,review=review,alignment=alignment))
    except (Mark2Error,OSError) as error:
        # Preserve progress without converting a known check failure into a pass.
        if isinstance(error,Mark2Error) and error.code in {'CHECK_FAILED','WORKER_ATTEMPTS','BUDGET_INSUFFICIENT','BUDGET_EXHAUSTED','QUOTA_LIMITED'}:
            try:error.continuation = _pause(store,task_id,'diagnose the preserved failure/allowance, then resume or replan the same logical task')
            except (Mark2Error,OSError):pass
        raise
    finally:
        store.release(lease_key,owner,fence)
