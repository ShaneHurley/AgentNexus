import copy
import json
from datetime import datetime,timedelta,timezone
import sqlite3
import sys
import time
import pytest
from .conftest import prepared,authorized,write_new,run_check,alignment
from mark2.acceptance import accept
from mark2.authority import Authority
from mark2.bootstrap import preview,apply,uninstall,inspect
from mark2.continuation import checkpoint,resume,eligible_time
from mark2.contracts import validate,plan_hash
from mark2.context import RepetitionGuard,fresh_context
from mark2.errors import Mark2Error
from mark2.history import History
from mark2.intake import brief
from mark2.planning import validate_plan
from mark2.project import inventory,snapshot
from mark2.resources import load,validate_resources
from mark2.routing import assess,select_route
from mark2.runtime import Runtime
from mark2.state import Store
from mark2.tools import Gateway
from mark2.util import canonical,digest,relative


def test_small_real_gateway_result_and_preserved_dirty_file(project):
 store,runtime,started,plan=authorized(project)
 write_new(store,started);runtime.complete_item(started['task_id'],'W-1')
 checked=run_check(store,started)
 result=accept(store,started['task_id'],alignment=alignment(store,started,checked['receipt']))
 assert result['status']=='ACCEPTED'
 assert result['evidence_tier']=='OFFLINE_VERIFIED_LOCAL_UNISOLATED'
 assert result['provider_live_certified'] is False
 assert (project/'unrelated.txt').read_text()=='preserve\n'
 assert Store(project).task(started['task_id'])['status']=='ACCEPTED'

@pytest.mark.parametrize('bad',['../escape','/absolute','a/../b','a//b','./a','C:/escape','a\\b','.','a/'])
def test_normalized_paths(bad):
 with pytest.raises(Mark2Error):relative(bad)


def test_contracts_reject_authority_extras_versions_and_nonfinite():
 profile=load('profiles/default.json');validate(profile)
 with pytest.raises(Mark2Error):validate({**profile,'extra_permission':True})
 with pytest.raises(Mark2Error):validate({**profile,'schema':'runtime-profile/v99'})
 with pytest.raises(Mark2Error):validate({**profile,'additional_cash_allowance_usd':float('nan')})
 assert validate_resources()['assets']>=56


def test_schema_examples_and_nested_payloads_closed(project):
 _,_,_,plan=prepared(project);validate(plan)
 plan['checks'][0]['environment']['shell']='yes'
 with pytest.raises(Mark2Error):validate(plan)

@pytest.mark.parametrize('mutation,code',[
 (lambda p:p['unresolved_decisions'].append('choose architecture'),'DESIGN_UNRESOLVED'),
 (lambda p:p['tasks'][0]['dependencies'].append('W-1'),'PLAN_DEPENDENCY'),
 (lambda p:p['methods'].clear(),'CRITERION_COVERAGE'),
 (lambda p:p['checks'][0]['method_refs'].clear(),'METHOD_COVERAGE'),
 (lambda p:p['checks'][0]['expectations'].__setitem__(0,{'kind':'test_count_min','path':None,'value':'not a number'}),'EXPECTATION_INVALID'),
 (lambda p:p['checks'][0]['expectations'].__setitem__(0,{'kind':'file_equals','path':None,'value':'x'}),'EXPECTATION_INVALID'),
])
def test_plan_negative_cases(project,mutation,code):
 _,_,_,plan=prepared(project);mutation(plan)
 with pytest.raises(Mark2Error) as e:validate_plan(plan)
 assert e.value.code==code


def test_hash_set_normalization_and_command_order(project):
 _,_,_,plan=prepared(project,paths=['value.txt','unrelated.txt'])
 other=copy.deepcopy(plan);other['scope'].reverse();other['required_writes'].reverse();other['tasks'].reverse()
 assert plan_hash(other)==plan_hash(plan)
 other['checks'][0]['argv'].reverse()
 assert plan_hash(other)!=plan_hash(plan)


