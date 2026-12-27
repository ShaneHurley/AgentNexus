"""Capacity estimates stay unknown; checked unit evidence never accepts the full task."""
import copy
import json
import pytest
from .conftest import authorized,prepared,write_new,run_check
from .test_orchestration import Writer
from .test_dispatch import route
from mark2.budgeting import assess
from mark2.contracts import plan_hash
from mark2.errors import Mark2Error
from mark2.milestones import boundary
from mark2.planning import granularity_advice,coalesce_proposal
from mark2.telemetry import observe_call,observations


def test_budget_separates_unknown_estimates_timeboxes_and_known_lower_bounds(project):
 store,_,started,_=authorized(project,size='M')
 result=assess(store,started['task_id'])
 assert result['elapsed_estimate_seconds']=={'low':None,'likely':None,'high':None}
 assert result['estimate_status']=='unknown' and result['operation_fit']=='unknown'
 assert result['known_gateway_operation_floor']==3 and result['fresh_worker_protocol_minimum']==2
 assert result['configured_check_timeout_sum_seconds']==10
 assert sum(result['reference_remaining_timeboxes_seconds'].values())==pytest.approx(result['remaining_seconds'])
 assert result['observed_phase_totals_seconds']['intake_preparation']>=0
 assert result['observed_phase_totals_seconds']['plan_validation']>=0
 assert result['observed_phase_totals_seconds']['worker_execution'] is None
 assert 'host_research' in result['unknown_phases']
 with store.connect() as db:assert db.execute('SELECT count(*) FROM invocations').fetchone()[0]==0


def test_small_budget_report_does_not_invent_a_timing_forecast(project):
 store,_,started,_=authorized(project)
 with store.transaction() as db:db.execute('UPDATE tasks SET remaining=1 WHERE id=?',(started['task_id'],))
 result=assess(store,started['task_id'])
 assert result['operation_fit']=='insufficient' and result['reference_remaining_timeboxes_seconds'] is None
 assert store.task(started['task_id'])['remaining']==1


def test_phase_failure_retains_original_error_without_changing_authority(project):
 store,_,started,_=authorized(project);before=store.task(started['task_id'])
 original=Mark2Error('MEASUREMENT_TEST','expected failure')
 def fail():raise original
 with pytest.raises(Mark2Error) as error:observe_call(store,started['task_id'],'worker_execution',fail,operation_key='failed-attempt')
 assert error.value is original
 values=observations(store,started['task_id']);failed=[item for item in values['observations'] if item['phase']=='worker_execution']
 assert len(failed)==1 and failed[0]['status']=='failed' and failed[0]['error_category']=='MEASUREMENT_TEST'
 after=store.task(started['task_id']);assert (after['revision'],after['epoch'],after['remaining'])==(before['revision'],before['epoch'],before['remaining'])
 assert 'overlap' in values['aggregation']


def test_plan_validation_observation_preserves_entry_and_exit_pins(project):
 store,_,started,plan=authorized(project)
 value=next(item for item in observations(store,started['task_id'])['observations'] if item['phase']=='plan_validation')
 assert value['plan_hash'] is None and value['end_plan_hash']==plan_hash(plan)
 assert value['end_revision']>value['start_revision']


def test_granularity_proposal_does_not_mutate_existing_plan_or_authority(project):
 store,_,_,plan=authorized(project,paths=['value.txt','unit.txt','other.txt'])
 original=copy.deepcopy(plan);report=granularity_advice(plan)
 assert report['candidates'][0]['work_items']==['W-1','W-2','W-3']
 proposal=coalesce_proposal(plan,['W-1','W-2','W-3'])
 assert plan==original and proposal['proposed_plan_hash']!=proposal['original_plan_hash']
 assert len(proposal['proposal']['tasks'])==1
 assert proposal['proposal']['tasks'][0]['ownership']==plan['scope']
 assert report['candidates'][0]['expected_savings_seconds'] is None
 with store.connect() as db:
  assert db.execute('SELECT count(*) FROM plans').fetchone()[0]==1
  assert db.execute('SELECT count(*) FROM authorizations').fetchone()[0]==1


@pytest.mark.parametrize('barrier',['check','role','branch'])
def test_granularity_does_not_cross_approved_boundaries(project,barrier):
 _,_,_,plan=prepared(project,paths=['value.txt','unit.txt'] if barrier!='branch' else ['value.txt','unit.txt','other.txt'])
 if barrier=='check':plan['tasks'][0]['checks']=['C-01']
 if barrier=='role':plan['tasks'][1]['role']='documenter'
 if barrier=='branch':plan['tasks'][2]['dependencies']=['W-1']
 assert granularity_advice(plan)['candidates']==[]
 with pytest.raises(Mark2Error):coalesce_proposal(plan,[item['id'] for item in plan['tasks']])


