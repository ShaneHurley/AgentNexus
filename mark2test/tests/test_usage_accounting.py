"""Metering evidence does not grant execution authority or erase uncertainty."""
import json
import pytest
from mark2.usage import record,aggregate,observations,journal_usage,best_effort
from mark2.providers.base import TokenUsage,InvocationResult,ProviderError,ToolCall
from mark2.dispatch import invoke_role
from mark2.errors import Mark2Error
from mark2.util import canonical
from .conftest import authorized
from .test_dispatch import route,worker_packet,Observer

def setup(project):
 store,_,started,plan=authorized(project)
 return store,started['task_id'],started,plan

def put(store,task,key='provider:one',source='result',usage=None,**kwargs):
 return record(store,task,key,configuration_ref='config-a',source_event=source,disposition='metering_only',usage=usage,**kwargs)

def test_idempotent_duplicates_and_append_correction(project):
 store,task,_,_=setup(project)
 first=put(store,task,usage=TokenUsage(input_tokens=10,output_tokens=3))
 assert put(store,task,usage=TokenUsage(input_tokens=10,output_tokens=3))==first
 correction=put(store,task,source='reconciled',usage=TokenUsage(input_tokens=12,output_tokens=3,evidence_status='reconciled'))
 assert correction!=first and len(observations(store,task))==2
 assert aggregate(store,task)['totals']['total_tokens']==15
 assert json.loads(store.read_artifact(first))['usage']['total_tokens']==13

def test_subsets_unknown_categories_and_cash_not_invented(project):
 store,task,_,_=setup(project)
 put(store,task,usage=TokenUsage(input_tokens=100,output_tokens=20,cached_tokens=60,reasoning_tokens=8,cached_input_is_subset=True,reasoning_output_is_subset=True))
 value=aggregate(store,task)
 assert value['totals']['total_tokens']==120
 assert value['totals']['cost_usd'] is None
 assert value['operations']['provider:one']['uncached_input_tokens']==40
 put(store,task,key='provider:two',usage=TokenUsage(input_tokens=5))
 value=aggregate(store,task)
 assert value['totals']['total_tokens'] is None and value['known_partial_totals']['total_tokens']==120
 assert value['operations']['provider:two']['uncached_input_tokens'] is None

@pytest.mark.parametrize('flag',['cached_input_is_subset','reasoning_output_is_subset'])
def test_subset_semantics_are_explicit_and_validated(flag):
 with pytest.raises(ValueError):TokenUsage(input_tokens=2,output_tokens=2,cached_tokens=3,reasoning_tokens=3,**{flag:True})

def test_host_attribution_is_separate_and_overlap_visible(project):
 store,task,_,_=setup(project)
 with pytest.raises(Mark2Error):put(store,task,scope='host',usage=TokenUsage(input_tokens=2,output_tokens=3))
 put(store,task,scope='host',attribution_ref='external-report',overlap_operation_keys=['provider:one'],usage=TokenUsage(input_tokens=2,output_tokens=3))
 value=aggregate(store,task)
 assert value['totals']['total_tokens'] is None and not value['host_totals_included']
 assert value['host_observations'][0]['overlap_operation_keys']==['provider:one']

@pytest.mark.parametrize('outcome',['success','invalid_tool','timeout','partial_timeout','rejected'])
def test_every_admitted_dispatch_attempt_retains_metering_and_disposition(project,outcome):
 store,task,started,plan=setup(project);selected=route('implementer');packet=worker_packet(store,started,plan,selected)
 class Fake(Observer):
  def invoke(self,request):
   self.calls+=1
   if outcome in {'timeout','partial_timeout','rejected'}:
    error=ProviderError('fixture',category='timeout',remote_acceptance='rejected' if outcome=='rejected' else 'unknown')
    if outcome=='partial_timeout':error.response=InvocationResult(usage=TokenUsage(input_tokens=7))
    raise error
   return InvocationResult(tool_calls=[ToolCall('patch.apply' if outcome=='success' else 'forbidden',{'path':'value.txt','before_hash':None,'content':'new'},'call')],usage=TokenUsage(input_tokens=10,output_tokens=3))
 provider=Fake(None)
 if outcome=='success':invoke_role(store,task,'implementer',packet,[selected],provider=provider,route_id=selected['id'],operation_key='attempt')
 else:
  with pytest.raises((Mark2Error,ProviderError)):invoke_role(store,task,'implementer',packet,[selected],provider=provider,route_id=selected['id'],operation_key='attempt')
 value=aggregate(store,task);assert value['provider_attempts']==1
 assert len(observations(store,task))>=3
 assert value['totals']['total_tokens']==(13 if outcome in {'success','invalid_tool'} else None)
 if outcome=='partial_timeout':assert value['totals']['input_tokens']==7
 if outcome in {'timeout','partial_timeout','invalid_tool'}:assert store.task(task)['status']=='UNCERTAIN'
 assert provider.calls==1

def test_journal_capture_crash_fallback_and_duplicate_ingestion_do_not_settle(project):
 store,task,_,_=setup(project)
 with store.transaction() as db:db.execute("INSERT INTO invocations VALUES(?,?,'uncertain',?,NULL,1,0,1)",('provider:crash',task,'hash'))
 event=store.artifact({'type':'turn.completed','usage':{'input_tokens':40,'output_tokens':4,'cached_input_tokens':10}})
 request=store.artifact({'model':'requested-only'})
 journal={'binding':{'task_id':task,'operation_key':'provider:crash','configuration_ref':'config-a','request_ref':request},'protocol':[event]}
 ref=store.artifact(journal)
 with store.transaction() as db:store.event(db,task,'provider_journal',operation_key='provider:crash',journal_ref=ref)
 assert aggregate(store,task)['totals']['total_tokens']==44
 journal_usage(store,ref,journal);journal_usage(store,ref,journal)
 assert len(observations(store,task))==1 and aggregate(store,task)['totals']['total_tokens']==44
 with store.connect() as db:assert db.execute('SELECT state FROM invocations').fetchone()[0]=='uncertain'