def test_cycle_and_overlap(project):
 _,_,_,plan=prepared(project,paths=['value.txt','unrelated.txt']);plan['tasks'][0]['dependencies']=['W-2']
 with pytest.raises(Mark2Error,match='cycle'):validate_plan(plan)
 plan['tasks'][0]['dependencies']=[];plan['tasks'][1]['ownership']=['value.txt']
 with pytest.raises(Mark2Error,match='One task owner'):validate_plan(plan)


def test_dependencies_enforced_before_mutation(project):
 store,runtime,started,_=authorized(project,paths=['value.txt','unrelated.txt'])
 with pytest.raises(Mark2Error) as e:write_new(store,started,'unrelated.txt','W-2','other\n')
 assert e.value.code=='DEPENDENCY_PENDING'
 assert (project/'unrelated.txt').read_text()=='preserve\n'
 write_new(store,started);runtime.complete_item(started['task_id'],'W-1')
 write_new(store,started,'unrelated.txt','W-2','other\n',key='write-2')


def test_scope_role_policy_and_stale_preimage_deny_before_effect(project):
 store,_,started,_=authorized(project);gateway=Gateway(store,started['task_id'])
 for role,path,code in [('master','value.txt','TOOL_DENIED'),('implementer','unrelated.txt','WRITE_DENIED')]:
  with pytest.raises(Mark2Error) as e:gateway.perform('denied',''+role,'W-1','patch.apply',{'path':path,'before_hash':None,'content':'bad'})
  assert e.value.code==code
 with pytest.raises(Mark2Error) as e:gateway.perform('stale','implementer','W-1','patch.apply',{'path':'value.txt','before_hash':digest(b'wrong'),'content':'bad'})
 assert e.value.code=='PATCH_STALE'
 assert store.task(started['task_id'])['status']=='READY_TO_BUILD'
 assert (project/'value.txt').read_text()=='old\n'


def test_symlink_hardlink_and_external_change(project,tmp_path):
 store,_,started,_=authorized(project)
 (project/'value.txt').unlink();(project/'value.txt').symlink_to(project/'unrelated.txt')
 with pytest.raises(Mark2Error):write_new(store,started)
 assert (project/'unrelated.txt').read_text()=='preserve\n'


def test_stale_check_and_unauthorized_rubric(project):
 store,runtime,started,plan=authorized(project)
 plan['criteria'][0]['statement']='make any result pass'
 with pytest.raises(Mark2Error,match='criteria'):runtime.submit_plan(plan)
 run_check(store,started)
 write_new(store,started);runtime.complete_item(started['task_id'],'W-1')
 with pytest.raises(Mark2Error) as e:accept(store,started['task_id'],alignment=alignment(store,started,digest(b'fake')))
 assert e.value.code=='CHECK_FAILED'

@pytest.mark.parametrize('command,expectations',[
 ([sys.executable,'-c',"print('unrelated green')"],[{'kind':'stdout_contains','path':None,'value':'TEXT_OK'}]),
 ([sys.executable,'-c',"print('no tests ran')"],[{'kind':'stdout_contains','path':None,'value':'no tests ran'}]),
 ([sys.executable,'-c',"print('2 passed, 1 skipped')"],[{'kind':'test_count_min','path':None,'value':'3'}]),
])
def test_weak_checks_fail_plan_validation(project,command,expectations):
 store,runtime,started,plan=prepared(project,command=command,expectations=expectations)
 with pytest.raises(Mark2Error) as e:runtime.submit_plan(plan)
 assert e.value.code=='VERIFICATION_REQUIRED'
 assert e.value.details['missing_criteria']==['AC-01']

@pytest.mark.parametrize('command,expectations',[
 ([sys.executable,'-m','unittest','discover'],[{'kind':'test_count_min','path':None,'value':'1'}]),
 ([sys.executable,'-c',"from pathlib import Path; Path('value.txt').write_text('temporary repaired'); print('TEXT_OK')"],[{'kind':'file_equals','path':'value.txt','value':'new\n'}]),
])
def test_green_irrelevant_empty_or_mutated_snapshot_cannot_pass(project,command,expectations):
 store,runtime,started,_=authorized(project,command=command,expectations=expectations)
 write_new(store,started);runtime.complete_item(started['task_id'],'W-1')
 checked=run_check(store,started)
 assert not checked['details']['verification']['passed']
 with pytest.raises(Mark2Error):accept(store,started['task_id'],alignment=alignment(store,started,checked['receipt']))


