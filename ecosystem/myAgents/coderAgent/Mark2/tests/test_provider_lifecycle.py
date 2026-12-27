"""Account/quota protocol fixtures; these tests do not claim live-provider qualification."""
from datetime import datetime,timedelta,timezone
import json
from pathlib import Path
import sys
import pytest
from mark2.activation import activate,deactivate
from mark2.continuation import checkpoint,resume
from mark2.dispatch import invoke_role
from mark2.errors import Mark2Error
from mark2.provider_lifecycle import refresh_for_resume
from mark2.providers.account_status import CodexMetadataClient,STARTUP,normalize
from mark2.providers.base import InvocationResult
from mark2.util import digest
from .conftest import authorized
from .test_dispatch import route,worker_packet


VERSION='codex-cli 0.164.0-alpha.11.1'

def config_for(path,catalog):
 import hashlib
 return {'executable':str(path),'expected_version':VERSION,'model':'mock-model','expected_executable_sha256':hashlib.sha256(path.read_bytes()).hexdigest(),'catalog_path':str(catalog),'expected_catalog_sha256':hashlib.sha256(catalog.read_bytes()).hexdigest(),'reasoning_effort':'low'}


def configuration(tmp_path):
 catalog=tmp_path/'catalog.json';catalog.write_text('{"models":[{"slug":"mock-model"}]}')
 return config_for(Path(sys.executable).resolve(),catalog)


def selected_route():
 selected=route('implementer');selected.update(provider='codex_cli',quota_bucket_ids=['codex']);return selected


def quota(primary=20,secondary=30,*,allowed=True,account_id='fixture-account',spend=False):
 return {'accountId':account_id,'ordinaryUsageAllowed':allowed,'rateLimits':{},'rateLimitsByLimitId':{'codex':{'limitId':'codex','primary':{'usedPercent':primary,'windowDurationMins':300,'resetsAt':1},'secondary':{'usedPercent':secondary,'windowDurationMins':10080,'resetsAt':2},'spendControlReached':spend,'rateLimitReachedType':None}}}


def account(method='chatgpt'):
 return {'account':{'type':method,'email':'fixture-private@example.invalid','planType':'pro','accessToken':'MUST_NOT_BE_PERSISTED'},'requiresOpenaiAuth':True}


def observation(project_id,config,selected,**kwargs):
 return normalize(project_id,config,selected,account(),quota(**kwargs))


class ObservedFixtureProvider:
 """Exercises the real-provider admission branch without claiming live acceptance."""
 name='codex_cli';model='mock-model';reasoning_effort='low';simulated=False
 def __init__(self,config,started):self.config=config;self.started=started;self.calls=0;self.reads=0;self.quota=quota();self.account=account();self.age=0;self.on_read=None
 def observation_context_qualified(self):return True
 def configuration(self):return self.config
 def observe(self,project_id,selected,*,refresh=False):
  self.reads+=1
  if self.on_read:self.on_read()
  return normalize(project_id,self.config,selected,self.account,self.quota,observed_at=datetime.now(timezone.utc)-timedelta(seconds=self.age),refresh=refresh)
 def invoke(self,request):
  self.calls+=1
  return InvocationResult(output={'schema':'worker-result/v1','task_id':self.started['task_id'],'status':'PARTIAL','base_snapshot':self.started['base_snapshot'],'result_snapshot':self.started['base_snapshot'],'changed_paths':[],'diff_ref':None,'criterion_results':[],'tool_receipts':[],'checks':[],'deviations':[],'unknowns':['protocol fixture only; no live acceptance'],'usage':{'tokens':None,'cash_usd':None},'next_action':'run meaningful gateway checks'},model=self.model)


def observed_task(project,tmp_path):
 store,runtime,started,plan=authorized(project);selected=selected_route();packet=worker_packet(store,started,plan,selected);packet['route_pin']['provider']='codex_cli'
 provider=ObservedFixtureProvider(configuration(tmp_path),started)
 return store,runtime,started,selected,packet,provider


def dispatch(store,started,selected,packet,provider,key='first'):
 return invoke_role(store,started['task_id'],'implementer',packet,[selected],provider=provider,route_id=selected['id'],operation_key=key)


