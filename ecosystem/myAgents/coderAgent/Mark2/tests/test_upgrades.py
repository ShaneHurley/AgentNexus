"""Install selection preserves active task pins and never rolls back authority."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import pytest
from mark2 import upgrades
from mark2.errors import Mark2Error
from mark2.installations import current_installation, selected_installation, inspect_installation
from mark2.runtime import Runtime
from mark2.state import Store
from mark2.util import digest
from .conftest import authorized, write_new


def candidate_package(tmp_path):
 import mark2
 package=tmp_path/'release 0.1.1 Ω'/'src'/'mark2';package.parent.mkdir(parents=True)
 shutil.copytree(Path(mark2.__file__).parent,package,ignore=shutil.ignore_patterns('__pycache__'))
 init=package/'__init__.py';init.write_text(init.read_text().replace('0.1.0','0.1.1'))
 runtime_path=package/'resources/runtime-integrity.json';runtime=json.loads(runtime_path.read_text())
 runtime['runtime_version']='0.1.1';runtime['files']['__init__.py']=digest(init.read_bytes());runtime_path.write_text(json.dumps(runtime,indent=2)+'\n')
 manifest_path=package/'resources/manifest.json';manifest=json.loads(manifest_path.read_text())
 manifest['package_version']='0.1.1';manifest['assets']['runtime-integrity.json']=digest(runtime_path.read_bytes());manifest_path.write_text(json.dumps(manifest,indent=2)+'\n')
 return package


def test_upgrade_selects_new_tasks_preserves_old_run_and_rollback_keeps_new_evidence(project,tmp_path):
 store,_,started,_=authorized(project);old=current_installation();candidate=candidate_package(tmp_path)
 with store.connect() as db:before=[tuple(row) for row in db.execute('SELECT * FROM authorizations')]
 tx=upgrades.preview(store,candidate)
 assert selected_installation(store)['resource_hash']==old['resource_hash']
 selected=upgrades.apply(store,tx['transaction_id'],tx['expected_hash'])
 assert selected['state_restored'] is False
 assert selected_installation(store)['package_version']=='0.1.1'
 assert selected_installation(store,started['task_id'])['resource_hash']==old['resource_hash']
 assert upgrades.apply(Store(project),tx['transaction_id'],tx['expected_hash'])['installation_ref']==selected['installation_ref']
 # The preserved runtime can still finish its existing exact plan.
 write_new(store,started)
 with pytest.raises(Mark2Error) as error:Runtime(store).start('Old process new objective',[{'id':'A','statement':'result'}])
 assert error.value.code=='INSTALLATION_SELECTION'
 invocation=selected['launch_argv']+['start','--project',str(project),'--objective','New version objective','--criterion','source evidence','--request-type','question']
 result=subprocess.run(invocation,text=True,capture_output=True,check=True)
 newer=json.loads(result.stdout)['task_id']
 assert Store(project).task(newer)['status']=='READY'
 assert selected_installation(store,newer)['package_version']=='0.1.1'
 rollback=upgrades.preview(Store(project),old['package']);upgrades.apply(Store(project),rollback['transaction_id'],rollback['expected_hash'])
 assert selected_installation(Store(project))['package_version']=='0.1.0'
 assert Store(project).task(newer)['status']=='READY'
 assert (project/'value.txt').read_text()=='new\n'
 with store.connect() as db:assert [tuple(row) for row in db.execute('SELECT * FROM authorizations')]==before
 assert selected_installation(store,newer)['package_version']=='0.1.1'


def test_stale_authority_and_candidate_drift_block_switch(project,tmp_path):
 store,_,started,_=authorized(project);candidate=candidate_package(tmp_path)
 tx=upgrades.preview(store,candidate);write_new(store,started)
 with pytest.raises(Mark2Error) as error:upgrades.apply(store,tx['transaction_id'],tx['expected_hash'])
 assert error.value.code=='SETUP_STALE'
 tx=upgrades.preview(store,candidate);(candidate/'util.py').write_text('unreviewed replacement')
 with pytest.raises(Mark2Error) as error:upgrades.apply(store,tx['transaction_id'],tx['expected_hash'])
 assert error.value.code=='INSTALLATION_HASH'
 assert selected_installation(store)['package_version']=='0.1.0'


def test_busy_worker_and_future_schema_cannot_upgrade(project,tmp_path):
 store,_,started,_=authorized(project);candidate=candidate_package(tmp_path)
 tx=upgrades.preview(store,candidate)
 fence=store.acquire(started['task_id'],'active-worker')
 with pytest.raises(Mark2Error) as error:upgrades.apply(store,tx['transaction_id'],tx['expected_hash'])
 assert error.value.code=='LEASE_BUSY'
 store.release(started['task_id'],'active-worker',fence)
 with store.connect() as db:db.execute('PRAGMA user_version=2')
 with pytest.raises(Mark2Error) as error:upgrades.preview(store,candidate)
 assert error.value.code=='STATE_VERSION'
 with store.connect() as db:assert db.execute('PRAGMA user_version').fetchone()[0]==2


@pytest.mark.parametrize('boundary',['before_binding','after_binding'])
def test_interrupted_selection_recovery_retains_state_and_trial(project,tmp_path,monkeypatch,boundary):
 store,_,started,_=authorized(project);candidate=candidate_package(tmp_path);tx=upgrades.preview(store,candidate)
 actual=upgrades.atomic_write
 def interrupt(path,data,*args,**kwargs):
  if Path(path).name=='local.json':
   if boundary=='before_binding':raise SystemExit('before selection')
   actual(path,data,*args,**kwargs);raise SystemExit('after selection')
  return actual(path,data,*args,**kwargs)
 monkeypatch.setattr(upgrades,'atomic_write',interrupt)
 with pytest.raises(SystemExit):upgrades.apply(store,tx['transaction_id'],tx['expected_hash'])
 monkeypatch.setattr(upgrades,'atomic_write',actual)
 result=upgrades.apply(Store(project),tx['transaction_id'],tx['expected_hash'])
 assert Path(result['validated_copy']).is_file()
 assert Store(project).task(started['task_id'])['status']=='READY_TO_BUILD'
 assert selected_installation(store,started['task_id'])['package_version']=='0.1.0'


def test_candidate_missing_persisted_contract_does_not_switch(project,tmp_path):
 store,_,_,_=authorized(project);candidate=candidate_package(tmp_path)
 manifest_path=candidate/'resources/manifest.json';manifest=json.loads(manifest_path.read_text())
 (candidate/'resources/schemas/authorization.v1.json').unlink();del manifest['assets']['schemas/authorization.v1.json'];manifest_path.write_text(json.dumps(manifest))
 with pytest.raises(Mark2Error) as error:upgrades.preview(store,candidate)
 assert error.value.code=='INSTALLATION_MANIFEST'
 assert selected_installation(store)['package_version']=='0.1.0'


def test_undeclared_integrity_asset_and_wrong_caller_selection_are_rejected(project,tmp_path):
 store=Store(project);candidate=candidate_package(tmp_path)
 command=inspect_installation(candidate)['launch_argv']+['installation','--project',str(project)]
 result=subprocess.run(command,text=True,capture_output=True)
 assert result.returncode==3 and json.loads(result.stdout)['error']['code']=='INSTALLATION_UNKNOWN'
 manifest_path=candidate/'resources/manifest.json';manifest=json.loads(manifest_path.read_text())
 del manifest['assets']['runtime-integrity.json'];manifest_path.write_text(json.dumps(manifest))
 with pytest.raises(Mark2Error) as error:inspect_installation(candidate)
 assert error.value.code=='INSTALLATION_MANIFEST'


def test_upgrade_schema_references_cannot_retrieve_network_or_local_files(project,tmp_path,monkeypatch):
 import urllib.request
 store=Store(project);candidate=candidate_package(tmp_path)
 schema_path=candidate/'resources/schemas/authorization.v1.json';schema=json.loads(schema_path.read_text());schema['$ref']='https://invalid.example/private.json'
 schema_path.write_text(json.dumps(schema));manifest_path=candidate/'resources/manifest.json';manifest=json.loads(manifest_path.read_text());manifest['assets']['schemas/authorization.v1.json']=digest(schema_path.read_bytes());manifest_path.write_text(json.dumps(manifest))
 monkeypatch.setattr(urllib.request,'urlopen',lambda *a,**k:pytest.fail('upgrade attempted external retrieval'))
 with pytest.raises(Mark2Error) as error:upgrades.preview(store,candidate)
 assert error.value.code=='INSTALLATION_SCHEMA'
 assert selected_installation(store)['package_version']=='0.1.0'


def test_selected_upgrade_recovers_without_temporary_preview(project,tmp_path,monkeypatch):
 store=Store(project);candidate=candidate_package(tmp_path);tx=upgrades.preview(store,candidate)
 actual=upgrades.atomic_write
 def interrupt(path,data,*args,**kwargs):
  actual(path,data,*args,**kwargs)
  if path.name=='local.json':raise SystemExit('selection published')
 monkeypatch.setattr(upgrades,'atomic_write',interrupt)
 with pytest.raises(SystemExit):upgrades.apply(store,tx['transaction_id'],tx['expected_hash'])
 (upgrades._transactions()/(tx['transaction_id']+'.json')).unlink()
 monkeypatch.setattr(upgrades,'atomic_write',actual)
 result=upgrades.apply(Store(project),tx['transaction_id'],tx['expected_hash'])
 assert result['state_restored'] is False and selected_installation(Store(project))['package_version']=='0.1.1'
