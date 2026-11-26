from pathlib import Path
import json
import sys
import pytest
from mark2.bootstrap import preview, apply
from mark2.state import Store
from mark2.runtime import Runtime
from mark2.resources import resource_hash
from mark2.util import digest

@pytest.fixture
def project(tmp_path):
 root=tmp_path/'project space Ω';root.mkdir()
 (root/'value.txt').write_text('old\n')
 (root/'unrelated.txt').write_text('preserve\n')
 tx=preview(root);apply(root,tx['transaction_id'],tx['expected_hash'])
 policy=root/'.mark2/policies.json';data=json.loads(policy.read_text());data['allow_local_checks']=True;policy.write_text(json.dumps(data))
 return root

def prepared(root, *, risk='low', size='S', command=None, expectations=None, paths=None, chat_id=None, activation_id=None, objective="Replace old with new while preserving unrelated files"):
 store=Store(root);runtime=Runtime(store)
 paths=paths or ['value.txt']
 started=runtime.start(objective,[{'id':'AC-01','statement':'value.txt contains exactly new newline'}],paths=paths,size=size,risk=risk,chat_id=chat_id,activation_id=activation_id)
 base=started['base_snapshot'];task=started['task_id']
 method={'schema':'verification-method/v1','id':'V-01','criterion_id':'AC-01','behavior_under_test':'exact requested text','method_kind':'exact_text','oracle_source':{'kind':'user_requirement','ref':'task:AC-01','hash':digest(b'new\n')},'required_inputs':['value.txt'],'fixture_or_environment':'disposable snapshot','expected_observation':'new newline','counterexample_or_negative_control':'old newline fails exact-text assertion','coverage_limits':['exact requested text only'],'independence_level':'requirement_based','snapshot_ref':base,'result_receipt_refs':[]}
 check={'id':'C-01','argv':command or [sys.executable,'-c',"from pathlib import Path; assert Path('value.txt').read_text()=='new\\n'; print('TEXT_OK')"],'cwd':'.','timeout_seconds':10,'expected_exit_code':0,'method_refs':['V-01'],'required_inputs':['value.txt'],'environment':{'kind':'local','image':None},'expectations':expectations or [{'kind':'stdout_contains','path':None,'value':'TEXT_OK'},{'kind':'file_equals','path':'value.txt','value':'new\n'}]}
 tasks=[{'id':'W-'+str(i+1),'role':'implementer','objective':'Update '+p,'ownership':[p],'dependencies':[] if i==0 else ['W-'+str(i)],'checks':[]} for i,p in enumerate(paths)]
 decision=store.artifact({'schema':'decision/v1','question':'How to make the exact requested text change while preserving unrelated work?','considered_options':[{'id':'exact-change','benefits':['Matches the explicit criterion'],'downside':['Only the named fixture scope is covered'],'assumptions':['The approved text contract remains current']}],'choice':'exact-change','rationale':'Apply the exact requirement; no unresolved design choice is delegated.','invariants':['Preserve unrelated work'],'allowed_local_choices':['Private names'],'unresolved_decisions':[]})
 plan={'schema':'change-plan/v2','project_id':store.project_id,'task_id':task,'original_request_hash':started['brief']['original_request_hash'],'steering_version':0,'base_snapshot':base,'decision_ref':decision,'resource_hash':resource_hash(),'policy_version':'gateway/v1','size':size,'risk':started['route']['risk'],'scope':paths,'required_writes':paths,'criteria':started['brief']['criteria'],'methods':[method],'tasks':tasks,'checks':[check],'unresolved_decisions':[],'rollback':'Restore exact preimage through separately authorized plan'}
 return store,runtime,started,plan

def authorized(root, **kwargs):
 store,runtime,started,plan=prepared(root,**kwargs)
 pin=runtime.submit_plan(plan)['plan_hash'];runtime.authorize(started['task_id'],pin,source='test operator exact task authority',execution_mode='local')
 return store,runtime,started,plan

def write_new(store,started,path='value.txt',item='W-1',content='new\n',key='write-1'):
 from mark2.tools import Gateway
 target=store.root/path
 return Gateway(store,started['task_id']).perform(key,'implementer',item,'patch.apply',{'path':path,'before_hash':digest(target.read_bytes()) if target.exists() else None,'content':content})

def run_check(store,started,key='check-1'):
 from mark2.tools import Gateway
 return Gateway(store,started['task_id']).perform(key,'test_executor','verification','tests.run',{'check_id':'C-01'})