def test_same_identity_refresh_resumes_same_task_and_complete_calls_need_no_remote_read(project,tmp_path):
 store,_,started,selected,packet,provider=observed_task(project,tmp_path)
 first=dispatch(store,started,selected,packet,provider);remaining=store.task(started['task_id'])['remaining']
 assert first['record']['provider_observation_ref'] and provider.calls==1
 body=json.loads(store.task(started['task_id'])['body']);assert next(iter(body['provider_bindings'].values()))['admitted']
 saved=checkpoint(store,started['task_id'],'continue qualified work')
 value=json.loads(store.read_artifact(saved['checkpoint']));assert value['schema']=='checkpoint/v2' and value['provider_bindings_ref'] and value['auth_pin']
 assert resume(store,started['task_id'],saved['checkpoint'],provider_resolver=lambda config:provider)['task_id']==started['task_id']
 assert provider.reads==2 and provider.calls==1 and store.task(started['task_id'])['remaining']==remaining
 provider.quota=quota(100,100,allowed=False)
 replay=dispatch(store,started,selected,packet,provider)
 assert replay['already_complete'] and provider.reads==2 and provider.calls==1


@pytest.mark.parametrize('allowed',[False,None])
def test_low_usage_and_passed_reset_do_not_replace_backend_permission(project,tmp_path,allowed):
 store,_,started,selected,packet,provider=observed_task(project,tmp_path);provider.quota=quota(0,0,allowed=allowed)
 with pytest.raises(Mark2Error) as error:dispatch(store,started,selected,packet,provider)
 assert error.value.code in {'QUOTA_UNKNOWN','QUOTA_LIMITED'} and provider.calls==0
 with store.connect() as db:assert db.execute('SELECT count(*) FROM invocations').fetchone()[0]==0
 assert store.task(started['task_id'])['remaining']==100
 saved=checkpoint(store,started['task_id'],'wait for supported eligibility read')
 with pytest.raises(Mark2Error):resume(store,started['task_id'],saved['checkpoint'],provider_resolver=lambda config:provider)
 assert store.task(started['task_id'])['status']=='CHECKPOINTED'
 provider.quota=quota(0,100,allowed=True)
 with pytest.raises(Mark2Error) as error:resume(store,started['task_id'],saved['checkpoint'],provider_resolver=lambda config:provider)
 assert error.value.code=='QUOTA_LIMITED'
 provider.quota=quota(0,0,allowed=True)
 assert resume(store,started['task_id'],saved['checkpoint'],provider_resolver=lambda config:provider)['status']=='READY_TO_BUILD'


@pytest.mark.parametrize('change',['account','billing','transport','missing_week','unknown_spend'])
def test_resume_rejects_identity_changes_and_missing_known_windows(project,tmp_path,change):
 store,_,started,selected,packet,provider=observed_task(project,tmp_path);dispatch(store,started,selected,packet,provider)
 saved=checkpoint(store,started['task_id'],'preserve original route')
 if change=='account':provider.quota=quota(account_id='different-account')
 elif change=='billing':provider.account=account('apiKey')
 elif change=='transport':provider.config={**provider.config,'expected_executable_sha256':'1'*64}
 elif change=='missing_week':provider.quota['rateLimitsByLimitId']['codex']['secondary']=None
 else:provider.quota['rateLimitsByLimitId']['codex']['spendControlReached']=None
 with pytest.raises(Mark2Error) as error:resume(store,started['task_id'],saved['checkpoint'],provider_resolver=lambda config:provider)
 assert error.value.code==('QUOTA_UNKNOWN' if change in {'missing_week','unknown_spend'} else 'AUTH_CHANGED')
 assert store.task(started['task_id'])['status']=='CHECKPOINTED' and provider.calls==1


