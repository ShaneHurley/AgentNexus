"""Scope routing, pause durability and risk preservation acceptance scenarios."""
import json
import threading
import sys
import pytest

from .conftest import authorized, write_new, run_check
from mark2.activation import activate, deactivate
from mark2.bootstrap import preview, apply
from mark2.continuation import checkpoint, resume
from mark2.errors import Mark2Error
from mark2.runtime import Runtime
from mark2.state import Store
from mark2.util import digest


def test_chat_stop_pauses_only_matching_tasks_and_blocks_new_routing(project):
 store=Store(project)
 activate(store,'chat','chat-a');activate(store,'chat','chat-b')
 _,_,first,_=authorized(project,chat_id='chat-a')
 _,_,second,_=authorized(project,chat_id='chat-b')
 report=deactivate(store,'chat','chat-a')
 assert [item['task_id'] for item in report['tasks']]==[first['task_id']]
 assert store.task(first['task_id'])['status']=='PAUSED'
 assert store.task(second['task_id'])['status']=='READY_TO_BUILD'
 assert store.task(second['task_id'])['epoch']==0
 with pytest.raises(Mark2Error) as error:Runtime(store).start('Another objective',[{'id':'A','statement':'result'}],chat_id='chat-a')
 assert error.value.code=='ACTIVATION_INACTIVE'
 assert Runtime(store).start('Independent objective',[{'id':'A','statement':'result'}],chat_id='chat-b')['activation']['scope_id']=='chat-b'
 with pytest.raises(Mark2Error):write_new(store,first)
 assert (project/'value.txt').read_text()=='old\n'
 write_new(store,second)


def test_chat_reactivation_preserves_task_and_rejects_old_scheduled_generation(project):
 store=Store(project);activate(store,'chat','chat-a')
 _,_,started,_=authorized(project,chat_id='chat-a')
 old=checkpoint(store,started['task_id'],'finish approved edit')
 stopped=deactivate(store,'chat','chat-a')['tasks'][0]
 with pytest.raises(Mark2Error):resume(store,started['task_id'],stopped['checkpoint'])
 activate(store,'chat','chat-a')
 with pytest.raises(Mark2Error):resume(store,started['task_id'],old['checkpoint'])
 saved=json.loads(store.read_artifact(stopped['checkpoint']))
 with pytest.raises(Mark2Error) as error:resume(store,started['task_id'],stopped['checkpoint'],scheduler_generation=saved['state_revision'])
 assert error.value.code=='WAKE_STALE'
 result=resume(Store(project),started['task_id'],stopped['checkpoint'])
 assert result['task_id']==started['task_id'] and result['status']=='READY_TO_BUILD'
 write_new(store,started)


def test_unapproved_intake_can_pause_and_resume_without_new_authority(project):
 store=Store(project);runtime=Runtime(store)
 started=runtime.start('Inspect requested code',[{'id':'A','statement':'cited source'}],request_type='question')
 stopped=deactivate(store,'task',started['task_id'])['tasks'][0]
 assert stopped['status']=='PAUSED'
 preserved=json.loads(store.read_artifact(stopped['checkpoint']))
 assert preserved['schema']=='pause-checkpoint/v1'
 activate(store,'task',started['task_id'])
 result=resume(store,started['task_id'],stopped['checkpoint'])
 assert result['status']=='READY'
 body=json.loads(store.task(started['task_id'])['body'])
 assert body['authorization_ref'] is None and body['original_request_hash']==started['brief']['original_request_hash']


def test_uncertainty_is_not_overwritten_by_deactivation(project):
 store,_,started,_=authorized(project)
 with store.control(started['task_id']) as (owner,fence):
  body=json.loads(store.task(started['task_id'])['body'])
  store.admit(started['task_id'],'unknown-effect',digest(b'fixture'),owner,fence,0,expected_plan_hash=body['plan_hash'],expected_authorization=body['authorization_ref'])
  store.uncertain(started['task_id'],'unknown-effect')
 stopped=deactivate(store,'task',started['task_id'])['tasks'][0]
 assert stopped['status']=='UNCERTAIN'
 assert store.task(started['task_id'])['status']=='UNCERTAIN'
 cp=json.loads(store.read_artifact(stopped['checkpoint']))
 assert cp['uncertain_operations']==['unknown-effect']
 activate(store,'task',started['task_id'])
 with pytest.raises(Mark2Error):resume(store,started['task_id'],stopped['checkpoint'])
 with store.connect() as db:assert db.execute("SELECT status FROM budget_reservations WHERE operation_key='unknown-effect'").fetchone()[0]=='uncertain'


def test_repository_stop_does_not_change_another_project(project,tmp_path):
 store=Store(project);activate(store,'repository','repository')
 first=Runtime(store).start('First project objective',[{'id':'A','statement':'result'}],chat_id='chat-a')
 other=tmp_path/'other';other.mkdir();tx=preview(other);apply(other,tx['transaction_id'],tx['expected_hash']);other_store=Store(other)
 independent=Runtime(other_store).start('Other project objective',[{'id':'A','statement':'result'}])
 stopped=deactivate(store,'repository','repository')
 assert store.task(first['task_id'])['status']=='PAUSED'
 assert other_store.task(independent['task_id'])['status']=='READY'
 with pytest.raises(Mark2Error):Runtime(store).start('Disabled project',[{'id':'A','statement':'result'}])
 activate(store,'repository','repository')
 assert resume(store,first['task_id'],stopped['tasks'][0]['checkpoint'])['status']=='READY'


