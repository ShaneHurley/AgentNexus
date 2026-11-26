"""Synthetic inference exercises real gateway writes/checks; no live qualification."""
import json
import pytest

from .conftest import prepared as legacy_prepared, alignment

def prepared(*args,**kwargs):
 store,runtime,started,plan=legacy_prepared(*args,**kwargs)
 for item in plan["tasks"]:item["checks"]=["C-01"]
 return store,runtime,started,plan

def authorized(*args,**kwargs):
 store,runtime,started,plan=prepared(*args,**kwargs)
 pin=runtime.submit_plan(plan)["plan_hash"];runtime.authorize(started["task_id"],pin,source="explicit offline serial plan",execution_mode="local")
 return store,runtime,started,plan
from .test_selected_inputs import selected_authorized as authoritative_selected_authorized
from .test_dispatch import route, Observer
from mark2.errors import Mark2Error
from mark2.inputs import snapshot_hash
from mark2.orchestration import build_packet, ready_work, run_serial
from mark2.providers.base import InvocationResult, ToolCall, TokenUsage
from mark2.util import digest


class Writer(Observer):
 def __init__(self):super().__init__(None)
 def invoke(self, request):
  self.calls += 1
  packet=request.input_packet['input']['packet'];path=packet['ownership'][0]
  if not request.tool_results:
   return InvocationResult(tool_calls=[ToolCall('patch.apply',{'path':path,'before_hash':digest(b'old\n'),'content':'new\n'},'write')],model=self.model,usage=TokenUsage(input_tokens=3,output_tokens=4,evidence_status='reported'))
  output={'schema':'worker-result/v1','task_id':packet['task_id'],'status':'COMPLETE','base_snapshot':packet['workspace']['baseline_hash'],'result_snapshot':request.input_packet['snapshot'],'changed_paths':[path],'diff_ref':None,'criterion_results':[],'tool_receipts':[r['result']['receipt'] for r in request.tool_results],'checks':[],'deviations':[],'unknowns':[],'usage':{'tokens':None,'cash_usd':None},'next_action':'Run independent checks'}
  if packet['return_schema']=='worker-result/v2':
   output.update(schema='worker-result/v2',status='READY_FOR_VERIFICATION',**{key:packet[key] for key in ('project_id','run_id','work_item_id','plan_hash','authorization_ref')})
   output['criterion_results']=[{'id':c['id'],'status':'pending_verification','evidence_refs':[]} for c in packet['acceptance_criteria']]
  if packet['return_schema']=='implementation-judgment/v1':
   output={'schema':'implementation-judgment/v1','status':'READY_FOR_VERIFICATION','changed_paths':[path],'criterion_results':[{'id':c['id'],'status':'pending_verification'} for c in packet['acceptance_criteria']],'unresolved_issues':[],'next_action':'Coordinator verifies'}
  return InvocationResult(output=output,model=self.model,usage=TokenUsage(input_tokens=3,output_tokens=4,evidence_status='reported'))


def selected_authorized(root):
 store,_,started,_,_=authoritative_selected_authorized(root)
 return store,started


@pytest.mark.parametrize(('mode','expected_schema'),[('full','worker-task/v5'),('selected','worker-task/v5')])
def test_packet_contract_tracks_input_mode(project,mode,expected_schema):
 if mode=='full':store,_,started,_=authorized(project)
 else:store,started=selected_authorized(project)
 packet=build_packet(store,started['task_id'],'W-1',[route('implementer')])['packet']
 assert packet['schema']==expected_schema
 body=json.loads(store.task(started['task_id'])['body'])
 if mode=='selected':
  assert packet['input_manifest_ref']==body['input_manifest_ref']
  assert packet['input_snapshot_ref']==snapshot_hash(store,body,body['current_inventory'])
 else:
  assert packet['input_manifest_ref'] is None and packet['input_snapshot_ref'] is None


def test_assignment_is_derived_and_dependency_ready(project):
 store,_,started,plan=authorized(project,paths=['value.txt','unrelated.txt'])
 selected=route('implementer')
 view=ready_work(store,started['task_id']);assert view['ready_items']==['W-1']
 with pytest.raises(Mark2Error,match='pending dependency-ready'):build_packet(store,started['task_id'],'W-2',[selected])
 built=build_packet(store,started['task_id'],'W-1',[selected]);packet=built['packet']
 assert packet['schema']=='worker-task/v5' and packet['objective']==plan['tasks'][0]['objective']
 assert packet['ownership']==['value.txt'] and built['estimated_context_with_output_reserve']>8192
 assert store.task(started['task_id'])['remaining']==100