def test_scope_pause_has_same_fresh_account_quota_gate(project,tmp_path):
 store,_,started,selected,packet,provider=observed_task(project,tmp_path);dispatch(store,started,selected,packet,provider)
 saved=deactivate(store,'task',started['task_id'])['tasks'][0];activate(store,'task',started['task_id'])
 provider.quota=quota(0,100)
 with pytest.raises(Mark2Error) as error:resume(store,started['task_id'],saved['checkpoint'],provider_resolver=lambda config:provider)
 assert error.value.code=='QUOTA_LIMITED' and store.task(started['task_id'])['status']=='PAUSED'
 provider.quota=quota()
 assert resume(store,started['task_id'],saved['checkpoint'],provider_resolver=lambda config:provider)['status']=='READY_TO_BUILD'


def test_expired_observation_and_cancellation_during_read_admit_no_provider_call(project,tmp_path):
 store,runtime,started,selected,packet,provider=observed_task(project,tmp_path);provider.age=300
 with pytest.raises(Mark2Error) as error:dispatch(store,started,selected,packet,provider)
 assert error.value.code=='OBSERVATION_EXPIRED'
 saved=error.value.continuation
 provider.age=0
 resume(store,started['task_id'],saved['checkpoint'],provider_resolver=lambda config:provider)
 provider.on_read=lambda:runtime.cancel(started['task_id'])
 with pytest.raises(Mark2Error) as error:dispatch(store,started,selected,packet,provider)
 assert error.value.code=='STATE_RACE' and provider.calls==0 and store.task(started['task_id'])['status']=='CANCELLED'


def test_quota_normalization_prioritizes_multibucket_and_strips_private_fields(project,tmp_path):
 config=configuration(tmp_path);selected=selected_route();raw=quota()
 raw['rateLimits']={'limitId':'codex','primary':{'usedPercent':0}}
 raw['rateLimitsByLimitId']={}
 value=normalize('project',config,selected,account(),raw)
 assert value['eligibility']=='unknown'
 encoded=json.dumps(value)
 assert 'fixture-private' not in encoded and 'MUST_NOT_BE_PERSISTED' not in encoded and 'fixture-account' not in encoded
 assert value['workspace_identity']=='unavailable' and value['model_entitlement']=='not_tested'


def metadata_executable(tmp_path,*,account_change=False,server_request=False,flood=False):
 script=tmp_path/'fake-codex';log=tmp_path/'requests.jsonl';catalog=tmp_path/'catalog.json';catalog.write_text('{"models":[{"slug":"mock-model"}]}')
 body='''import sys,json
if sys.argv[1:]==['--version']:
 print(VERSION);raise SystemExit()
for line in sys.stdin:
 request=json.loads(line)
 with open(LOG,'a') as stream:stream.write(json.dumps(request)+'\\n')
 if 'id' not in request:continue
 if FLOOD:print('x'*270000,flush=True);continue
 if SERVER and request['method']=='account/read':
  print(json.dumps({'id':'refresh','method':'account/chatgptAuthTokens/refresh','params':{}}),flush=True);continue
 if request['method']=='initialize':result={'userAgent':'fixture'}
 elif request['method']=='account/read':
  result=ACCOUNT
  if CHANGE and request['id']==4:result={'account':{'type':'chatgpt','email':'changed@example.invalid'}}
 elif request['method']=='account/rateLimits/read':result=QUOTA
 else:raise SystemExit(8)
 print(json.dumps({'id':request['id'],'result':result}),flush=True)
'''
 values={'VERSION':VERSION,'LOG':str(log),'ACCOUNT':account(),'QUOTA':quota(),'CHANGE':account_change,'SERVER':server_request,'FLOOD':flood}
 script.write_text('#!'+sys.executable+'\n'+''.join(key+'='+repr(value)+'\n' for key,value in values.items())+body);script.chmod(0o700)
 return script,log,catalog


def test_metadata_client_uses_only_supported_reads_and_optional_managed_refresh(tmp_path):
 script,log,catalog=metadata_executable(tmp_path)
 client=CodexMetadataClient(config_for(script,catalog))
 result=client.observe('project',selected_route(),refresh=True)
 assert result['eligibility']=='available' and result['refresh_requested']
 rows=[json.loads(line) for line in log.read_text().splitlines()]
 assert [row['method'] for row in rows]==['initialize','initialized','account/read','account/rateLimits/read','account/read']
 assert rows[2]['params']=={'refreshToken':True} and rows[3]['params']['supportsLunaReserve'] is False
 assert all('forced_login_method' not in arg and 'cli_auth_credentials_store' not in arg for arg in STARTUP)
 assert 'MUST_NOT_BE_PERSISTED' not in json.dumps(result)