def test_active_worker_observes_chat_deactivation_epoch(project,monkeypatch):
 import mark2.tools as tools
 store=Store(project);activate(store,'chat','chat-a')
 _,_,started,_=authorized(project,chat_id='chat-a',command=[sys.executable,'-c',"import time;time.sleep(10);print('TEXT_OK')"])
 entered=threading.Event();actual=tools.execute_argv;results=[];errors=[]
 def observed(*args,**kwargs):entered.set();return actual(*args,**kwargs)
 def run():
  try:results.append(run_check(store,started))
  except BaseException as error:errors.append(error)
 monkeypatch.setattr(tools,'execute_argv',observed)
 thread=threading.Thread(target=run);thread.start();assert entered.wait(3)
 stopped=deactivate(store,'chat','chat-a')['tasks'][0]
 thread.join(5)
 assert not thread.is_alive() and not errors
 assert stopped['status']=='UNCERTAIN' and store.task(started['task_id'])['status']=='UNCERTAIN'
 assert results[0]['details']['verification']['passed'] is False


def test_steering_retains_risk_size_and_observed_blast_radius(project):
 store,runtime,started,_=authorized(project,risk='high',size='M',paths=['value.txt','unrelated.txt'])
 write_new(store,started)
 checkpoint(store,started['task_id'],'continue after steering')
 previous=json.loads(store.task(started['task_id'])['body'])['route']
 runtime.steering(started['task_id'],'Adjust the label wording',[{'id':'AC-01','statement':'Updated wording follows the requirement'}])
 current=json.loads(store.task(started['task_id'])['body'])['route']
 assert current['risk']=='high' and current['size']=='M'
 assert current['blast_radius']==previous['blast_radius']
 assert (project/'value.txt').read_text()=='new\n'


def test_repeated_chat_stop_invalidates_older_task_activation_alias(project):
 store=Store(project)
 activate(store,'chat','chat-a')
 deactivate(store,'chat','chat-a')
 activate(store,'task','explicit-session')
 started=Runtime(store).start('Scoped objective',[{'id':'A','statement':'result'}],chat_id='chat-a',activation_id='explicit-session')
 assert started['activation']['scope_id']=='explicit-session'
 deactivate(store,'chat','chat-a')
 with pytest.raises(Mark2Error) as error:Runtime(store).start('Stale alias',[{'id':'A','statement':'result'}],chat_id='chat-a',activation_id='explicit-session')
 assert error.value.code=='ACTIVATION_INACTIVE'


def test_resume_of_repeated_pause_uses_latest_preserved_checkpoint(project):
 store=Store(project)
 started=Runtime(store).start('Read-only request',[{'id':'A','statement':'source'}],request_type='question')
 first=deactivate(store,'task',started['task_id'])['tasks'][0]
 second=deactivate(store,'task',started['task_id'])['tasks'][0]
 assert first['checkpoint']!=second['checkpoint']
 activate(store,'task',started['task_id'])
 with pytest.raises(Mark2Error):resume(store,started['task_id'],first['checkpoint'])
 assert resume(store,started['task_id'],second['checkpoint'])['status']=='READY'


def test_stop_barrier_survives_snapshot_failure_and_checkpoint_can_be_retried(project,monkeypatch):
 import mark2.activation as activation
 store,_,started,_=authorized(project)
 actual=activation.inventory
 def unavailable(*args,**kwargs):raise Mark2Error('SNAPSHOT_BOUND','injected oversized source')
 monkeypatch.setattr(activation,'inventory',unavailable)
 stopped=deactivate(store,'task',started['task_id'])['tasks'][0]
 assert stopped['checkpoint'] is None and stopped['checkpoint_error']=='SNAPSHOT_BOUND'
 assert store.task(started['task_id'])['status']=='PAUSED' and store.task(started['task_id'])['epoch']==1
 with pytest.raises(Mark2Error):write_new(store,started)
 monkeypatch.setattr(activation,'inventory',actual)
 cp=checkpoint(store,started['task_id'],'continue after source diagnostic')
 activate(store,'task',started['task_id'])
 assert resume(store,started['task_id'],cp['checkpoint'])['status']=='READY_TO_BUILD'


def test_task_alias_stop_after_chat_rebinding_creates_a_new_checkpoint(project):
 store=Store(project);activate(store,'task','alias-a')
 _,_,started,_=authorized(project,chat_id='chat-c',activation_id='alias-a')
 first=deactivate(store,'chat','chat-c')['tasks'][0]
 activate(store,'chat','chat-c');resume(store,started['task_id'],first['checkpoint'])
 assert json.loads(store.task(started['task_id'])['body'])['activation']['scope']=='chat'
 stopped=deactivate(store,'task','alias-a')['tasks'][0]
 assert stopped['task_id']==started['task_id'] and stopped['status']=='PAUSED' and stopped['checkpoint']


def test_narrower_activation_rebinds_existing_ready_task_coherently(project):
 store=Store(project);activate(store,'chat','chat-a')
 _,_,started,_=authorized(project,chat_id='chat-a')
 activate(store,'task',started['task_id'])
 body=json.loads(store.task(started['task_id'])['body'])
 assert body['activation']['scope']=='task' and body['activation']['scope_id']==started['task_id']
 write_new(store,started)
