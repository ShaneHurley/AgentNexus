"""Append-only metering. Accounting never settles execution or permits replay."""
from __future__ import annotations
from dataclasses import asdict, is_dataclass
import json
import math
from .contracts import validate
from .errors import require
from .util import canonical, digest, now

COUNTS=('input_tokens','output_tokens','total_tokens','cached_tokens','reasoning_tokens','cache_creation_tokens')
MEASURES=(*COUNTS,'cost_usd')

def _usage(value):
    if is_dataclass(value):value=asdict(value)
    value=value or {}
    result={name:value.get(name) for name in MEASURES}
    for name in COUNTS:
        v=result[name]
        require(v is None or type(v) is int and v>=0,'USAGE_INVALID','Token counts must be nonnegative integers or null')
    v=result['cost_usd']
    require(v is None or type(v) in (int,float) and math.isfinite(v) and v>=0,'USAGE_INVALID','Observed cash must be finite and nonnegative or null')
    if result['total_tokens'] is None and result['input_tokens'] is not None and result['output_tokens'] is not None:
        result['total_tokens']=result['input_tokens']+result['output_tokens']
    require(result['total_tokens'] is None or result['input_tokens'] is None or result['output_tokens'] is None or result['total_tokens']==result['input_tokens']+result['output_tokens'],'USAGE_INVALID','Reported total conflicts with input/output')
    return result

def record(store,task_id,operation_key,*,configuration_ref,source_event,disposition,usage=None,raw_usage_ref=None,requested_model=None,confirmed_model=None,prompt_bytes=None,estimated_input_tokens=None,scope='runtime',attribution_ref=None,overlap_operation_keys=()):
    store.task(task_id)
    require(scope in {'runtime','host'} and (scope!='host' or attribution_ref),'USAGE_ATTRIBUTION','Host usage requires explicit attribution')
    require(isinstance(operation_key,str) and operation_key and isinstance(source_event,str) and source_event,'USAGE_IDENTITY','Exact operation and source event are required')
    original=asdict(usage) if is_dataclass(usage) else usage or {};counts=_usage(original)
    value={'schema':'usage-observation/v1','project_id':store.project_id,'task_id':task_id,'operation_key':operation_key,'configuration_ref':configuration_ref,'source_event':source_event,'scope':scope,'disposition':disposition,'usage':counts,'measurement_status':original.get('evidence_status','reported' if any(v is not None for v in counts.values()) else 'unknown'),'raw_usage_ref':raw_usage_ref,'requested_model':requested_model,'confirmed_model':confirmed_model,'identity_status':'confirmed' if confirmed_model else 'requested_only','prompt_utf8_bytes':prompt_bytes,'estimated_input_tokens':estimated_input_tokens,'estimated_credits':None,'included_allowance':None,'attribution_ref':attribution_ref,'overlap_operation_keys':list(overlap_operation_keys),'cached_input_is_subset':original.get('cached_input_is_subset'),'reasoning_output_is_subset':original.get('reasoning_output_is_subset'),'execution_authority':'none'}
    identity=digest(value);index='usage:'+task_id+':'+identity[7:];value['id']=identity;value['observed_at']=now()
    with store.transaction() as db:
        existing=db.execute('SELECT value FROM metadata WHERE key=?',(index,)).fetchone()
        if existing:
            ref=json.loads(existing[0])['ref'];store.read_artifact(ref);return ref
        validate(value,'usage-observation/v1');ref=store.artifact(value)
        db.execute('INSERT INTO metadata VALUES(?,?)',(index,canonical({'ref':ref})))
        store.event(db,task_id,'usage_observed',observation_ref=ref,operation_key=operation_key,source_event=source_event)
    return ref

def best_effort(store,task_id,operation_key,**kwargs):
    try:return record(store,task_id,operation_key,**kwargs)
    except Exception as error:
        try:
            with store.transaction() as db:store.event(db,task_id,'usage_observation_failed',operation_key=operation_key,failure_category=type(error).__name__)
        except Exception:pass
        return None

def _journal_values(store,journal_ref,journal):
    binding=journal['binding'];result=[]
    for index,ref in enumerate(journal['protocol']):
        event=json.loads(store.read_artifact(ref))
        if event.get('type')!='turn.completed' or not isinstance(event.get('usage'),dict):continue
        raw=event['usage'];names={'input_tokens':'input_tokens','output_tokens':'output_tokens','cached_input_tokens':'cached_tokens','cache_write_input_tokens':'cache_creation_tokens','reasoning_output_tokens':'reasoning_tokens'}
        counts={target:raw.get(source) if type(raw.get(source)) is int and raw[source]>=0 else None for source,target in names.items()}
        counts.update(cached_input_is_subset=True,reasoning_output_is_subset=True)
        result.append({'configuration_ref':binding['configuration_ref'],'source_event':'journal:'+str(index)+':'+ref,'disposition':'terminal_metering_execution_unresolved','usage':counts,'raw_usage_ref':ref,'requested_model':json.loads(store.read_artifact(binding['request_ref'])).get('model')})
    return result

def journal_usage(store,journal_ref,journal):
    return [best_effort(store,journal['binding']['task_id'],journal['binding']['operation_key'],**value) for value in _journal_values(store,journal_ref,journal)]

