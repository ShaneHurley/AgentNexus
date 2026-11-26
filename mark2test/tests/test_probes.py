"""Experiments use approved checks and real isolated receipts; no provider calls."""
from pathlib import Path
import json
import os
import pytest
from mark2.probes import run_probe,validate_probe,_classify
from mark2.state import Store
from mark2.runtime import Runtime
from mark2.resources import resource_hash
from mark2.util import digest
from mark2.errors import Mark2Error

IMAGE=os.environ.get('MARK2_DOCKER_IMAGE','python@sha256:'+'0'*64)


def experiment(project,*,metric='0.5',effects=(),command=None,approved=True,relevant=True):
 store=Store(project);runtime=Runtime(store)
 started=runtime.start('Measure the bounded fixture before choosing the implementation strategy',[{'id':'AC-01','statement':'A numeric measurement is emitted by the isolated approved protocol'}],paths=['value.txt'],size='S')
 base=started['base_snapshot'];task=started['task_id']
 check={'id':'C-PROBE','argv':['python','-c',command or 'print(\'{"metric":'+metric+'}\')'],'cwd':'.','timeout_seconds':10,'expected_exit_code':0,'method_refs':['V-01'],'required_inputs':['value.txt'],'environment':{'kind':'docker','image':IMAGE},'expectations':[{'kind':'stdout_contains','path':None,'value':'metric'}]}
 probe={'schema':'probe/v2','probe_id':'P-01','question':'Does the fixture metric justify the candidate?','hypothesis':'Candidate metric falls inside the success bound','comparison':['candidate','reference bound'],'fixture':'Isolated immutable value.txt fixture','maximum_duration_seconds':60,'maximum_model_calls':0,'permitted_effects':list(effects),'measurement':'Read finite metric from the complete JSON stdout object','success_threshold':'Lower is better, at most 1','failure_threshold':'At least 2','inconclusive_rule':'Return to planning; do not promote the candidate','cleanup':'Remove disposable fixture after retaining redacted outputs and receipts','decision_if_pass':'Keep candidate for the next separately approved design step','decision_if_fail':'Reject candidate and repair the design','can_change_decision':relevant,'snapshot_ref':base,'check_hash':digest(check),'check_id':check['id'],'cash_allowance_usd':0,'measurement_spec':{'source':'stdout_json_number','json_key':'metric','direction':'lower_is_better','success_boundary':1,'failure_boundary':2}}
 ref=store.artifact(probe)
 decision=store.artifact({'schema':'decision/v2','question':'Which bounded measurement should precede the final implementation decision?','considered_options':[{'id':'measure','benefits':['Evidence changes the later design'],'downside':['One bounded deterministic process'],'assumptions':['The fixture scope is representative only of the stated measurement']}],'choice':'measure','rationale':'Approve this exact measurement protocol before choosing a later implementation design','invariants':['Original sources remain read-only','No account, provider, network or cash access'],'allowed_local_choices':[],'unresolved_decisions':[],'probe_refs':[ref] if approved else []})
 method={'schema':'verification-method/v1','id':'V-01','criterion_id':'AC-01','behavior_under_test':'Measurement protocol emits a numeric observation','method_kind':'performance','oracle_source':{'kind':'protocol_contract','ref':ref,'hash':ref},'required_inputs':['value.txt'],'fixture_or_environment':'Pinned no-network container','expected_observation':'Complete JSON metric','counterexample_or_negative_control':'Missing or malformed metric cannot decide the hypothesis','coverage_limits':['Synthetic numeric fixture only'],'independence_level':'requirement_based','snapshot_ref':base,'result_receipt_refs':[]}
 plan={'schema':'change-plan/v2','project_id':store.project_id,'task_id':task,'original_request_hash':started['brief']['original_request_hash'],'steering_version':0,'base_snapshot':base,'decision_ref':decision,'resource_hash':resource_hash(),'policy_version':'gateway/v1','size':'S','risk':started['route']['risk'],'scope':['value.txt'],'required_writes':[],'criteria':started['brief']['criteria'],'methods':[method],'tasks':[{'id':'W-1','role':'implementer','objective':'Preserve the fixture while measuring','ownership':['value.txt'],'dependencies':[],'checks':[]}],'checks':[check],'unresolved_decisions':[],'rollback':'Discard the disposable fixture; preserve original project sources'}
 pin=runtime.submit_plan(plan)['plan_hash'];runtime.authorize(task,pin,source='test operator exact frozen measurement authority',execution_mode='docker')
 return store,started,probe


@pytest.fixture
def docker_available():
 pass  # Central lane prerequisite owns environment admission


