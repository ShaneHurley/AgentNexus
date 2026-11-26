"""Actual multi-turn read/patch loop with runtime provenance; offline evidence only."""
import copy
import json
import os

import pytest
from mark2.dispatch import invoke_role
from mark2.errors import Mark2Error
from mark2.execution import run_worker
from mark2.handoff import validate_saved
from mark2.orchestration import build_packet, ready_work, run_serial
from mark2.providers.base import InvocationResult, ToolCall
from mark2.state import Store
from mark2.util import digest
from .conftest import alignment, run_check, write_new
from .test_dispatch import Observer, route
from .test_verification_handoff import setup_handoff, counts


def judgment(request, status='READY_FOR_VERIFICATION'):
    packet=request.input_packet['input']['packet']
    return {'schema':'implementation-judgment/v1','status':status,'changed_paths':packet['ownership'],
            'criterion_results':[{'id':c['id'],'status':'pending_verification' if status=='READY_FOR_VERIFICATION' else 'blocked'} for c in packet['acceptance_criteria']],
            'unresolved_issues':[] if status=='READY_FOR_VERIFICATION' else ['Implementation is unfinished'],
            'next_action':'Coordinator owns the assigned checks'}


class MultiTurn(Observer):
    def __init__(self, terminal=None):
        super().__init__(None);self.terminal=terminal;self.snapshots=[]
    def invoke(self,request):
        self.calls+=1;self.snapshots.append(request.input_packet['snapshot'])
        assert request.output_schema['properties']['schema']['const']==request.input_packet['input']['packet']['return_schema']
        assert {x['name'] for x in request.tools}=={'filesystem.read','patch.apply'}
        n=len(request.tool_results)
        if n==0:return InvocationResult(tool_calls=[ToolCall('filesystem.read',{'path':'value.txt'},'read')])
        if n==1:return InvocationResult(tool_calls=[ToolCall('patch.apply',{'path':'value.txt','before_hash':digest(b'old\n'),'content':'intermediate\n'},'first-write')])
        if n==2:return InvocationResult(tool_calls=[ToolCall('patch.apply',{'path':'value.txt','before_hash':digest(b'intermediate\n'),'content':'new\n'},'second-write')])
        return InvocationResult(output=self.terminal(request) if self.terminal else judgment(request))


def test_multiple_writes_bind_actual_current_invocation_then_verify_without_another_call(project):
    store,_,started,_=setup_handoff(project);provider=MultiTurn();routes=[route('implementer')]
    result=run_serial(store,started['task_id'],routes,provider_factory=lambda _:provider,operation_key='multiple',max_turns=4,max_attempts=1)
    assert result['stage']=='AWAITING_ALIGNMENT' and provider.calls==4
    assert len(set(provider.snapshots))==3 and provider.snapshots[0]!=provider.snapshots[-1]
    with store.connect() as db:
        record=json.loads(db.execute("SELECT result FROM invocations WHERE key LIKE 'provider:%' ORDER BY rowid DESC LIMIT 1").fetchone()[0])
    value, raw=validate_saved(store,started['task_id'],record['handoff_ref'])
    assert value['schema']=='bound-submission/v1' and value['snapshot']==provider.snapshots[-1]
    assert set(raw)=={'schema','status','changed_paths','criterion_results','unresolved_issues','next_action'}
    assert json.loads(store.read_artifact(value['response_ref']))['output']==raw==record['output']
    assert value['output_ref']!=value['response_ref'] and value['admission_request_ref']==record['input_ref']
    assert len(value['write_receipts'])==1 and len(value['receipt_chain_refs'])==3
    assert ready_work(store,started['task_id'])['completed_items']==['W-1']
    before=counts(store)
    accepted=run_serial(Store(project),started['task_id'],routes,provider_factory=lambda _:pytest.fail('no implementer retry'),operation_key='multiple',max_turns=4,max_attempts=1,alignment=alignment(started,result['checks']['C-01']['receipt']))
    assert accepted['status']=='SIMULATED' and counts(store)==before


