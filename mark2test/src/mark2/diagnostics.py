"""Read-only explanations derived from durable task records and current grammar."""
from __future__ import annotations
import json
import time
from .contracts import validate
from .errors import Mark2Error

TERMINAL={'ACCEPTED','ANSWERED','SIMULATED','CANCELLED','FAILED'}
NONTERMINAL={'READY','WAITING_APPROVAL','READY_TO_BUILD','EXECUTING','VERIFYING','REVIEWING','REPAIR','CHECKPOINTED','PAUSED','UNCERTAIN'}
FAILURES={
 'DOCKER_UNAVAILABLE':'Start the configured Docker daemon and prepare the approved digest-pinned image.',
 'WORKER_UNAVAILABLE':'Provide the approved Docker image and daemon; no automatic pull or installation is performed.',
 'ISOLATION_REQUIRED':'Prepare the approved digest-pinned Docker environment and exact check contract.',
 'NO_QUALIFIED_ROUTE':'Supply an existing eligible qualified route covering the exact role/size/risk/effort, or retain the task for manual handoff. Qualification remains separate.',
 'ROUTE_CONTEXT':'Reduce only permitted evidence, split the work, or obtain an eligible route with sufficient context; preserve protected intent.',
 'WORKER_CONTEXT_OVERFLOW':'Repair the bounded worker context contract while preserving protected intent and authority.',
 'REVIEW_CONTEXT_OVERFLOW':'Split the review evidence under a reviewed contract; retain the final diff and decisive sources.',
 'CONTEXT_OVERFLOW':'Repair the bounded context contract while preserving protected intent and authority.',
 'ALIGNMENT_REQUIRED':'Prepare alignment/v2 covering every original criterion with current retained evidence; acceptance remains pending.',
 'ALIGNMENT_VERSION_REQUIRED':'alignment/v2 is required for new acceptance; v1 is unsupported.',
 'ALIGNMENT_STALE':'Alignment packet reference or request hash is stale; request a current packet and re-align.',
 'ALIGNMENT_EVIDENCE':'Cited receipt or observation index is ineligible, not passing, or unapproved.',
 'ALIGNMENT_JUDGMENT_REQUIRED':'Explicit substantive alignment judgment is required; templates cannot approve.',
 'ALIGNMENT_FAILED':'Inspect criterion evidence and repair the unmet requirement before a new explicit alignment.',
 'VERIFICATION_REQUIRED':'Every plan criterion requires qualifying method and command verification expectations.',
 'TEST_COLLECTION':'Required test command needs an actual executed-case count expectation.',
 'METHOD_COVERAGE':'Provide a requirement-based verification method, negative control and exact expected observation before approval.',
 'METHOD_APPLICABILITY':'Repair the verification method applicability and required source inputs before approval.',
 'METHOD_INPUT':'Provide the exact required oracle inputs before execution.',
 'CHECK_FAILED':'Inspect retained check output and method applicability; repair the cause under existing scope before a fresh identified attempt.',
 'AUTH_INTERACTIVE_REQUIRED':'Finish supported CLI sign-in, then refresh metadata for the same preserved checkpoint. Do not export credentials.',
 'QUOTA_LIMITED':'Wait for fresh evidence that every required allowance window is available; timestamps alone do not prove eligibility.',
 'QUOTA_UNKNOWN':'Obtain fresh supported provider metadata without inference; preserve allowance and checkpoint.',
 'AUTH_CHANGED':'Preserve old account pins and request explicit task-wide provider reassessment.',
}