@pytest.mark.parametrize('metric,verdict',[('0.5','PASS'),('3','FAIL'),('1.5','INCONCLUSIVE')])
@pytest.mark.docker
def test_frozen_measurements_run_through_gateway(project,docker_available,metric,verdict):
 from mark2.orchestration import ready_work
 store,started,probe=experiment(project,metric=metric)
 result=run_probe(store,started['task_id'],probe,source='existing approved measurement authority')
 assert result['verdict']==verdict and result['measurement']==float(metric)
 assert result['actual_cash_usd']==0 and result['model_calls']==0 and result['eligible_current']
 assert (project/'value.txt').read_text()=='old\n'
 receipt=json.loads(store.read_artifact(result['receipt']));details=json.loads(store.read_artifact(receipt['details_ref']))
 assert details['workspace_cleanup']=='removed' and details['evidence_purpose']=='probe'
 assert ready_work(store,started['task_id'])['checks']['C-PROBE']['status']=='missing'
 again=run_probe(store,started['task_id'],probe,source='existing approved measurement authority')
 assert again['already_complete'] and again['receipt']==result['receipt']
 with store.connect() as db:assert db.execute('SELECT count(*) FROM invocations').fetchone()[0]==1


def test_irrelevant_experiment_spends_no_operation(project):
 store,started,probe=experiment(project,relevant=False)
 result=run_probe(store,started['task_id'],probe,source='existing approved measurement authority')
 assert result['verdict']=='SKIPPED' and result['receipt'] is None and store.task(started['task_id'])['remaining']==100
 with store.connect() as db:assert db.execute('SELECT count(*) FROM invocations').fetchone()[0]==0


def test_unapproved_threshold_change_cannot_execute(project):
 store,started,probe=experiment(project);probe['measurement_spec']['success_boundary']=0.25
 with pytest.raises(Mark2Error) as error:run_probe(store,started['task_id'],probe,source='existing authority')
 assert error.value.code=='PROBE_APPROVAL'
 with store.connect() as db:assert db.execute('SELECT count(*) FROM invocations').fetchone()[0]==0


def test_overlapping_thresholds_rejected(project):
 _,_,probe=experiment(project);probe['measurement_spec']['success_boundary']=3
 with pytest.raises(Mark2Error) as error:validate_probe(probe)
 assert error.value.code=='PROBE_THRESHOLDS'


@pytest.mark.docker
def test_readonly_inputs_and_exact_disposable_output_mount(project,docker_available):
 command="from pathlib import Path\ntry: Path('value.txt').write_text('forbidden')\nexcept OSError: pass\nelse: raise AssertionError('input writable')\nPath('out/result.txt').write_text('measurement')\nprint('{\"metric\":0.5}')"
 store,started,probe=experiment(project,effects=['out/result.txt'],command=command)
 result=run_probe(store,started['task_id'],probe,source='existing authority')
 assert result['verdict']=='PASS' and not (project/'out').exists()
 receipt=json.loads(store.read_artifact(result['receipt']));details=json.loads(store.read_artifact(receipt['details_ref']))
 assert details['executed_output_paths']==['out/result.txt'] and not details['executed_input_changes']


@pytest.mark.docker
def test_only_one_evidenced_repair_of_inconclusive_measurement(project,docker_available):
 store,started,probe=experiment(project,metric='"missing"')
 first=run_probe(store,started['task_id'],probe,source='existing authority')
 repair=store.artifact({'schema':'probe-repair/v1','prior_result_ref':first['artifact'],'observed_defect':'The capture emitted a string instead of the required finite numeric observation','repair_action':'One restart of the isolated measurement to address a suspected capture failure; keep the exact approved protocol','scope_limits':'No changed threshold, fixture, command or implementation','authority_source':'Explicit operator allowance for exactly one fresh sample'})
 second=run_probe(store,started['task_id'],probe,source='existing authority',repair_ref=repair)
 assert second['verdict']=='INCONCLUSIVE' and second['attempt']==2 and second['repeat_of']==first['artifact']
 with pytest.raises(Mark2Error) as error:run_probe(store,started['task_id'],probe,source='existing authority',repair_ref=repair)
 assert error.value.code=='PROBE_REPEAT'
 with store.connect() as db:assert db.execute('SELECT count(*) FROM invocations').fetchone()[0]==2


@pytest.mark.parametrize('output',[b'{"metric":'+b'['*2000+b'0'+b']'*2000+b'}',b'{"metric":'+b'9'*1000+b'}',b'{"metric":NaN}',b'{"metric":true}',b'{"metric":1,"metric":0}',b'{"other":0}',b'broken'])
def test_invalid_metrics_are_inconclusive(project,output):
 store,_,probe=experiment(project)
 receipt={'outcome':'final','truncated':False,'simulated':False,'output_refs':[store.artifact(output)]}
 details={'executed_input_changes':[],'executed_output_paths':[],'verification':{'passed':True},'elapsed_seconds':0.01}
 verdict,value,_=_classify(store,probe,receipt,details)
 assert verdict=='INCONCLUSIVE' and value is None


