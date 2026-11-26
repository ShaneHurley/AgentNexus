"""Frozen decisions are real protected inputs, not unverifiable digest labels."""
import json
import pytest
from mark2.context import compile_packet
from mark2.dispatch import invoke_role
from mark2.errors import Mark2Error
from .conftest import prepared,authorized
from .test_dispatch import route,worker_packet,Observer


@pytest.mark.parametrize('change,code',[('missing','ARTIFACT_MISSING'),('choice','DECISION_CHOICE'),('duplicate','DECISION_CHOICE'),('unresolved','DESIGN_UNRESOLVED'),('invariants','DECISION_INCOMPLETE')])
def test_incomplete_decision_cannot_enter_approved_complex_plan(project,change,code):
 store,runtime,_,plan=prepared(project,size='M')
 decision=json.loads(store.read_artifact(plan['decision_ref']))
 if change=='missing':plan['decision_ref']='sha256:'+'0'*64
 else:
  if change=='choice':decision['choice']='not-considered'
  elif change=='duplicate':decision['considered_options'].append({**decision['considered_options'][0],'benefits':['different text does not make a second unique ID']})
  elif change=='unresolved':decision['unresolved_decisions']=['Choose the shared public interface']
  else:decision['invariants']=[]
  plan['decision_ref']=store.artifact(decision)
 with pytest.raises(Mark2Error) as error:runtime.submit_plan(plan)
 assert error.value.code==code
 assert store.task(plan['task_id'])['status']=='READY'


def test_worker_gets_exact_frozen_decision_and_cannot_change_intent_or_local_discretion(project):
 store,_,started,plan=authorized(project);selected=route('implementer');packet=worker_packet(store,started,plan,selected)
 with store.connect() as db:grants={row['key'].split(':',1)[1]:json.loads(row['value']) for row in db.execute("SELECT * FROM metadata WHERE key LIKE 'reference-grant:%'")}
 compiled=compile_packet(store,packet,grants)
 assert compiled['protected']['decision_ref']==plan['decision_ref']
 assert compiled['protected']['frozen_decision']==json.loads(store.read_artifact(plan['decision_ref']))
 for field,value,code in [('objective','Different assignment','PACKET_INTENT'),('invariants',[],'PACKET_DESIGN'),('allowed_local_choices',['Change the public interface'],'PACKET_DESIGN')]:
  changed={**packet,field:value}
  provider=Observer(lambda request:pytest.fail('unfrozen design reached a worker'))
  with pytest.raises(Mark2Error) as error:invoke_role(store,started['task_id'],'implementer',changed,[selected],provider=provider,route_id=selected['id'],operation_key='blocked-'+field)
  assert error.value.code==code and provider.calls==0


def test_protected_decision_overflow_is_not_silently_compacted(project):
 store,runtime,_,plan=prepared(project,size='M')
 decision=json.loads(store.read_artifact(plan['decision_ref']))
 decision['invariants']=['Essential frozen invariant '+str(index)+' '+('x'*3900) for index in range(5)]
 plan['decision_ref']=store.artifact(decision)
 with pytest.raises(Mark2Error) as error:runtime.submit_plan(plan)
 assert error.value.code=='DECISION_CONTEXT_OVERFLOW'


def test_missing_frozen_decision_after_approval_denies_gateway_effect(project):
 from .conftest import write_new
 store,_,started,plan=authorized(project)
 (store.directory/'artifacts'/plan['decision_ref'][7:]).unlink()
 with pytest.raises(Mark2Error) as error:write_new(store,started)
 assert error.value.code=='ARTIFACT_MISSING'
 assert (project/'value.txt').read_text()=='old\n'
