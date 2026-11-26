"""Automatic conventions and durable project-specific outcome/blocker retrieval."""
import json
import sys
import pytest
from mark2.acceptance import accept
from mark2.bootstrap import preview, apply
from mark2.context import compile_packet, fresh_context
from mark2.continuation import checkpoint, resume
from mark2.errors import Mark2Error
from mark2.history import History
from mark2.project import inventory
from mark2.runtime import Runtime
from mark2.state import Store
from mark2.util import digest
from .conftest import prepared, authorized, write_new, run_check, alignment
from .test_dispatch import worker_packet, route


def test_worker_gets_pinned_current_conventions_and_style_without_new_tools(project):
 (project/'GUIDE.md').write_text('Use established domain names; preserve the public API.\n')
 profile=project/'.mark2/project.json';value=json.loads(profile.read_text())
 value['conventions']=[{'rule':'Use established domain names','source':'GUIDE.md','source_hash':digest((project/'GUIDE.md').read_bytes()),'confidence':'observed'}]
 profile.write_text(json.dumps(value))
 store,_,started,plan=authorized(project)
 value['purpose']='UNREVIEWED_REPLACEMENT';profile.write_text(json.dumps(value))
 selected=route('implementer');packet=worker_packet(store,started,plan,selected)
 with store.connect() as db:grants={row['key'].split(':',1)[1]:json.loads(row['value']) for row in db.execute("SELECT * FROM metadata WHERE key LIKE 'reference-grant:%'")}
 compiled=compile_packet(store,packet,grants)
 context=compiled['protected']['conventions']
 assert context['project_profile']['purpose']!='UNREVIEWED_REPLACEMENT'
 assert context['convention_sources'][0]['content'].startswith('Use established domain names')
 assert context['style']['id']=='agent-communication/v1'
 assert compiled['packet']['tools']==packet['tools']
 body=json.loads(store.task(started['task_id'])['body'])
 (project/'GUIDE.md').write_text('Changed rule\n');body['current_inventory']=inventory(project)
 from mark2.context import profile_context
 assert profile_context(store,body)['project_profile']['conventions']==[]
 assert profile_context(store,body)['convention_sources']==[]


def test_compiled_profile_counts_against_packet_bound(project):
 store,_,started,plan=authorized(project);packet=worker_packet(store,started,plan,route('implementer'))
 with store.connect() as db:grants={row['key'].split(':',1)[1]:json.loads(row['value']) for row in db.execute("SELECT * FROM metadata WHERE key LIKE 'reference-grant:%'")}
 with pytest.raises(Mark2Error) as error:compile_packet(store,packet,grants,max_bytes=10)
 assert error.value.code=='PROTECTED_CONTEXT_OVERFLOW'


def test_deletion_only_acceptance_publishes_absence_bound_history(project):
 store,runtime,started,plan=prepared(project)
 plan['methods'][0]['required_inputs']=['unrelated.txt']
 plan['checks'][0].update(argv=[sys.executable,'-c',"from pathlib import Path;assert not Path('value.txt').exists();print('DELETED')"],required_inputs=['unrelated.txt'],expectations=[{'kind':'file_absent','path':'value.txt','value':'absent'}])
 pin=runtime.submit_plan(plan)['plan_hash'];runtime.authorize(started['task_id'],pin,source='delete exact fixture',execution_mode='local')
 write_new(store,started,content=None);runtime.complete_item(started['task_id'],'W-1');checked=run_check(store,started)
 report=accept(store,started['task_id'],alignment=alignment(store,started,checked['receipt']))
 facts=fresh_context(store)['facts'];assert len(facts)==1
 fact=facts[0];assert fact['absent_paths']==['value.txt'] and fact['source_hashes']=={} and report['artifact'] in fact['evidence_refs']
 accept(store,started['task_id'])
 with store.connect() as db:assert db.execute('SELECT count(*) FROM history_facts').fetchone()[0]==1
 (project/'value.txt').symlink_to(project/'missing')
 assert fresh_context(store)['facts']==[]
 (project/'value.txt').unlink();(project/'value.txt').mkdir()
 assert fresh_context(store)['facts']==[]
 (project/'value.txt').rmdir();(project/'value.txt').write_text('recreated\n')
 assert fresh_context(store)['facts']==[]
 with store.connect() as db:assert db.execute('SELECT count(*) FROM history_facts').fetchone()[0]==1