def test_plain_check_and_unregistered_gateway_probe_cannot_bypass_ledger(project):
 import time
 from mark2.tools import Gateway
 store,started,probe=experiment(project)
 gateway=Gateway(store,started['task_id'])
 with pytest.raises(Mark2Error) as error:gateway.perform('plain-check','test_executor','verification','tests.run',{'check_id':probe['check_id']})
 assert error.value.code=='PROBE_ATTEMPT'
 for number in range(3):
  with pytest.raises(Mark2Error) as error:gateway.perform('arbitrary-'+str(number),'test_executor','verification','tests.run',{'check_id':probe['check_id']},probe_ref=digest(probe),operation_deadline=time.time()+30)
  assert error.value.code=='PROBE_ATTEMPT'
 with store.connect() as db:assert db.execute('SELECT count(*) FROM invocations').fetchone()[0]==0


@pytest.mark.docker
def test_completed_measurement_recovers_after_deadline_without_reexecution(project,docker_available,monkeypatch):
 import mark2.probes as probes
 from mark2.tools import Gateway
 store,started,probe=experiment(project)
 real=Gateway.perform
 def interrupted(self,*args,**kwargs):
  real(self,*args,**kwargs)
  raise SystemExit('crash after immutable receipt, before probe-result publication')
 monkeypatch.setattr(Gateway,'perform',interrupted)
 with pytest.raises(SystemExit):run_probe(store,started['task_id'],probe,source='existing authority')
 monkeypatch.setattr(Gateway,'perform',real)
 real_time=probes.time.time
 monkeypatch.setattr(probes.time,'time',lambda:real_time()+61)
 recovered=run_probe(store,started['task_id'],probe,source='existing authority')
 assert recovered['verdict']=='PASS' and recovered['runtime_elapsed_seconds']<60
 with store.connect() as db:assert db.execute('SELECT count(*) FROM invocations').fetchone()[0]==1


@pytest.mark.docker
def test_valid_inconclusive_gap_is_not_a_measurement_defect(project,docker_available):
 store,started,probe=experiment(project,metric='1.5')
 first=run_probe(store,started['task_id'],probe,source='existing authority')
 repair=store.artifact({'schema':'probe-repair/v1','prior_result_ref':first['artifact'],'observed_defect':'Try to relabel a valid middle observation as defective','repair_action':'Repeat unchanged sampling','scope_limits':'Same protocol','authority_source':'operator repeat request'})
 with pytest.raises(Mark2Error) as error:run_probe(store,started['task_id'],probe,source='existing authority',repair_ref=repair)
 assert error.value.code=='PROBE_REPEAT'
 with store.connect() as db:assert db.execute('SELECT count(*) FROM invocations').fetchone()[0]==1


@pytest.mark.parametrize('effects',[['VALUE.TXT'],['.venv/output.txt'],['fresh','fresh/nested.txt'],['new.txt','NEW.TXT']])
def test_output_aliases_and_unobservable_paths_reject_before_admission(project,effects):
 store,started,probe=experiment(project,effects=effects)
 with pytest.raises(Mark2Error) as error:run_probe(store,started['task_id'],probe,source='existing authority')
 assert error.value.code=='PROBE_EFFECT'
 with store.connect() as db:assert db.execute('SELECT count(*) FROM invocations').fetchone()[0]==0


def test_cli_imports_proposal_without_granting_task_authority(project,tmp_path):
 from mark2.cli import parser,execute
 store,started,probe=experiment(project)
 proposal=tmp_path/'probe.json';proposal.write_text(json.dumps(probe))
 imported=execute(parser().parse_args(['artifact','--project',str(project),'--file',str(proposal)]))
 assert imported['artifact']==digest(probe) and imported['schema']=='probe/v2'
 with store.connect() as db:
  assert db.execute('SELECT count(*) FROM authorizations').fetchone()[0]==1
  assert db.execute('SELECT count(*) FROM invocations').fetchone()[0]==0
 assert store.task(started['task_id'])['status']=='READY_TO_BUILD'


def test_measurement_plan_has_no_original_source_mutation_grant(project):
 from mark2.tools import Gateway
 store,started,_=experiment(project)
 body=json.loads(store.task(started['task_id'])['body'])
 with store.connect() as db:grant=json.loads(db.execute('SELECT body FROM authorizations WHERE id=?',(body['authorization_ref'],)).fetchone()[0])
 assert 'patch.apply' not in grant['tools']
 with pytest.raises(Mark2Error) as error:Gateway(store,started['task_id']).perform('escape-probe-write','implementer','W-1','patch.apply',{'path':'value.txt','before_hash':digest(b'old\n'),'content':'forbidden\n'})
 assert error.value.code=='TOOL_DENIED' and (project/'value.txt').read_text()=='old\n'
 with store.connect() as db:assert db.execute('SELECT count(*) FROM invocations').fetchone()[0]==0
