"""Observed runtime wall intervals; no fabricated host effort or authority changes."""
from __future__ import annotations
from .inputs import envelope_scope,manifest,snapshot_hash,selected
import json
import time
import uuid
from datetime import datetime,timezone
from .contracts import validate
from .errors import Mark2Error,require
from .util import canonical,digest

PHASES=('intake_preparation','plan_validation','context_preparation','worker_execution','integration_verification','independent_review','checkpoint','acceptance_closeout')


def _stamp(value):return datetime.fromtimestamp(value,timezone.utc).isoformat()


def record(store,task_id,phase,*,identity,started_at,elapsed_seconds,status,result_ref=None,error_category=None,operation_key=None,start_pins=None):
    require(phase in PHASES,'PHASE_UNKNOWN','Unsupported runtime timing phase')
    current=store.task(task_id);body=json.loads(current['body'])
    start_pins=start_pins or {'plan_hash':body.get('plan_hash'),'snapshot':snapshot_hash(store,body,body['current_inventory']),'revision':current['revision'],'epoch':current['epoch'],'input_manifest_ref':body.get('input_manifest_ref')}
    selected_mode=selected(body)
    value={'schema':'phase-observation/v2' if selected_mode else 'phase-observation/v1','id':identity,'project_id':store.project_id,'task_id':task_id,'phase':phase,'plan_hash':start_pins['plan_hash'],'snapshot':start_pins['snapshot'],'end_plan_hash':body.get('plan_hash'),'result_snapshot':snapshot_hash(store,body,body['current_inventory']),'start_revision':start_pins['revision'],'end_revision':current['revision'],'start_epoch':start_pins['epoch'],'end_epoch':current['epoch'],'started_at':_stamp(started_at),'ended_at':_stamp(time.time()),'elapsed_seconds':elapsed_seconds,'clock':'monotonic_wall_interval','status':status,'result_ref':result_ref,'error_category':error_category,'operation_key':operation_key,'includes_nested_work':True,'evidence_scope':'Runtime-controlled interval only; host work, idle periods between calls and earlier preparation remain unmeasured'}
    if selected_mode:
        value.update(envelope_scope(body,'phase observation'))
        value.update(input_generation=manifest(store,body)['capture_generation'],input_snapshot_ref=value['result_snapshot'],outside_paths='unobserved_and_not_gateway_accessible')
        value['start_input_manifest_ref']=start_pins['input_manifest_ref']
    validate(value,value['schema']);ref=store.artifact(value)
    with store.transaction() as db:
        db.execute('INSERT INTO metadata VALUES(?,?)',('phase:'+task_id+':'+identity,canonical({'ref':ref,'phase':phase,'elapsed_seconds':elapsed_seconds,'status':status})))
        store.event(db,task_id,'phase_finished',phase_id=identity,phase=phase,artifact=ref)
    return ref


def observe_call(store,task_id,phase,call,*,operation_key=None):
    require(phase in PHASES,'PHASE_UNKNOWN','Unsupported runtime timing phase')
    identity=uuid.uuid4().hex;wall=time.time();started=time.monotonic()
    current=store.task(task_id);body=json.loads(current['body'])
    pins={'plan_hash':body.get('plan_hash'),'snapshot':snapshot_hash(store,body,body['current_inventory']),'revision':current['revision'],'epoch':current['epoch'],'input_manifest_ref':body.get('input_manifest_ref')}
    with store.transaction() as db:store.event(db,task_id,'phase_started',phase_id=identity,phase=phase)
    try:result=call()
    except BaseException as error:
        try:record(store,task_id,phase,identity=identity,started_at=wall,elapsed_seconds=max(0,time.monotonic()-started),status='failed',error_category=getattr(error,'code',getattr(error,'category',type(error).__name__)),operation_key=operation_key,start_pins=pins)
        except Exception as observer_error:
            error.telemetry_failure=type(observer_error).__name__
            note_failure(store,task_id,identity,phase,observer_error)
        raise
    try:
        ref=store.artifact(result)
        record(store,task_id,phase,identity=identity,started_at=wall,elapsed_seconds=max(0,time.monotonic()-started),status='complete',result_ref=ref,operation_key=operation_key,start_pins=pins)
    except Exception as error:
        # The operation's own durable outcome remains authoritative. An open
        # phase_started record exposes missing telemetry without replaying work.
        note_failure(store,task_id,identity,phase,error)
        if isinstance(result,dict):
            return {**result,'telemetry_warning':{'phase_id':identity,'failure':type(error).__name__,'meaning':'Operation outcome is preserved; this timing observation was not recorded'}}
    return result


