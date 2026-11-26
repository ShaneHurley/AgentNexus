"""Offline fake subprocess judgments. Nothing here qualifies a live provider."""
import json
import os
import sqlite3
from pathlib import Path
import pytest
from .conftest import authorized,write_new,run_check,alignment
from .test_dispatch import route
from .test_codex_transport import pinned
from .test_provider_lifecycle import observation
from mark2.acceptance import accept
from mark2.dispatch import invoke_role
from mark2.errors import Mark2Error
from mark2.provider_journal import evidence,InvocationJournal
from mark2.providers.base import ProviderError
from mark2.review import verify_bound_review
from mark2.tools import Gateway
from mark2.util import digest

VERSION='codex-cli 0.164.0-alpha.11.1'


@pytest.fixture(autouse=True)
def isolate_dispatch_lock(tmp_path,monkeypatch):
    monkeypatch.setattr('mark2.providers.codex_subscription._dispatch_state_directory',lambda:tmp_path/'dispatch-state')


def fake_reviewer(tmp_path,mode='good',effort='high'):
    marker=tmp_path/'review-processes.txt'
    program='''import sys,json,time
if sys.argv[1:]==['--version']:print(VERSION)
elif sys.argv[1:]==['login','status']:print('Logged in using ChatGPT')
else:
    with open(MARKER,'a') as f:f.write('inference\\n')
    payload=json.loads(sys.stdin.read());ctx=payload['input_packet'];packet=ctx['input']
    def emit(value):print(json.dumps(value),flush=True)
    emit({'type':'thread.started','thread_id':'offline-review-thread'})
    if MODE=='partial':time.sleep(10)
    output={'schema':'review-judgment/v1','verdict':'APPROVE','findings':[],'evidence_refs':[packet['diff_ref']]}
    if ctx['output_contract']=='code-review/v2':
        output.update(schema='code-review/v2',reviewer_id='code-reviewer' if MODE=='legacy_wrong' else ctx['context_id'],author_id=ctx['author_context_id'],independent=True,plan_hash=ctx['plan_hash'],snapshot=ctx['snapshot'])
    if MODE=='unrelated':output['evidence_refs'].append('sha256:'+'f'*64)
    if MODE=='decision':output['evidence_refs'].append(packet['decision_ref'])
    if MODE=='receipt':output['evidence_refs'].append(packet['checks'][0]['receipt_ref'])
    if MODE=='advertised':output['evidence_refs']=packet['allowed_evidence_refs']
    if MODE=='identity_extra':output['reviewer_id']='invented'
    emit({'type':'item.completed','item':{'type':'agent_message','text':json.dumps({'version':'anx_codex_role_v2','output_json':json.dumps(output),'tool_calls':[]})}})
    emit({'type':'turn.completed','usage':{'input_tokens':4,'output_tokens':5}})
    if MODE=='hang':time.sleep(10)
'''
    prefix='VERSION='+repr(VERSION)+'\nMODE='+repr(mode)+'\nMARKER='+repr(str(marker))+'\n'
    provider=pinned(tmp_path,prefix+program);provider.expected_version=VERSION;provider.reasoning_effort=effort;provider.timeout=5.0
    provider.observe=lambda project_id,selected,refresh=False:observation(project_id,provider.configuration(),selected)
    return provider,marker


def reviewer_fixture(project,tmp_path,mode='good'):
    provider,marker=fake_reviewer(tmp_path,mode)
    store,runtime,started,_=authorized(project,risk='high')
    write_new(store,started);checked=run_check(store,started);runtime.complete_item(started['task_id'],'W-1')
    selected=route('code_reviewer','high','high');selected.update(provider='codex_cli',model=provider.model,quota_bucket_ids=['codex'])
    return store,runtime,started,checked,selected,provider,marker


def invoke(values,key='review',legacy=False,context_id=None):
    store,_,started,_,selected,provider,_=values
    return invoke_role(store,started['task_id'],'code_reviewer',{'review_contract':'code-review/v2'} if legacy else {},[selected],provider=provider,route_id=selected['id'],operation_key=key,context_id=context_id)


