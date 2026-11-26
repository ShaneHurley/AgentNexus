"""Project deny paths apply to indirect verification snapshot reads too."""
import json
import sys
import pytest
from .conftest import prepared,write_new,run_check
from mark2.errors import Mark2Error


def setup_denied(project, *, require_secret=False):
 (project/'private').mkdir();(project/'private/secret.txt').write_text('MUST_NOT_COPY')
 policy=project/'.mark2/policies.json';value=json.loads(policy.read_text());value['deny_paths']=['private'];policy.write_text(json.dumps(value))
 command=[sys.executable,'-c',"from pathlib import Path; assert not Path('private').exists(); assert Path('value.txt').read_text()=='new\\n'; print('TEXT_OK')"]
 store,runtime,started,plan=prepared(project,command=command)
 if require_secret:plan['checks'][0]['required_inputs'].append('private/secret.txt')
 pin=runtime.submit_plan(plan)['plan_hash'];runtime.authorize(started['task_id'],pin,source='explicit deny-path fixture',execution_mode='local')
 write_new(store,started)
 return store,started


def test_verification_snapshot_omits_denied_files_and_records_coverage(project):
 store,started=setup_denied(project);result=run_check(store,started)
 assert result['details']['verification']['passed']
 assert result['details']['policy_excluded_inputs']==['private/secret.txt']
 assert 'private/secret.txt' not in result['details']['snapshot_inputs']
 assert result['details']['executed_input_changes']==[]
 assert (project/'private/secret.txt').read_text()=='MUST_NOT_COPY'


def test_required_denied_input_rejected_before_admission(project):
 store,started=setup_denied(project,require_secret=True)
 with pytest.raises(Mark2Error) as error:run_check(store,started)
 assert error.value.code=='PROJECT_DENIED'
 with store.connect() as db:assert db.execute("SELECT count(*) FROM invocations WHERE key='check-1'").fetchone()[0]==0


def test_denied_convention_never_enters_worker_profile(project):
 from mark2.context import profile_context
 from mark2.util import digest
 (project/'GUIDE.md').write_text('PRIVATE_CONVENTION_TEXT')
 profile=project/'.mark2/project.json';value=json.loads(profile.read_text());value['conventions']=[{'rule':'PRIVATE_RULE','source':'GUIDE.md','source_hash':digest((project/'GUIDE.md').read_bytes()),'confidence':'observed'}];profile.write_text(json.dumps(value))
 policy=project/'.mark2/policies.json';value=json.loads(policy.read_text());value['deny_paths']=['GUIDE.md'];policy.write_text(json.dumps(value))
 store,_,started,_=prepared(project)
 body=json.loads(store.task(started['task_id'])['body']);compiled=profile_context(store,body)
 assert compiled['convention_sources']==[] and compiled['project_profile']['conventions']==[]
 assert 'PRIVATE_' not in json.dumps(compiled)


def test_denied_scope_cannot_be_read_into_baseline_artifact(project):
 policy=project/'.mark2/policies.json';value=json.loads(policy.read_text());value['deny_paths']=['value.txt'];policy.write_text(json.dumps(value))
 store,runtime,started,plan=prepared(project)
 with pytest.raises(Mark2Error) as error:runtime.submit_plan(plan)
 assert error.value.code=='PROJECT_DENIED'
 assert store.task(started['task_id'])['status']=='READY'


def test_reviewer_cannot_receive_denied_decisive_source(project):
 from mark2.review import review_packet
 store,started=setup_denied(project,require_secret=True)
 with pytest.raises(Mark2Error) as error:review_packet(store,started['task_id'])
 assert error.value.code=='PROJECT_DENIED'


def test_fresh_context_and_history_omit_denied_conventions_facts_and_symbols(project):
 from mark2.context import fresh_context
 from mark2.history import History
 from mark2.state import Store
 from mark2.util import digest
 (project/'private.py').write_text('def PRIVATE_SYMBOL(): return 42\n')
 profile=project/'.mark2/project.json';value=json.loads(profile.read_text());value['conventions']=[{'rule':'PRIVATE_RULE','source':'private.py','source_hash':digest((project/'private.py').read_bytes()),'confidence':'observed'}];profile.write_text(json.dumps(value))
 store=Store(project);sources={'private.py':digest((project/'private.py').read_bytes())}
 History(store).add('PRIVATE_HISTORY','convention',sources)
 policy=project/'.mark2/policies.json';value=json.loads(policy.read_text());value['deny_paths']=['private.py'];policy.write_text(json.dumps(value))
 context=fresh_context(store)
 assert 'PRIVATE_' not in json.dumps(context) and 'private.py' not in json.dumps(context)
 assert History(store).lookup_facts(store.project_id,sources)==[]


@pytest.mark.parametrize('prefix',['./private','private/','/private','private/../public','private//secret','C:\\private'])
def test_invalid_policy_prefixes_fail_closed(project,prefix):
 from mark2.policy import restrictions
 from mark2.state import Store
 policy=project/'.mark2/policies.json';value=json.loads(policy.read_text());value['deny_paths']=[prefix];policy.write_text(json.dumps(value))
 with pytest.raises(Mark2Error) as error:restrictions(Store(project))
 assert error.value.code=='POLICY_INVALID'


def test_case_and_unicode_aliases_cannot_weaken_denial(project):
 from mark2.policy import denied
 from mark2.util import confined
 assert denied('PRIVATE/secret.txt',{'deny_paths':['private']})
 assert denied('cafe\u0301/secret.txt',{'deny_paths':['CAFÉ']})
 assert not denied('privately/public.txt',{'deny_paths':['private']})
 with pytest.raises(Mark2Error) as error:confined(project,'.MARK2/state.sqlite3')
 assert error.value.code=='PROTECTED_PATH'


def test_inventory_excludes_protected_case_aliases_and_git_pointer_files(tmp_path):
 from mark2.project import inventory
 root=tmp_path/'aliases';root.mkdir()
 (root/'.MARK2').mkdir();(root/'.MARK2/secret').write_text('private runtime')
 (root/'.GIT').write_text('gitdir: /private/path')
 (root/'public.txt').write_text('public')
 assert set(inventory(root))=={'public.txt'}
