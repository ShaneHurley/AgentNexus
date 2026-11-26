from pathlib import Path
src=Path('/Users/shurley/Documents/AgentNexus/mark 2/src/mark2');tests=src.parents[1]/'tests'
p=src/'dispatch.py';s=p.read_text();line='    usage_configuration_ref = store.artifact(provider.configuration()) if callable(getattr(provider,"configuration",None)) else digest(chosen)\n';assert line in s;s=s.replace(line,'    usage_configuration_ref = None\n',1);s=s.replace('    try:\n        fence = store.acquire(task_id, owner, seconds=240)','    try:\n        usage_configuration_ref = store.artifact(provider.configuration()) if callable(getattr(provider,"configuration",None)) else digest(chosen)\n        fence = store.acquire(task_id, owner, seconds=240)',1);p.write_text(s)
p=src/'routing.py';s=p.read_text().replace('from .errors import require','from .errors import require\nfrom .util import digest',1)
old='reasons.append(json.dumps({"kind":"risk_rule","rule":rule,"source":source,"source_text":text[:1500],"matched":normalized[token.start():end],"start":token.start(),"end":end,"span_encoding":"NFKC_casefold"},sort_keys=True,separators=(",",":")))'
new='''excerpt_start=max(0,token.start()-80)
                reason=json.dumps({"kind":"risk_rule","rule":rule,"source":source,"source_sha256":digest(text.encode('utf-8')),"source_text":normalized[excerpt_start:excerpt_start+256],"source_excerpt_start":excerpt_start,"matched":normalized[token.start():end][:128],"start":token.start(),"end":end,"span_encoding":"NFKC_casefold"},ensure_ascii=False,sort_keys=True,separators=(",",":"))
                require(len(reason)<=4000,"ROUTE_EVIDENCE_BOUND","Risk explanation exceeds v1 evidence bound")
                reasons.append(reason)'''
assert old in s;s=s.replace(old,new);s=s.replace('    evidence = (evidence +', '    require(not reasons or len(evidence)<128,"ROUTE_EVIDENCE_BOUND","Reserve evidence capacity for risk explanations")\n    evidence = (evidence +',1);p.write_text(s)
p=tests/'conftest.py';s=p.read_text().replace('activation_id=None):','activation_id=None, objective="Replace old with new while preserving unrelated files"):',1).replace("runtime.start('Replace old with new while preserving unrelated files',","runtime.start(objective,",1);p.write_text(s)
p=tests/'test_risk_classification.py';s=p.read_text();start=s.index('def test_fresh_author_fixture');s=s[:start]+'''def test_fresh_author_fixture_no_longer_hits_historical_route_downgrade(project):
 from .conftest import authorized
 from .test_dispatch import route,worker_packet,Observer
 from mark2.dispatch import invoke_role
 from mark2.providers.base import InvocationResult,ToolCall
 store,runtime,started,plan=authorized(project,objective='Update authored documentation')
 assert started['route']['risk']=='low' and plan['risk']=='low'
 assert store.task(started['task_id'])['status']=='READY_TO_BUILD'
 selected=route('implementer');packet=worker_packet(store,started,plan,selected)
 class Reader(Observer):
  def invoke(self,request):
   self.calls+=1
   return InvocationResult(tool_calls=[ToolCall('filesystem.read',{'path':'value.txt'},'read')])
 provider=Reader(None)
 result=invoke_role(store,started['task_id'],'implementer',packet,[selected],provider=provider,route_id=selected['id'],operation_key='fresh-authored')
 assert provider.calls==1 and result['record']['route_id']==selected['id']

@pytest.mark.parametrize('prefix',['é'*1490,'\\x01'*1490,'表'*1800])
def test_long_encoded_explanation_retains_match_and_source_identity(prefix):
 from mark2.util import digest
 text=prefix+' auth'
 result=classify(text);reason=json.loads(result['repository_evidence'][0])
 assert result['risk']=='high' and len(result['repository_evidence'][0])<=4000
 assert reason['matched']=='auth' and reason['start']>=1490
 assert reason['source_sha256']==digest(text.encode())
 assert 'auth' in reason['source_text']

def test_long_unicode_sensitive_path_explanation_is_bounded():
 result=classify('Update one line',paths=['表'*1500+'/auth.py'])
 assert result['risk']=='high' and all(len(item)<=4000 for item in result['repository_evidence'])
''';p.write_text(s)
p=tests/'test_usage_accounting.py';p.write_text(p.read_text()+'''

@pytest.mark.parametrize('failure',['configuration','artifact'])
def test_metering_setup_failure_releases_workspace_without_admission(project,monkeypatch,failure):
 store,task,started,plan=setup(project);selected=route('implementer');packet=worker_packet(store,started,plan,selected)
 class Configured(Observer):
  def configuration(self):
   if failure=='configuration':raise OSError('fixture configuration')
   return {'metering_fixture':True}
 provider=Configured(lambda request:pytest.fail('must not invoke'))
 if failure=='artifact':
  original=store.artifact
  def fail(value,*a,**k):
   if value=={'metering_fixture':True}:raise OSError('fixture artifact')
   return original(value,*a,**k)
  monkeypatch.setattr(store,'artifact',fail)
 with pytest.raises(OSError):invoke_role(store,task,'implementer',packet,[selected],provider=provider,route_id=selected['id'],operation_key='setup-failure')
 with store.connect() as db:
  assert db.execute('SELECT count(*) FROM invocations').fetchone()[0]==0
  assert db.execute("SELECT count(*) FROM leases WHERE expires>?",(__import__('time').time(),)).fetchone()[0]==0
 assert provider.calls==0

def test_timing_failure_after_committed_patch_preserves_receipt_and_no_replay(project,monkeypatch):
 import mark2.telemetry as telemetry
 from .conftest import write_new
 store,task,started,_=setup(project)
 def fail(*a,**k):raise OSError('observer fails after patch commit')
 monkeypatch.setattr(telemetry,'record',fail)
 result=telemetry.observe_call(store,task,'worker_execution',lambda:write_new(store,started))
 assert (project/'value.txt').read_text()=='new\\n' and result['telemetry_warning']
 with store.connect() as db:
  assert db.execute('SELECT count(*) FROM tool_receipts').fetchone()[0]==1
  assert db.execute("SELECT state FROM invocations WHERE key='write-1'").fetchone()[0]=='complete'
 assert store.read_artifact(result['receipt'])
''')
p=tests/'test_runtime.py';p.write_text(p.read_text()+'''

def test_one_line_sensitive_task_cannot_weaken_intake_risk(project):
 store,runtime,started,plan=prepared(project,objective='Change auth permissions in one line')
 assert started['route']['risk']=='high'
 plan['risk']='low'
 with pytest.raises(Mark2Error) as error:runtime.submit_plan(plan)
 assert error.value.code=='ROUTE_DOWNGRADE'
''')