def invocation(values,key='review'):
    with values[0].connect() as db:return dict(db.execute('SELECT * FROM invocations WHERE key=?',('provider:'+key,)).fetchone())


def test_judgment_has_no_model_identity_and_bound_review_needs_alignment(project,tmp_path):
    values=reviewer_fixture(project,tmp_path);store,_,started,check,_,_,marker=values
    result=invoke(values);raw=result['output'];bound=result['bound_review'];record=result['record']
    assert set(raw)=={'schema','verdict','findings','evidence_refs'} and raw['schema']=='review-judgment/v1'
    assert bound['schema']=='bound-review/v1' and bound['judgment_ref']!=bound['response_ref']
    assert json.loads(store.read_artifact(record['judgment_ref']))==raw
    assert verify_bound_review(store,started['task_id'],bound)==raw
    with pytest.raises(Mark2Error) as error:accept(store,started['task_id'],review=bound)
    assert error.value.code=='ALIGNMENT_REQUIRED'
    accepted=accept(store,started['task_id'],review=bound,alignment=alignment(store,started,check['receipt']))
    assert accepted['status']=='ACCEPTED' and accepted['bound_review_ref']==record['bound_review_ref']
    assert marker.read_text().splitlines()==['inference']
    assert invoke(values)['already_complete'] and marker.read_text().splitlines()==['inference']


@pytest.mark.parametrize('mode,legacy',[('legacy_wrong',True),('unrelated',False)])
def test_proven_invalid_completion_is_rejected_consumed_and_never_replayed(project,tmp_path,mode,legacy):
    values=reviewer_fixture(project,tmp_path,mode);store,_,started,_,_,_,marker=values;remaining=store.task(started['task_id'])['remaining']
    with pytest.raises(Mark2Error) as error:invoke(values,legacy=legacy)
    assert error.value.code=='REVIEW_PROVENANCE' and error.value.rejected_result
    row=invocation(values);record=json.loads(row['result'])
    assert row['state']=='complete' and record['status']=='REJECTED_RESULT' and record['output']['verdict']=='APPROVE'
    assert not record.get('bound_review_ref') and not record['operation_refunded'] and not record['tools_executed']
    assert store.task(started['task_id'])['remaining']==remaining-1 and store.task(started['task_id'])['status']=='CHECKPOINTED'
    summary=evidence(store,started['task_id'],'provider:review')
    assert summary['result_status']=='REJECTED_RESULT' and summary['operation_state']=='complete' and summary['reservation_status']=='settled' and summary['rejection_ref']
    assert error.value.evidence_refs

    with store.connect() as db:
        reservation=db.execute('SELECT status,amount FROM budget_reservations WHERE operation_key=?',('provider:review',)).fetchone()
        assert reservation['status']=='settled' and reservation['amount']==1
    with pytest.raises(Mark2Error) as replay:invoke(values,legacy=legacy)
    assert replay.value.code=='PROVIDER_RESULT_REJECTED' and marker.read_text().splitlines()==['inference']


@pytest.mark.parametrize('mode',['partial','identity_extra','hang'])
def test_incomplete_or_unretained_completion_stays_uncertain(project,tmp_path,mode):
    values=reviewer_fixture(project,tmp_path,mode)
    with pytest.raises(ProviderError):invoke(values)
    row=invocation(values);assert row['state']=='uncertain' and json.loads(row['result'])['status']=='OUTCOME_UNKNOWN'
    with values[0].connect() as db:assert db.execute('SELECT status FROM budget_reservations WHERE operation_key=?',('provider:review',)).fetchone()[0]=='uncertain'
    assert values[0].task(values[2]['task_id'])['status']=='UNCERTAIN'


def test_returned_response_must_match_durable_completion(project,tmp_path):
    values=reviewer_fixture(project,tmp_path);provider=values[5];actual=provider.invoke
    def mutated(request):
        result=actual(request);result.output['evidence_refs'].append('sha256:'+'f'*64);return result
    provider.invoke=mutated
    with pytest.raises(Mark2Error):invoke(values)
    assert invocation(values)['state']=='uncertain'


