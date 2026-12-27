"""Honest capacity evidence: lower bounds, timeboxes and unmeasured effort stay distinct."""
from __future__ import annotations
from .inputs import task_inventory,snapshot_hash
import json
import time
from .authority import Authority
from .contracts import validate,plan_hash
from .errors import require
from .evidence import check_states
from .planning import validate_plan,granularity_advice,review_required
from .project import changes,inventory
from .telemetry import observations,PHASES
from .util import digest


def assess(store,task_id):
    task=store.task(task_id);body=json.loads(task['body'])
    scope='authorized_plan' if body.get('authorization_ref') else 'proposed_plan' if body.get('plan_hash') else 'unplanned'
    if scope=='authorized_plan':task,body,plan,_=Authority(store,task_id).records(allow_expired=True)
    elif scope=='proposed_plan':
        with store.connect() as db:row=db.execute('SELECT body FROM plans WHERE hash=? AND task_id=?',(body['plan_hash'],task_id)).fetchone()
        require(row is not None,'PLAN_MISSING','Submitted plan is unavailable')
        plan=json.loads(row[0]);validate_plan(plan)
        require(plan_hash(plan)==body['plan_hash'] and plan['task_id']==task_id and plan['project_id']==store.project_id,'PLAN_STALE','Submitted diagnostic scope differs from this task/project')
        from .decisions import frozen_decision
        frozen_decision(store,plan)
    else:plan={'size':body['route']['size'],'risk':body['route']['risk'],'tasks':[],'required_writes':[],'checks':[],'methods':[],'criteria':body['criteria']}
    current=snapshot_hash(store,body,body['current_inventory']);checks=check_states(store,task_id,body,plan) if scope!='unplanned' else {}
    changed=set(changes(body['base_inventory'],body['current_inventory']))
    missing_writes=set(plan['required_writes'])-changed
    with store.connect() as db:
        completed={row[0].split(':',1)[1] for row in db.execute("SELECT id FROM work_items WHERE task_id=? AND status='COMPLETE'",(task_id,))}
        calls=[json.loads(row[0]) for row in db.execute("SELECT result FROM invocations WHERE task_id=? AND state='complete' AND key LIKE 'provider:%'",(task_id,))]
    if scope!='authorized_plan':completed=set()
    pending=[item for item in plan['tasks'] if item['id'] not in completed]
    worker_calls=sum(2 if missing_writes & set(item['ownership']) else 1 for item in pending)
    review=review_needed(store,task_id,body,plan,calls) if scope!='unplanned' else False
    check_count=len(checks) if missing_writes else sum(state['status']!='passed' for state in checks.values())
    gateway_floor=len(missing_writes)+check_count+int(review)
    timing=observations(store,task_id)
    from .state import is_durable_execution, active_budget_remaining
    from datetime import datetime
    grant_val = None
    if body.get('authorization_ref'):
        with store.connect() as db:
            a_row = db.execute("SELECT body FROM authorizations WHERE id=? AND task_id=?", (body["authorization_ref"], task_id)).fetchone()
        if a_row:
            grant_val = json.loads(a_row[0])
    is_durable = is_durable_execution(task, body, grant_val)
    if is_durable:
        remaining = active_budget_remaining(task, body)
        abs_dl = body.get('absolute_deadline')
        if abs_dl is not None:
            abs_ts = abs_dl if isinstance(abs_dl, (int, float)) else datetime.fromisoformat(abs_dl).timestamp()
            remaining = min(remaining, max(0.0, abs_ts - time.time()))
    else:
        remaining = max(0.0, task['deadline'] - time.time())
    # The outline's 45/30/120/75/30-minute allocation is a configurable
    # reference timebox, never a prediction of the actual task's duration.
    weights={'investigation_decision':.15,'planning_contracts':.10,'implementation':.40,'integration_verification':.25,'contingency_closeout':.10}
    timeboxes={key:remaining*weight for key,weight in weights.items()} if plan['size'] in {'M','L','XL'} else None
    boundaries=[]
    for item in pending:
        if not item['checks'] or not set(item['dependencies'])<=completed:continue
        methods={ref for check in plan['checks'] if check['id'] in item['checks'] for ref in check['method_refs']}
        boundaries.append({'work_item_id':item['id'],'checks':item['checks'],'criterion_ids':sorted({method['criterion_id'] for method in plan['methods'] if method['id'] in methods}),
                           'meaning':'Candidate checked work-item boundary only; full objective/review/alignment remain pending','estimated_elapsed_seconds':None})
    value={'schema':'budget-assessment/v1','project_id':store.project_id,'task_id':task_id,'plan_hash':body['plan_hash'],'scope_status':scope,'snapshot':current,
           'remaining_operations':task['remaining'],'remaining_seconds':remaining,'elapsed_estimate_seconds':{'low':None,'likely':None,'high':None},'estimate_status':'unknown',
           'known_gateway_operation_floor':gateway_floor,'fresh_worker_protocol_minimum':worker_calls,'fresh_serial_protocol_minimum':gateway_floor+worker_calls,
           'operation_fit':'insufficient' if gateway_floor>task['remaining'] else 'unknown','fresh_protocol_capacity':'below_fresh_minimum' if gateway_floor+worker_calls>task['remaining'] else 'unknown','protocol_basis':'Fresh serial assignments need one response, or a tool proposal plus final response for new writes. Saved responses can reduce future calls; this is not a necessary remaining-call floor.','time_fit':'exhausted' if remaining<=0 else 'unknown',
           'configured_check_timeout_sum_seconds':sum(check['timeout_seconds'] for check in plan['checks']) if scope!='unplanned' else None,'reference_remaining_timeboxes_seconds':timeboxes,
           'timebox_basis':'Uncalibrated outline reference allocation for substantial cycles; timeout sums and timeboxes are not forecasts or an end-to-end guarantee',
           'observed_phase_totals_seconds':timing['totals_seconds'],'observation_refs':[item['ref'] for item in timing['observations']],
           'observation_count':timing['record_count'],'omitted_observation_references':timing['omitted_reference_count'],'unfinished_observations':timing['unfinished_observations'],'unknown_phases':['host_research','host_decision','host_planning','human_or_idle_wait']+[phase for phase in PHASES if timing['totals_seconds'][phase] is None],
           'timing_aggregation':timing['aggregation'],'candidate_checked_boundaries':boundaries,'granularity':granularity_advice(plan) if scope!='unplanned' else None,
           'workspace_current':task_inventory(store,body,full_inventory=inventory)==body['current_inventory'],'authority':'Read-only assessment. Unplanned zero counts mean no defined approved work, not zero future effort. A lower bound fitting capacity does not prove completion fits; no estimate, grouping or timing observation grants execution authority'}
    return validate(value,'budget-assessment/v1')


def review_needed(store,task_id,body,plan,calls):
    if not review_required(plan, body): return False
    possible=[call for call in calls if call.get('role')=='code_reviewer' and call.get('simulated') is False and call.get('output_ref')]
    if not possible:return True
    from .review import verify_bound_review
    from .errors import Mark2Error
    for call in possible:
        if not call.get('bound_review_ref'):continue
        try:judgment=verify_bound_review(store,task_id,json.loads(store.read_artifact(call['bound_review_ref'])),allow_expired=True)
        except Mark2Error:continue
        if judgment['verdict']=='APPROVE' and all(f['resolved'] for f in judgment['findings']):return False
    return True


def usage_assessment(store,task_id):
    """Episode metering is distinct from operation capacity and time forecasts."""
    from .usage import aggregate
    return aggregate(store,task_id)