def alignment(store, started, receipt, criterion_id='AC-01', observation_indexes=None):
 from mark2.alignment import alignment_packet
 task_id=started['task_id']
 info=alignment_packet(store,task_id,allow_expired=True)
 packet=info['packet']
 diff_ref=packet.get('diff_ref')
 if diff_ref:
  source_refs=[diff_ref]
 elif packet.get('source_refs'):
  source_refs=list(packet['source_refs'])
 else:
  source_refs=[]
 if observation_indexes is not None:
  obs_idx=list(observation_indexes)
 else:
  eligible=packet.get('eligible_criterion_evidence',{}).get(criterion_id,[])
  found=[e for e in eligible if e.get('receipt_ref')==receipt]
  if found:
   obs_idx=list(found[0]['observation_indexes'])
  else:
   obs_idx=[0]
 crit_list=packet.get('criteria',[])
 if crit_list and all(c.get('id')!=criterion_id for c in crit_list):
  crit_list=[{'id':criterion_id}]
 if not crit_list:
  crit_list=[{'id':criterion_id}]
 criterion_results=[]
 for crit in crit_list:
  cid=crit['id']
  if cid==criterion_id:
   c_receipt=receipt;c_obs=obs_idx
  else:
   eligible=packet.get('eligible_criterion_evidence',{}).get(cid,[])
   if eligible:
    c_receipt=eligible[0]['receipt_ref']
    c_obs=list(eligible[0]['observation_indexes'])
   else:
    c_receipt=receipt;c_obs=obs_idx
  criterion_results.append({
   'id':cid,
   'status':'satisfied',
   'evidence':[{'receipt_ref':c_receipt,'observation_indexes':c_obs}],
   'rationale':f'Fixture verified: {cid} matched expected observation at index {c_obs}.',
   'source_refs':source_refs,
   'limitations':[],
  })
 return {
  'schema':'alignment/v2',
  'packet_ref':info['packet_ref'],
  'original_request_hash':packet['original_request_hash'],
  'steering_version':packet['steering_version'],
  'verdict':'PASS',
  'unresolved_issues':[],
  'criterion_results':criterion_results,
 }


# Release lanes are deliberately opt-in; missing prerequisites are errors.
LANES = ('offline', 'docker', 'installed_transport', 'process_inspection', 'live_provider')

def pytest_addoption(parser):
 parser.addoption('--lane', choices=LANES, default='offline', help='Explicit Mark 2 evidence lane (default offline)')

def lane_prerequisite(lane):
 import os, re, subprocess
 def probe(argv):
  try:
   result=subprocess.run(argv,capture_output=True,text=True,timeout=15)
   return result.returncode==0
  except (OSError,subprocess.TimeoutExpired):return False
 if lane in ('docker','installed_transport'):
  image=os.environ.get('MARK2_DOCKER_IMAGE','')
  if not re.fullmatch(r'[^\s]+@sha256:[0-9a-f]{64}',image):return 'MARK2_DOCKER_IMAGE must name an existing digest-pinned image'
  if not probe(['docker','info','--format','{{.ServerVersion}}']):return 'Docker daemon is unavailable'
  if not probe(['docker','image','inspect',image]):return 'Digest-pinned Docker image is missing; prepare it explicitly'
 if lane=='installed_transport':
  bundle=Path(os.environ.get('MARK2_TRANSPORT_BUNDLE','/nonexistent'))
  if not (bundle/'venv/bin/python').is_file() or not (bundle/'installation.json').is_file():return 'MARK2_TRANSPORT_BUNDLE must contain venv/bin/python and installation.json'
 if lane=='process_inspection' and not probe(['ps','-o','stat=','-p',str(os.getpid())]):return 'Process inspection is unavailable'
 if lane=='live_provider' and os.environ.get('MARK2_LIVE_PROVIDER_AUTHORIZED')!='1':return 'Live provider lane requires separate explicit authority'
 return None

def pytest_collection_modifyitems(config,items):
 lane=config.getoption('--lane');selected=[];excluded=[]
 for item in items:
  lanes={name for name in LANES if item.get_closest_marker(name)}
  if not lanes:item.add_marker(pytest.mark.offline);lanes={'offline'}
  (selected if lane in lanes else excluded).append(item)
 config._mark2_lane_counts=(lane,len(items),len(selected),len(excluded))
 if excluded:config.hook.pytest_deselected(items=excluded)
 items[:]=selected
 if not selected:raise pytest.UsageError('Mark 2 lane '+lane+' collected zero selected cases')
 if not config.getoption('collectonly'):
  reason=lane_prerequisite(lane)
  if reason:raise pytest.UsageError('Mark 2 lane '+lane+' BLOCKED: '+reason)

def pytest_terminal_summary(terminalreporter,exitstatus,config):
 counts=getattr(config,'_mark2_lane_counts',None)
 if counts:
  lane,total,selected,excluded=counts
  outcomes={name:len(terminalreporter.stats.get(name,[])) for name in ('passed','failed','skipped','error')}
  terminalreporter.write_sep('=',f'Mark 2 lane={lane} collected={total} selected={selected} excluded={excluded} outcomes={outcomes}')