@pytest.mark.parametrize('failure',['journal_close','rejected_artifact','rejected_event','rejected_sqlite'])
def test_evidence_persistence_failure_never_settles_rejection(project,tmp_path,monkeypatch,failure):
    values=reviewer_fixture(project,tmp_path,'unrelated');store=values[0];artifact=store.artifact;event=store.event
    def fail_artifact(value):
        if isinstance(value,dict) and (failure=='journal_close' and value.get('schema')=='provider-journal/v1' and value['closed'] or failure=='rejected_artifact' and value.get('status')=='REJECTED_RESULT' and 'binding' in value):raise OSError('offline evidence storage failure')
        return artifact(value)
    def fail_event(db,task,name,**kwargs):
        if failure=='rejected_event' and name=='provider_result_rejected':raise OSError('offline event persistence failure')
        if failure=='rejected_sqlite' and name=='provider_result_rejected':raise sqlite3.OperationalError('offline database write failure')
        return event(db,task,name,**kwargs)
    monkeypatch.setattr(store,'artifact',fail_artifact);monkeypatch.setattr(store,'event',fail_event)
    with pytest.raises((Mark2Error,ProviderError)):invoke(values)
    row=invocation(values);record=json.loads(row['result'])
    assert row['state']=='uncertain' and record['evidence_persistence_error']
    with store.connect() as db:assert db.execute('SELECT status FROM budget_reservations WHERE operation_key=?',('provider:review',)).fetchone()[0]=='uncertain'


@pytest.mark.parametrize('change',['snapshot','packet','operation','judgment','epoch'])
def test_altered_or_imported_bound_artifact_is_insufficient(project,tmp_path,change):
    values=reviewer_fixture(project,tmp_path);result=invoke(values);bound=dict(result['bound_review']);store=values[0]
    if change=='snapshot':bound['snapshot']='sha256:'+'f'*64
    elif change=='packet':bound['review_packet_ref']=store.artifact({'actual_diff':'forged harmless source'})
    elif change=='operation':bound['operation_key']='provider:imported-approval'
    elif change=='judgment':bound['judgment_ref']=store.artifact({'schema':'review-judgment/v1','verdict':'APPROVE','findings':[],'evidence_refs':[]})
    else:bound['cancellation_epoch']+=1
    with pytest.raises(Mark2Error):verify_bound_review(store,values[2]['task_id'],bound)


def test_self_review_is_rejected_before_inference(project,tmp_path):
    values=reviewer_fixture(project,tmp_path);store=values[0];task=values[2]['task_id']
    with store.transaction() as db:
        row=db.execute('SELECT body FROM tasks WHERE id=?',(task,)).fetchone();body=json.loads(row[0]);body.update(author_context_id='author-context',author_context_ids=['author-context']);db.execute('UPDATE tasks SET body=? WHERE id=?',(json.dumps(body),task))
    with pytest.raises(Mark2Error) as error:invoke(values,context_id='author-context')
    assert error.value.code=='REVIEW_PROVENANCE' and not values[-1].exists()


def test_gateway_source_change_invalidates_review(project,tmp_path):
    values=reviewer_fixture(project,tmp_path);bound=invoke(values)['bound_review'];store=values[0];task=values[2]['task_id']
    Gateway(store,task).perform('later-source','implementer','W-1','patch.apply',{'path':'value.txt','before_hash':digest(b'new\n'),'content':'different\n'})
    with pytest.raises(Mark2Error):verify_bound_review(store,task,bound)


def test_invocation_row_epoch_drift_is_rejected(project,tmp_path):
    values=reviewer_fixture(project,tmp_path);bound=invoke(values)['bound_review'];store=values[0]
    with store.transaction() as db:db.execute("UPDATE invocations SET epoch=epoch+1 WHERE key='provider:review'")
    with pytest.raises(Mark2Error):verify_bound_review(store,values[2]['task_id'],bound)


