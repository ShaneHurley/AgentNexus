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

def prepared(root, *, risk='low', size='S', command=None, expectations=None, paths=None, chat_id=None, activation_id=None):
 store=Store(root);runtime=Runtime(store)
 paths=paths or ['value.txt']
 started=runtime.start('Replace old with new while preserving unrelated files',[{'id':'AC-01','statement':'value.txt contains exactly new newline'}],paths=paths,size=size,risk=risk,chat_id=chat_id,activation_id=activation_id)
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

def alignment(started, receipt):
 return {'schema':'alignment/v1','original_request_hash':started['brief']['original_request_hash'],'steering_version':0,'criterion_results':[{'id':'AC-01','status':'satisfied','evidence_refs':[receipt]}],'verdict':'PASS'}