@pytest.mark.parametrize('case,code',[('account_change','AUTH_CHANGED'),('server_request','AUTH_INTERACTIVE_REQUIRED'),('flood','STATUS_BOUND')])
def test_metadata_failure_is_bounded_and_sanitized(tmp_path,case,code):
 script,_,catalog=metadata_executable(tmp_path,**{case:True})
 with pytest.raises(Mark2Error) as error:CodexMetadataClient(config_for(script,catalog),timeout=1).observe('project',selected_route())
 assert error.value.code==code and 'MUST_NOT_BE_PERSISTED' not in str(error.value)


def test_account_reassessment_is_explicit_preserves_allowance_and_returns_fresh_checkpoint(project,tmp_path):
 from mark2.provider_lifecycle import reassess
 store,_,started,selected,packet,provider=observed_task(project,tmp_path);dispatch(store,started,selected,packet,provider)
 saved=checkpoint(store,started['task_id'],'continue after account change');before=store.task(started['task_id'])
 body=json.loads(before['body']);key=next(iter(body['provider_bindings']));old_grant=body['authorization_ref']
 provider.quota=quota(account_id='explicitly-new-account')
 with pytest.raises(Mark2Error):resume(store,started['task_id'],saved['checkpoint'],provider_resolver=lambda config:provider)
 with pytest.raises(Mark2Error):reassess(store,started['task_id'],key,selected,provider,source='')
 result=reassess(store,started['task_id'],key,selected,provider,source='human confirmed current subscription account')
 after=store.task(started['task_id']);updated=json.loads(after['body'])
 assert result['authorization_ref']!=old_grant and old_grant in updated['authorization_lineage']
 assert after['remaining']==before['remaining'] and after['deadline']==before['deadline'] and after['epoch']==before['epoch']
 assert result['allowance_changed'] is False and result['scope_changed'] is False
 assert resume(store,started['task_id'],result['checkpoint'],provider_resolver=lambda config:provider)['task_id']==started['task_id']


def test_missing_known_window_is_not_erased_by_repeated_failed_reads(project,tmp_path):
 store,_,started,selected,packet,provider=observed_task(project,tmp_path);dispatch(store,started,selected,packet,provider)
 provider.quota['rateLimitsByLimitId']['codex']['secondary']=None
 with pytest.raises(Mark2Error) as error:dispatch(store,started,selected,packet,provider,key='missing-week')
 assert error.value.code=='QUOTA_UNKNOWN'
 saved=error.value.continuation
 with pytest.raises(Mark2Error) as error:resume(store,started['task_id'],saved['checkpoint'],provider_resolver=lambda config:provider)
 assert error.value.code=='QUOTA_UNKNOWN'
 provider.quota=quota(0,100)
 with pytest.raises(Mark2Error) as error:resume(store,started['task_id'],saved['checkpoint'],provider_resolver=lambda config:provider)
 assert error.value.code=='QUOTA_LIMITED'


def test_different_route_cannot_bypass_task_account_continuity(project,tmp_path):
 store,_,started,selected,packet,provider=observed_task(project,tmp_path);dispatch(store,started,selected,packet,provider)
 second={**selected,'id':'another-qualified-route'};changed=json.loads(json.dumps(packet));changed['route_pin']['capability_manifest_hash']=digest(second)
 provider.quota=quota(account_id='another-account')
 with pytest.raises(Mark2Error) as error:dispatch(store,started,second,changed,provider,key='different-route')
 assert error.value.code=='AUTH_CHANGED' and provider.calls==1


