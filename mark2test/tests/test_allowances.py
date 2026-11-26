"""Explicit post-wait authority renewals preserve task, evidence and scope."""
from datetime import datetime,timedelta,timezone
import json
import time
import pytest

from .conftest import authorized, write_new, run_check, alignment
from mark2.acceptance import accept
from mark2.allowances import renew
from mark2.authority import Authority
from mark2.continuation import checkpoint, resume
from mark2.contracts import plan_hash
from mark2.errors import Mark2Error


def test_expired_grant_can_checkpoint_but_cannot_execute_without_new_authority(project,monkeypatch):
 import mark2.authority as authority
 class FutureDatetime(datetime):
  @classmethod
  def now(cls,tz=None):return datetime.now(tz)+timedelta(days=1)
 store,_,started,_=authorized(project)
 monkeypatch.setattr(authority,'datetime',FutureDatetime)
 saved=checkpoint(store,started['task_id'],'wait for supported quota metadata')
 assert saved['checkpoint']
 with pytest.raises(Mark2Error) as error:write_new(store,started)
 assert error.value.code=='AUTHORIZATION_EXPIRED'


def test_explicit_renewal_preserves_old_grant_and_verified_work(project,monkeypatch):
 import mark2.authority as authority
 import mark2.allowances as allowances
 class FutureDatetime(datetime):
  @classmethod
  def now(cls,tz=None):return datetime.now(tz)+timedelta(days=1)
 store,runtime,started,plan=authorized(project)
 write_new(store,started);checked=run_check(store,started);runtime.complete_item(started['task_id'],'W-1')
 checkpoint(store,started['task_id'],'resume after long wait')
 body=json.loads(store.task(started['task_id'])['body']);old_id=body['authorization_ref']
 with store.connect() as db:old_grant=db.execute('SELECT body FROM authorizations WHERE id=?',(old_id,)).fetchone()[0]
 with store.transaction() as db:db.execute('UPDATE tasks SET deadline=? WHERE id=?',(time.time()-1,started['task_id']))
 monkeypatch.setattr(authority,'datetime',FutureDatetime);monkeypatch.setattr(allowances,'datetime',FutureDatetime)
 with pytest.raises(Mark2Error):Authority(store,started['task_id']).records()
 updated=renew(store,started['task_id'],plan_hash(plan),source='operator explicitly authorizes a new bounded continuation cycle',additional_operations=4,max_seconds=300)
 assert updated['authorization_ref']!=old_id and updated['scope_changed'] is False and updated['billing_changed'] is False
 assert updated['checkpoint']
 with store.connect() as db:
  assert db.execute('SELECT body FROM authorizations WHERE id=?',(old_id,)).fetchone()[0]==old_grant
  fresh=json.loads(db.execute('SELECT body FROM authorizations WHERE id=?',(updated['authorization_ref'],)).fetchone()[0])
 original=json.loads(old_grant)
 for key in ['scope','roles','tools','plan_hash','execution_mode','additional_cash_allowance_usd']:
  assert fresh[key]==original[key]
 assert resume(store,started['task_id'],updated['checkpoint'])['status']=='READY_TO_BUILD'
 accepted=accept(store,started['task_id'],alignment=alignment(store,started,checked['receipt']))
 assert accepted['status']=='ACCEPTED' and accepted['artifact']
 assert (project/'value.txt').read_text()=='new\n'


@pytest.mark.parametrize('source,operations,seconds',[
 ('',2,300),('operator',-1,300),('operator',True,300),('operator',2,0),('operator',10001,300),('operator',2,18001)])
def test_renewal_requires_explicit_bounded_authority(project,source,operations,seconds):
 store,_,started,plan=authorized(project)
 with pytest.raises(Mark2Error):renew(store,started['task_id'],plan_hash(plan),source=source,additional_operations=operations,max_seconds=seconds)


def test_cancellation_or_uncertainty_cannot_be_renewed_into_execution(project):
 store,runtime,started,plan=authorized(project)
 runtime.cancel(started['task_id'])
 with pytest.raises(Mark2Error):renew(store,started['task_id'],plan_hash(plan),source='operator',additional_operations=2,max_seconds=300)
 assert json.loads(store.task(started['task_id'])['body'])['cancel_requested'] is True