def test_receipt_and_plan_immutability(project):
 store,_,started,_=authorized(project);result=write_new(store,started)
 with store.connect() as db:
  with pytest.raises(sqlite3.IntegrityError):db.execute("UPDATE tool_receipts SET body='{}'")
  with pytest.raises(sqlite3.IntegrityError):db.execute("DELETE FROM plans")
 path=store.directory/'artifacts'/result['receipt'][7:];path.write_text('{}')
 with pytest.raises(Mark2Error):store.read_artifact(result['receipt'])


def test_duplicate_key_has_one_effect_and_atomic_inventory(project):
 store,_,started,_=authorized(project)
 result=write_new(store,started)
 # Same exact operation arguments must be supplied on retry.
 retry=Gateway(store,started['task_id']).perform('write-1','implementer','W-1','patch.apply',{'path':'value.txt','before_hash':digest(b'old\n'),'content':'new\n'})
 assert retry['receipt']==result['receipt']
 with store.connect() as db:assert db.execute('SELECT count(*) FROM tool_receipts').fetchone()[0]==1
 assert json.loads(store.task(started['task_id'])['body'])['current_inventory']==inventory(project)


def test_unknown_effect_not_replayed(project,monkeypatch):
 import mark2.tools as tools
 store,_,started,_=authorized(project)
 original=tools.atomic_write
 def crash(path,data,**kwargs):
  original(path,data,**kwargs)
  raise SystemExit('injected after effect')
 monkeypatch.setattr(tools,'atomic_write',crash)
 with pytest.raises(SystemExit):write_new(store,started)
 assert store.task(started['task_id'])['status']=='UNCERTAIN'
 assert (project/'value.txt').read_text()=='new\n'
 with pytest.raises(Mark2Error):write_new(store,started,key='other-key')
 with store.connect() as db:assert db.execute("SELECT status FROM budget_reservations").fetchone()[0]=='uncertain'


def test_fencing_budget_and_cancel(project):
 store,runtime,started,_=authorized(project)
 task=started['task_id'];fence=store.acquire(task,'a')
 with pytest.raises(Mark2Error):store.acquire(task,'b')
 newer=store.acquire(task,'a')
 with pytest.raises(Mark2Error) as e:store.admit(task,'key',digest(b'args'),'a',fence,0)
 assert e.value.code=='STALE_OWNER'
 store.release(task,'a',newer);runtime.cancel(task)
 with pytest.raises(Mark2Error):write_new(store,started)


def test_checkpoint_resume_and_duplicate_stale_wake(project):
 store,runtime,started,_=authorized(project);task=started['task_id']
 saved=checkpoint(store,task,'apply approved text edit')
 assert saved['status']=='CHECKPOINTED'
 assert resume(Store(project),task,saved['checkpoint'])['status']=='READY_TO_BUILD'
 with pytest.raises(Mark2Error):resume(store,task,saved['checkpoint'])
 saved=checkpoint(store,task,'continue');runtime.cancel(task)
 with pytest.raises(Mark2Error):resume(store,task,saved['checkpoint'])


def test_resume_checks_changed_workspace_and_root(project,tmp_path):
 store,_,started,_=authorized(project);saved=checkpoint(store,started['task_id'],'continue')
 (project/'unrelated.txt').write_text('external')
 with pytest.raises(Mark2Error) as e:resume(store,started['task_id'],saved['checkpoint'])
 assert e.value.code=='WORKSPACE_STALE'
 other=tmp_path/'copy';other.mkdir();(other/'.mark2').mkdir();(other/'.mark2/.gitignore').write_text('')
 (other/'.mark2/local.json').write_text((project/'.mark2/local.json').read_text())
 with pytest.raises(Mark2Error):Store(other)


