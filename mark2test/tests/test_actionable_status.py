import json
import pytest
from mark2.cli import parser,execute
from mark2.diagnostics import actionable_status,NONTERMINAL,TERMINAL
from mark2.errors import Mark2Error
from mark2.util import canonical
from .conftest import authorized,prepared

def state(store,task,status,**updates):
 row=store.task(task);body=json.loads(row['body']);body.update(updates)
 with store.transaction() as db:db.execute('UPDATE tasks SET status=?,body=? WHERE id=?',(status,canonical(body),task))

def snapshot(store):
 with store.connect() as db:
  names=[r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")]
  return {name:[tuple(r) for r in db.execute('SELECT * FROM '+name+' ORDER BY rowid')] for name in names}

@pytest.mark.parametrize('status',sorted(NONTERMINAL))
def test_nonterminal_has_explicit_safe_action_without_state_change(project,status):
 store,_,started,_=authorized(project);task=started['task_id'];state(store,task,status)
 before=snapshot(store);value=actionable_status(store,task)
 assert value['task_status']==status and value['status_command_succeeded'] is True
 assert not value['task_accepted'] and value['next_safe_action']['description']
 assert snapshot(store)==before

@pytest.mark.parametrize('status',['CANCELLED','ACCEPTED','CHECKPOINTED','PAUSED','UNCERTAIN'])
def test_unknown_effect_always_prevents_retry_or_resume(project,status):
 store,_,started,_=authorized(project);task=started['task_id'];state(store,task,status)
 with store.transaction() as db:db.execute("INSERT INTO invocations VALUES(?,?,'uncertain',?,NULL,1,0,1)",('provider:lost',task,'a'*64))
 result=actionable_status(store,task);argv=result['next_safe_action']['command_argv']
 assert result['blocker']=='UNKNOWN_EFFECTS' and not result['task_accepted']
 assert result['unknown_effects']==['provider:lost']
 assert argv is None or 'provider-evidence' in argv
 assert argv is None or not any(x in argv for x in ('resume','worker','dispatch','orchestrate','reconcile-provider'))
 assert store.task(task)['status']==status

@pytest.mark.parametrize('status',sorted(TERMINAL))
def test_terminal_none_and_acceptance_distinct(project,status):
 store,_,started,_=authorized(project);state(store,started['task_id'],status)
 value=actionable_status(store,started['task_id'])
 assert value['next_safe_action']['kind']=='NONE'
 assert value['task_accepted']==(status=='ACCEPTED')

@pytest.mark.parametrize('reason',['DOCKER_UNAVAILABLE','NO_QUALIFIED_ROUTE','ROUTE_CONTEXT','METHOD_COVERAGE','ALIGNMENT_REQUIRED','ALIGNMENT_VERSION_REQUIRED','ALIGNMENT_STALE','ALIGNMENT_EVIDENCE','ALIGNMENT_JUDGMENT_REQUIRED','VERIFICATION_REQUIRED','TEST_COLLECTION','QUOTA_UNKNOWN','AUTH_INTERACTIVE_REQUIRED'])
def test_failures_name_precise_operator_requirement(project,reason):
 store,_,started,_=authorized(project)
 result=actionable_status(store,started['task_id'],error=Mark2Error(reason,'fixture failure'))
 assert result['blocker']==reason and result['next_safe_action']['kind']=='OPERATOR'
 if reason.startswith('ALIGNMENT'):assert result['next_safe_action']['required_artifact']=='alignment/v2'
 elif reason in {'VERIFICATION_REQUIRED','TEST_COLLECTION'}:assert result['next_safe_action']['required_artifact']=='verification-method/v1'

def test_pinned_readonly_command_resolves_parser(project):
 from mark2.installations import selected_installation
 store,_,started,_=authorized(project);task=started['task_id']
 argv=actionable_status(store,task)['next_safe_action']['command_argv']
 assert argv and argv[:5]==selected_installation(store,task)['launch_argv']
 options=parser().parse_args(argv[5:]);assert options.command=='ready' and options.task==task

def test_active_owner_requires_wait(project):
 store,_,started,_=authorized(project);task=started['task_id'];fence=store.acquire(task,'owner',seconds=60)
 before=snapshot(store);value=actionable_status(store,task)
 assert value['blocker']=='LEASE_BUSY' and value['next_safe_action']['command_argv'] is None
 assert snapshot(store)==before;store.release(task,'owner',fence)

def test_exhausted_budget_requires_finite_authority(project):
 store,_,started,_=authorized(project);task=started['task_id']
 with store.transaction() as db:db.execute('UPDATE tasks SET remaining=0 WHERE id=?',(task,))
 result=actionable_status(store,task)
 assert result['blocker']=='BUDGET_EXHAUSTED' and result['next_safe_action']['requires_authority']

def test_plan_and_approval_artifacts(project):
 store,runtime,started,plan=prepared(project);task=started['task_id']
 assert actionable_status(store,task)['blocker']=='PLAN_REQUIRED'
 pin=runtime.submit_plan(plan)['plan_hash'];value=actionable_status(store,task)
 assert value['blocker']=='AUTHORIZATION_REQUIRED' and value['next_safe_action']['required_artifact']==pin

def test_checkpoint_preserves_work_without_runnable_resume(project):
 from mark2.continuation import checkpoint
 store,_,started,_=authorized(project);task=started['task_id'];saved=checkpoint(store,task,'Finish same work')
 before=snapshot(store);value=actionable_status(store,task)
 assert value['blocker']=='CONTINUATION_PREFLIGHT_REQUIRED'
 assert value['next_safe_action']['required_artifact']==saved['checkpoint']
 assert value['next_safe_action']['command_argv'] is None and snapshot(store)==before

def test_status_cli_legacy_compatibility(project):
 _,_,started,_=authorized(project);task=started['task_id']
 selected=execute(parser().parse_args(['status','--project',str(project),'--task',task]))
 assert selected['schema']=='actionable-status/v1' and selected['task_id']==task
 listing=execute(parser().parse_args(['status','--project',str(project)]))
 assert listing['tasks'][0]['actionable_status']['task_id']==task

@pytest.mark.parametrize('stage,blocker',[('ALIGNMENT','ALIGNMENT_REQUIRED'),('AWAITING_ALIGNMENT','ALIGNMENT_REQUIRED'),('REVIEW','REVIEW_REQUIRED'),('VERIFY','CHECK_RECEIPTS_REQUIRED'),('DIAGNOSE','CHECK_FAILED')])
def test_semantic_readiness_blockers(project,monkeypatch,stage,blocker):
 store,_,started,_=authorized(project)
 monkeypatch.setattr('mark2.orchestration.ready_work',lambda *a:{'stage':stage,'blockers':[],'checks':{}})
 assert actionable_status(store,started['task_id'])['blocker']==blocker

def test_missing_installation_does_not_invent_command(project,monkeypatch):
 store,_,started,_=authorized(project)
 def missing(*a):raise Mark2Error('INSTALLATION_CHANGED','fixture')
 monkeypatch.setattr('mark2.installations.selected_installation',missing)
 value=actionable_status(store,started['task_id'])
 assert value['blocker']=='INSTALLATION_CHANGED' and value['next_safe_action']['command_argv'] is None


def test_changed_source_is_reported_separately_from_saved_inventory(project):
 store,_,started,_=authorized(project);task=started['task_id']
 (project/'value.txt').write_text('unreceipted external change\n')
 before=snapshot(store);value=actionable_status(store,task)
 assert value['preserved_work']['snapshot_inventory_preserved'] is True
 assert value['preserved_work']['workspace_current'] is False
 assert value['blocker']=='WORKSPACE_STALE'
 assert value['next_safe_action']['command_argv'] is None and snapshot(store)==before
