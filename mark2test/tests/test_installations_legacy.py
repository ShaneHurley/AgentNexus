"""Read-only resolution of synthetic older installations; never opens old task state."""
import json
from pathlib import Path
import shutil
import sys

import pytest
import mark2
from mark2.errors import Mark2Error
from mark2.installations import inspect_installation, selected_installation
from mark2.state import Store
from mark2.runtime import Runtime
from mark2.util import digest


def old_pin(project,tmp_path):
    package=tmp_path/'preserved package'/'mark2'
    shutil.copytree(Path(mark2.__file__).parent,package,ignore=shutil.ignore_patterns('__pycache__'))
    manifest=package/'resources/manifest.json';value=json.loads(manifest.read_text())
    for name in ('schemas/worker-result.v2.json','schemas/worker-task.v4.json'):
        (package/'resources'/name).unlink();value['assets'].pop(name)
    value['compatible_schemas']=[name for name in value['compatible_schemas'] if name not in {'worker-result/v2','worker-task/v4'}]
    manifest.write_text(json.dumps(value))
    python=tmp_path/'preserved python';python.symlink_to(sys.executable)
    pin=inspect_installation(package,historical=True,executable=str(python))
    store=Store(project);started=Runtime(store).start('Inspect preserved fixture',[{'id':'AC-1','statement':'No execution'}],request_type='question')
    ref=store.artifact(pin)
    with store.transaction() as db:
        row=db.execute('SELECT body FROM tasks WHERE id=?',(started['task_id'],)).fetchone();body=json.loads(row[0]);body['installation_ref']=ref
        db.execute('UPDATE tasks SET body=? WHERE id=?',(json.dumps(body),started['task_id']))
    return store,started['task_id'],package,pin


def test_historical_pin_resolves_old_assets_and_interpreter_without_execution(project,tmp_path,monkeypatch):
    store,task,package,pin=old_pin(project,tmp_path)
    def no_execution(*args,**kwargs):pytest.fail('Read-only pin lookup must never execute the preserved interpreter')
    monkeypatch.setattr('subprocess.Popen',no_execution)
    result=selected_installation(store,task)
    assert result['launch_argv']==pin['launch_argv'] and result['launch_argv'][0]!=sys.executable
    assert result['resource_hash']==pin['resource_hash']
    with pytest.raises(Mark2Error) as error:inspect_installation(package)
    assert error.value.code=='INSTALLATION_MANIFEST'  # Upgrade validation remains strict.


@pytest.mark.parametrize('change',['resource','runtime','argv','core_asset','missing_python'])
def test_historical_resolution_still_rejects_drift(project,tmp_path,change):
    store,task,package,pin=old_pin(project,tmp_path)
    if change=='resource':
        p=package/'resources/roles/implementer.md';p.write_text(p.read_text()+'\nchanged\n')
    elif change=='runtime':
        p=package/'runtime.py';p.write_text(p.read_text()+'\n# changed\n')
    elif change=='core_asset':
        p=package/'resources/manifest.json';v=json.loads(p.read_text());v['assets'].pop('state-compatibility.json');p.write_text(json.dumps(v))
        pin['resource_hash']=digest(v)
    elif change=='missing_python':Path(pin['launch_argv'][0]).unlink()
    else:pin['launch_argv'][3]='print("never execute mutated launcher")'
    if change in {'core_asset','argv'}:
        with store.transaction() as db:
            row=db.execute('SELECT body FROM tasks WHERE id=?',(task,)).fetchone();body=json.loads(row[0]);body['installation_ref']=store.artifact(pin)
            db.execute('UPDATE tasks SET body=? WHERE id=?',(json.dumps(body),task))
    with pytest.raises(Mark2Error):selected_installation(store,task)