@pytest.mark.parametrize('status',['PARTIAL','BLOCKED'])
def test_genuine_unfinished_implementation_stays_stopped(project,status):
    store,_,started,_=setup_handoff(project);provider=MultiTurn(lambda r:judgment(r,status))
    result=run_serial(store,started['task_id'],[route('implementer')],provider_factory=lambda _:provider,operation_key='partial',max_turns=4,max_attempts=1)
    assert result['stage']=='PARTIAL' and provider.calls==4
    assert ready_work(store,started['task_id'])['completed_items']==[]
    assert ready_work(store,started['task_id'])['checks']['C-01']['status']=='missing'


@pytest.mark.parametrize('tamper',['source','admission','authority','cancel','revision','lease','receipt','missing_receipt','issues'])
def test_actual_terminal_loop_rejects_drift_or_invalid_evidence(project,monkeypatch,tamper):
    store,runtime,started,_=setup_handoff(project)
    def terminal(request):
        if tamper=='source':(project/'value.txt').write_text('external drift\n')
        if tamper=='admission':request.input_packet['snapshot']='sha256:'+'a'*64
        if tamper=='cancel':runtime.cancel(started['task_id'])
        if tamper in {'authority','revision','lease','receipt','missing_receipt'}:
            with store.transaction() as db:
                if tamper=='authority':
                    row=db.execute('SELECT body FROM tasks WHERE id=?',(started['task_id'],)).fetchone();body=json.loads(row[0]);body['authorization_ref']='foreign-authority'
                    db.execute('UPDATE tasks SET body=? WHERE id=?',(json.dumps(body),started['task_id']))
                if tamper=='revision':db.execute('UPDATE tasks SET revision=revision+1 WHERE id=?',(started['task_id'],))
                if tamper=='lease':db.execute("UPDATE leases SET expires=0 WHERE task_id='__workspace__'")
                if tamper=='receipt':
                    db.execute('DROP TRIGGER immutable_receipts_update');row=db.execute("SELECT hash,body FROM tool_receipts WHERE json_extract(body,'$.tool')='patch.apply' ORDER BY rowid DESC LIMIT 1").fetchone();value=json.loads(row['body']);value['work_item_id']='foreign-item';db.execute('UPDATE tool_receipts SET body=? WHERE hash=?',(json.dumps(value),row['hash']))
                if tamper=='missing_receipt':
                    db.execute('DROP TRIGGER immutable_receipts_delete');db.execute("DELETE FROM tool_receipts WHERE json_extract(body,'$.tool')='patch.apply'")
        value=judgment(request)
        if tamper=='issues':value['unresolved_issues']=['Unresolved design']
        return value
    provider=MultiTurn(terminal)
    with pytest.raises(Mark2Error):run_serial(store,started['task_id'],[route('implementer')],provider_factory=lambda _:provider,operation_key='bad',max_turns=4,max_attempts=1)
    assert provider.calls==4
    with store.connect() as db:
        assert db.execute("SELECT count(*) FROM work_items WHERE status='COMPLETE'").fetchone()[0]==0
        assert db.execute("SELECT count(*) FROM tool_receipts WHERE json_extract(body,'$.tool')='tests.run'").fetchone()[0]==0
        assert db.execute("SELECT status FROM budget_reservations WHERE operation_key LIKE 'provider:%' ORDER BY rowid DESC LIMIT 1").fetchone()[0]=='uncertain'


def test_missing_writes_cannot_become_a_submission(project):
    store,_,started,_=setup_handoff(project);selected=route('implementer');packet=build_packet(store,started['task_id'],'W-1',[selected])['packet']
    with pytest.raises(Mark2Error) as caught:invoke_role(store,started['task_id'],'implementer',packet,[selected],provider=Observer(judgment),route_id=selected['id'],operation_key='missing')
    assert caught.value.code=='SUBMISSION_WRITES'