def checked_first_unit(project):
 (project/'unit.txt').write_text('old\n')
 store,runtime,started,plan=prepared(project,paths=['value.txt','unit.txt']);plan['tasks'][0]['checks']=['C-01']
 pin=runtime.submit_plan(plan)['plan_hash'];runtime.authorize(started['task_id'],pin,source='explicit checked-unit fixture',execution_mode='local')
 write_new(store,started);run_check(store,started);runtime.complete_item(started['task_id'],'W-1')
 return store,runtime,started


def test_checked_boundary_keeps_remaining_work_and_final_gates_explicit(project):
 store,_,started=checked_first_unit(project)
 report=boundary(store,started['task_id'],['W-1'])
 assert report['status']=='CHECKED_WORK_ITEM_BOUNDARY' and report['remaining_work_items']==['W-2']
 assert report['criterion_evidence'][0]['criterion_id']=='AC-01' and not report['overall_accepted']
 assert 'original_intent_alignment' in report['required_final_gates']
 write_new(store,started,path='unit.txt',item='W-2',key='later-unit')
 stale=boundary(store,started['task_id'],['W-1'])
 assert stale['status']=='PRESERVED_PARTIAL' and stale['unchecked_work_items']==['W-1']


def test_unchecked_unit_bound_is_preserved_partial_not_verified_milestone(project,monkeypatch):
 from mark2.orchestration import run_serial
 import mark2.orchestration as coordination
 original=coordination.build_packet
 def legacy_packet(*args,**kwargs):
  built=original(*args,**kwargs);packet=built['packet']
  packet.update(schema='worker-task/v2',return_schema='worker-result/v1');packet.pop('input_manifest_ref');packet.pop('input_snapshot_ref')
  built['packet_ref']=args[0].artifact(packet)
  return built
 monkeypatch.setattr(coordination,'build_packet',legacy_packet)
 (project/'unit.txt').write_text('old\n')
 store,_,started,_=authorized(project,paths=['value.txt','unit.txt']);provider=Writer();selected=route('implementer')
 result=run_serial(store,started['task_id'],[selected],provider_factory=lambda _:provider,operation_key='unchecked',max_items=1)
 assert result['stage']=='PARTIAL' and result['milestone']['status']=='PRESERVED_PARTIAL'
 assert result['milestone']['unchecked_work_items']==['W-1'] and not result['milestone']['overall_accepted']
 assert store.task(started['task_id'])['status']=='CHECKPOINTED'


def test_checked_serial_bound_records_actual_receipts_before_checkpoint(project):
 from mark2.orchestration import run_serial
 (project/'unit.txt').write_text('old\n')
 store,runtime,started,plan=prepared(project,paths=['value.txt','unit.txt']);plan['tasks'][0]['checks']=['C-01']
 pin=runtime.submit_plan(plan)['plan_hash'];runtime.authorize(started['task_id'],pin,source='checked serial fixture',execution_mode='local')
 provider=Writer();selected=route('implementer')
 result=run_serial(store,started['task_id'],[selected],provider_factory=lambda _:provider,operation_key='checked',max_items=1)
 assert result['milestone']['status']=='CHECKED_WORK_ITEM_BOUNDARY' and result['milestone']['criterion_evidence'][0]['receipt_refs']
 timing=observations(store,started['task_id'])
 assert timing['totals_seconds']['worker_execution']>=0 and timing['totals_seconds']['integration_verification']>=0
 assert timing['totals_seconds']['checkpoint']>=0
 assert not timing['unfinished_observations']


def test_intake_preparation_is_inside_persisted_deadline(project,monkeypatch):
 import mark2.runtime as runtime_module
 from mark2.state import Store
 clock=[1000000000.0];original=runtime_module.inventory
 monkeypatch.setattr(runtime_module.time,'time',lambda:clock[0])
 def slow_scan(root):
  value=original(root);clock[0]+=2
  return value
 monkeypatch.setattr(runtime_module,'inventory',slow_scan)
 store=Store(project)
 result=runtime_module.Runtime(store).start('Inspect source',[{'id':'AC-1','statement':'Source evidence'}],request_type='question',max_seconds=100)
 assert store.task(result['task_id'])['deadline']==1000000100.0
 assert json.loads(store.task(result['task_id'])['body'])['runtime_started_at'].startswith('2001-09-09')


def test_saved_complete_worker_response_is_not_counted_as_a_necessary_fresh_call(project):
 from mark2.execution import run_worker
 from mark2.orchestration import build_packet
 from .test_dispatch import worker_packet
 store,_,started,plan=authorized(project);selected=route('implementer');provider=Writer()
 packet=worker_packet(store,started,plan,selected)
 run_worker(store,packet,[selected],provider=provider,route_id=selected['id'],operation_key='saved-complete')
 with store.transaction() as db:db.execute('UPDATE tasks SET remaining=1 WHERE id=?',(started['task_id'],))
 result=assess(store,started['task_id'])
 assert result['known_gateway_operation_floor']==1 and result['operation_fit']=='unknown'
 assert result['fresh_serial_protocol_minimum']==2 and result['fresh_protocol_capacity']=='below_fresh_minimum'
 assert 'Saved responses' in result['protocol_basis'] and provider.calls==2


