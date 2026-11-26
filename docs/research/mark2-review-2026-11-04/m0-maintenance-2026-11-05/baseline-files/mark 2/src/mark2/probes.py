"""Frozen numeric experiments reuse exact approved gateway checks, never shell bypasses."""
from __future__ import annotations
from .inputs import task_inventory,snapshot_hash
import json
import math
import time
import uuid
from datetime import datetime
from .authority import Authority
from .contracts import validate
from .errors import require
from .policy import restrictions, denied
from .project import inventory
from .tools import Gateway
from .util import canonical, digest, relative, confined


def validate_probe(probe):
    validate(probe)
    require(probe['schema'] in {'probe/v1','probe/v2'},'PROBE_VERSION','Unsupported experiment contract')
    if probe['schema']=='probe/v2':
        require(len(probe['comparison'])>=2,'PROBE_COMPARISON','Declare the candidate and comparison before execution')
        spec=probe['measurement_spec']
        low,high=spec['success_boundary'],spec['failure_boundary']
        require(low < high if spec['direction']=='lower_is_better' else low > high,'PROBE_THRESHOLDS','Success and failure boundaries must be disjoint; the gap is inconclusive')
        require((spec['json_key'] is not None) == (spec['source']=='stdout_json_number'),'PROBE_MEASUREMENT','JSON metrics require a root object key; elapsed time does not')
        for name in probe['permitted_effects']:relative(name)
    return {'action':'run' if probe['can_change_decision'] else 'skip','reason':'decision-relevant' if probe['can_change_decision'] else 'outcome cannot change the chosen action'}


def _save(store,key,flow):
    with store.transaction() as db:db.execute('INSERT OR REPLACE INTO metadata VALUES(?,?)',(key,canonical(flow)))


def _classify(store,probe,receipt,details):
    if receipt['outcome']!='final' or receipt['truncated'] or receipt['simulated']:
        return 'INCONCLUSIVE',None,'Nonfinal, truncated or simulated measurement cannot decide the hypothesis'
    if details['executed_input_changes'] or set(details['executed_output_paths'])-set(probe['permitted_effects']):
        return 'FAIL',None,'Experiment exceeded frozen disposable-workspace effects'
    if not details['verification']['passed']:
        return 'FAIL',None,'The exact approved measurement check failed its frozen observations'
    spec=probe['measurement_spec']
    if spec['source']=='elapsed_seconds':value=details['elapsed_seconds']
    else:
        raw=store.read_artifact(receipt['output_refs'][0])
        if len(raw)>64000:return 'INCONCLUSIVE',None,'Measurement output exceeds the bounded JSON decoder'
        try:
            def unique(pairs):
                value={}
                for name,item in pairs:
                    if name in value:raise ValueError('duplicate metric key')
                    value[name]=item
                return value
            decoded=json.loads(raw,object_pairs_hook=unique)
            value=decoded[spec['json_key']] if isinstance(decoded,dict) else None
        except (ValueError,KeyError,UnicodeError,RecursionError):value=None
    if type(value) not in {int,float} or (isinstance(value,float) and not math.isfinite(value)) or abs(value)>10**308:
        return 'INCONCLUSIVE',None,'Required finite numeric measurement is missing or invalid'
    if spec['direction']=='lower_is_better':
        verdict='PASS' if value<=spec['success_boundary'] else 'FAIL' if value>=spec['failure_boundary'] else 'INCONCLUSIVE'
    else:verdict='PASS' if value>=spec['success_boundary'] else 'FAIL' if value<=spec['failure_boundary'] else 'INCONCLUSIVE'
    return verdict,value,'Frozen numeric thresholds evaluated against the recorded measurement'