def test_answer_history_retains_full_evidence_and_invalidates_with_source(project):
 store=Store(project);runtime=Runtime(store)
 started=runtime.start('Explain the text',[{'id':'A','statement':'cite source'}],request_type='question')
 answer={'schema':'answer/v1','original_request_hash':started['brief']['original_request_hash'],'steering_version':0,'answer':'Current text is old.','sources':[{'path':'value.txt','hash':digest(b'old\n')}],'criterion_sources':[{'criterion_id':'A','paths':['value.txt']}],'unknowns':['No runtime check requested']}
 result=runtime.record_answer(started['task_id'],answer)
 fact=fresh_context(store)['facts'][0]
 assert fact['kind']=='answer_summary' and fact['evidence_status']=='observed' and result['artifact'] in fact['evidence_refs']
 with pytest.raises(Mark2Error):runtime.record_answer(started['task_id'],answer)
 (project/'value.txt').write_text('new\n');assert fresh_context(store)['facts']==[]


@pytest.mark.parametrize('resolve',['resume','cancel'])
def test_checkpoint_blocker_is_task_state_fresh_without_deleting_audit(project,resolve):
 store,runtime,started,_=authorized(project)
 saved=checkpoint(store,started['task_id'],'run final verification')
 fact=fresh_context(store)['facts'][0]
 assert fact['kind']=='blocker' and fact['task_pin']['status']=='CHECKPOINTED'
 if resolve=='resume':resume(store,started['task_id'],saved['checkpoint'])
 else:runtime.cancel(started['task_id'])
 assert fresh_context(store)['facts']==[]
 with store.connect() as db:assert db.execute('SELECT count(*) FROM history_facts').fetchone()[0]==1


def test_history_failure_rolls_back_acceptance_and_retry_publishes_once(project,monkeypatch):
 store,runtime,started,_=authorized(project)
 write_new(store,started);runtime.complete_item(started['task_id'],'W-1');checked=run_check(store,started)
 actual=History.add
 def fail(*a,**k):raise OSError('disk full injection')
 monkeypatch.setattr(History,'add',fail)
 with pytest.raises(OSError):accept(store,started['task_id'],alignment=alignment(store,started,checked['receipt']))
 assert store.task(started['task_id'])['status']!='ACCEPTED'
 monkeypatch.setattr(History,'add',actual)
 accept(store,started['task_id'],alignment=alignment(store,started,checked['receipt']))
 assert len(fresh_context(store)['facts'])==1


def test_long_answer_history_marks_excerpts_and_retains_late_qualifications(project):
 store=Store(project);runtime=Runtime(store);started=runtime.start('Explain source with qualifications',[{'id':'A','statement':'cite source'}],request_type='question')
 full='Initial observation. '*180+'Decisive qualification at the end.'
 unknown='x'*3000+' Critical limitation.'
 answer={'schema':'answer/v1','original_request_hash':started['brief']['original_request_hash'],'steering_version':0,'answer':full,'sources':[{'path':'value.txt','hash':digest(b'old\n')}],'criterion_sources':[{'criterion_id':'A','paths':['value.txt']}],'unknowns':[unknown]}
 result=runtime.record_answer(started['task_id'],answer);fact=fresh_context(store)['facts'][0]
 assert 'incomplete' in fact['statement'] and 'Unresolved qualifications: 1' in fact['statement']
 assert result['artifact'] in fact['statement'] and json.loads(store.read_artifact(result['artifact']))==answer
