"""Independent lexical cases for sensitive routing and historical false positives."""
import json
import pytest
from mark2.intake import brief
from mark2.routing import assess
from .conftest import prepared

def classify(text,paths=(),risk='low'):
 return assess(brief('fixture',text,[{'id':'AC-01','statement':'Requested behavior is observed'}]),paths=paths,risk=risk)

@pytest.mark.parametrize('text',['author','authored','authorship','Edit author-guide.md','Add author metadata','Copyright authority note'])
def test_benign_author_words(text):
 result=classify(text,paths=['docs/author-guide.md'])
 assert result['risk']=='low' and result['repository_evidence']==[]

@pytest.mark.parametrize('text',['auth','authenticate','authenticated','authenticating','authentication','authorize','authorized','authorizing','authorization','credentials','secrets','permissions','payment','payments','migrate','migrating','migration','delete','deleting','deletion','concurrent','concurrency','public API','public_api','trust-boundary','trust boundaries','SECURITY','ＡＵＴＨ'])
def test_explicit_risk_inflections(text):
 result=classify('One-line change to '+text)
 assert result['risk']=='high' and result['effort_intent']=='high'
 reason=json.loads(result['repository_evidence'][0]);assert reason['kind']=='risk_rule' and reason['source']=='intent'

@pytest.mark.parametrize('path',['auth.py','src/auth/login.py','src\\auth\\login.py','AUTH.py','src/authentication_test.py','payments/handler.py','db/migrations/001.py','concurrency-test.py','public-api.md','trust_boundary.py'])
def test_sensitive_paths(path):
 result=classify('Update authored note',paths=[path]);assert result['risk']=='high'
 reason=json.loads(result['repository_evidence'][0]);assert reason['source']=='path' and reason['source_sha256']==__import__('mark2.util',fromlist=['digest']).digest(path.encode())

def test_mixed_and_explicit_risk_never_downgrades():
 assert classify('authored permissions guide')['risk']=='high'
 assert classify('author',risk='high')['risk']=='high'
 assert classify('author',risk='medium')['risk']=='medium'

def test_fresh_author_fixture_no_longer_hits_historical_route_downgrade(project):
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

@pytest.mark.parametrize('prefix',['é'*1490,'\x01'*1490,'表'*1800])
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