@pytest.mark.parametrize('window',['secondary','spend_control'])
def test_first_unknown_required_window_blocks_before_inference(project,tmp_path,window):
 store,_,started,selected,packet,provider=observed_task(project,tmp_path)
 provider.quota['rateLimitsByLimitId']['codex']['secondary' if window=='secondary' else 'spendControlReached']=None
 with pytest.raises(Mark2Error) as error:dispatch(store,started,selected,packet,provider)
 assert error.value.code=='QUOTA_UNKNOWN' and provider.calls==0


def test_failed_resume_preserves_new_individual_limit_without_invalidating_checkpoint(project,tmp_path):
 store,_,started,selected,packet,provider=observed_task(project,tmp_path);dispatch(store,started,selected,packet,provider)
 saved=checkpoint(store,started['task_id'],'same checkpoint remains recoverable');before=store.task(started['task_id'])
 provider.quota['rateLimitsByLimitId']['codex']['individualLimit']={'remainingPercent':0,'resetsAt':1,'used':'100','limit':'100'}
 with pytest.raises(Mark2Error) as error:resume(store,started['task_id'],saved['checkpoint'],provider_resolver=lambda config:provider)
 assert error.value.code=='QUOTA_LIMITED' and store.task(started['task_id'])['revision']==before['revision']
 provider.quota['rateLimitsByLimitId']['codex']['individualLimit']=None
 with pytest.raises(Mark2Error) as error:resume(store,started['task_id'],saved['checkpoint'],provider_resolver=lambda config:provider)
 assert error.value.code=='QUOTA_UNKNOWN'
 provider.quota['rateLimitsByLimitId']['codex']['individualLimit']={'remainingPercent':80,'resetsAt':1,'used':'20','limit':'100'}
 assert resume(store,started['task_id'],saved['checkpoint'],provider_resolver=lambda config:provider)['task_id']==started['task_id']


def test_unqualified_inference_auth_source_is_not_replaced_by_valid_metadata(project,tmp_path):
 store,_,started,selected,packet,provider=observed_task(project,tmp_path)
 provider.observation_context_qualified=lambda:False
 with pytest.raises(Mark2Error) as error:dispatch(store,started,selected,packet,provider)
 assert error.value.code=='INFERENCE_CONTEXT_UNQUALIFIED' and provider.reads==provider.calls==0


@pytest.mark.parametrize('model',[None,[], '', 'x'*201])
def test_bad_model_pin_is_rejected_before_any_metadata_process(tmp_path,monkeypatch,model):
 config=configuration(tmp_path);config['model']=model
 monkeypatch.setattr('subprocess.Popen',lambda *a,**k:pytest.fail('invalid model launched metadata process'))
 with pytest.raises(Mark2Error) as error:CodexMetadataClient(config)
 assert error.value.code=='PROVIDER_CONFIG'


def test_missing_initial_auth_can_establish_first_identity_after_supported_login(project,tmp_path):
 store,_,started,selected,packet,provider=observed_task(project,tmp_path)
 provider.account={'account':None,'requiresOpenaiAuth':True};provider.quota={}
 with pytest.raises(Mark2Error) as error:dispatch(store,started,selected,packet,provider)
 assert error.value.code=='AUTH_INTERACTIVE_REQUIRED' and provider.calls==0
 saved=error.value.continuation
 provider.account=account();provider.quota=quota()
 assert resume(store,started['task_id'],saved['checkpoint'],provider_resolver=lambda config:provider)['task_id']==started['task_id']
 assert provider.calls==0


def test_expired_auth_preserves_known_identity_until_same_account_returns(project,tmp_path):
 store,_,started,selected,packet,provider=observed_task(project,tmp_path);dispatch(store,started,selected,packet,provider)
 saved=checkpoint(store,started['task_id'],'continue after supported sign-in')
 provider.account={'account':None,'requiresOpenaiAuth':True};provider.quota={}
 with pytest.raises(Mark2Error) as error:resume(store,started['task_id'],saved['checkpoint'],provider_resolver=lambda config:provider)
 assert error.value.code=='AUTH_INTERACTIVE_REQUIRED'
 provider.account=account();provider.quota=quota()
 assert resume(store,started['task_id'],saved['checkpoint'],provider_resolver=lambda config:provider)['status']=='READY_TO_BUILD'