def test_legacy_invocations_remain_readable_and_unknown_attempts_count(project):
 store,task,_,_=setup(project)
 with store.transaction() as db:
  db.execute("INSERT INTO invocations VALUES(?,?,'complete',?,?,1,0,1)",('provider:old',task,'hash',canonical({'usage':{'input_tokens':3,'output_tokens':4}})))
  db.execute("INSERT INTO invocations VALUES(?,?,'uncertain',?,NULL,1,0,1)",('provider:lost',task,'hash'))
 value=aggregate(store,task)
 assert value['provider_attempts']==2 and value['known_partial_totals']['total_tokens']==7 and value['totals']['total_tokens'] is None

def test_observation_failure_cannot_undo_effect(project,monkeypatch):
 store,task,_,_=setup(project)
 import mark2.usage as usage
 monkeypatch.setattr(usage,'record',lambda *a,**k: (_ for _ in ()).throw(OSError('fixture')))
 assert best_effort(store,task,'provider:one',configuration_ref='config-a',source_event='result',disposition='complete') is None
 assert store.task(task)['status']=='READY_TO_BUILD'

@pytest.mark.parametrize('mode',['schema','sensitive','nested','json_reasoning','terminal_hang'])
def test_invalid_or_timed_out_jsonl_keeps_known_terminal_metering(project,tmp_path,monkeypatch,mode):
 from .test_provider_journal import setup as journal_setup,dispatch as journal_dispatch,KEY
 monkeypatch.setattr('mark2.providers.codex_subscription._dispatch_state_directory',lambda:tmp_path/'dispatch-state')
 values=journal_setup(project,tmp_path,mode)
 with pytest.raises(ProviderError):journal_dispatch(values)
 store,_,started,*_=values;task=started['task_id'];value=aggregate(store,task)
 assert value['totals']['input_tokens']==4 and value['totals']['output_tokens']==5
 assert value['totals']['total_tokens']==9
 with store.connect() as db:
  assert db.execute('SELECT state FROM invocations WHERE key=?',(KEY,)).fetchone()[0]=='uncertain'
  assert db.execute('SELECT status FROM budget_reservations WHERE operation_key=?',(KEY,)).fetchone()[0]=='uncertain'
 if mode=='terminal_hang':
  from mark2.recovery import reconcile_provider
  reconcile_provider(store,task,KEY,source='explicit fixture recovery')
  assert aggregate(store,task)['totals']['total_tokens']==9

@pytest.mark.parametrize('mode',['silent','partial'])
def test_timeout_without_metering_remains_unknown(project,tmp_path,monkeypatch,mode):
 from .test_provider_journal import setup as journal_setup,dispatch as journal_dispatch
 monkeypatch.setattr('mark2.providers.codex_subscription._dispatch_state_directory',lambda:tmp_path/'dispatch-state')
 values=journal_setup(project,tmp_path,mode)
 with pytest.raises(ProviderError):journal_dispatch(values)
 assert aggregate(values[0],values[2]['task_id'])['totals']['total_tokens'] is None

def test_estimates_remain_separate_from_provider_report(project):
 store,task,_,_=setup(project)
 put(store,task,usage=TokenUsage(input_tokens=10,output_tokens=3,evidence_status='estimated'))
 value=aggregate(store,task)
 assert value['totals']['total_tokens'] is None
 assert len(value['estimated_observations'])==1


@pytest.mark.parametrize('failure',['configuration','artifact'])
def test_metering_setup_failure_releases_workspace_without_admission(project,monkeypatch,failure):
 store,task,started,plan=setup(project);selected=route('implementer');packet=worker_packet(store,started,plan,selected)
 class Configured(Observer):
  def configuration(self):
   if failure=='configuration':raise OSError('fixture configuration')
   return {'metering_fixture':True}
 provider=Configured(lambda request:pytest.fail('must not invoke'))
 if failure=='artifact':
  original=store.artifact
  def fail(value,*a,**k):
   if value=={'metering_fixture':True}:raise OSError('fixture artifact')
   return original(value,*a,**k)
  monkeypatch.setattr(store,'artifact',fail)
 with pytest.raises(OSError):invoke_role(store,task,'implementer',packet,[selected],provider=provider,route_id=selected['id'],operation_key='setup-failure')
 with store.connect() as db:
  assert db.execute('SELECT count(*) FROM invocations').fetchone()[0]==0
  assert db.execute("SELECT count(*) FROM leases WHERE expires>?",(__import__('time').time(),)).fetchone()[0]==0
 assert provider.calls==0

def test_timing_failure_after_committed_patch_preserves_receipt_and_no_replay(project,monkeypatch):
 import mark2.telemetry as telemetry
 from .conftest import write_new
 store,task,started,_=setup(project)
 def fail(*a,**k):raise OSError('observer fails after patch commit')
 monkeypatch.setattr(telemetry,'record',fail)
 result=telemetry.observe_call(store,task,'worker_execution',lambda:write_new(store,started))
 assert (project/'value.txt').read_text()=='new\n' and result['telemetry_warning']
 with store.connect() as db:
  assert db.execute('SELECT count(*) FROM tool_receipts').fetchone()[0]==1
  assert db.execute("SELECT state FROM invocations WHERE key='write-1'").fetchone()[0]=='complete'
 assert store.read_artifact(result['receipt'])