def actionable_status(store,task_id,*,error=None):
    task=store.task(task_id);body=json.loads(task['body'])
    with store.connect() as db:
        operations=[dict(r) for r in db.execute('SELECT key,state,result FROM invocations WHERE task_id=? ORDER BY rowid',(task_id,))]
        receipts=[r[0] for r in db.execute('SELECT hash FROM tool_receipts WHERE task_id=?',(task_id,))]
        leases=db.execute("SELECT expires FROM leases WHERE task_id IN (?, '__workspace__')",(task_id,)).fetchall()
        continuations=db.execute('SELECT id,body FROM continuations WHERE task_id=? ORDER BY rowid DESC',(task_id,)).fetchall()
    uncertain=[r['key'] for r in operations if r['state']!='complete'];completed=[r['key'] for r in operations if r['state']=='complete']
    action={'kind':'OPERATOR','description':'Inspect preserved records for this unsupported state.','command_argv':None,'required_artifact':None,'requires_authority':False}
    blocker=None;phase=task['status'].lower();installation=None;installation_error=None
    try:
        from .installations import selected_installation
        installation=selected_installation(store,task_id)
    except (Mark2Error,OSError,ValueError,KeyError) as problem:installation_error=getattr(problem,'code',type(problem).__name__)
    def operator(reason,text,artifact=None,authority=False):
        nonlocal blocker
        blocker=reason;action.update(kind='OPERATOR',description=text,command_argv=None,required_artifact=artifact,requires_authority=authority)
    def command(name,text,*extra):
        from .cli import parser
        from .resources import resource_hash
        if installation is None or installation['resource_hash']!=resource_hash():
            operator('TASK_INSTALLATION','Use the preserved installation to inspect its own parser/help; current grammar cannot certify another runtime.',body.get('installation_ref'));return
        argv=[name,'--project',str(store.root),'--task',task_id,*extra]
        try:parser().parse_args(argv)
        except SystemExit:
            operator('UNSUPPORTED_COMMAND','Inspect the pinned installation help for a supported read-only command.');return
        action.update(kind='COMMAND',description=text,command_argv=[*installation['launch_argv'],*argv],required_artifact=None,requires_authority=False)
    code=getattr(error,'code',getattr(error,'category',None)) if error else None
    grant_val = None
    if body.get('authorization_ref'):
        with store.connect() as db:
            a_row = db.execute("SELECT body FROM authorizations WHERE id=? AND task_id=?", (body["authorization_ref"], task_id)).fetchone()
        if a_row:
            grant_val = json.loads(a_row[0])
    from .state import is_durable_execution, active_budget_remaining
    is_durable = is_durable_execution(task, body, grant_val)
    budget_exhausted = False
    if not is_durable:
        budget_exhausted = (task['remaining'] <= 0 or task['deadline'] <= time.time())
    else:
        budget_exhausted = (task['remaining'] <= 0 or active_budget_remaining(task, body) <= 0)
        abs_dl = body.get('absolute_deadline')
        if abs_dl is not None:
            from datetime import datetime
            abs_ts = abs_dl if isinstance(abs_dl, (int, float)) else datetime.fromisoformat(abs_dl).timestamp()
            if time.time() >= abs_ts:
                budget_exhausted = True
    if uncertain:
        phase='reconciliation';blocker='UNKNOWN_EFFECTS'
        provider=next((key for key in uncertain if key.startswith('provider:')),None)
        if provider:command('provider-evidence','Inspect exact captured evidence without retrying inference.','--operation-key',provider)
        else:operator('UNKNOWN_EFFECTS','Inspect the admitted operation and output; only supported reconciliation may prove an effect. Never blindly retry.',uncertain[0])
    elif body.get('cancel_requested') or task['status'] in TERMINAL:
        action.update(kind='NONE',description='This task is terminal or cancelled; inspect its preserved outcome. Status success does not establish acceptance.')
    elif installation_error:operator(installation_error,'Restore the exact preserved installation bytes and original interpreter; do not rehash changed installed code.',body.get('installation_ref'))
    elif any(row['expires']>time.time() for row in leases):operator('LEASE_BUSY','Wait for the active owner to finish or explicitly release ownership; do not steal the lease.')
    elif budget_exhausted:operator('BUDGET_EXHAUSTED','Review remaining work and obtain explicit finite continuation authority through renew; status never replenishes capacity.',body.get('plan_hash'),True)
    elif code in FAILURES:operator(code,FAILURES[code],'alignment/v2' if code.startswith('ALIGNMENT') else 'verification-method/v1' if code.startswith('METHOD') or code in {'VERIFICATION_REQUIRED','TEST_COLLECTION'} else None)
    elif body.get('provider_pause_pending'):
        reason=body['provider_pause_pending'];reason=reason if isinstance(reason,str) else 'PROVIDER_ELIGIBILITY'
        operator(reason,FAILURES.get(reason,'Refresh exact provider eligibility for the preserved task before continuation.'))
    elif task['status']=='READY':operator('PLAN_REQUIRED','Prepare a frozen decision and complete change-plan/v2 for the exact task/criteria; review before plan --file.','change-plan/v2')
    elif task['status']=='WAITING_APPROVAL':operator('AUTHORIZATION_REQUIRED','Review the exact current plan and obtain task-specific human authority and execution mode before authorize.',body.get('plan_hash'),True)
    elif task['status'] in {'PAUSED','CHECKPOINTED'}:
        valid=[]
        for row in continuations:
            continuation=json.loads(row['body']);ref=continuation.get('checkpoint_ref')
            if not ref:continue
            try:saved=json.loads(store.read_artifact(ref))
            except (Mark2Error,OSError,ValueError):continue
            if saved.get('state_revision')==task['revision'] and saved.get('cancellation_epoch')==task['epoch'] and saved.get('task_id')==task_id and saved.get('project_id')==store.project_id:valid.append((ref,saved))
        if not valid:operator('CHECKPOINT_REQUIRED','Create a fresh checkpoint from settled preserved state before continuation; inspect paused scope/current authority.','checkpoint/v2 or pause-checkpoint/v1')
        elif valid[0][1].get('required_decisions'):operator('DECISION_REQUIRED','Resolve every explicit required decision before continuation.',valid[0][0])
        elif body.get('suspension'):operator('SCOPE_REACTIVATION_REQUIRED','Reactivate the exact original task/chat/repository scope with explicit authority before continuation.',valid[0][0],True)
        else:operator('CONTINUATION_PREFLIGHT_REQUIRED','Use the exact preserved checkpoint with the pinned installation resume command only after checking authority, source, activation, provider/account pins and budget. Resume validates prerequisites and performs no inference.',valid[0][0])
    elif task['status'] in {'READY_TO_BUILD','EXECUTING','VERIFYING','REVIEWING','REPAIR'}:
        from .orchestration import ready_work
        try:view=ready_work(store,task_id)
        except Mark2Error as problem:operator(problem.code,str(problem),body.get('plan_hash'))
        else:
            phase=view['stage'].lower()
            if view['blockers']:operator(view['blockers'][0],'Resolve current authoritative readiness blockers: '+', '.join(view['blockers']),body.get('plan_hash'),any(x in {'AUTHORIZATION_EXPIRED','AUTHORIZATION_MISSING'} for x in view['blockers']))
            elif view['stage']=='DIAGNOSE':operator('CHECK_FAILED',FAILURES['CHECK_FAILED'],next((v.get('receipt') for v in view['checks'].values() if v['status']=='failed'),None))
            elif view['stage']=='REVIEW':operator('REVIEW_REQUIRED','Obtain current independent review against the exact final snapshot and resolve findings.','bound-review/v1')
            elif view['stage'] in {'ALIGNMENT','AWAITING_ALIGNMENT'}:operator('ALIGNMENT_REQUIRED',FAILURES['ALIGNMENT_REQUIRED'],'alignment/v2')
            elif view['stage'] in {'VERIFY','VERIFY_WORK_ITEM'}:operator('CHECK_RECEIPTS_REQUIRED','Execute only frozen missing checks under the current grant; retain receipts before completing work items.',','.join(k for k,v in view['checks'].items() if v['status']=='missing') or 'current work-item verification')
            else:command('ready','Inspect dependency-ready work and current authority before the next separately authorized operation.')
    else:operator('UNSUPPORTED_STATE','Use a compatible runtime to interpret this persisted state; no transition is inferred.')
    from .inputs import task_inventory
    from .project import inventory
    workspace_current=None;workspace_error=None
    try:workspace_current=task_inventory(store,body,full_inventory=inventory)==body['current_inventory']
    except (Mark2Error,OSError,ValueError,KeyError) as problem:workspace_error=getattr(problem,'code',type(problem).__name__)
    from .usage import aggregate
    result={'schema':'actionable-status/v1','project_id':store.project_id,'task_id':task_id,'task_status':task['status'],'status_command_succeeded':True,'task_accepted':task['status']=='ACCEPTED' and not uncertain,'installation_ref':body.get('installation_ref'),'installation':installation,'phase':phase,'blocker':blocker,'known_effects':{'completed_operations':completed,'receipt_refs':receipts},'unknown_effects':uncertain,'preserved_work':{'plan_hash':body.get('plan_hash'),'authorization_ref':body.get('authorization_ref'),'snapshot_inventory_preserved':bool(body.get('current_inventory') is not None),'workspace_current':workspace_current,'workspace_observation_error':workspace_error,'checkpoint_refs':[r['id'] for r in continuations]},'next_safe_action':action,'usage':aggregate(store,task_id),'authority':'Diagnostic only; no transition, budget renewal, qualification or execution authority is granted.'}
    return validate(result,'actionable-status/v1')