def test_large_server_request_cannot_block_rejection_pipe(tmp_path):
 import time
 script,_,catalog=metadata_executable(tmp_path)
 text=script.read_text().replace("if SERVER and request['method']=='account/read':", "if request['method']=='account/read':")
 text=text.replace("{'id':'refresh','method':'account/chatgptAuthTokens/refresh','params':{}}", "{'id':'x'*100000,'method':'account/chatgptAuthTokens/refresh','params':{}}")
 text=text.replace('flush=True);continue\n if request', "flush=True);__import__('time').sleep(30);continue\n if request")
 script.write_text(text)
 started=__import__('time').monotonic()
 with pytest.raises(Mark2Error) as error:CodexMetadataClient(config_for(script,catalog),timeout=1).observe('project',selected_route())
 assert error.value.code=='AUTH_INTERACTIVE_REQUIRED' and time.monotonic()-started < 2


def test_metadata_timeout_is_bounded_without_startup_response(tmp_path):
 import time
 script,_,catalog=metadata_executable(tmp_path)
 script.write_text(script.read_text().replace('for line in sys.stdin:',"__import__('time').sleep(30)\nfor line in sys.stdin:"))
 started=time.monotonic()
 with pytest.raises(Mark2Error) as error:CodexMetadataClient(config_for(script,catalog),timeout=.3).observe('project',selected_route())
 assert error.value.code=='STATUS_TIMEOUT' and time.monotonic()-started < 2


@pytest.mark.parametrize('method',['chatgpt','apiKey','none'])
def test_account_metadata_source_uses_captured_child_environment(tmp_path,monkeypatch,method):
 import mark2.providers.account_status as status
 script,log,catalog=metadata_executable(tmp_path)
 if method!='chatgpt':
  old='ACCOUNT='+repr(account())
  replacement='ACCOUNT='+repr({'account':None,'requiresOpenaiAuth':True} if method=='none' else account(method))
  script.write_text(script.read_text().replace(old,replacement))
 monkeypatch.setenv('CODEX_HOME',str(tmp_path/'captured-auth-context'))
 expected=status.auth_source_context(dict(__import__('os').environ))
 original=status.normalize
 def concurrent_parent_change(*args,**kwargs):
  monkeypatch.setenv('CODEX_HOME',str(tmp_path/'changed-parent-context'))
  return original(*args,**kwargs)
 monkeypatch.setattr(status,'normalize',concurrent_parent_change)
 result=CodexMetadataClient(config_for(script,catalog)).observe('project',selected_route())
 assert result['source_context']==expected
 rows=[json.loads(line) for line in log.read_text().splitlines()]
 if method!='chatgpt':assert [row['method'] for row in rows]==['initialize','initialized','account/read']
 assert all('login' not in row['method'] and 'logout' not in row['method'] for row in rows)


@pytest.mark.parametrize('changed',['executable','catalog'])
def test_metadata_pin_mismatch_blocks_before_process_start(tmp_path,monkeypatch,changed):
 config=configuration(tmp_path)
 if changed=='executable':config['expected_executable_sha256']='0'*64
 else:Path(config['catalog_path']).write_text('changed after pin')
 monkeypatch.setattr('subprocess.Popen',lambda *a,**k:pytest.fail('unverified transport started'))
 with pytest.raises(Mark2Error) as error:CodexMetadataClient(config).observe('project',selected_route())
 assert error.value.code=='TRANSPORT_CHANGED'


def test_one_explicit_account_reassessment_updates_all_responsibilities(project,tmp_path):
 from mark2.provider_lifecycle import reassess
 store,_,started,selected,packet,provider=observed_task(project,tmp_path);dispatch(store,started,selected,packet,provider)
 second={**selected,'id':'second-qualified-route'};changed=json.loads(json.dumps(packet));changed['route_pin']['capability_manifest_hash']=digest(second)
 dispatch(store,started,second,changed,provider,key='other-route')
 saved=checkpoint(store,started['task_id'],'account change applies to all preserved roles')
 before=store.task(started['task_id'])
 from mark2.provider_lifecycle import binding_key
 key=binding_key(selected,'low','implementer')
 provider.quota=quota(account_id='new-account')
 result=reassess(store,started['task_id'],key,selected,provider,source='human approved current account for this task',resolver=lambda config:provider)
 assert result['responsibilities_reassessed']==2
 assert resume(store,started['task_id'],result['checkpoint'],provider_resolver=lambda config:provider)['status']=='READY_TO_BUILD'
 after=store.task(started['task_id']);assert after['remaining']==before['remaining'] and after['deadline']==before['deadline']