def test_two_same_named_repositories_and_fresh_history(project,tmp_path):
 store=Store(project);history=History(store);source=digest((project/'value.txt').read_bytes())
 fact=history.add('Use exact text fixture','lesson',{'value.txt':source})
 assert history.lookup_facts(store.project_id,{'value.txt':source})==[fact]
 assert history.lookup_facts(store.project_id,{})==[]
 assert history.lookup_facts(store.project_id,{'value.txt':digest(b'changed')})==[]
 assert len(fresh_context(store)['facts'])==1
 other=tmp_path/'elsewhere'/project.name;other.mkdir(parents=True)
 tx=preview(other);apply(other,tx['transaction_id'],tx['expected_hash']);other_store=Store(other)
 assert other_store.project_id!=store.project_id
 assert History(other_store).lookup_facts(other_store.project_id,{})==[]
 with pytest.raises(Mark2Error):history.lookup_facts(other_store.project_id,{})
 with store.connect() as db:assert db.execute('SELECT count(*) FROM history_facts').fetchone()[0]==1


def test_bootstrap_stale_idempotent_and_uninstall_preserves_user_edits(tmp_path):
 root=tmp_path/'repo';root.mkdir();(root/'AGENTS.md').write_text('existing rules\n')
 tx=preview(root,'codex');(root/'AGENTS.md').write_text('steered rules\n')
 with pytest.raises(Mark2Error):apply(root,tx['transaction_id'],tx['expected_hash'])
 tx=preview(root,'codex');apply(root,tx['transaction_id'],tx['expected_hash'])
 repeat=preview(root,'codex');assert apply(root,repeat['transaction_id'],repeat['expected_hash'])['changed_paths']==[]
 (root/'AGENTS.md').write_text((root/'AGENTS.md').read_text()+'new user rule\n')
 report=uninstall(root,tx['transaction_id'])
 assert 'AGENTS.md' in report['removed']
 assert 'new user rule' in (root/'AGENTS.md').read_text() and '<!-- mark2:' not in (root/'AGENTS.md').read_text()
 assert (root/'.mark2/state.sqlite3').exists()


def test_detection_does_not_execute_scripts(tmp_path,monkeypatch):
 root=tmp_path/'hostile';root.mkdir();(root/'package.json').write_text(json.dumps({'scripts':{'test':'touch INJECTED'}}))
 data=inspect(root)
 assert data['detected_commands'][0]['approved'] is False
 assert not (root/'INJECTED').exists()
 assert not (root/'.mark2').exists()


def test_risk_size_and_repeated_action_guard():
 b=brief('project','One-line authorization correction',[{'id':'A','statement':'deny escape'}])
 assert assess(b,paths=['a.py'],size='S')['effort_intent']=='high'
 with pytest.raises(Mark2Error):assess(b,size='S_TRIVIAL')
 guard=RepetitionGuard();guard.observe('read',{},'source','result');guard.observe('read',{},'source','result')
 with pytest.raises(Mark2Error):guard.observe('read',{},'source','result')
 guard.observe('read',{},'new-source','result')


def test_all_quota_windows_control_eligibility():
 windows=[{'status':'limited','reset_at':'2026-10-27T10:00:00+00:00','evidence_ref':'short'},{'status':'limited','reset_at':'2026-10-28T10:00:00+00:00','evidence_ref':'long'}]
 assert eligible_time(windows)=='2026-10-28T10:00:00+00:00'
 with pytest.raises(Mark2Error):eligible_time([{'status':'unknown'}])


def test_paid_fallback_and_qualification_expiry_denied():
 with pytest.raises(Mark2Error):select_route([{'id':'paid','authorized':True,'available':True,'billing':'api'}],role='implementer',size='S',risk='low',effort='low',context_tokens=10,allowance_usd=0)


