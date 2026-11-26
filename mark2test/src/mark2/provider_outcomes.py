"""Exact completed-response evidence; no request replay or inferred rejection."""
from __future__ import annotations

from dataclasses import asdict
import json
import time

from .authority import Authority
from .errors import require
from .inputs import task_inventory,snapshot_hash
from .project import inventory
from .util import canonical,digest,now


def completed_evidence(store,task_id,key):
    """Shared proof for rejection accounting and explicit quarantined recovery."""
    from .installations import require_task_installation
    from .provider_journal import latest
    from .providers.account_status import transport_pin
    from .providers.base import Invocation
    from .providers.codex_subscription import parse_codex_jsonl,ENVELOPE_VERSION
    task,body,plan,grant=Authority(store,task_id).records(allow_expired=True)
    require_task_installation(store,body)
    with store.connect() as db:
        operation=db.execute('SELECT * FROM invocations WHERE key=? AND task_id=?',(key,task_id)).fetchone()
        admissions=[json.loads(r[0]) for r in db.execute("SELECT body FROM events WHERE task_id=? AND json_extract(body,'$.event')='operation_admitted'",(task_id,))]
    require(operation is not None and key.startswith('provider:'),'PROVIDER_RECOVERY_OPERATION','Select the exact admitted provider key')
    previous=json.loads(operation['result']) if operation['result'] else {}
    require(not previous.get('evidence_persistence_error'),'PROVIDER_EVIDENCE_INCOMPLETE','Evidence persistence failed; an earlier prefix is insufficient')
    ref,journal=latest(store,task_id,key);binding=journal['binding']
    admission=next((v for v in admissions if v['key']==key),None)
    require(admission and binding['project_id']==store.project_id and binding['task_id']==task_id and binding['run_id']==body['run_id'] and
            binding['operation_key']==key and binding['args_hash']==operation['args_hash'] and binding['epoch']==operation['epoch']==admission['epoch'] and
            binding['admission_request_ref']==admission['request_ref'] and binding['installation_ref']==body['installation_ref'] and
            binding['plan_hash']==body['plan_hash'] and binding['authorization_ref']==grant['id'],
            'PROVIDER_EVIDENCE_BINDING','Journal does not bind the exact admitted request and authority')
    require(journal['closed'] and journal['process']['spawned'] and not journal['capture_invalid'] and not journal['response_omitted'] and
            journal['remote_observation']=='terminal_completion_observed' and journal['identifiers'].get('thread_id'),
            'PROVIDER_EVIDENCE_INCOMPLETE','Only a complete retained bounded terminal response establishes completion')
    raw=json.loads(store.read_artifact(binding['request_ref']));require(digest(raw)==binding['request_hash'],'PROVIDER_EVIDENCE_BINDING','Invocation hash differs')
    request=Invocation(**raw);supplied=json.loads(store.read_artifact(binding['admission_request_ref']))
    route=json.loads(store.read_artifact(binding['route_ref']));config=json.loads(store.read_artifact(binding['configuration_ref']))
    require(transport_pin(config)==binding['transport_hash'] and request.model==route['model']==config['model'] and
            request.idempotency_key==key and request.run_id==body['run_id'] and request.input_packet==supplied and
            digest({'role':request.role,'input':supplied,'route':route})==operation['args_hash'],
            'PROVIDER_EVIDENCE_BINDING','Request/configuration/route lineage differs')
    assessment=body.get('provider_bindings',{}).get(supplied.get('provider_binding_key'))
    require(assessment and assessment['configuration_ref']==binding['configuration_ref'] and assessment['route_ref']==binding['route_ref'],
            'PROVIDER_EVIDENCE_BINDING','Original admitted provider configuration is unavailable')
    require(task_inventory(store,body,full_inventory=inventory)==body['current_inventory'] and supplied['snapshot']==snapshot_hash(store,body,body['current_inventory']),
            'WORKSPACE_STALE','Changed source cannot validate a captured response')
    result=parse_codex_jsonl([canonical(json.loads(store.read_artifact(r))) for r in journal['protocol']],request,model=config['model'],envelope_version=ENVELOPE_VERSION)
    return {'task':task,'body':body,'grant':grant,'operation':operation,'journal_ref':ref,'journal':journal,'binding':binding,
            'request':request,'supplied':supplied,'route':route,'configuration':config,'packet':json.loads(store.read_artifact(binding['input_packet_ref'])),'result':result}


