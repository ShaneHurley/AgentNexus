"""Copied identities are archived; no prior authority becomes executable."""
import json
import shutil
import subprocess
import pytest
from mark2 import rebinding
from mark2.errors import Mark2Error
from mark2.history import History
from mark2.state import Store
from mark2.util import digest
from .conftest import authorized


def copied_project(project,tmp_path):
 store,_,started,_=authorized(project)
 History(store).add('Old private fact','lesson',{'value.txt':digest(b'old\n')})
 copy=tmp_path/'copy Ω'/project.name;copy.parent.mkdir();shutil.copytree(project,copy)
 return copy,store,started


def test_reviewed_rebind_preserves_old_private_bytes_and_starts_empty(project,tmp_path):
 target,original,started=copied_project(project,tmp_path)
 before={str(path.relative_to(target/'.mark2')):path.read_bytes() for path in (target/'.mark2').rglob('*') if path.is_file()}
 with pytest.raises(Mark2Error):Store(target)
 tx=rebinding.preview(target)
 assert json.loads((target/'.mark2/local.json').read_text())['project_id']==original.project_id
 result=rebinding.apply(target,tx['transaction_id'],tx['expected_hash']);fresh=Store(target)
 assert fresh.project_id!=original.project_id
 assert original.task(started['task_id'])['status']=='READY_TO_BUILD'
 archive=__import__('pathlib').Path(result['archive'])/'old'
 for relative,data in before.items():
  old=archive/relative
  if old.exists():assert old.read_bytes()==data
  else:assert (target/'.mark2'/relative).read_bytes()==data
 with fresh.connect() as db:
  for table in ('tasks','history_facts','authorizations','invocations','continuations'):
   assert db.execute('SELECT count(*) FROM '+table).fetchone()[0]==0
 assert rebinding.apply(target,tx['transaction_id'],tx['expected_hash'])['already_complete']


@pytest.mark.parametrize('after_move',[1,2,4])
def test_interrupted_archive_resumes_same_identity_transaction(project,tmp_path,monkeypatch,after_move):
 target,original,_=copied_project(project,tmp_path);tx=rebinding.preview(target)
 actual=rebinding._move;calls=[]
 def interrupt(*args):
  actual(*args);calls.append(args)
  if len(calls)==after_move:raise SystemExit('power interruption boundary')
 monkeypatch.setattr(rebinding,'_move',interrupt)
 with pytest.raises(SystemExit):rebinding.apply(target,tx['transaction_id'],tx['expected_hash'])
 monkeypatch.setattr(rebinding,'_move',actual)
 result=rebinding.apply(target,tx['transaction_id'],tx['expected_hash'])
 assert result['project_id']==tx['transaction']['new_binding']['project_id']!=original.project_id
 assert Store(target).project_id==result['project_id']


def test_stale_preview_and_same_root_cannot_rebind(project,tmp_path):
 with pytest.raises(Mark2Error) as error:rebinding.preview(project)
 assert error.value.code=='REBIND_UNNEEDED'
 target,_,_=copied_project(project,tmp_path);tx=rebinding.preview(target)
 (target/'.mark2/cache').mkdir();(target/'.mark2/cache/new').write_text('unreviewed bytes')
 with pytest.raises(Mark2Error) as error:rebinding.apply(target,tx['transaction_id'],tx['expected_hash'])
 assert error.value.code=='SETUP_STALE'
 assert not (target/'.mark2/exports'/('rebind-'+tx['transaction_id'])/'transaction.json').exists()


def test_archive_is_ignored_and_user_host_instructions_remain(project,tmp_path):
 target,_,_=copied_project(project,tmp_path)
 (target/'AGENTS.md').write_text('User edited instructions\n')
 subprocess.run(['git','init','-q',str(target)],check=True)
 tx=rebinding.preview(target);result=rebinding.apply(target,tx['transaction_id'],tx['expected_hash'])
 assert (target/'AGENTS.md').read_text()=='User edited instructions\n'
 relative=__import__('pathlib').Path(result['archive']).relative_to(target).as_posix()+'/old/local.json'
 assert subprocess.run(['git','-C',str(target),'check-ignore','--no-index','-q',relative]).returncode==0


def test_competing_previews_share_root_lock_and_cannot_poison_recovery(project,tmp_path,monkeypatch):
 import threading
 target,_,_=copied_project(project,tmp_path)
 first=rebinding.preview(target);second=rebinding.preview(target)
 entered=threading.Event();release=threading.Event();errors=[];actual=rebinding._move
 def hold(*args):
  entered.set();assert release.wait(5);actual(*args)
 def run():
  try:rebinding.apply(target,first['transaction_id'],first['expected_hash'])
  except BaseException as error:errors.append(error)
 monkeypatch.setattr(rebinding,'_move',hold)
 thread=threading.Thread(target=run);thread.start();assert entered.wait(3)
 try:
  with pytest.raises(Mark2Error) as error:rebinding.apply(target,second['transaction_id'],second['expected_hash'])
  assert error.value.code=='REBIND_BUSY'
  assert not (target/'.mark2/exports'/('rebind-'+second['transaction_id'])).exists()
 finally:release.set();thread.join(5)
 assert not errors and not thread.is_alive()
 assert Store(target).project_id==first['transaction']['new_binding']['project_id']
 assert rebinding.apply(target,first['transaction_id'],first['expected_hash'])['already_complete']


def test_pending_fresh_identity_cannot_start_work_until_origin_is_committed(project,tmp_path,monkeypatch):
 target,_,_=copied_project(project,tmp_path);tx=rebinding.preview(target)
 actual=rebinding.atomic_write
 def interrupt(path,data,*args,**kwargs):
  actual(path,data,*args,**kwargs)
  if path.name=='local.json':raise SystemExit('binding written before state origin')
 monkeypatch.setattr(rebinding,'atomic_write',interrupt)
 with pytest.raises(SystemExit):rebinding.apply(target,tx['transaction_id'],tx['expected_hash'])
 with pytest.raises(Mark2Error) as error:Store(target)
 assert error.value.code=='REBIND_PENDING'
 monkeypatch.setattr(rebinding,'atomic_write',actual)
 rebinding.apply(target,tx['transaction_id'],tx['expected_hash'])
 assert Store(target).project_id==tx['transaction']['new_binding']['project_id']


def test_interrupted_rebind_recovers_after_temporary_preview_is_lost(project,tmp_path,monkeypatch):
 target,_,_=copied_project(project,tmp_path);tx=rebinding.preview(target)
 actual=rebinding._move
 def interrupt(*args):actual(*args);raise SystemExit('first durable move')
 monkeypatch.setattr(rebinding,'_move',interrupt)
 with pytest.raises(SystemExit):rebinding.apply(target,tx['transaction_id'],tx['expected_hash'])
 (rebinding._transactions()/(tx['transaction_id']+'.json')).unlink()
 monkeypatch.setattr(rebinding,'_move',actual)
 result=rebinding.apply(target,tx['transaction_id'],tx['expected_hash'])
 assert result['project_id']==tx['transaction']['new_binding']['project_id']
 assert (target/'.mark2/exports'/('rebind-'+tx['transaction_id'])/'old/local.json').is_file()