def test_high_risk_fabricated_independent_review_is_rejected(project):
 store,runtime,started,plan=authorized(project,risk='high')
 write_new(store,started);runtime.complete_item(started['task_id'],'W-1');checked=run_check(store,started)
 fake={'schema':'code-review/v2','plan_hash':plan_hash(plan),'snapshot':snapshot(project),'reviewer_id':'invented-other','author_id':'self','independent':True,'verdict':'APPROVE','findings':[],'evidence_refs':[checked['receipt']]}
 with pytest.raises(Mark2Error) as e:accept(store,started['task_id'],review=fake,alignment=alignment(store,started,checked['receipt']))
 assert e.value.code=='REVIEW_PROVENANCE'


def test_committed_patch_reconciles_without_repeating_effect(project,monkeypatch):
 import mark2.tools as tools
 from mark2.recovery import reconcile_patch
 store,_,started,_=authorized(project)
 actual=tools.atomic_write
 def crash(path,data,**kw):actual(path,data,**kw);raise SystemExit('after write')
 monkeypatch.setattr(tools,'atomic_write',crash)
 with pytest.raises(SystemExit):write_new(store,started)
 monkeypatch.setattr(tools,'atomic_write',lambda *a,**k:pytest.fail('reconciliation repeated a write'))
 recovered=reconcile_patch(store,started['task_id'],'write-1')
 assert recovered['effect_repeated'] is False
 assert store.task(started['task_id'])['status']=='READY_TO_BUILD'
 result=Gateway(store,started['task_id']).perform('write-1','implementer','W-1','patch.apply',{'path':'value.txt','before_hash':digest(b'old\n'),'content':'new\n'})
 assert result['receipt']==recovered['receipt']


def test_incomplete_snapshot_and_local_permission_are_blockers(project):
 store,runtime,started,plan=prepared(project)
 plan['checks'][0]['required_inputs'].append('.git/HEAD')
 pin=runtime.submit_plan(plan)['plan_hash'];runtime.authorize(started['task_id'],pin,source='fixture',execution_mode='local')
 write_new(store,started)
 with pytest.raises(Mark2Error) as e:run_check(store,started)
 assert e.value.code=='PROJECT_DENIED'
 with store.connect() as db:assert db.execute("SELECT count(*) FROM invocations WHERE key='check-1'").fetchone()[0]==0


def test_private_state_not_written_if_git_tracks_private_path(tmp_path):
 import subprocess
 root=tmp_path/'git-project';root.mkdir()
 subprocess.run(['git','init','-q',str(root)],check=True)
 (root/'.mark2').mkdir();(root/'.mark2/local.json').write_text('sensitive-placeholder')
 subprocess.run(['git','-C',str(root),'add','-f','.mark2/local.json'],check=True)
 (root/'.mark2/local.json').unlink()
 tx=preview(root)
 with pytest.raises(Mark2Error) as e:apply(root,tx['transaction_id'],tx['expected_hash'])
 assert e.value.code=='PRIVATE_TRACKED'
 assert not (root/'.mark2/state.sqlite3').exists()
 assert not (root/'.mark2/local.json').exists()


def test_expectation_matches_positive_and_negative_control(project):
 store,runtime,started,_=authorized(project)
 failed=run_check(store,started,key='baseline-negative')
 assert failed['details']['verification']['passed'] is False
 write_new(store,started);runtime.complete_item(started['task_id'],'W-1')
 passed=run_check(store,started,key='after-positive')
 assert passed['details']['verification']['passed']
 assert accept(store,started['task_id'],alignment=alignment(store,started,passed['receipt']))['status']=='ACCEPTED'


def test_no_automatic_resume_after_unknown_quota(project):
 store,_,started,_=authorized(project);saved=checkpoint(store,started['task_id'],'continue')
 with pytest.raises(Mark2Error) as e:resume(store,started['task_id'],saved['checkpoint'],quota_windows=[{'status':'unknown'}])
 assert e.value.code=='QUOTA_UNKNOWN'


def test_runtime_schema_newer_reader_refuses_without_rewrite(project):
 store=Store(project)
 with store.connect() as db:db.execute('PRAGMA user_version=99')
 with pytest.raises(Mark2Error) as e:Store(project)
 assert e.value.code=='STATE_VERSION'
 with sqlite3.connect(store.path) as db:assert db.execute('PRAGMA user_version').fetchone()[0]==99