def response_value(result):
    return {'output':result.output,'tool_calls':[asdict(c) for c in result.tool_calls],
            'usage':asdict(result.usage) if result.usage else None,'provider_request_id':result.provider_request_id}


def reject_completed_response(store,task_id,key,result,sink,error,*,owner,fence,simulated,elapsed_seconds=None):
    require(not sink.failure,'PROVIDER_EVIDENCE_INCOMPLETE','Journal persistence failed')
    proof=completed_evidence(store,task_id,key)
    require(proof['journal_ref']==sink.ref and proof['journal']['parse_status']=='validated' and
            response_value(proof['result'])==response_value(result),
            'PROVIDER_EVIDENCE_BINDING','Returned result differs from its durable validated terminal response')
    binding=proof['binding'];supplied=proof['supplied']
    response_ref=store.artifact(response_value(result))
    rejected_ref=store.artifact({'status':'REJECTED_RESULT','operation_key':key,'journal_ref':proof['journal_ref'],'binding':binding,
                                'response_ref':response_ref,'validation_error':error.code,'observed_at':now(),
                                'operation_refunded':False,'inference_replayed':False,'tools_executed':False})
    record={'role':proof['request'].role,'status':'REJECTED_RESULT','category':error.code,'rejection_ref':rejected_ref,
            'input_ref':binding['admission_request_ref'],'original_input_ref':binding['original_input_ref'],
            'original_input_hash':digest(json.loads(store.read_artifact(binding['original_input_ref']))),
            'context_id':supplied['context_id'],'route_id':proof['route']['id'],'route_ref':binding['route_ref'],
            'simulated':simulated,'output':result.output,'tool_calls':[asdict(c) for c in result.tool_calls],
            'output_ref':store.artifact({'output':result.output,'tool_calls':[asdict(c) for c in result.tool_calls]}),'output_hash':digest(result.output),
            'provider_journal_ref':proof['journal_ref'],'usage':asdict(result.usage) if result.usage else None,
            'provider_observation_ref':supplied.get('provider_observation_ref'),'requested_model':proof['request'].model,
            'requested_effort':proof['configuration']['reasoning_effort'],
            'operation_refunded':False,'tools_executed':False,'inference_replayed':False}
    with store.transaction() as db:
        task=db.execute('SELECT * FROM tasks WHERE id=?',(task_id,)).fetchone();body=json.loads(task['body'])
        lease=db.execute('SELECT * FROM leases WHERE task_id=?',(task_id,)).fetchone()
        require(task['epoch']==binding['epoch'] and lease and lease['owner']==owner and lease['fence']==fence and lease['expires']>time.time() and
                body['plan_hash']==binding['plan_hash'] and body['authorization_ref']==binding['authorization_ref'],
                'STALE_OWNER','Cannot settle a response after ownership/authority changed')
        db.execute("UPDATE invocations SET state='complete',result=? WHERE key=? AND task_id=? AND state!='complete'",(canonical(record),key,task_id))
        require(db.execute('SELECT changes()').fetchone()[0]==1,'STATE_RACE','Invocation changed while recording rejected result')
        db.execute("UPDATE budget_reservations SET status='settled' WHERE operation_key=?",(key,))
        if elapsed_seconds is not None:
            body['active_seconds_consumed'] = float(body.get('active_seconds_consumed', 0.0) + elapsed_seconds)
        if 'active_reservations' in body and key in body['active_reservations']:
            del body['active_reservations'][key]
        pending=db.execute("SELECT 1 FROM invocations WHERE task_id=? AND state!='complete'",(task_id,)).fetchone()
        status='UNCERTAIN' if pending else 'CANCELLED' if body.get('cancel_requested') else 'PAUSED' if body.get('suspension') else 'CHECKPOINTED'
        db.execute('UPDATE tasks SET body=?,status=?,revision=revision+1 WHERE id=?',(canonical(body),status,task_id))
        store.event(db,task_id,'provider_result_rejected',operation_key=key,rejection_ref=rejected_ref,journal_ref=proof['journal_ref'],
                    validation_error=error.code,operation_refunded=False,state=status)
    if status in {'PAUSED', 'CHECKPOINTED'}:
        from .continuation import checkpoint
        try:
            checkpoint(store, task_id, "resume after rejected provider result")
        except Exception:
            pass
    from .usage import best_effort
    best_effort(store,task_id,key,configuration_ref=binding['configuration_ref'],source_event='rejected_result',disposition='rejected_completed_output',usage=result.usage,raw_usage_ref=response_ref,requested_model=proof['request'].model)
    return record
