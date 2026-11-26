from datetime import datetime,timedelta,timezone
import json
import pytest
from .conftest import authorized,write_new
from mark2.context import grant_reference
from mark2.contracts import plan_hash
from mark2.dispatch import invoke_role
from mark2.errors import Mark2Error
from mark2.providers.base import InvocationResult,TokenUsage,ProviderError
from mark2.util import digest


def route(role,risk='low',effort='low'):
 return {'id':'mock-qualified-fixture','provider':'mock','model':'mock-model','authorized':True,'available':True,'billing':'subscription','efforts':[effort],'context_tokens':40000,'qualification':{'roles':[role],'sizes':['S'],'risks':[risk],'expires_at':(datetime.now(timezone.utc)+timedelta(hours=1)).isoformat(),'critical_failures':0},'observed_seconds_per_accepted':None}


def worker_packet(store,started,plan,selected):
 body=json.loads(store.task(started['task_id'])['body']);art=store.artifact({'critical':'MUST_REACH_RECIPIENT'})
 key,_=grant_reference(store,started['task_id'],'W-1',art,(datetime.now(timezone.utc)+timedelta(hours=1)).isoformat())
 return {'schema':'worker-task/v1','task_id':started['task_id'],'project_id':store.project_id,'run_id':started['run_id'],'work_item_id':'W-1','plan_ref':plan_hash(plan),'plan_hash':plan_hash(plan),'authorization_ref':body['authorization_ref'],'objective':next(item['objective'] for item in plan['tasks'] if item['id']=='W-1'),'why':'AC-01','acceptance_criteria':plan['criteria'],'workspace':{'workspace_id':store.project_id+':'+started['run_id'],'expected_revision':started['base_snapshot'],'baseline_hash':started['base_snapshot']},'context':{'inline_critical':'Keep original requirement','refs':[{'id':art,'hash':art,'access_grant':key,'essential':True}]},'dependencies':[],'ownership':['value.txt'],'allowed_changes':['Replace exact text'],'invariants':['Preserve unrelated work'],'exclusions':['Other paths'],'allowed_local_choices':['Private names'],'style_refs':['agent-communication/v1'],'tools':['filesystem.read','patch.apply'],'route_pin':{'provider':'mock','requested_model':'mock-model','confirmed_model':None,'requested_effort':'low','confirmed_effort':None,'confirmation_source':None,'identity_status':'requested_only','capability_manifest_hash':digest(selected)},'verification':[],'budgets':{'max_attempts':2,'max_tool_calls':10,'deadline_ref':'task:deadline'},'stop_conditions':['missing evidence'],'return_schema':'worker-result/v1'}


class Observer:
 name='mock';model='mock-model';reasoning_effort='low';simulated=True
 def __init__(self,fn):self.fn=fn;self.calls=0
 def invoke(self,request):
  self.calls+=1
  return InvocationResult(output=self.fn(request),model=self.model,usage=TokenUsage(input_tokens=10,output_tokens=20,evidence_status='reported'))


def test_tool_free_recipient_gets_contents_and_repeated_author_call_not_replayed(project):
 store,_,started,plan=authorized(project);selected=route('implementer')
 packet=worker_packet(store,started,plan,selected)
 def output(request):
  assert {tool['name'] for tool in request.tools}=={'filesystem.read','patch.apply'}
  assert 'MUST_REACH_RECIPIENT' in json.dumps(request.input_packet)
  assert request.input_packet['input']['protected']['original_request_hash']==started['brief']['original_request_hash']
  return {'schema':'worker-result/v1','task_id':started['task_id'],'status':'PARTIAL','base_snapshot':started['base_snapshot'],'result_snapshot':started['base_snapshot'],'changed_paths':[],'diff_ref':None,'criterion_results':[],'tool_receipts':[],'checks':[],'deviations':[],'unknowns':['proposal only'],'usage':{'tokens':None,'cash_usd':None},'next_action':'Host submits exact gateway patch'}
 provider=Observer(output)
 first=invoke_role(store,started['task_id'],'implementer',packet,[selected],provider=provider,route_id=selected['id'],operation_key='author-1')
 second=invoke_role(store,started['task_id'],'implementer',packet,[selected],provider=provider,route_id=selected['id'],operation_key='author-1')
 assert provider.calls==1 and second['already_complete']
 assert first['status']==second['status']=='SIMULATED'


def test_reviewer_receives_runtime_actual_diff_not_supplied_harmless_artifact(project):
 store,_,started,_=authorized(project,risk='high');write_new(store,started)
 selected=route('code_reviewer','high','high')
 def output(request):
  content=request.input_packet['input']
  assert '-old' in content['actual_diff'] and '+new' in content['actual_diff']
  assert content['decisive_sources'][0]['content']=='new\n'
  return {'schema':'review-judgment/v1','verdict':'APPROVE','findings':[],'evidence_refs':[content['diff_ref']]}
 provider=Observer(output);provider.reasoning_effort='high'
 proposal=invoke_role(store,started['task_id'],'code_reviewer',{'diff_ref':store.artifact(b'harmless old diff')},[selected],provider=provider,route_id=selected['id'],operation_key='review-1')
 assert proposal['record']['review_packet_ref'] and proposal['record']['simulated']