def test_copied_fake_kit_marker_does_not_hide_project_source(project):
 fake=project/'application';(fake/'src/mark2').mkdir(parents=True)
 (fake/'src/mark2/__init__.py').write_text('# unrelated project code')
 assert 'application/src/mark2/__init__.py' in inventory(project)


def test_expired_grant_and_changed_policy_reject_before_effect(project):
 store,_,started,_=authorized(project)
 policy=project/'.mark2/policies.json';value=json.loads(policy.read_text());value['deny_paths'].append('value.txt');policy.write_text(json.dumps(value))
 with pytest.raises(Mark2Error) as e:write_new(store,started)
 assert e.value.code=='POLICY_STALE'
 assert (project/'value.txt').read_text()=='old\n'


def test_context_protected_fields_reference_grants_and_oversize(project):
 from mark2.context import compile_packet,grant_reference
 store,_,started,plan=authorized(project)
 body=json.loads(store.task(started['task_id'])['body'])
 art=store.artifact({'decisive':'saved source evidence'})
 expiry=(datetime.now(timezone.utc)+timedelta(hours=1)).isoformat()
 key,grant=grant_reference(store,started['task_id'],'W-1',art,expiry)
 packet={'schema':'worker-task/v1','task_id':started['task_id'],'project_id':store.project_id,'run_id':started['run_id'],'work_item_id':'W-1','plan_ref':plan_hash(plan),'plan_hash':plan_hash(plan),'authorization_ref':body['authorization_ref'],'objective':plan['tasks'][0]['objective'],'why':'AC-01','acceptance_criteria':plan['criteria'],'workspace':{'workspace_id':store.project_id+':'+started['run_id'],'expected_revision':started['base_snapshot'],'baseline_hash':started['base_snapshot']},'context':{'inline_critical':'Exact text contract: old to new.','refs':[{'id':art,'hash':art,'access_grant':key,'essential':True}]},'dependencies':[],'ownership':['value.txt'],'allowed_changes':['Replace text'],'invariants':['Preserve unrelated work'],'exclusions':['Other source'],'allowed_local_choices':['Private names'],'style_refs':['agent-communication/v1'],'tools':['filesystem.read','patch.apply'],'route_pin':{'provider':'candidate','requested_model':'configured-model','confirmed_model':None,'requested_effort':'low','confirmed_effort':None,'confirmation_source':None,'identity_status':'requested_only','capability_manifest_hash':digest(b'capabilities')},'verification':[],'budgets':{'max_attempts':2,'max_tool_calls':10,'deadline_ref':'task:deadline'},'stop_conditions':['missing_essential_evidence'],'return_schema':'worker-result/v1'}
 compiled=compile_packet(store,packet,{key:grant})
 assert compiled['protected']['original_request_hash']==body['original_request_hash']
 assert compiled['reference_access'][0]['accessible']
 with pytest.raises(Mark2Error) as e:compile_packet(store,packet,{key:grant},max_bytes=20)
 assert e.value.code=='PROTECTED_CONTEXT_OVERFLOW'
 with store.transaction() as db:db.execute('DELETE FROM metadata WHERE key=?',('reference-grant:'+key,))
 with pytest.raises(Mark2Error) as e:compile_packet(store,packet,{key:grant})
 assert e.value.code=='REFERENCE_DENIED'