@pytest.mark.parametrize('entry',['manual','worker_restart','coordinator_commit_gap'])
def test_restart_or_manual_adoption_uses_exact_durable_submission(project,monkeypatch,entry):
    import mark2.orchestration as coordinator
    store,_,started,_=setup_handoff(project);selected=route('implementer');provider=MultiTurn();packet=build_packet(store,started['task_id'],'W-1',[selected])['packet']
    if entry=='coordinator_commit_gap':
        original=coordinator._save_flow
        def crash(store,key,value):
            if any(v['status']=='READY_FOR_VERIFICATION' for v in value['items'].values()):raise RuntimeError('after actual invocation commit')
            return original(store,key,value)
        monkeypatch.setattr(coordinator,'_save_flow',crash)
        with pytest.raises(RuntimeError):run_serial(store,started['task_id'],[selected],provider_factory=lambda _:provider,operation_key='gap',max_turns=4,max_attempts=1)
        monkeypatch.setattr(coordinator,'_save_flow',original)
    else:
        result=run_worker(store,packet,[selected],provider=provider,route_id=selected['id'],operation_key='manual',max_turns=4)
        assert result['handoff_ref']
        if entry=='worker_restart':
            before=counts(store)
            replayed=run_worker(Store(project),packet,[selected],provider=Observer(lambda _:pytest.fail('no provider replay')),route_id=selected['id'],operation_key='manual',max_turns=4)
            assert replayed['handoff_ref']==result['handoff_ref'] and counts(store)==before
    before=counts(store)
    result=run_serial(Store(project),started['task_id'],[selected],provider_factory=lambda _:pytest.fail('no inference for coordinator adoption'),operation_key='fresh-coordinator',max_turns=4,max_attempts=1)
    assert result['stage']=='AWAITING_ALIGNMENT' and provider.calls==4 and counts(store)==(before[0],before[1]+1)


@pytest.mark.parametrize('kind',['import','snapshot','later_partial','later_recovered'])
def test_only_exact_current_completed_submission_can_be_adopted(project,kind):
    store,_,started,_=setup_handoff(project);selected=route('implementer');provider=MultiTurn();packet=build_packet(store,started['task_id'],'W-1',[selected])['packet']
    result=run_worker(store,packet,[selected],provider=provider,route_id=selected['id'],operation_key='save',max_turns=4);ref=result['handoff_ref']
    if kind=='import':
        bound=json.loads(store.read_artifact(ref));bound['context_id']='imported-context';ref=store.artifact(bound)
    if kind=='snapshot':write_new(store,started,content='other\n',key='later-write')
    if kind=='later_partial':
        newer=build_packet(store,started['task_id'],'W-1',[selected])['packet']
        invoke_role(store,started['task_id'],'implementer',newer,[selected],provider=Observer(lambda r:judgment(r,'PARTIAL')),route_id=selected['id'],operation_key='later-partial')
    if kind=='later_recovered':
        with store.transaction() as db:
            row=db.execute("SELECT key,result FROM invocations WHERE key LIKE 'provider:%' ORDER BY rowid DESC LIMIT 1").fetchone();record=json.loads(row['result']);record['status']='RECOVERED_RESPONSE_ONLY';db.execute('UPDATE invocations SET result=? WHERE key=?',(json.dumps(record),row['key']))
    with pytest.raises(Mark2Error):validate_saved(store,started['task_id'],ref)
    assert provider.calls==4


def test_legacy_earlier_base_response_stays_rejected_and_never_enters_new_path(project):
    from .test_verification_handoff import handoff_output
    store,_,started,_=setup_handoff(project);selected=route('implementer');packet=build_packet(store,started['task_id'],'W-1',[selected])['packet'];packet.update(schema='worker-task/v4',return_schema='worker-result/v2')
    base=packet['workspace']['baseline_hash']
    def stale(request):
        value=handoff_output(request);value['base_snapshot']=base;return value
    provider=MultiTurn(stale)
    with pytest.raises(Mark2Error) as caught:run_worker(store,packet,[selected],provider=provider,route_id=selected['id'],operation_key='legacy',max_turns=4)
    assert caught.value.code=='WORKER_HANDOFF_SNAPSHOT'
    with store.connect() as db:assert not db.execute("SELECT 1 FROM events WHERE json_extract(body,'$.event')='implementation_submitted'").fetchone()


