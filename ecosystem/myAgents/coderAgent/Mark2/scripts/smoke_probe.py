#!/usr/bin/env python3
"""Installed-package experiment rejects a candidate using explicit behavior cases."""
import argparse
import json
from pathlib import Path
import sys

from mark2.bootstrap import preview,apply
from mark2.state import Store
from mark2.runtime import Runtime
from mark2.probes import run_probe
from mark2.resources import resource_hash
from mark2.util import digest

parser=argparse.ArgumentParser()
parser.add_argument('--project',required=True)
parser.add_argument('--image',required=True)
args=parser.parse_args()
root=Path(args.project);root.mkdir()
(root/'candidate.py').write_text("def parse(value):\n    return tuple(value.split(':',1)) if ':' in value else None\n")
tx=preview(root);apply(root,tx['transaction_id'],tx['expected_hash'])
store=Store(root);runtime=Runtime(store)
started=runtime.start('Measure whether the candidate satisfies the explicit split-label behavior cases before choosing its design',[{'id':'AC-01','statement':'The frozen measurement compares candidate results to five explicit requirement cases'}],paths=['candidate.py'],size='S')
base=started['base_snapshot'];task=started['task_id']
command="import json; from candidate import parse; cases=[('scope:kind:value',('scope:kind','value')),('plain',None),(':value',None),('scope:',None),('scope:value',('scope','value'))]; print(json.dumps({'violations':sum(parse(value)!=expected for value,expected in cases)}))"
check={'id':'C-PROBE','argv':['python','-c',command],'cwd':'.','timeout_seconds':15,'expected_exit_code':0,'method_refs':['V-01'],'required_inputs':['candidate.py'],'environment':{'kind':'docker','image':args.image},'expectations':[{'kind':'stdout_contains','path':None,'value':'violations'}]}
probe={'schema':'probe/v2','probe_id':'P-PARSER','question':'Does the candidate meet the declared split-label requirements?','hypothesis':'No explicit fixture violates the candidate behavior','comparison':['candidate parse','five user-requirement input/output pairs'],'fixture':'Frozen candidate.py and five explicit behavior cases','maximum_duration_seconds':120,'maximum_model_calls':0,'permitted_effects':[],'measurement':'Count candidate outputs differing from explicit expectations','success_threshold':'Zero violations','failure_threshold':'At least one violation','inconclusive_rule':'Preserve evidence and return to planning','cleanup':'Retain outputs/receipt and discard copied container workspace','decision_if_pass':'Candidate is suitable only for this bounded fixture scope','decision_if_fail':'Reject candidate design; fix it under a separately approved implementation plan','can_change_decision':True,'snapshot_ref':base,'check_hash':digest(check),'check_id':check['id'],'cash_allowance_usd':0,'measurement_spec':{'source':'stdout_json_number','json_key':'violations','direction':'lower_is_better','success_boundary':0,'failure_boundary':1}}
probe_ref=store.artifact(probe)
decision_ref=store.artifact({'schema':'decision/v2','question':'Which bounded behavior experiment should inform the later parser design?','considered_options':[{'id':'measure-explicit-cases','benefits':['Directly checks the stated cases'],'downside':['Five cases do not prove arbitrary parser behavior'],'assumptions':['The explicit input/output contract remains current']}],'choice':'measure-explicit-cases','rationale':'Freeze this measurement protocol; a production change requires a later plan','invariants':['Preserve original candidate bytes','No provider/account/network access'],'allowed_local_choices':[],'unresolved_decisions':[],'probe_refs':[probe_ref]})
method={'schema':'verification-method/v1','id':'V-01','criterion_id':'AC-01','behavior_under_test':'Five explicit split-label input/output cases','method_kind':'behavior','oracle_source':{'kind':'user_requirement','ref':'task:AC-01','hash':digest(command)},'required_inputs':['candidate.py'],'fixture_or_environment':'Pinned isolated Python container','expected_observation':'Complete JSON violation count','counterexample_or_negative_control':'The baseline first-split/empty-label candidate violates three cases','coverage_limits':['Five explicit cases only'],'independence_level':'requirement_based','snapshot_ref':base,'result_receipt_refs':[]}
plan={'schema':'change-plan/v2','project_id':store.project_id,'task_id':task,'original_request_hash':started['brief']['original_request_hash'],'steering_version':0,'base_snapshot':base,'decision_ref':decision_ref,'resource_hash':resource_hash(),'policy_version':'gateway/v1','size':'S','risk':started['route']['risk'],'scope':['candidate.py'],'required_writes':[],'criteria':started['brief']['criteria'],'methods':[method],'tasks':[{'id':'W-1','role':'implementer','objective':'Preserve candidate while measuring explicit behavior','ownership':['candidate.py'],'dependencies':[],'checks':[]}],'checks':[check],'unresolved_decisions':[],'rollback':'Discard disposable measurement workspace; never change original candidate'}
pin=runtime.submit_plan(plan)['plan_hash'];runtime.authorize(task,pin,source='explicit internal fixture measurement authority',execution_mode='docker')
result=run_probe(store,task,probe,source='existing exact fixture measurement authorization')
assert result['verdict']=='FAIL' and result['measurement']==3
assert (root/'candidate.py').read_text().startswith('def parse')
assert not any(name.startswith(('agent_core','daily_coder','research_forge','agent_dashboard')) for name in sys.modules)
print(json.dumps({'status':'DIAGNOSTIC_PROBE_VERIFIED','project_id':store.project_id,'task_id':task,'probe_result':result['artifact'],'receipt':result['receipt'],'verdict':result['verdict'],'measurement':result['measurement'],'model_calls':result['model_calls'],'provider_live_certified':False,'implementation_accepted':False}))