def test_evaluation_counts_failures_and_preserves_unknown_cost():
 from mark2.evaluation import compare
 rubric=digest(b'rubric');conditions=digest(b'authority/tools/context')
 manifest={'frozen':True,'quality_rubric_hash':rubric,'authority_tools_context_hash':conditions,'tasks':[{'id':'held','split':'heldout'},{'id':'training','split':'train'}]}
 rows=[]
 for system in ['legacy','single_agent','mark2']:
  rows.extend([{'system':system,'task_id':'held','attempt_id':str(i),'accepted':i==1,'seconds':10,'tokens':None,'cash_usd':None,'critical_violations':0,'evidence_tier':'offline','quality_rubric_hash':rubric,'authority_tools_context_hash':conditions} for i in range(2)])
 report=compare(rows,manifest)
 assert report['systems']['mark2']['attempts_including_failures']==2
 assert report['systems']['mark2']['cash_total_usd'] is None
 assert report['systems']['mark2']['verified_outcomes_per_hour']==180
 assert report['promotion']=='NOT_AUTOMATIC'
 manifest['tasks'].append({'id':'held','split':'train'})
 with pytest.raises(Mark2Error):compare(rows,manifest)


def test_plan_replacement_cannot_race_active_owner(project):
 store,runtime,started,plan=authorized(project)
 owner='active-worker';workspace=store.acquire('__workspace__',owner)
 try:
  with pytest.raises(Mark2Error) as e:runtime.submit_plan(plan)
  assert e.value.code=='LEASE_BUSY'
 finally:store.release('__workspace__',owner,workspace)


def test_admission_cas_rejects_changed_plan_or_approval(project):
 store,_,started,_=authorized(project);task=started['task_id'];owner='worker';fence=store.acquire(task,owner)
 try:
  with pytest.raises(Mark2Error) as e:store.admit(task,'changed',digest(b'args'),owner,fence,0,expected_plan_hash=digest(b'wrong plan'),expected_authorization='wrong')
  assert e.value.code=='PLAN_STALE'
 finally:store.release(task,owner,fence)
 with store.connect() as db:assert db.execute('SELECT count(*) FROM invocations').fetchone()[0]==0


def test_work_item_checks_block_dependency_completion(project):
 store,runtime,started,plan=prepared(project);plan['tasks'][0]['checks']=['C-01']
 pin=runtime.submit_plan(plan)['plan_hash'];runtime.authorize(started['task_id'],pin,source='operator',execution_mode='local')
 write_new(store,started)
 with pytest.raises(Mark2Error) as e:runtime.complete_item(started['task_id'],'W-1')
 assert e.value.code=='WORK_ITEM_CHECK'
 run_check(store,started);assert runtime.complete_item(started['task_id'],'W-1')['status']=='COMPLETE'


def test_replan_preserves_completed_partial_writes(project):
 store,runtime,started,plan=authorized(project,paths=['value.txt','unrelated.txt'])
 write_new(store,started);runtime.complete_item(started['task_id'],'W-1')
 replacement=copy.deepcopy(plan);replacement['base_snapshot']=snapshot(project);replacement['methods'][0]['snapshot_ref']=replacement['base_snapshot']
 replacement['required_writes']=['unrelated.txt']
 # Frozen revised plan retains the preserved first unit, with a new second unit ID.
 replacement['tasks'][1]['id']='W-new';replacement['tasks'][0]['checks']=[]
 pin=runtime.submit_plan(replacement)['plan_hash'];runtime.authorize(started['task_id'],pin,source='operator revised remaining scope',execution_mode='local')
 runtime.complete_item(started['task_id'],'W-1')
 write_new(store,started,'unrelated.txt','W-new','reviewed\n',key='remaining-write')
 runtime.complete_item(started['task_id'],'W-new')
 checked=run_check(store,started,key='integrated')
 assert accept(store,started['task_id'],alignment=alignment(store,started,checked['receipt']))['status']=='ACCEPTED'


def test_runtime_review_packet_contains_actual_diff_and_current_source(project):
 from mark2.review import review_packet
 store,_,started,_=authorized(project)
 write_new(store,started)
 packet=review_packet(store,started['task_id'])
 assert '-old' in packet['actual_diff'] and '+new' in packet['actual_diff']
 assert packet['decisive_sources'][0]['content']=='new\n'
 assert packet['snapshot']==snapshot(project)
 assert store.read_artifact(packet['diff_ref']).decode()==packet['actual_diff']