@pytest.mark.skipif(not os.environ.get('MARK2_DOCKER_IMAGE'),reason='existing pinned Docker image required')
def test_new_judgment_real_docker_then_independent_review_and_separate_alignment(tmp_path,monkeypatch):
    from .test_candidates import candidate_task
    from .test_provider_lifecycle import ObservedFixtureProvider
    from mark2.candidates import authorize, report
    store,runtime,started,plan,proposal=candidate_task(tmp_path,monkeypatch);plan['tasks'][0]['checks']=['C-01'];proposal['plan_hash']=runtime.submit_plan(plan)['plan_hash'];authorize(store,started['task_id'],proposal,source='human:offline new provenance');runtime.authorize(started['task_id'],proposal['plan_hash'],source='human:offline plan',execution_mode='docker')
    class Fixture(ObservedFixtureProvider):
        def __init__(self,config,started):super().__init__(config,started);self.snapshots=[];self.terminal=None
        def invoke(self,request):
            if request.role!='code_reviewer':return MultiTurn.invoke(self,request)
            self.calls+=1;packet=request.input_packet['input'];assert ready_work(store,started['task_id'])['completed_items']==['W-1']
            return InvocationResult(output={'schema':'review-judgment/v1','verdict':'APPROVE','findings':[],'evidence_refs':[packet['diff_ref']]})
    providers={r['id']:Fixture(proposal['provider_configs'][r['id']],started) for r in proposal['routes']}
    for r in proposal['routes']:providers[r['id']].reasoning_effort=r['efforts'][0]
    args=dict(provider_factory=lambda r:providers[r['id']],operation_key='new-docker',max_turns=4,max_attempts=1)
    result=run_serial(store,started['task_id'],proposal['routes'],**args)
    assert result['stage']=='AWAITING_ALIGNMENT' and providers['low'].calls==4 and providers['medium'].calls==1
    assert not report(store,started['task_id'])['accepted_fixture']
    accepted=run_serial(Store(store.root),started['task_id'],proposal['routes'],alignment=alignment(started,result['checks']['C-01']['receipt']),**args)
    assert accepted['status']=='ACCEPTED' and accepted['candidate_execution_verified']
    evidence=report(store,started['task_id']);assert evidence['accepted_fixture'] and not evidence['production_eligible']
    assert {r['role'] for r in evidence['tested_coverage']}=={'implementer','code_reviewer'}
    assert evidence['verification_handoffs'][0]['verified_work_item_complete']


@pytest.mark.parametrize('field',['task_id','plan_hash','result_snapshot','tool_receipts'])
def test_judgment_rejects_model_authored_provenance(project,field):
    store,_,started,_=setup_handoff(project);selected=route('implementer');write_new(store,started)
    packet=build_packet(store,started['task_id'],'W-1',[selected])['packet']
    def invalid(request):
        value=judgment(request);value[field]=[] if field=='tool_receipts' else 'invented';return value
    with pytest.raises(Mark2Error) as caught:invoke_role(store,started['task_id'],'implementer',packet,[selected],provider=Observer(invalid),route_id=selected['id'],operation_key='echo')
    assert caught.value.code=='CONTRACT_INVALID'


@pytest.mark.parametrize('change',['external','gateway','later_partial'])
def test_actual_cached_worker_restart_revalidates_submission_without_inference(project,change):
    store,_,started,_=setup_handoff(project);selected=route('implementer');packet=build_packet(store,started['task_id'],'W-1',[selected])['packet'];provider=MultiTurn()
    run_worker(store,packet,[selected],provider=provider,route_id=selected['id'],operation_key='cached-worker',max_turns=4)
    if change=='external':(project/'value.txt').write_text('external drift\n')
    elif change=='gateway':write_new(store,started,content='later\n',key='post-submission-write')
    else:
        current=build_packet(store,started['task_id'],'W-1',[selected])['packet']
        invoke_role(store,started['task_id'],'implementer',current,[selected],provider=Observer(lambda r:judgment(r,'PARTIAL')),route_id=selected['id'],operation_key='later-terminal')
    before=counts(store)
    with pytest.raises(Mark2Error):run_worker(Store(project),packet,[selected],provider=Observer(lambda _:pytest.fail('never replay inference')),route_id=selected['id'],operation_key='cached-worker',max_turns=4)
    assert provider.calls==4 and counts(store)==before