def run_probe(store,task_id,probe,*,source,repair_ref=None):
    validate_probe(probe)
    require(probe['schema']=='probe/v2','PROBE_EXECUTION_CONTRACT','Execution requires machine-evaluable probe/v2')
    require(isinstance(source,str) and 0<len(source.strip())<=4000,'PROBE_AUTHORITY','Record the existing human authority for this exact measurement plan')
    repair=validate(json.loads(store.read_artifact(repair_ref)),'probe-repair/v1') if repair_ref else None
    measurement_defect=repair['observed_defect'] if repair else None
    repeat_source=repair['authority_source'] if repair else None
    owner=uuid.uuid4().hex;lease='__probe__:'+task_id+':'+digest(probe['probe_id'])[7:]
    fence=store.acquire(lease,owner,seconds=1860)
    key='probe-run:'+task_id+':'+probe['probe_id']
    try:
        task,body,plan,_=Authority(store,task_id).records()
        require(probe['snapshot_ref']==snapshot_hash(store,body,body['current_inventory']) and task_inventory(store,body,full_inventory=inventory)==body['current_inventory'], 'PROBE_STALE','Experiment pins differ from the approved plan/current sources')
        check=next((item for item in plan['checks'] if item['id']==probe['check_id']),None)
        require(check is not None and probe['check_hash']==digest(check),'PROBE_CHECK','Use an exact check already frozen in the approved measurement plan')
        require(check['timeout_seconds']<=probe['maximum_duration_seconds'],'PROBE_BOUND','Check timeout exceeds the experiment duration ceiling')
        policy=restrictions(store,expected_hash=body['project_policy_hash'])
        validate_effects(store,probe,policy,body['current_inventory'])
        probe_ref=store.artifact(probe)
        from .decisions import frozen_decision
        decision=frozen_decision(store,plan)
        require(probe_ref in decision.get('probe_refs',[]),'PROBE_APPROVAL','Exact experiment specification must be referenced by the approved frozen decision/v2')
        require(check['environment']['kind']=='docker','PROBE_ISOLATION','Executable experiments require the isolated pinned Docker worker')
        require(not set(probe['permitted_effects']) & set(body['current_inventory']),'PROBE_EFFECT','Experiment outputs must be fresh disposable files, never existing source inputs')
        with store.connect() as db:row=db.execute('SELECT value FROM metadata WHERE key=?',(key,)).fetchone()
        flow=json.loads(row[0]) if row else {'probe_ref':probe_ref,'plan_hash':body['plan_hash'],'snapshot':probe['snapshot_ref'],'epoch':task['epoch'],'source':source,'attempts':[],'deadline':None}
        require(flow['probe_ref']==probe_ref and flow['plan_hash']==body['plan_hash'] and flow['epoch']==task['epoch'],'PROBE_CONFLICT','Probe identity is already bound to another definition or cancellation generation')
        if not probe['can_change_decision']:
            result={'schema':'probe-result/v1','project_id':store.project_id,'task_id':task_id,'probe_id':probe['probe_id'],'probe_ref':probe_ref,'plan_hash':body['plan_hash'],'snapshot':probe['snapshot_ref'],'attempt':0,'verdict':'SKIPPED','measurement':None,'receipt':None,'reason':'Outcome cannot change the decision; no command was dispatched','decision':probe['inconclusive_rule'],'evidence_refs':[],'repeat_of':None,'measurement_defect':None,'repeat_source':None,'repair_ref':None,'runtime_elapsed_seconds':0,'eligible_current':True,'actual_cash_usd':0,'model_calls':0}
            validate(result,'probe-result/v1');return {**result,'artifact':store.artifact(result)}
        attempts=flow['attempts']
        last=attempts[-1] if attempts else None
        if last and last.get('result_ref'):
            prior=json.loads(store.read_artifact(last['result_ref']))
            if repair is None:return {**prior,'artifact':last['result_ref'],'already_complete':True}
            require(len(attempts)==1 and prior['verdict']=='INCONCLUSIVE' and prior['measurement'] is None and prior['eligible_current'] and repair['prior_result_ref']==last['result_ref'],'PROBE_REPEAT','Only one explicitly justified repair of an inconclusive measurement is permitted; PASS/FAIL are retained')
            require(time.time()<flow['deadline'],'PROBE_BOUND','Original experiment time allowance is exhausted')
            last=None
        elif not attempts:
            require(repair is None,'PROBE_REPEAT','The first attempt cannot claim a prior measurement defect')
            flow['deadline']=min(time.time()+probe['maximum_duration_seconds'],task['deadline'])
        if last is None:
            require(len(attempts)<2,'PROBE_REPEAT','Experiment repeat bound reached')
            last={'number':len(attempts)+1,'operation_key':'probe:'+digest({'task':task_id,'probe_ref':probe_ref,'attempt':len(attempts)+1})[7:],'measurement_defect':measurement_defect,'repeat_source':repeat_source,'repair_ref':repair_ref,'started_at':time.time(),'result_ref':None}
            attempts.append(last);_save(store,key,flow)
        require(repair_ref is None or last.get('repair_ref')==repair_ref,'PROBE_CONFLICT','Saved attempt belongs to another exact repair authority')
        # Do not hold Store.control here: Gateway owns project/task execution leases.
        store.renew_lease(lease,owner,fence,seconds=1860)
        performed=Gateway(store,task_id).perform(last['operation_key'],'test_executor','verification','tests.run',{'check_id':check['id']},expected_snapshot=probe['snapshot_ref'],expected_plan_hash=body['plan_hash'],operation_deadline=flow['deadline'],probe_ref=probe_ref)
        receipt=json.loads(store.read_artifact(performed['receipt']));details=json.loads(store.read_artifact(receipt['details_ref']))
        verdict,value,reason=_classify(store,probe,receipt,details)
        current=store.task(task_id);current_body=json.loads(current['body'])
        eligible=current['epoch']==flow['epoch'] and current_body['plan_hash']==flow['plan_hash'] and current['status'] not in {'CANCELLED','UNCERTAIN','FAILED'} and snapshot_hash(store,current_body,current_body['current_inventory'])==flow['snapshot'] and task_inventory(store,current_body,full_inventory=inventory)==current_body['current_inventory']
        ended=datetime.fromisoformat(receipt['ended_at']).timestamp()
        if not eligible or ended>flow['deadline']:verdict,value,reason='INCONCLUSIVE',None,'Current authority/source/time boundary no longer qualifies the recorded observation'
        decision=probe['decision_if_pass'] if verdict=='PASS' else probe['decision_if_fail'] if verdict=='FAIL' else probe['inconclusive_rule']
        result={'schema':'probe-result/v1','project_id':store.project_id,'task_id':task_id,'probe_id':probe['probe_id'],'probe_ref':probe_ref,'plan_hash':body['plan_hash'],'snapshot':probe['snapshot_ref'],'attempt':last['number'],'verdict':verdict,'measurement':value,'receipt':performed['receipt'],'reason':reason,'decision':decision,'evidence_refs':[performed['receipt']]+([last['repair_ref']] if last['repair_ref'] else []),'repeat_of':attempts[0]['result_ref'] if len(attempts)>1 else None,'measurement_defect':last['measurement_defect'],'repeat_source':last['repeat_source'],'repair_ref':last['repair_ref'],'runtime_elapsed_seconds':max(0,ended-last['started_at']),'eligible_current':eligible,'actual_cash_usd':0,'model_calls':0}
        validate(result,'probe-result/v1');last['result_ref']=store.artifact(result);_save(store,key,flow)
        return {**result,'artifact':last['result_ref'],'authority':'Diagnostic decision evidence only; no change, route promotion or acceptance authority is created'}
    finally:store.release(lease,owner,fence)


