"""Offline handoff fixtures; synthetic output is never live qualification."""
import json
import os
import pytest
from .conftest import prepared, authorized, alignment
from .test_dispatch import Observer, route, worker_packet
from .test_orchestration import Writer
from .test_candidates import candidate_task
from .test_provider_lifecycle import ObservedFixtureProvider
from mark2.errors import Mark2Error
from mark2.orchestration import build_packet, ready_work, run_serial
from mark2.providers.base import InvocationResult, ToolCall
from mark2.state import Store
from mark2.util import digest


@pytest.fixture(autouse=True)
def explicit_legacy_v4_assignments(monkeypatch):
    """This module retains the original v2 matrix under explicit legacy cards."""
    import mark2.orchestration as coordinator
    original = coordinator.build_packet
    def legacy(*args, **kwargs):
        built = original(*args, **kwargs)
        packet = built['packet']
        if packet['schema'] == 'worker-task/v5':
            packet = {**packet, 'schema':'worker-task/v4', 'return_schema':'worker-result/v2'}
            built = {**built, 'packet':packet, 'packet_ref':args[0].artifact(packet)}
        return built
    monkeypatch.setattr(coordinator,'build_packet',legacy)
    monkeypatch.setattr(__import__(__name__,fromlist=['build_packet']),'build_packet',legacy)


def handoff_output(request, status='READY_FOR_VERIFICATION'):
    p=request.input_packet['input']['packet']
    return {'schema':'worker-result/v2', **{k:p[k] for k in ('project_id','task_id','run_id','work_item_id','plan_hash','authorization_ref')},
            'status':status,'base_snapshot':request.input_packet['snapshot'],'result_snapshot':request.input_packet['snapshot'],
            'changed_paths':p['ownership'],'diff_ref':None,
            'criterion_results':[{'id':c['id'],'status':'pending_verification' if status=='READY_FOR_VERIFICATION' else 'blocked','evidence_refs':[]} for c in p['acceptance_criteria']],
            'tool_receipts':[r['result']['receipt'] for r in request.tool_results],'checks':[],
            'deviations':[],'unknowns':[],'usage':{'tokens':None,'cash_usd':None},'next_action':'Coordinator runs declared checks.'}


class HandoffWriter(Observer):
    def __init__(self,status='READY_FOR_VERIFICATION',mutate=None):
        super().__init__(None);self.status=status;self.mutate=mutate
    def invoke(self,request):
        self.calls+=1
        assert {t['name'] for t in request.tools}=={'filesystem.read','patch.apply'}
        p=request.input_packet['input']['packet'];path=p['ownership'][0]
        if not request.tool_results:return InvocationResult(tool_calls=[ToolCall('filesystem.read',{'path':path},'read')])
        if len(request.tool_results)==1:return InvocationResult(tool_calls=[ToolCall('patch.apply',{'path':path,'before_hash':digest(b'old\n'),'content':'new\n'},'write')])
        output=handoff_output(request,self.status)
        if self.mutate:self.mutate(output)
        return InvocationResult(output=output)


def setup_handoff(project,*,failing=False):
    store,runtime,started,plan=prepared(project,command=['/usr/bin/false'] if failing else None)
    plan['tasks'][0]['checks']=['C-01'];pin=runtime.submit_plan(plan)['plan_hash']
    runtime.authorize(started['task_id'],pin,source='human:offline handoff fixture',execution_mode='local')
    return store,runtime,started,plan


def counts(store):
    with store.connect() as db:
        return (db.execute("SELECT count(*) FROM invocations WHERE key LIKE 'provider:%'").fetchone()[0],db.execute('SELECT count(*) FROM tool_receipts').fetchone()[0])