@pytest.mark.parametrize('stop',['checkpoint','expired','paused'])
def test_submission_cannot_complete_stopped_or_expired_work_but_can_be_audited(project,stop):
    from mark2.continuation import checkpoint
    from mark2.submission import verify
    store,runtime,started,_=setup_handoff(project);selected=route('implementer');packet=build_packet(store,started['task_id'],'W-1',[selected])['packet']
    result=run_worker(store,packet,[selected],provider=MultiTurn(),route_id=selected['id'],operation_key='eligibility',max_turns=4)
    run_check(store,started)
    if stop=='checkpoint':checkpoint(store,started['task_id'],'Stop before completion; no implicit resume')
    else:
        with store.transaction() as db:
            if stop=='expired':db.execute('UPDATE tasks SET deadline=0 WHERE id=?',(started['task_id'],))
            else:db.execute("UPDATE tasks SET status='PAUSED',revision=revision+1 WHERE id=?",(started['task_id'],))
    before=counts(store)
    with pytest.raises(Mark2Error) as caught:runtime.complete_item(started['task_id'],'W-1')
    assert caught.value.code=='TASK_INELIGIBLE' and counts(store)==before
    # Read-only historical reporting is explicitly separate from execution admission.
    bound,_=verify(store,started['task_id'],result['handoff_ref'],allow_expired=True)
    assert bound['snapshot']==provider_snapshot(store,started)


def provider_snapshot(store,started):
    from mark2.inputs import snapshot_hash
    body=json.loads(store.task(started['task_id'])['body'])
    return snapshot_hash(store,body,body['current_inventory'])


def test_cached_result_cannot_copy_another_completed_invocations_bound_submission(project):
    store,_,started,_=setup_handoff(project);selected=route('implementer');packet=build_packet(store,started['task_id'],'W-1',[selected])['packet']
    run_worker(store,packet,[selected],provider=MultiTurn(),route_id=selected['id'],operation_key='cache-origin',max_turns=4)
    current=build_packet(store,started['task_id'],'W-1',[selected])['packet']
    other=invoke_role(store,started['task_id'],'implementer',current,[selected],provider=Observer(judgment),route_id=selected['id'],operation_key='other-completion')
    key='provider:cache-origin:turn3'
    with store.transaction() as db:
        row=db.execute('SELECT result FROM invocations WHERE key=?',(key,)).fetchone();record=json.loads(row['result']);record['handoff_ref']=other['record']['handoff_ref']
        db.execute('UPDATE invocations SET result=? WHERE key=?',(json.dumps(record),key))
    original=json.loads(store.read_artifact(record['original_input_ref']));before=counts(store)
    with pytest.raises(Mark2Error) as caught:invoke_role(store,started['task_id'],'implementer',original['packet'],[selected],provider=Observer(lambda _:pytest.fail('no inference')),route_id=selected['id'],operation_key='cache-origin:turn3',tool_results=original['tool_results'])
    assert caught.value.code=='SUBMISSION_BINDING' and counts(store)==before


def test_pending_submission_cannot_downgrade_to_legacy_partial_for_manual_completion(project):
    from .test_verification_handoff import handoff_output
    store,runtime,started,_=setup_handoff(project);selected=route('implementer');packet=build_packet(store,started['task_id'],'W-1',[selected])['packet']
    run_worker(store,packet,[selected],provider=MultiTurn(),route_id=selected['id'],operation_key='pending-new',max_turns=4)
    legacy=build_packet(store,started['task_id'],'W-1',[selected])['packet'];legacy.update(schema='worker-task/v2',return_schema='worker-result/v1');legacy.pop('input_manifest_ref');legacy.pop('input_snapshot_ref')
    def partial(request):
        value=handoff_output(request,'PARTIAL');value['schema']='worker-result/v1'
        for key in ('project_id','run_id','work_item_id','plan_hash','authorization_ref'):value.pop(key)
        return value
    invoke_role(store,started['task_id'],'implementer',legacy,[selected],provider=Observer(partial),route_id=selected['id'],operation_key='legacy-partial')
    run_check(store,started)
    with pytest.raises(Mark2Error) as caught:runtime.complete_item(started['task_id'],'W-1')
    assert caught.value.code=='WORKER_HANDOFF_REQUIRED'
    assert ready_work(store,started['task_id'])['completed_items']==[]