def observations(store,task_id):
    with store.connect() as db:
        prefix='phase:'+task_id+':%'
        rows=db.execute("SELECT value FROM metadata WHERE key LIKE ? ORDER BY rowid DESC LIMIT 256",(prefix,)).fetchall()
        count=db.execute("SELECT count(*) FROM metadata WHERE key LIKE ?",(prefix,)).fetchone()[0]
        totals={row['phase']:row['elapsed'] for row in db.execute("SELECT json_extract(value,'$.phase') AS phase, sum(json_extract(value,'$.elapsed_seconds')) AS elapsed FROM metadata WHERE key LIKE ? GROUP BY phase",(prefix,))}
        unfinished=db.execute("SELECT json_extract(body,'$.phase_id') AS id,max(json_extract(body,'$.phase')) AS phase,max(CASE WHEN json_extract(body,'$.event')='phase_observation_failed' THEN json_extract(body,'$.failure_category') END) AS failure FROM events WHERE task_id=? AND json_extract(body,'$.event') IN ('phase_started','phase_finished','phase_observation_failed') GROUP BY id HAVING sum(CASE WHEN json_extract(body,'$.event')='phase_finished' THEN 1 ELSE 0 END)=0 ORDER BY max(seq) DESC LIMIT 256",(task_id,)).fetchall()
    values=[]
    for row in rows:
        ref=json.loads(row[0])['ref'];value=json.loads(store.read_artifact(ref));validate(value,value['schema'])
        require(value['schema'] in {'phase-observation/v1','phase-observation/v2'},'PHASE_VERSION','Unsupported timing observation')
        require(value['project_id']==store.project_id and value['task_id']==task_id,'PHASE_IDENTITY','Timing observation belongs to another task/project')
        values.append({'ref':ref,**value})
    require(set(totals)<=set(PHASES),'PHASE_UNKNOWN','Timing index contains an unknown phase')
    return {'observations':values,'record_count':count,'omitted_reference_count':max(0,count-len(values)),
            'unfinished_observations':[{'id':row['id'],'phase':row['phase'],'meaning':('Timing storage failed: '+row['failure']+'; operation outcome is preserved') if row['failure'] else 'No matching finish record; process liveness is unknown'} for row in unfinished],
            'totals_seconds':{phase:totals.get(phase) for phase in PHASES},
            'aggregation':'All runtime-indexed finished intervals, including failed attempts; latest 256 immutable references and unfinished records. Per-phase wall totals may overlap nested phases; never add them as exclusive effort'}


def phase_method(phase):
    from functools import wraps
    def decorate(method):
        @wraps(method)
        def call(self,task_or_plan,*args,**kwargs):
            task_id=task_or_plan['task_id'] if isinstance(task_or_plan,dict) else task_or_plan
            return observe_call(self.store,task_id,phase,lambda:method(self,task_or_plan,*args,**kwargs))
        return call
    return decorate


def phase_function(phase):
    from functools import wraps
    def decorate(function):
        @wraps(function)
        def call(store,task_id,*args,**kwargs):
            return observe_call(store,task_id,phase,lambda:function(store,task_id,*args,**kwargs))
        return call
    return decorate


def note_failure(store,task_id,identity,phase,error):
    try:
        with store.transaction() as db:store.event(db,task_id,'phase_observation_failed',phase_id=identity,phase=phase,failure_category=type(error).__name__)
    except Exception:pass  # A diagnostic write cannot replace a durable outcome.


def usage_observations(store,task_id):
    """Provider/host metering is separate from overlapping wall intervals."""
    from .usage import aggregate
    return aggregate(store,task_id)