def test_read_patch_handoff_checks_then_separate_alignment(project):
    store,_,started,_=setup_handoff(project);provider=HandoffWriter();routes=[route('implementer')]
    built=build_packet(store,started['task_id'],'W-1',routes)['packet']
    assert built['schema']=='worker-task/v4' and built['return_schema']=='worker-result/v2'
    assert set(built['tools'])=={'filesystem.read','patch.apply'}
    result=run_serial(store,started['task_id'],routes,provider_factory=lambda _:provider,operation_key='handoff',max_turns=3,max_attempts=1)
    assert result['stage']=='AWAITING_ALIGNMENT' and result['checks']['C-01']['status']=='passed'
    assert provider.calls==3 and ready_work(store,started['task_id'])['completed_items']==['W-1']
    assert store.task(started['task_id'])['status'] not in {'ACCEPTED','SIMULATED'}
    before=counts(store)
    accepted=run_serial(Store(project),started['task_id'],routes,provider_factory=lambda _:pytest.fail('no repeat inference'),operation_key='handoff',max_turns=3,max_attempts=1,alignment=alignment(started,result['checks']['C-01']['receipt']))
    assert accepted['status']=='SIMULATED' and counts(store)==before


@pytest.mark.parametrize('after_check',[False,True])
def test_restart_after_handoff_never_repeats_inference_or_effects(project,monkeypatch,after_check):
    import mark2.orchestration as coordination
    from mark2.runtime import Runtime
    store,_,started,_=setup_handoff(project);provider=HandoffWriter();routes=[route('implementer')]
    original=Runtime.complete_item if after_check else coordination._run_checks
    def crash(*args,**kwargs):raise RuntimeError('deterministic crash after durable handoff')
    target=Runtime if after_check else coordination;name='complete_item' if after_check else '_run_checks'
    monkeypatch.setattr(target,name,crash)
    with pytest.raises(RuntimeError):run_serial(store,started['task_id'],routes,provider_factory=lambda _:provider,operation_key='crash',max_turns=3,max_attempts=1)
    assert provider.calls==3
    with store.connect() as db:
        saved=json.loads(db.execute("SELECT value FROM metadata WHERE key LIKE 'serial-run:%'").fetchone()[0])
        assert saved['items']['W-1']['status']=='READY_FOR_VERIFICATION'
        assert db.execute('SELECT status FROM work_items').fetchone()[0]=='READY_FOR_VERIFICATION'
    before=counts(store);monkeypatch.setattr(target,name,original)
    result=run_serial(Store(project),started['task_id'],routes,provider_factory=lambda _:pytest.fail('no inference on handoff resume'),operation_key='crash',max_turns=3,max_attempts=1)
    assert result['stage']=='AWAITING_ALIGNMENT' and provider.calls==3
    assert counts(store)==(before[0],before[1]+(0 if after_check else 1))


@pytest.mark.parametrize('status',['PARTIAL','BLOCKED'])
def test_real_partial_or_blocked_is_not_readiness(project,status):
    store,_,started,_=setup_handoff(project);provider=HandoffWriter(status)
    result=run_serial(store,started['task_id'],[route('implementer')],provider_factory=lambda _:provider,operation_key='partial',max_turns=3,max_attempts=1)
    assert result['stage']=='PARTIAL' and store.task(started['task_id'])['status']=='CHECKPOINTED'
    assert ready_work(store,started['task_id'])['completed_items']==[]
    assert ready_work(store,started['task_id'])['checks']['C-01']['status']=='missing'


def test_turn_exhaustion_does_not_infer_handoff_from_patch(project):
    store,_,started,_=setup_handoff(project);provider=HandoffWriter()
    result=run_serial(store,started['task_id'],[route('implementer')],provider_factory=lambda _:provider,operation_key='turn-bound',max_turns=2,max_attempts=1)
    assert result['stage']=='PARTIAL' and provider.calls==2
    assert ready_work(store,started['task_id'])['completed_items']==[]
    assert ready_work(store,started['task_id'])['checks']['C-01']['status']=='missing'


@pytest.mark.parametrize(('field','value','code'),[
    ('plan_hash','sha256:'+'a'*64,'WORKER_HANDOFF_BINDING'),
    ('work_item_id','different-item','WORKER_HANDOFF_BINDING'),
    ('result_snapshot','sha256:'+'b'*64,'WORKER_HANDOFF_SNAPSHOT'),
])
def test_handoff_rejects_wrong_binding_or_stale_snapshot(project,field,value,code):
    store,_,started,_=setup_handoff(project);provider=HandoffWriter(mutate=lambda output:output.__setitem__(field,value))
    with pytest.raises(Mark2Error) as error:run_serial(store,started['task_id'],[route('implementer')],provider_factory=lambda _:provider,operation_key='bad-binding',max_turns=3,max_attempts=1)
    assert error.value.code==code and ready_work(store,started['task_id'])['completed_items']==[]