def test_legacy_review_stays_strict_and_raw_output_is_preserved(project,tmp_path):
    values=reviewer_fixture(project,tmp_path);result=invoke(values,legacy=True)
    assert result['output']['schema']=='code-review/v2'
    assert result['output']['reviewer_id']==result['record']['context_id']
    assert result['bound_review']['judgment_contract']=='code-review/v2'
    assert verify_bound_review(values[0],values[2]['task_id'],result['bound_review'])==result['output']


def test_judgment_recovery_is_quarantined_and_never_bound(project,tmp_path):
    from mark2.recovery import reconcile_provider
    values=reviewer_fixture(project,tmp_path,'hang')
    with pytest.raises(ProviderError):invoke(values)
    before=values[-1].read_text()
    recovered=reconcile_provider(values[0],values[2]['task_id'],'provider:review',source='human:offline explicit fixture proof')
    assert recovered['status']=='RECOVERED_RESPONSE_ONLY' and not recovered['tools_executed'] and not recovered.get('bound_review_ref')
    response=json.loads(values[0].read_artifact(recovered['recovered_response_ref']))
    assert response['output']['schema']=='review-judgment/v1' and values[-1].read_text()==before
    with pytest.raises(Mark2Error) as error:invoke(values)
    assert error.value.code=='PROVIDER_RESULT_QUARANTINED'


def test_missing_journal_keeps_invalid_response_uncertain(project,tmp_path):
    values=reviewer_fixture(project,tmp_path,'unrelated');values[5].journal_supported=False
    with pytest.raises(Mark2Error):invoke(values)
    assert invocation(values)['state']=='uncertain'


@pytest.mark.parametrize('field',['task_id','operation_key','request_hash','installation_ref','configuration_ref','epoch'])
def test_invalid_completion_proof_binding_does_not_settle(project,tmp_path,monkeypatch,field):
    values=reviewer_fixture(project,tmp_path,'unrelated');actual=values[5].invoke
    def altered_journal(request):
        result=actual(request);journal=request.evidence_journal
        journal.data['binding']={**journal.data['binding'],field:99 if field=='epoch' else 'sha256:'+'0'*64}
        journal.checkpoint();return result
    monkeypatch.setattr(values[5],'invoke',altered_journal)
    with pytest.raises(Mark2Error):invoke(values)
    assert invocation(values)['state']=='uncertain'


@pytest.mark.docker
def test_rejected_approve_cannot_establish_candidate_coverage(tmp_path,monkeypatch):
    from .test_candidates import candidate_task
    from mark2.candidates import authorize,report
    store,runtime,started,plan,proposal=candidate_task(tmp_path,monkeypatch)
    provider,marker=fake_reviewer(tmp_path,'unrelated',effort='medium')
    for selected in proposal['routes']:
        selected['model']=provider.model
        proposal['provider_configs'][selected['id']]={**provider.configuration(),'reasoning_effort':selected['efforts'][0]}
    authorize(store,started['task_id'],proposal,source='human:offline rejected-judgment fixture')
    runtime.authorize(started['task_id'],proposal['plan_hash'],source='human:offline exact plan',execution_mode='docker')
    write_new(store,started);run_check(store,started);runtime.complete_item(started['task_id'],'W-1')
    with pytest.raises(Mark2Error) as error:
        invoke_role(store,started['task_id'],'code_reviewer',{},proposal['routes'],provider=provider,route_id='medium',operation_key='candidate-invalid-review')
    assert error.value.rejected_result
    recorded=report(store,started['task_id'])
    assert recorded['tested_coverage']==[] and not recorded['accepted_fixture'] and not recorded['production_eligible']
    assert recorded['failed_or_unknown_attempts'][0]['status']=='REJECTED_RESULT'
    with pytest.raises(Mark2Error):report(store,started['task_id'],source='human:must reject offline qualification export')
    assert marker.read_text().splitlines()==['inference']