def test_serial_writes_verifies_and_waits_for_separate_alignment(project):
 store,_,started,_=authorized(project);selected=route('implementer');provider=Writer()
 result=run_serial(store,started['task_id'],[selected],provider_factory=lambda _:provider,operation_key='serial-1')
 assert result['stage']=='AWAITING_ALIGNMENT' and result['checks']['C-01']['status']=='passed'
 assert provider.calls==2 and (project/'value.txt').read_text()=='new\n'
 with store.connect() as db:assert db.execute('SELECT status FROM work_items').fetchone()[0]=='COMPLETE'
 again=run_serial(store,started['task_id'],[selected],provider_factory=lambda _:provider,operation_key='serial-1')
 assert again['stage']=='AWAITING_ALIGNMENT' and provider.calls==2
 final=run_serial(store,started['task_id'],[selected],provider_factory=lambda _:provider,operation_key='serial-1',alignment=alignment(store,started,result['checks']['C-01']['receipt']))
 assert final['status']=='SIMULATED' and provider.calls==2


@pytest.mark.parametrize('size,count',[('M',3),('L',5)])
def test_multi_item_dependencies_actual_checks_and_review_gate(project,size,count):
 paths=['value.txt']+['unit'+str(i)+'.txt' for i in range(count-1)]
 for path in paths[1:]:(project/path).write_text('old\n')
 store,runtime,started,plan=prepared(project,size=size,paths=paths)
 plan['tasks'][0]['checks']=['C-01']
 pin=runtime.submit_plan(plan)['plan_hash'];runtime.authorize(started['task_id'],pin,source='explicit synthetic workflow fixture',execution_mode='local')
 selected=route('implementer',plan['risk']);selected['qualification']['sizes']=[size]
 provider=Writer()
 result=run_serial(store,started['task_id'],[selected],provider_factory=lambda _:provider,operation_key='multi-item')
 assert result['stage']=='AWAITING_REVIEW' and provider.calls==count*2
 assert all((project/path).read_text()=='new\n' for path in paths)
 view=ready_work(store,started['task_id']);assert not view['remaining_items'] and view['checks']['C-01']['status']=='passed'
 assert store.task(started['task_id'])['status'] not in {'ACCEPTED','SIMULATED'}
 with store.connect() as db:assert db.execute("SELECT count(*) FROM tool_receipts WHERE json_extract(body,'$.tool')='tests.run'").fetchone()[0]==count


def test_failed_check_preserves_work_and_checkpoints(project):
 store,_,started,_=authorized(project,command=['/usr/bin/false']);provider=Writer();selected=route('implementer')
 with pytest.raises(Mark2Error) as error:run_serial(store,started['task_id'],[selected],provider_factory=lambda _:provider,operation_key='failed')
 assert error.value.code=='CHECK_FAILED' and hasattr(error.value,'continuation')
 assert store.task(started['task_id'])['status']=='CHECKPOINTED' and (project/'value.txt').read_text()=='new\n'
 assert ready_work(store,started['task_id'])['checks']['C-01']['status']=='failed'


def test_context_overflow_rejects_before_inference(project):
 store,_,started,_=authorized(project);selected=route('implementer');selected['context_tokens']=8192
 with pytest.raises(Mark2Error) as error:build_packet(store,started['task_id'],'W-1',[selected])
 assert error.value.code=='NO_QUALIFIED_ROUTE'
 with store.connect() as db:assert db.execute('SELECT count(*) FROM invocations').fetchone()[0]==0


@pytest.mark.parametrize('role,contract',[('test_author','test-authorship/v1'),('documenter','documentation/v1')])
def test_packet_v2_preserves_role_return_contract(project,role,contract):
 store,runtime,started,plan=prepared(project,paths=['test_value.txt'] if role=='test_author' else ['value.txt']);plan['tasks'][0]['role']=role
 pin=runtime.submit_plan(plan)['plan_hash'];runtime.authorize(started['task_id'],pin,source='role fixture',execution_mode='local')
 built=build_packet(store,started['task_id'],'W-1',[route(role)])
 assert built['packet']['return_schema']==contract