def test_required_write_cannot_be_replaced_by_handoff_label(project):
    store,_,started,_=setup_handoff(project);provider=Observer(handoff_output)
    with pytest.raises(Mark2Error) as error:run_serial(store,started['task_id'],[route('implementer')],provider_factory=lambda _:provider,operation_key='missing-write',max_turns=1,max_attempts=1)
    assert error.value.code=='WORKER_HANDOFF_WRITES' and provider.calls==1
    assert (project/'value.txt').read_text()=='old\n'
    with store.connect() as db:assert db.execute('SELECT count(*) FROM tool_receipts').fetchone()[0]==0


def test_failed_check_retained_without_repeating_worker(project):
    from mark2.continuation import resume
    store,_,started,_=setup_handoff(project,failing=True);provider=HandoffWriter();routes=[route('implementer')]
    with pytest.raises(Mark2Error) as error:run_serial(store,started['task_id'],routes,provider_factory=lambda _:provider,operation_key='failed-check',max_turns=3,max_attempts=1)
    assert error.value.code=='CHECK_FAILED' and provider.calls==3
    assert ready_work(store,started['task_id'])['checks']['C-01']['status']=='failed'
    assert ready_work(store,started['task_id'])['completed_items']==[]
    before=counts(store);resume(store,started['task_id'],error.value.continuation['checkpoint'])
    with pytest.raises(Mark2Error) as repeated:run_serial(Store(project),started['task_id'],routes,provider_factory=lambda _:pytest.fail('no inference after failed check'),operation_key='failed-check',max_turns=3,max_attempts=1)
    assert repeated.value.code=='CHECK_FAILED' and counts(store)==before


def test_legacy_complete_contract_is_still_supported(project):
    from mark2.execution import run_worker
    store,_,started,plan=authorized(project);selected=route('implementer');provider=Writer()
    result=run_worker(store,worker_packet(store,started,plan,selected),[selected],provider=provider,route_id=selected['id'],operation_key='legacy',max_turns=2)
    assert result['worker_result']['schema']=='worker-result/v1' and result['worker_result']['status']=='COMPLETE'
    assert provider.calls==2 and ready_work(store,started['task_id'])['completed_items']==[]