def registered_attempt(store,task_id,probe,probe_ref,operation_key,deadline,body,epoch):
    """The gateway admits only a durable attempt already reserved by the coordinator."""
    with store.connect() as db:
        row=db.execute('SELECT value FROM metadata WHERE key=?',('probe-run:'+task_id+':'+probe['probe_id'],)).fetchone()
    require(row is not None,'PROBE_ATTEMPT','Reserve the exact experiment attempt before gateway execution')
    flow=json.loads(row[0]);attempts=flow['attempts']
    require(flow['probe_ref']==probe_ref and flow['plan_hash']==body['plan_hash'] and flow['snapshot']==probe['snapshot_ref'] and flow['epoch']==epoch and flow['deadline']==deadline and 1<=len(attempts)<=2,
            'PROBE_ATTEMPT','Experiment attempt authority or preserved limits differ')
    found=next((item for item in attempts if item['operation_key']==operation_key),None)
    require(found is not None and found['number'] in {1,2},'PROBE_ATTEMPT','Arbitrary keys cannot create extra experiment attempts')
    expected='probe:'+digest({'task':task_id,'probe_ref':probe_ref,'attempt':found['number']})[7:]
    require(operation_key==expected,'PROBE_ATTEMPT','Attempt operation identity is not canonical')
    if found['number']==2:
        require(len(attempts)==2 and attempts[0]['result_ref'] and found.get('repair_ref'),'PROBE_REPEAT','Second attempt lacks its retained first outcome and repair')
        prior=json.loads(store.read_artifact(attempts[0]['result_ref']))
        repair=validate(json.loads(store.read_artifact(found['repair_ref'])),'probe-repair/v1')
        require(prior['verdict']=='INCONCLUSIVE' and prior['measurement'] is None and prior['eligible_current'] and repair['prior_result_ref']==attempts[0]['result_ref'],'PROBE_REPEAT','Repeat cannot erase a decided hypothesis or cite another outcome')
    with store.connect() as db:
        saved=db.execute('SELECT state FROM invocations WHERE key=? AND task_id=?',(operation_key,task_id)).fetchone()
    require(found is attempts[-1] or saved and saved['state']=='complete','PROBE_ATTEMPT','Only the current registered attempt may dispatch; old completed results remain readable')


def validate_effects(store,probe,policy,sources):
    from .project import EXCLUDED
    effects=probe['permitted_effects']
    for index,name in enumerate(effects):
        require(not denied(name,policy),'PROJECT_DENIED','Experiment output is project-denied')
        require(',' not in name and not any(part.casefold() in EXCLUDED for part in name.split('/')),'PROBE_EFFECT','Output must be observable and supported by the snapshot/mount policy')
        require(not denied(name,{'deny_paths':list(sources)}),'PROBE_EFFECT','Output aliases an original source or lies below a source file')
        require(not any(denied(name,{'deny_paths':[other]}) or denied(other,{'deny_paths':[name]}) for other in effects[:index]),'PROBE_EFFECT','Output files cannot alias or contain each other')
        target=confined(store.root,name)
        require(not target.exists(),'PROBE_EFFECT','Output must be a fresh disposable file')
        for parent in target.parents:
            if parent==store.root:break
            require(not parent.exists() or parent.is_dir(),'PROBE_EFFECT','Output parent is an existing regular file')