def test_unknown_provider_outcome_retains_reservation_and_never_retries(project):
 store,_,started,plan=authorized(project);selected=route('implementer');packet=worker_packet(store,started,plan,selected)
 def fail(request):raise ProviderError('remote outcome unknown',remote_acceptance='unknown')
 provider=Observer(fail)
 with pytest.raises(ProviderError):invoke_role(store,started['task_id'],'implementer',packet,[selected],provider=provider,route_id=selected['id'],operation_key='unknown')
 with pytest.raises(Mark2Error):invoke_role(store,started['task_id'],'implementer',packet,[selected],provider=provider,route_id=selected['id'],operation_key='unknown')
 assert provider.calls==1 and store.task(started['task_id'])['status']=='UNCERTAIN'
 with store.connect() as db:assert db.execute('SELECT status FROM budget_reservations').fetchone()[0]=='uncertain'


def test_prespawn_failure_settles_reservation_and_resets_task_ready_to_build(project):
 store,_,started,plan=authorized(project);selected=route('implementer');packet=worker_packet(store,started,plan,selected)
 initial_remaining=store.task(started['task_id'])['remaining']
 def fail(request):
  err=ProviderError('Codex process unavailable',category='transport',remote_acceptance='rejected')
  err.diagnostics={'process_started':False,'remote_acceptance_possible':False,'os_error':'FileNotFoundError'}
  raise err
 provider=Observer(fail)
 with pytest.raises(ProviderError) as caught:
  invoke_role(store,started['task_id'],'implementer',packet,[selected],provider=provider,route_id=selected['id'],operation_key='prespawn-1')
 assert caught.value.category=='transport' and caught.value.remote_acceptance=='rejected'
 assert caught.value.diagnostics['process_started'] is False and caught.value.diagnostics['remote_acceptance_possible'] is False
 task=store.task(started['task_id'])
 assert task['status']=='READY_TO_BUILD'
 assert task['remaining']==initial_remaining-1
 with store.connect() as db:
  assert db.execute("SELECT status FROM budget_reservations WHERE operation_key='provider:prespawn-1'").fetchone()[0]=='settled'
  inv=db.execute("SELECT state,result FROM invocations WHERE key='provider:prespawn-1'").fetchone()
  assert inv['state']=='complete'
  res=json.loads(inv['result'])
  assert res['status']=='REJECTED_BEFORE_REMOTE_ACCEPTANCE' and res['category']=='transport'
  event=db.execute("SELECT body FROM events WHERE task_id=? AND json_extract(body,'$.event')='provider_rejected'",(started['task_id'],)).fetchone()
  assert event is not None and json.loads(event[0])['operation_key']=='provider:prespawn-1'
 with pytest.raises(Mark2Error) as replay_err:
  invoke_role(store,started['task_id'],'implementer',packet,[selected],provider=provider,route_id=selected['id'],operation_key='prespawn-1')
 assert replay_err.value.code=='PROVIDER_RESULT_REJECTED'
 assert provider.calls==1



def test_worker_requests_apply_through_gateway_and_resume_without_duplicate(project):
 from mark2.execution import run_worker
 from mark2.providers.base import ToolCall
 from mark2.project import snapshot
 store,_,started,plan=authorized(project);selected=route('implementer');packet=worker_packet(store,started,plan,selected)
 class Scripted(Observer):
  def invoke(self,request):
   self.calls+=1
   if self.calls==1:
    return InvocationResult(tool_calls=[ToolCall('patch.apply',{'path':'value.txt','before_hash':digest(b'old\n'),'content':'new\n'},'patch-1')],model=self.model,usage=TokenUsage(input_tokens=2,output_tokens=3,evidence_status='reported'))
   assert request.tool_results[0]['result']['details']['after_hash']==digest(b'new\n')
   return InvocationResult(output={'schema':'worker-result/v1','task_id':started['task_id'],'status':'COMPLETE','base_snapshot':started['base_snapshot'],'result_snapshot':snapshot(project),'changed_paths':['value.txt'],'diff_ref':None,'criterion_results':[],'tool_receipts':[request.tool_results[0]['result']['receipt']],'checks':[],'deviations':[],'unknowns':['verification remains required'],'usage':{'tokens':None,'cash_usd':None},'next_action':'Run required verification'},model=self.model,usage=TokenUsage(input_tokens=2,output_tokens=3,evidence_status='reported'))
 provider=Scripted(lambda request:None)
 first=run_worker(store,packet,[selected],provider=provider,route_id=selected['id'],operation_key='worker-1')
 assert (project/'value.txt').read_text()=='new\n'
 assert len(first['tool_receipts'])==1 and provider.calls==2
 second=run_worker(store,packet,[selected],provider=provider,route_id=selected['id'],operation_key='worker-1')
 assert provider.calls==2 and second['tool_receipts']==first['tool_receipts']
 with store.connect() as db:assert db.execute('SELECT count(*) FROM tool_receipts').fetchone()[0]==1
 assert store.task(started['task_id'])['status']!='ACCEPTED'


def test_unreceipted_source_change_is_rejected_before_provider_inference(project):
 store,_,started,plan=authorized(project);selected=route('implementer');packet=worker_packet(store,started,plan,selected)
 (project/'value.txt').write_text('unreceipted change\n')
 provider=Observer(lambda request:pytest.fail('stale source reached provider'))
 with pytest.raises(Mark2Error) as error:invoke_role(store,started['task_id'],'implementer',packet,[selected],provider=provider,route_id=selected['id'],operation_key='stale-source')
 assert error.value.code=='WORKSPACE_STALE' and provider.calls==0
 with store.connect() as db:assert db.execute('SELECT count(*) FROM invocations').fetchone()[0]==0