@pytest.mark.skipif(not os.environ.get('MARK2_DOCKER_IMAGE'),reason='explicit existing digest-pinned Docker image required')
@pytest.mark.parametrize('failing',[False,True])
def test_offline_candidate_handoff_real_docker_review_and_alignment(tmp_path,monkeypatch,failing):
    from mark2.candidates import authorize,report
    store,runtime,started,plan,proposal=candidate_task(tmp_path,monkeypatch)
    plan['tasks'][0]['checks']=['C-01']
    if failing:plan['checks'][0]['argv']=['python','-c','raise SystemExit(7)']
    proposal['plan_hash']=runtime.submit_plan(plan)['plan_hash']
    authorize(store,started['task_id'],proposal,source='human:offline exact fixture')
    runtime.authorize(started['task_id'],proposal['plan_hash'],source='human:offline plan',execution_mode='docker')
    class Fixture(ObservedFixtureProvider):
        # Intentionally drives real-provider admission offline; never live qualification.
        def __init__(self,config,started):super().__init__(config,started);self.status='READY_FOR_VERIFICATION';self.mutate=None
        def invoke(self,request):
            if request.role!='code_reviewer':return HandoffWriter.invoke(self,request)
            self.calls+=1;current=ready_work(store,started['task_id'])
            assert current['completed_items']==['W-1'] and current['checks']['C-01']['status']=='passed'
            actual=request.input_packet['input']
            assert '-old' in actual['actual_diff'] and '+new' in actual['actual_diff']
            assert request.input_packet['context_id']!=request.input_packet['author_context_id']
            return InvocationResult(output={'schema':'review-judgment/v1',
                'verdict':'APPROVE','findings':[],'evidence_refs':[actual['diff_ref']]})
    providers={r['id']:Fixture(proposal['provider_configs'][r['id']],started) for r in proposal['routes']}
    for r in proposal['routes']:providers[r['id']].reasoning_effort=r['efforts'][0]
    arguments=dict(provider_factory=lambda r:providers[r['id']],operation_key='offline-docker-handoff',max_turns=3,max_attempts=1)
    if failing:
        with pytest.raises(Mark2Error) as error:run_serial(store,started['task_id'],proposal['routes'],**arguments)
        assert error.value.code=='CHECK_FAILED' and providers['low'].calls==3 and providers['medium'].calls==0
        evidence=report(store,started['task_id']);assert evidence['tested_coverage']==[] and not evidence['accepted_fixture']
        with pytest.raises(Mark2Error):report(store,started['task_id'],source='human:reject failed promotion')
        return
    result=run_serial(store,started['task_id'],proposal['routes'],**arguments)
    assert result['stage']=='AWAITING_ALIGNMENT' and providers['medium'].calls==1
    bound=json.loads(store.read_artifact(result['review_ref']))
    assert bound['schema']=='bound-review/v1' and bound['judgment_contract']=='review-judgment/v1'
    judgment=json.loads(store.read_artifact(bound['judgment_ref']))
    assert set(judgment)=={'schema','verdict','findings','evidence_refs'} and bound['judgment_ref']!=bound['response_ref']
    assert not report(store,started['task_id'])['accepted_fixture']
    with pytest.raises(Mark2Error):report(store,started['task_id'],source='human:handoff and review alone cannot promote')
    accepted=run_serial(Store(store.root),started['task_id'],proposal['routes'],alignment=alignment(started,result['checks']['C-01']['receipt']),**arguments)
    assert accepted['status']=='ACCEPTED' and accepted['candidate_execution_verified'] and not accepted['provider_live_certified']
    evidence=report(store,started['task_id'])
    assert evidence['accepted_fixture'] and not evidence['production_eligible']
    assert {r['role'] for r in evidence['tested_coverage']}=={'implementer','code_reviewer'}
    assert providers['low'].calls==3 and providers['medium'].calls==1


def test_last_operation_can_verify_and_complete_submission(project):
    store,_,started,_=setup_handoff(project);provider=HandoffWriter()
    with store.transaction() as db:db.execute('UPDATE tasks SET remaining=6 WHERE id=?',(started['task_id'],))
    result=run_serial(store,started['task_id'],[route('implementer')],provider_factory=lambda _:provider,operation_key='exact-bound',max_items=1,max_turns=3,max_attempts=1)
    assert result['stage']=='AWAITING_ALIGNMENT' and store.task(started['task_id'])['remaining']==0
    assert ready_work(store,started['task_id'])['completed_items']==['W-1'] and provider.calls==3


def test_handoff_requires_explicit_assigned_checks(project):
    store,_,started,_=authorized(project);provider=HandoffWriter()
    with pytest.raises(Mark2Error) as error:run_serial(store,started['task_id'],[route('implementer')],provider_factory=lambda _:provider,operation_key='no-assigned-checks',max_turns=3,max_attempts=1)
    assert error.value.code=='WORKER_HANDOFF_CHECKS' and ready_work(store,started['task_id'])['completed_items']==[]


def test_v4_keeps_identity_consistency_rule(project):
    from mark2.contracts import validate
    store,_,started,_=setup_handoff(project);packet=build_packet(store,started['task_id'],'W-1',[route('implementer')])['packet']
    packet['route_pin']['confirmed_model']='fabricated'
    with pytest.raises(Mark2Error) as error:validate(packet)
    assert error.value.code=='IDENTITY_UNCONFIRMED'