def test_restored_bytes_require_check_after_latest_write(project):
 from .conftest import write_new,run_check
 from mark2.evidence import check_states
 from mark2.orchestration import _run_checks
 from mark2.tools import Gateway
 store,_,started,plan=authorized(project);write_new(store,started);old=run_check(store,started)
 Gateway(store,started['task_id']).perform('away','implementer','W-1','patch.apply',{'path':'value.txt','before_hash':digest(b'new\n'),'content':'intermediate\n'})
 Gateway(store,started['task_id']).perform('back','implementer','W-1','patch.apply',{'path':'value.txt','before_hash':digest(b'intermediate\n'),'content':'new\n'})
 body=json.loads(store.task(started['task_id'])['body'])
 assert check_states(store,started['task_id'],body,plan)['C-01']['status']=='missing'
 refs=_run_checks(store,started['task_id'],['C-01'],'fresh-generation',lambda:None)
 assert refs != [old['receipt']]
 assert ready_work(store,started['task_id'])['checks']['C-01']['status']=='passed'


def test_serial_item_bound_resumes_without_replaying_completed_work(project):
 from mark2.continuation import resume
 (project/'unit.txt').write_text('old\n')
 store,_,started,_=authorized(project,paths=['value.txt','unit.txt']);selected=route('implementer');provider=Writer()
 first=run_serial(store,started['task_id'],[selected],provider_factory=lambda _:provider,operation_key='bounded',max_items=1)
 assert first['stage']=='PARTIAL' and provider.calls==2
 resume(store,started['task_id'],first['checkpoint'])
 second=run_serial(store,started['task_id'],[selected],provider_factory=lambda _:provider,operation_key='bounded',max_items=1)
 assert second['stage']=='AWAITING_ALIGNMENT' and provider.calls==4
 assert ready_work(store,started['task_id'])['completed_items']==['W-1','W-2']


def test_saved_unexecuted_tool_batch_cannot_cross_intervening_snapshot(project):
 from mark2.dispatch import invoke_role
 from mark2.execution import run_worker
 from mark2.tools import Gateway
 store,runtime,started,plan=prepared(project,paths=['value.txt','unrelated.txt'])
 plan['tasks']= [{**plan['tasks'][0],'ownership':['value.txt','unrelated.txt']}]
 pin=runtime.submit_plan(plan)['plan_hash'];runtime.authorize(started['task_id'],pin,source='lineage fixture',execution_mode='local')
 selected=route('implementer');provider=Writer();packet=build_packet(store,started['task_id'],'W-1',[selected])['packet']
 invoke_role(store,started['task_id'],'implementer',packet,[selected],provider=provider,route_id=selected['id'],operation_key='saved-batch:turn0')
 Gateway(store,started['task_id']).perform('other-write','implementer','W-1','patch.apply',{'path':'unrelated.txt','before_hash':digest(b'preserve\n'),'content':'other admitted work\n'})
 with pytest.raises(Mark2Error) as error:run_worker(store,packet,[selected],provider=provider,route_id=selected['id'],operation_key='saved-batch')
 assert error.value.code=='WORKSPACE_STALE' and provider.calls==1
 assert (project/'value.txt').read_text()=='old\n'


def test_inference_preserves_write_and_final_verification_allowance(project):
 from mark2.dispatch import invoke_role
 store,_,started,_=authorized(project);selected=route('implementer');packet=build_packet(store,started['task_id'],'W-1',[selected])['packet']
 with store.transaction() as db:db.execute('UPDATE tasks SET remaining=2 WHERE id=?',(started['task_id'],))
 provider=Observer(lambda _:pytest.fail('reserved capacity spent on inference'))
 with pytest.raises(Mark2Error) as error:invoke_role(store,started['task_id'],'implementer',packet,[selected],provider=provider,route_id=selected['id'],operation_key='reserve')
 assert error.value.code=='BUDGET_INSUFFICIENT' and provider.calls==0
 with store.connect() as db:assert db.execute('SELECT count(*) FROM invocations').fetchone()[0]==0


def test_cli_exposes_runtime_owned_serial_assignments():
 from mark2.cli import parser
 assert parser().parse_args(['ready','--task','task']).command=='ready'
 assert parser().parse_args(['packet','--task','task','--item','W-1','--routes-file','routes.json']).command=='packet'
 args=parser().parse_args(['orchestrate','--task','task','--routes-file','routes.json','--provider-configs','configs.json','--operation-key','stable'])
 assert args.max_turns==6 and args.max_attempts==2 and args.alignment_file is None
