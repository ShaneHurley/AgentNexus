"""Explicit opt-in real isolation gate. A skipped run does not qualify a release."""
import json
import os
import pytest
from .conftest import prepared,write_new,run_check,alignment
from mark2.acceptance import accept

@pytest.mark.skipif(not os.environ.get('MARK2_DOCKER_IMAGE'),reason='explicit pinned existing image required for isolation release gate')
def test_real_isolated_change_acceptance(project):
 store,runtime,started,plan=prepared(project)
 plan['checks'][0]['argv'][0]='python'
 plan['checks'][0]['environment']={'kind':'docker','image':os.environ['MARK2_DOCKER_IMAGE']}
 pin=runtime.submit_plan(plan)['plan_hash']
 runtime.authorize(started['task_id'],pin,source='explicit Mark 2 implementation isolation fixture',execution_mode='docker')
 write_new(store,started);runtime.complete_item(started['task_id'],'W-1')
 result=run_check(store,started)
 assert result['details']['verification']['passed']
 accepted=accept(store,started['task_id'],alignment=alignment(started,result['receipt']))
 assert accepted['status']=='ACCEPTED' and accepted['evidence_tier']=='ISOLATED_EXECUTION_VERIFIED'
 print(json.dumps({'gate':'real Docker acceptance','task_id':started['task_id'],'receipt':result['receipt'],'acceptance':accepted['artifact'],'image':os.environ['MARK2_DOCKER_IMAGE'],'provider_live_certified':False}))