def test_corrupt_db_write_receipt_cannot_admit_handoff(project):
    from .conftest import write_new
    from mark2.handoff import validate_handoff
    store,_,started,_=setup_handoff(project);write_new(store,started)
    packet=build_packet(store,started['task_id'],'W-1',[route('implementer')])['packet']
    from types import SimpleNamespace
    request=SimpleNamespace(input_packet={'input':{'packet':packet},'snapshot':packet['workspace']['baseline_hash']},tool_results=[])
    output=handoff_output(request)
    with store.transaction() as db:
        # Deliberately corrupt only this disposable DB beyond its normal immutable trigger.
        db.execute('DROP TRIGGER immutable_receipts_update')
        row=db.execute('SELECT hash,body FROM tool_receipts').fetchone();receipt=json.loads(row['body']);receipt['exit_code']=9
        db.execute('UPDATE tool_receipts SET body=? WHERE hash=?',(json.dumps(receipt),row['hash']))
    with pytest.raises(Mark2Error) as error:validate_handoff(store,started['task_id'],output,packet)
    assert error.value.code=='RECEIPT_CORRUPT'


@pytest.mark.parametrize('entry',['dispatch','worker'])
def test_manual_entrypoints_persist_handoff_and_gate_complete(project,entry):
    from mark2.dispatch import invoke_role
    from mark2.execution import run_worker
    from .conftest import write_new,run_check
    store,runtime,started,_=setup_handoff(project);selected=route('implementer')
    if entry=='dispatch':write_new(store,started)
    packet=build_packet(store,started['task_id'],'W-1',[selected])['packet']
    if entry=='dispatch':
        provider=Observer(handoff_output)
        result=invoke_role(store,started['task_id'],'implementer',packet,[selected],provider=provider,route_id=selected['id'],operation_key='manual-dispatch')
        assert result['record']['handoff_ref']
    else:
        provider=HandoffWriter()
        result=run_worker(store,packet,[selected],provider=provider,route_id=selected['id'],operation_key='manual-worker',max_turns=3)
        assert result['handoff_ref']
    with pytest.raises(Mark2Error) as error:runtime.complete_item(started['task_id'],'W-1')
    assert error.value.code=='WORK_ITEM_CHECK'
    run_check(store,started);runtime.complete_item(started['task_id'],'W-1')
    with store.connect() as db:
        event=json.loads(db.execute("SELECT body FROM events WHERE json_extract(body,'$.event')='work_item_completed'").fetchone()[0])
        assert event['handoff_ref'] and event['output_ref'] and event['verification_refs']


def test_later_partial_does_not_reuse_an_earlier_ready_result(project):
    from mark2.dispatch import invoke_role
    from .conftest import write_new,run_check
    store,runtime,started,_=setup_handoff(project);selected=route('implementer');write_new(store,started)
    packet=build_packet(store,started['task_id'],'W-1',[selected])['packet']
    for status in ['READY_FOR_VERIFICATION','PARTIAL']:
        provider=Observer(lambda request:handoff_output(request,status))
        invoke_role(store,started['task_id'],'implementer',packet,[selected],provider=provider,route_id=selected['id'],operation_key='manual-'+status)
    run_check(store,started)
    with pytest.raises(Mark2Error) as error:runtime.complete_item(started['task_id'],'W-1')
    assert error.value.code=='WORKER_HANDOFF_REQUIRED' and ready_work(store,started['task_id'])['completed_items']==[]


def test_restart_between_provider_commit_and_coordinator_save(project,monkeypatch):
    import mark2.orchestration as coordination
    store,_,started,_=setup_handoff(project);provider=HandoffWriter();routes=[route('implementer')]
    original=coordination._save_flow
    def crash(store,key,value):
        if any(a['status']=='READY_FOR_VERIFICATION' for a in value['items'].values()):raise RuntimeError('before coordinator handoff commit')
        return original(store,key,value)
    monkeypatch.setattr(coordination,'_save_flow',crash)
    with pytest.raises(RuntimeError):run_serial(store,started['task_id'],routes,provider_factory=lambda _:provider,operation_key='commit-gap',max_turns=3,max_attempts=1)
    assert provider.calls==3;before=counts(store);monkeypatch.setattr(coordination,'_save_flow',original)
    result=run_serial(Store(project),started['task_id'],routes,provider_factory=lambda _:provider,operation_key='commit-gap',max_turns=3,max_attempts=1)
    assert result['stage']=='AWAITING_ALIGNMENT' and provider.calls==3 and counts(store)==(before[0],before[1]+1)