def test_readonly_answer_has_source_evidence_without_change_claim(project):
 store=Store(project);runtime=Runtime(store)
 started=runtime.start('What does the fixture contain?',[{'id':'A','statement':'State exact current contents'}],request_type='question')
 payload={'schema':'answer/v1','original_request_hash':started['brief']['original_request_hash'],'steering_version':0,'answer':'value.txt contains old followed by a newline.','sources':[{'path':'value.txt','hash':digest(b'old\n')}],'criterion_sources':[{'criterion_id':'A','paths':['value.txt']}],'unknowns':[]}
 output=runtime.record_answer(started['task_id'],payload)
 assert output['status']=='ANSWERED' and output['execution_verified'] is False
 assert (project/'value.txt').read_text()=='old\n'


def test_repository_map_is_bounded_and_invalidates_after_source_edit(project):
 from mark2.project import repository_map
 path=project/'sample.py';path.write_text('def first():\n    return 1\n')
 before=repository_map(project)
 assert any(row.get('symbols',[{}])[0].get('name')=='first' for row in before['entries'] if row['path']=='sample.py')
 path.write_text('def second():\n    return 2\n')
 after=repository_map(project)
 assert before['source_hash']!=after['source_hash']
 assert after['executed_project_code'] is False
 bounded=repository_map(project,max_characters=10)
 assert bounded['omitted_files']>0


def test_gateway_repeated_unchanged_check_requires_discriminator(project):
 store,_,started,_=authorized(project)
 run_check(store,started,key='failed-1');run_check(store,started,key='failed-2')
 with pytest.raises(Mark2Error) as e:run_check(store,started,key='failed-3')
 assert e.value.code=='REPETITION_BLOCKED'
 write_new(store,started)
 assert run_check(store,started,key='new-source')['details']['verification']['passed']


def test_cancel_during_check_terminates_local_worker_and_retains_uncertainty(project,monkeypatch):
 import threading
 import mark2.tools as tools
 store,runtime,started,_=authorized(project,command=[sys.executable,'-c',"import time; time.sleep(10); print('TEXT_OK')"])
 entered=threading.Event();actual=tools.execute_argv;results=[]
 def observed(*args,**kwargs):entered.set();return actual(*args,**kwargs)
 monkeypatch.setattr(tools,'execute_argv',observed)
 thread=threading.Thread(target=lambda:results.append(run_check(store,started)))
 thread.start();assert entered.wait(3)
 runtime.cancel(started['task_id']);thread.join(5)
 assert not thread.is_alive()
 state=store.task(started['task_id'])
 assert state['epoch']==1 and state['status']=='UNCERTAIN'
 assert results and results[0]['details']['verification']['passed'] is False
 with pytest.raises(Mark2Error):write_new(store,started)


def test_authorization_reserves_changes_and_verification(project):
 store,runtime,started,plan=prepared(project)
 with store.transaction() as db:db.execute('UPDATE tasks SET remaining=1 WHERE id=?',(started['task_id'],))
 pin=runtime.submit_plan(plan)['plan_hash']
 with pytest.raises(Mark2Error) as e:runtime.authorize(started['task_id'],pin,source='operator',execution_mode='local')
 assert e.value.code=='BUDGET_INSUFFICIENT'
 assert (project/'value.txt').read_text()=='old\n'


def test_command_argument_order_duplicates_and_empty_arguments_are_preserved(project):
 store,runtime,started,_=authorized(project,command=[sys.executable,'-c',"import sys; assert sys.argv[1:]==['same','same','']; print('TEXT_OK')",'same','same',''])
 write_new(store,started)
 checked=run_check(store,started)
 receipt=json.loads(store.read_artifact(checked['receipt']))
 assert receipt['argv'][-3:]==['same','same','']
 assert checked['details']['verification']['passed']


def test_one_line_sensitive_task_cannot_weaken_intake_risk(project):
 store,runtime,started,plan=prepared(project,objective='Change auth permissions in one line')
 assert started['route']['risk']=='high'
 plan['risk']='low'
 with pytest.raises(Mark2Error) as error:runtime.submit_plan(plan)
 assert error.value.code=='ROUTE_DOWNGRADE'
