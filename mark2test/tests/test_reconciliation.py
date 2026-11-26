"""Observed effects settle exposure while cancellation/scope stops stay authoritative."""
import json
import pytest
from mark2.activation import activate, deactivate
from mark2.continuation import checkpoint, resume
from mark2.errors import Mark2Error
from mark2.recovery import reconcile_patch
from .conftest import authorized, write_new


@pytest.mark.parametrize('retained_receipt',[False,True])
@pytest.mark.parametrize('stop',['cancel','scope'])
def test_stopped_patch_reconciles_without_reviving_task(project,monkeypatch,stop,retained_receipt):
 import mark2.tools as tools
 store,runtime,started,_=authorized(project)
 task_id=started['task_id']
 actual_finish=store.finish
 def finish(*args,**kwargs):
  (runtime.cancel(task_id) if stop=='cancel' else deactivate(store,'task',task_id))
  if retained_receipt:return actual_finish(*args,**kwargs)
  raise SystemExit('effect committed before receipt')
 monkeypatch.setattr(store,'finish',finish)
 if retained_receipt:write_new(store,started)
 else:
  with pytest.raises(SystemExit):write_new(store,started)
 monkeypatch.setattr(tools,'atomic_write',lambda *a,**k:pytest.fail('effect repeated'))
 assert store.task(task_id)['status']=='UNCERTAIN'
 with store.connect() as db:
  old_receipts=[tuple(row) for row in db.execute('SELECT * FROM tool_receipts')]
  remaining=store.task(task_id)['remaining']
 report=reconcile_patch(store,task_id,'write-1')
 assert report['task_status']==('CANCELLED' if stop=='cancel' else 'PAUSED')
 assert report['effect_repeated'] is False
 assert store.task(task_id)['remaining']==remaining
 assert (project/'value.txt').read_text()=='new\n'
 with store.connect() as db:
  assert db.execute("SELECT status FROM budget_reservations WHERE operation_key='write-1'").fetchone()[0]=='settled'
  if old_receipts:assert [tuple(row) for row in db.execute('SELECT * FROM tool_receipts')]==old_receipts
  assert db.execute('SELECT count(*) FROM tool_receipts').fetchone()[0]==1
 assert reconcile_patch(store,task_id,'write-1')['status']=='ALREADY_RECONCILED'
 with pytest.raises(Mark2Error):write_new(store,started)
 if stop=='scope':
  saved=checkpoint(store,task_id,'continue remaining verification')
  activate(store,'task',task_id)
  assert resume(store,task_id,saved['checkpoint'])['status']=='READY_TO_BUILD'
 else:
  assert json.loads(store.task(task_id)['body'])['cancel_requested']


def test_external_change_keeps_uncertainty_and_reservation(project,monkeypatch):
 import mark2.tools as tools
 store,_,started,_=authorized(project)
 actual=tools.atomic_write
 def crash(*args,**kwargs):actual(*args,**kwargs);raise SystemExit()
 monkeypatch.setattr(tools,'atomic_write',crash)
 with pytest.raises(SystemExit):write_new(store,started)
 (project/'unrelated.txt').write_text('external edit\n')
 with pytest.raises(Mark2Error) as error:reconcile_patch(store,started['task_id'],'write-1')
 assert error.value.code=='RECONCILIATION_REQUIRED'
 assert store.task(started['task_id'])['status']=='UNCERTAIN'
 with store.connect() as db:assert db.execute("SELECT status FROM budget_reservations WHERE operation_key='write-1'").fetchone()[0]=='uncertain'