def test_resume_rejects_source_changed_since_handoff(project,monkeypatch):
    import mark2.orchestration as coordination
    from mark2.tools import Gateway
    store,_,started,_=setup_handoff(project);provider=HandoffWriter();routes=[route('implementer')]
    original=coordination._run_checks
    def crash(*args,**kwargs):raise RuntimeError('after handoff')
    monkeypatch.setattr(coordination,'_run_checks',crash)
    with pytest.raises(RuntimeError):run_serial(store,started['task_id'],routes,provider_factory=lambda _:provider,operation_key='stale-handoff',max_turns=3,max_attempts=1)
    Gateway(store,started['task_id']).perform('later-write','implementer','W-1','patch.apply',{'path':'value.txt','before_hash':digest(b'new\n'),'content':'changed\n'})
    monkeypatch.setattr(coordination,'_run_checks',original)
    with pytest.raises(Mark2Error) as error:run_serial(Store(project),started['task_id'],routes,provider_factory=lambda _:pytest.fail('no inference on stale handoff'),operation_key='stale-handoff',max_turns=3,max_attempts=1)
    assert error.value.code=='WORKER_HANDOFF_SNAPSHOT' and provider.calls==3


@pytest.mark.parametrize('entry',['worker','dispatch'])
def test_coordinator_adopts_manual_submission_without_more_inference(project,entry):
    from mark2.execution import run_worker
    from mark2.dispatch import invoke_role
    from .conftest import write_new
    store,_,started,_=setup_handoff(project);selected=route('implementer')
    if entry=='dispatch':write_new(store,started)
    packet=build_packet(store,started['task_id'],'W-1',[selected])['packet']
    if entry=='worker':
        provider=HandoffWriter()
        run_worker(store,packet,[selected],provider=provider,route_id=selected['id'],operation_key='outside-worker',max_turns=3)
    else:
        provider=Observer(handoff_output)
        invoke_role(store,started['task_id'],'implementer',packet,[selected],provider=provider,route_id=selected['id'],operation_key='outside-dispatch')
    before=counts(store)
    assert ready_work(store,started['task_id'])['stage']=='VERIFY_WORK_ITEM'
    result=run_serial(Store(project),started['task_id'],[selected],provider_factory=lambda _:pytest.fail('adopt pending handoff without asking implementer'),operation_key='new-coordinator',max_turns=1,max_attempts=1)
    assert result['stage']=='AWAITING_ALIGNMENT' and counts(store)==(before[0],before[1]+1)


@pytest.mark.parametrize('legacy',[False,True])
def test_saved_handoff_cannot_override_later_partial(project,monkeypatch,legacy):
    import mark2.orchestration as coordination
    from mark2.dispatch import invoke_role
    store,_,started,_=setup_handoff(project);selected=route('implementer');provider=HandoffWriter()
    original=coordination._run_checks
    def crash(*args,**kwargs):raise RuntimeError('before checks')
    monkeypatch.setattr(coordination,'_run_checks',crash)
    with pytest.raises(RuntimeError):run_serial(store,started['task_id'],[selected],provider_factory=lambda _:provider,operation_key='superseded-handoff',max_turns=3,max_attempts=1)
    packet=build_packet(store,started['task_id'],'W-1',[selected])['packet']
    if legacy:
        packet.update(schema='worker-task/v2',return_schema='worker-result/v1');packet.pop('input_manifest_ref');packet.pop('input_snapshot_ref')
    def partial(request):
        output=handoff_output(request,'PARTIAL')
        if legacy:
            output['schema']='worker-result/v1'
            for key in ('project_id','run_id','work_item_id','plan_hash','authorization_ref'):output.pop(key)
        return output
    invoke_role(store,started['task_id'],'implementer',packet,[selected],provider=Observer(partial),route_id=selected['id'],operation_key='later-partial')
    monkeypatch.setattr(coordination,'_run_checks',original);before=counts(store)
    with pytest.raises(Mark2Error) as error:run_serial(store,started['task_id'],[selected],provider_factory=lambda _:pytest.fail('do not infer readiness from partial'),operation_key='superseded-handoff',max_turns=3,max_attempts=1)
    assert error.value.code in {'WORKER_HANDOFF_REQUIRED','WORKER_HANDOFF_BINDING'} and counts(store)==before