def observations(store,task_id):
    store.task(task_id)
    with store.connect() as db:
        rows=db.execute("SELECT body FROM events WHERE task_id=? AND json_extract(body,'$.event')='usage_observed' ORDER BY seq",(task_id,)).fetchall()
    result=[];seen=set()
    for row in rows:
        ref=json.loads(row[0])['observation_ref']
        if ref in seen:continue
        seen.add(ref);value=json.loads(store.read_artifact(ref));validate(value,'usage-observation/v1')
        require(value['project_id']==store.project_id and value['task_id']==task_id,'USAGE_IDENTITY','Usage belongs to another task/project')
        result.append({'ref':ref,**value})
    return result

def aggregate(store,task_id):
    values=observations(store,task_id);operations={};host=[];estimates=[]
    with store.connect() as db:
        attempts=db.execute("SELECT key,state,result FROM invocations WHERE task_id=? AND key LIKE 'provider:%'",(task_id,)).fetchall()
        journals=db.execute("SELECT body FROM events WHERE task_id=? AND json_extract(body,'$.event')='provider_journal' ORDER BY seq DESC",(task_id,)).fetchall()
    # Read-only journal fallback covers a crash after durable capture but before
    # observation indexing. It cannot reconcile an uncertain invocation.
    seen=set();fallback=[];unreadable=[];protocol_conflicts=[]
    for row in journals:
        event=json.loads(row[0]);key=event['operation_key']
        if key in seen:continue
        try:
            journal=json.loads(store.read_artifact(event['journal_ref']))
            require(journal['binding']['task_id']==task_id and journal['binding']['operation_key']==key,'USAGE_IDENTITY','Journal identity mismatch')
            seen.add(key)
            if sum(json.loads(store.read_artifact(ref)).get('type')=='turn.completed' for ref in journal['protocol'])>1:protocol_conflicts.append(key)
            for item in _journal_values(store,event['journal_ref'],journal):fallback.append({'operation_key':key,'scope':'runtime','ref':item['raw_usage_ref'],**item})
        except Exception:unreadable.append(key)
    # Durable observations follow fallback, so explicit corrections win.
    for value in [*fallback,*values]:
        if value['scope']=='host':host.append(value);continue
        if value.get('measurement_status')=='estimated':estimates.append(value);continue
        entry=operations.setdefault(value['operation_key'],{'usage':{k:None for k in MEASURES},'configuration_refs':set(),'refs':[],'disposition':None,'cached_input_is_subset':None,'reasoning_output_is_subset':None})
        entry['configuration_refs'].add(value['configuration_ref']);entry['refs'].append(value['ref']);entry['disposition']=value['disposition']
        for name,number in _usage(value['usage']).items():
            if number is not None:entry['usage'][name]=number
        for name in ('cached_input_is_subset','reasoning_output_is_subset'):
            semantic=value.get(name,value['usage'].get(name))
            if semantic is not None:entry[name]=semantic
    for row in attempts:
        entry=operations.setdefault(row['key'],{'usage':{k:None for k in MEASURES},'configuration_refs':set(),'refs':[],'disposition':row['state'],'cached_input_is_subset':None,'reasoning_output_is_subset':None})
        saved=json.loads(row['result']) if row['result'] else {}
        legacy_usage=saved.get('usage') or {}
        if legacy_usage.get('evidence_status')=='estimated':legacy_usage={}
        for name,number in _usage(legacy_usage).items():
            if entry['usage'][name] is None and number is not None:entry['usage'][name]=number
        entry['operation_state']=row['state']
    for entry in operations.values():
        u=entry['usage']
        if u['input_tokens'] is not None and u['output_tokens'] is not None:u['total_tokens']=u['input_tokens']+u['output_tokens']
    totals={};known={};coverage={}
    conflicts=any(len(entry['configuration_refs'])>1 for entry in operations.values())
    for name in MEASURES:
        numbers=[entry['usage'][name] for entry in operations.values()]
        known[name]=sum(n for n in numbers if n is not None) if any(n is not None for n in numbers) else None
        totals[name]=sum(numbers) if numbers and all(n is not None for n in numbers) and not conflicts and not unreadable and not protocol_conflicts else None
        coverage[name]={'known_attempts':sum(n is not None for n in numbers),'attempts':len(numbers)}
    for entry in operations.values():
        entry['configuration_refs']=sorted(v for v in entry['configuration_refs'] if v is not None)
        entry['configuration_conflict']=len(entry['configuration_refs'])>1
        u=entry['usage'];entry['uncached_input_tokens']=u['input_tokens']-u['cached_tokens'] if entry['cached_input_is_subset'] is True and u['input_tokens'] is not None and u['cached_tokens'] is not None and u['cached_tokens']<=u['input_tokens'] else None
    return {'provider_attempts':len(attempts),'totals':totals,'known_partial_totals':known,'coverage':coverage,'operations':operations,'observation_refs':[v['ref'] for v in values],'unreadable_journals':unreadable,'protocol_conflicts':protocol_conflicts,'estimated_observations':estimates,'host_observations':host,'host_totals_included':False,'estimated_credits':None,'included_allowance':None,'status':'reported' if totals['total_tokens'] is not None else 'partial' if any(v is not None for v in known.values()) else 'unknown','aggregation':'Per operation cumulative categories; cached input and reasoning remain separate subsets when documented. Host usage is separate and may overlap runtime. Cash policy is not an invoice; accounting never authorizes replay.'}