def test_review_capacity_reads_wrapped_output_without_forging_stored_provenance(project):
 from mark2.budgeting import review_needed
 from mark2.dispatch import invoke_role
 from .test_dispatch import Observer
 store,_,started,plan=authorized(project,risk='high');write_new(store,started)
 selected=route('code_reviewer','high','high')
 def review(request):
  packet=request.input_packet
  return {'schema':'review-judgment/v1','verdict':'APPROVE','findings':[],'evidence_refs':[packet['input']['diff_ref']]}
 provider=Observer(review);provider.reasoning_effort='high'
 proposed=invoke_role(store,started['task_id'],'code_reviewer',{},[selected],provider=provider,route_id=selected['id'],operation_key='capacity-review')
 body=json.loads(store.task(started['task_id'])['body']);record=proposed['record']
 assert review_needed(store,started['task_id'],body,plan,[record])
 # Pure capacity-recognizer fixture only; the stored provider remains simulated.
 assert review_needed(store,started['task_id'],body,plan,[{**record,'simulated':False}])
 assert proposed['record']['simulated'] and store.task(started['task_id'])['status'] not in {'ACCEPTED','SIMULATED'}


def test_intake_telemetry_failure_preserves_created_task(project,monkeypatch):
 import mark2.telemetry as telemetry
 from mark2.runtime import Runtime
 from mark2.state import Store
 def fail(*args,**kwargs):raise OSError('synthetic timing storage failure')
 monkeypatch.setattr(telemetry,'record',fail)
 store=Store(project);result=Runtime(store).start('Inspect source',[{'id':'AC-1','statement':'Explain actual source'}],request_type='question')
 assert result['telemetry_warning'] and store.task(result['task_id'])['status']=='READY'
 assert observations(store,result['task_id'])['unfinished_observations']


@pytest.mark.parametrize('action',['checkpoint','accept'])
def test_timing_storage_failure_does_not_replace_committed_outcome(project,monkeypatch,action):
 import mark2.telemetry as telemetry
 from mark2.continuation import checkpoint
 from mark2.acceptance import accept
 from .conftest import alignment
 store,runtime,started,_=authorized(project)
 if action=='accept':
  write_new(store,started);checked=run_check(store,started);runtime.complete_item(started['task_id'],'W-1')
  call=lambda:accept(store,started['task_id'],alignment=alignment(store,started,checked['receipt']))
 else:call=lambda:checkpoint(store,started['task_id'],'continue the same task')
 def fail(*args,**kwargs):raise OSError('synthetic observer failure after committed operation')
 monkeypatch.setattr(telemetry,'record',fail)
 result=observe_call(store,started['task_id'],'acceptance_closeout' if action=='accept' else 'checkpoint',call)
 expected='ACCEPTED' if action=='accept' else 'CHECKPOINTED'
 assert result['status']==expected and result['telemetry_warning']
 assert store.task(started['task_id'])['status']==expected
 assert observations(store,started['task_id'])['unfinished_observations']


def test_intake_budget_supports_direct_questions_without_creating_a_plan(project):
 from mark2.runtime import Runtime
 from mark2.state import Store
 from mark2.cli import execute,parser
 store=Store(project);started=Runtime(store).start('Explain the source',[{'id':'AC-1','statement':'Cite actual source'}],request_type='question')
 result=execute(parser().parse_args(['budget','--project',str(project),'--task',started['task_id']]))
 assert result['scope_status']=='unplanned' and result['plan_hash'] is None
 assert result['granularity'] is None and result['configured_check_timeout_sum_seconds'] is None
 assert result['operation_fit']=='unknown' and result['elapsed_estimate_seconds']['likely'] is None
 assert store.task(started['task_id'])['status']=='READY'
 with store.connect() as db:
  assert db.execute('SELECT count(*) FROM authorizations').fetchone()[0]==0
  assert db.execute('SELECT count(*) FROM invocations').fetchone()[0]==0


def test_proposed_plan_budget_is_available_before_operator_authorization(project):
 store,runtime,started,plan=prepared(project)
 runtime.submit_plan(plan)
 result=assess(store,started['task_id'])
 assert result['scope_status']=='proposed_plan' and result['plan_hash']==plan_hash(plan)
 assert result['known_gateway_operation_floor']==2
 assert store.task(started['task_id'])['status']=='WAITING_APPROVAL'
 with store.connect() as db:assert db.execute('SELECT count(*) FROM authorizations').fetchone()[0]==0
