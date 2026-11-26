#!/usr/bin/env python3
"""Actual regression/negative-control task in a NEW disposable repository only."""
from pathlib import Path
import argparse
import json
import sys

from mark2.acceptance import accept
from mark2.bootstrap import preview, apply
from mark2.resources import resource_hash
from mark2.runtime import Runtime
from mark2.state import Store
from mark2.tools import Gateway
from mark2.util import digest

OLD='def split_labels(value):\n    return [part.strip() for part in value.split(",")]\n'
NEW='def split_labels(value):\n    return [label for part in value.split(",") if (label := part.strip())]\n'
TEST='''import unittest
from labels import split_labels

class LabelBehavior(unittest.TestCase):
    def test_empty(self): self.assertEqual(split_labels(''), [])
    def test_whitespace(self): self.assertEqual(split_labels('  '), [])
    def test_repeated_delimiters(self): self.assertEqual(split_labels('a,,,b,'), ['a', 'b'])
    def test_order_and_stripping(self): self.assertEqual(split_labels(' b, a '), ['b', 'a'])
'''

def run(root, image=None):
    root=Path(root)
    if root.exists():raise ValueError('smoke fixture requires a NEW disposable directory')
    root.mkdir(parents=True)
    (root/'labels.py').write_text(OLD)
    (root/'test_labels.py').write_text(TEST)
    tx=preview(root);apply(root,tx['transaction_id'],tx['expected_hash'])
    if not image:
        path=root/'.mark2/policies.json';policy=json.loads(path.read_text());policy['allow_local_checks']=True;path.write_text(json.dumps(policy))
    store=Store(root);runtime=Runtime(store)
    objective='Omit empty split labels, strip nonempty labels and preserve their order.'
    criteria=[{'id':'AC-01','statement':'Empty/whitespace input and repeated delimiters omit empty labels; nonempty labels are stripped in original order.'}]
    started=runtime.start(objective,criteria,paths=['labels.py'],size='S')
    base=started['base_snapshot'];task=started['task_id']
    method={'schema':'verification-method/v1','id':'V-labels','criterion_id':'AC-01','behavior_under_test':objective,'method_kind':'behavior','oracle_source':{'kind':'user_requirement','ref':'task:AC-01','hash':digest(objective.encode())},'required_inputs':['labels.py','test_labels.py'],'fixture_or_environment':'four independent explicit input/output regression cases','expected_observation':'Four cases pass with exact list expectations','counterexample_or_negative_control':'Same approved test command fails on original split implementation before patch','coverage_limits':['String inputs and comma delimiter only'],'independence_level':'requirement_based','snapshot_ref':base,'result_receipt_refs':[]}
    check={'id':'C-labels','argv':['python' if image else sys.executable,'-m','unittest','discover','-s','.','-p','test_labels.py','-v'],'cwd':'.','timeout_seconds':30,'expected_exit_code':0,'method_refs':['V-labels'],'required_inputs':['labels.py','test_labels.py'],'environment':{'kind':'docker' if image else 'local','image':image},'expectations':[{'kind':'test_count_min','path':None,'value':'4'},{'kind':'file_equals','path':'labels.py','value':NEW}]}
    plan={'schema':'change-plan/v2','project_id':store.project_id,'task_id':task,'original_request_hash':started['brief']['original_request_hash'],'steering_version':0,'base_snapshot':base,'decision_ref':store.artifact({'schema':'decision/v1','question':'How should empty stripped labels be handled?','considered_options':[{'id':'filter-empty','benefits':['Satisfies the explicit input/output table'],'downside':['String inputs only'],'assumptions':['Public signature is unchanged']}],'choice':'filter-empty','rationale':'Filter empty stripped labels and preserve the order of nonempty labels.','invariants':['Preserve public signature','Preserve nonempty label order'],'allowed_local_choices':['Private helper names'],'unresolved_decisions':[]}),'resource_hash':resource_hash(),'policy_version':'gateway/v1','size':'S','risk':'low','scope':['labels.py'],'required_writes':['labels.py'],'criteria':criteria,'methods':[method],'tasks':[{'id':'labels-fix','role':'implementer','objective':objective,'ownership':['labels.py'],'dependencies':[],'checks':['C-labels']}],'checks':[check],'unresolved_decisions':[],'rollback':'Restore original labels.py using a separately authorized exact plan'}
    pin=runtime.submit_plan(plan)['plan_hash'];runtime.authorize(task,pin,source='Mark 2 disposable acceptance fixture requested for implementation validation',execution_mode='docker' if image else 'local')
    gateway=Gateway(store,task)
    before=gateway.perform('labels-negative','test_executor','verification','tests.run',{'check_id':'C-labels'})
    assert before['details']['verification']['passed'] is False
    gateway.perform('labels-write','implementer','labels-fix','patch.apply',{'path':'labels.py','before_hash':digest(OLD.encode()),'content':NEW})
    after=gateway.perform('labels-positive','test_executor','verification','tests.run',{'check_id':'C-labels'})
    assert after['details']['verification']['passed']
    runtime.complete_item(task,'labels-fix')
    from mark2.alignment import alignment_packet
    packet_info = alignment_packet(store, task)
    packet = packet_info['packet']
    alignment = {
        'schema': 'alignment/v2',
        'packet_ref': packet_info['packet_ref'],
        'original_request_hash': packet['original_request_hash'],
        'steering_version': packet['steering_version'],
        'verdict': 'PASS',
        'unresolved_issues': [],
        'criterion_results': [{
            'id': 'AC-01',
            'status': 'satisfied',
            'evidence': [{'receipt_ref': after['receipt'], 'observation_indexes': [0, 1]}],
            'rationale': 'Smoke verification: 4 unittest cases passed and labels.py matches expected implementation.',
            'source_refs': [packet['diff_ref']],
            'limitations': [],
        }],
    }
    result=accept(store,task,alignment=alignment)
    return {'status':result['status'],'evidence_tier':result['evidence_tier'],'project_id':store.project_id,'task_id':task,'negative_control':before['receipt'],'positive_check':after['receipt'],'acceptance':result['artifact'],'provider_live_certified':result['provider_live_certified']}

if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--project',required=True);parser.add_argument('--image');args=parser.parse_args()
    print(json.dumps(run(args.project,args.image),sort_keys=True))