def test_reassessment_uses_current_required_effort_after_risk_escalation(project,tmp_path):
 from mark2.provider_lifecycle import reassess,binding_key
 from mark2.contracts import plan_hash
 store,runtime,started,selected,packet,provider=observed_task(project,tmp_path);dispatch(store,started,selected,packet,provider)
 with store.connect() as db:original=json.loads(db.execute('SELECT body FROM plans WHERE task_id=?',(started['task_id'],)).fetchone()[0])
 checkpoint(store,started['task_id'],'settled provider proposal before steering')
 runtime.steering(started['task_id'],'Update authorization behavior',[{'id':'AC-01','statement':'value.txt contains exactly new newline'}])
 body=json.loads(store.task(started['task_id'])['body']);updated={**original,'steering_version':body['steering_version'],'risk':'high','criteria':body['criteria']}
 runtime.submit_plan(updated);runtime.authorize(started['task_id'],plan_hash(updated),source='human approved high-risk current plan',execution_mode='local')
 checkpoint(store,started['task_id'],'reassess stronger required worker effort')
 high={**selected,'efforts':['medium'],'qualification':{**selected['qualification'],'risks':['high']}}
 provider.config={**provider.config,'reasoning_effort':'medium'};provider.reasoning_effort='medium'
 result=reassess(store,started['task_id'],binding_key(selected,'low','implementer'),high,provider,source='human approved required medium effort')
 after=json.loads(store.task(started['task_id'])['body'])
 assert after['provider_bindings'][result['binding_key']]['effort']=='medium'
 assert resume(store,started['task_id'],result['checkpoint'],provider_resolver=lambda config:provider)['status']=='READY_TO_BUILD'


def test_exhausted_pinning_allowance_does_not_launch_version_probe(tmp_path,monkeypatch):
 import time
 client=CodexMetadataClient(configuration(tmp_path),timeout=.01)
 monkeypatch.setattr(client,'_check_pins',lambda deadline:time.sleep(.02))
 monkeypatch.setattr('subprocess.Popen',lambda *a,**k:pytest.fail('expired metadata budget launched a process'))
 with pytest.raises(Mark2Error) as error:client.observe('project',selected_route())
 assert error.value.code=='STATUS_TIMEOUT'


def test_quota_stop_survives_checkpoint_artifact_failure_and_status_exposes_recovery_key(project,tmp_path,monkeypatch):
 import mark2.continuation as continuation
 from mark2.provider_lifecycle import status_summary
 store,_,started,selected,packet,provider=observed_task(project,tmp_path);provider.quota=quota(100,100,allowed=False)
 actual=continuation.checkpoint
 monkeypatch.setattr(continuation,'checkpoint',lambda *a,**k:(_ for _ in ()).throw(OSError('artifact write injection')))
 with pytest.raises(Mark2Error) as error:dispatch(store,started,selected,packet,provider)
 assert error.value.code=='QUOTA_LIMITED' and error.value.checkpoint_error=='OSError'
 assert store.task(started['task_id'])['status']=='CHECKPOINTED' and provider.calls==0
 summary=status_summary(store,started['task_id']);assert len(summary)==1 and summary[0]['binding_key'] and summary[0]['eligibility_snapshot']=='limited'
 monkeypatch.setattr(continuation,'checkpoint',actual)
 saved=checkpoint(store,started['task_id'],'retry durable checkpoint after disk recovery')
 provider.quota=quota()
 assert resume(store,started['task_id'],saved['checkpoint'],provider_resolver=lambda config:provider)['status']=='READY_TO_BUILD'
 assert 'provider_pause_pending' not in json.loads(store.task(started['task_id'])['body'])
