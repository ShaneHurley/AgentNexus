"""Exact implementation pins survive copy and reject drift or hot replacement."""
from pathlib import Path
import json
import shutil
import pytest

from .conftest import authorized,write_new
from mark2 import resources
from mark2.errors import Mark2Error
from mark2.util import digest


def copy_package(tmp_path):
 source=Path(__file__).resolve().parents[1]/'src/mark2'
 target=tmp_path/'copied package Ω'
 shutil.copytree(source,target,ignore=shutil.ignore_patterns('__pycache__'))
 return target


def test_runtime_pin_is_content_based_and_independent_of_checkout_path(tmp_path,monkeypatch):
 expected=resources.resource_hash()
 package=copy_package(tmp_path)
 monkeypatch.setattr(resources,'files',lambda package_name:package)
 assert resources.resource_hash()==expected
 assert resources.validate_resources()['runtime_hash']


@pytest.mark.parametrize('change,expected_code',[('edit','RUNTIME_HASH'),('extra','RUNTIME_FILES'),('missing','RUNTIME_FILES')])
def test_changed_runtime_modules_cannot_inherit_old_resource_pin(tmp_path,monkeypatch,change,expected_code):
 resources.resource_hash();package=copy_package(tmp_path)
 if change=='edit':
  path=package/'util.py';path.write_text(path.read_text()+'\n# unreviewed replacement\n')
 elif change=='extra':(package/'unreviewed_module.py').write_text('pass\n')
 else:(package/'util.py').unlink()
 monkeypatch.setattr(resources,'files',lambda package_name:package)
 with pytest.raises(Mark2Error) as error:resources.resource_hash()
 assert error.value.code==expected_code


def test_rebuilding_files_in_place_requires_new_runtime_process(tmp_path,monkeypatch):
 resources.resource_hash();package=copy_package(tmp_path)
 path=package/'util.py';path.write_text(path.read_text()+'\n# rebuilt version\n')
 declaration_path=package/'resources/runtime-integrity.json'
 declaration=json.loads(declaration_path.read_text());declaration['files']['util.py']=digest(path.read_bytes())
 declaration_path.write_text(json.dumps(declaration,indent=2)+'\n')
 manifest_path=package/'resources/manifest.json';manifest=json.loads(manifest_path.read_text())
 manifest['assets']['runtime-integrity.json']=digest(declaration_path.read_bytes());manifest_path.write_text(json.dumps(manifest,indent=2)+'\n')
 monkeypatch.setattr(resources,'files',lambda package_name:package)
 with pytest.raises(Mark2Error) as error:resources.resource_hash()
 assert error.value.code=='RUNTIME_RESTART_REQUIRED'


def test_running_installation_is_not_a_mutable_worker_scope(project,monkeypatch):
 import mark2.authority as authority
 store,_,started,_=authorized(project)
 monkeypatch.setattr(authority,'KIT_ROOT',project)
 with pytest.raises(Mark2Error) as error:write_new(store,started)
 assert error.value.code=='RUNTIME_MUTATION_DENIED'
 assert (project/'value.txt').read_text()=='old\n'
 with store.connect() as db:assert db.execute('SELECT count(*) FROM invocations').fetchone()[0]==0


def test_installed_package_root_does_not_include_sibling_repositories(tmp_path):
 from mark2.project import installation_root
 module=tmp_path/'site'/'mark2'/'project.py'
 assert installation_root(module)==(tmp_path/'site'/'mark2').resolve()
 assert not (tmp_path/'repository').resolve().is_relative_to(installation_root(module))
 source=tmp_path/'kit'/'src'/'mark2'/'project.py'
 assert installation_root(source)==(tmp_path/'kit').resolve()
