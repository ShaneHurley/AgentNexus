"""Selected authority remains explicit in review, evidence, and acceptance outputs."""
import json

import pytest

pytestmark = pytest.mark.docker

from mark2.acceptance import accept
from mark2.errors import Mark2Error
from mark2.inputs import historical_receipt_scope_matches
from mark2.milestones import boundary
from mark2.review import review_packet
from mark2.telemetry import observations
from mark2.tools import Gateway
from mark2.util import canonical, digest

from .conftest import alignment
from .test_selected_inputs import proposal, selected_prepared
from .test_selected_propagation import replacement_plan


def expanded_verified(project):
 store,runtime,started,plan=selected_prepared(project)
 plan["checks"][0]["argv"][0]="python"
 plan["tasks"][0]["checks"]=["C-01"]
 first_pin=runtime.submit_plan(plan)["plan_hash"]
 runtime.authorize(started["task_id"],first_pin,source="initial selected evidence authority",execution_mode="docker")
 gateway=Gateway(store,started["task_id"])
 changed=gateway.perform("selected-evidence-write","implementer","W-1","patch.apply",{"path":"value.txt","before_hash":digest(b"old\n"),"content":"new\n"})
 old_receipt=json.loads(store.read_artifact(changed["receipt"]))

 expanded=runtime.expand_inputs(started["task_id"],proposal(("value.txt","unrelated.txt")),source="approved evidence coverage expansion")
 expanded_body=json.loads(store.task(started["task_id"])["body"])
 next_plan=replacement_plan(plan,expanded_body,expanded["base_snapshot"])
 next_pin=runtime.submit_plan(next_plan)["plan_hash"]
 runtime.authorize(started["task_id"],next_pin,source="expanded selected evidence authority",execution_mode="docker")
 checked=Gateway(store,started["task_id"]).perform("selected-evidence-check","test_executor","verification","tests.run",{"check_id":"C-01"})
 runtime.complete_item(started["task_id"],"W-1")
 current_body=json.loads(store.task(started["task_id"])["body"])
 return store,started,old_receipt,expanded,current_body,checked


def test_selected_review_telemetry_milestone_and_acceptance_share_authority(project):
 store,started,old_receipt,expanded,current_body,checked=expanded_verified(project)
 packet=review_packet(store,started["task_id"])
 assert packet["input_scope"]["input_manifest_ref"]==current_body["input_manifest_ref"]
 assert packet["snapshot"]==expanded["base_snapshot"]
 milestone=boundary(store,started["task_id"],["W-1"])
 assert milestone["schema"]=="milestone/v2"
 assert milestone["input_manifest_ref"]==current_body["input_manifest_ref"]
 assert milestone["input_generation"]==2 and milestone["input_snapshot_ref"]==expanded["base_snapshot"]
 assert milestone["outside_paths"]=="unobserved_and_not_gateway_accessible"
 timing=observations(store,started["task_id"])
 assert timing["observations"] and all(item["schema"]=="phase-observation/v2" for item in timing["observations"])
 assert any(item["input_manifest_ref"]==current_body["input_manifest_ref"] and item["input_generation"]==2 for item in timing["observations"])
 assert all(item["outside_paths"]=="unobserved_and_not_gateway_accessible" for item in timing["observations"])
 assert historical_receipt_scope_matches(store,current_body,old_receipt)

 accepted=accept(store,started["task_id"],alignment=alignment(store,started,checked["receipt"]))
 assert accepted["status"]=="ACCEPTED"
 assert accepted["input_scope"]["input_manifest_ref"]==current_body["input_manifest_ref"]
 assert accepted["input_scope"]["capture_generation"]==2
 assert accepted["input_scope"]["outside_paths"]=="unobserved_and_not_gateway_accessible"
 with store.connect() as db:
  fact=json.loads(db.execute("SELECT body FROM history_facts").fetchone()[0])
 assert fact["schema"]=="history-fact/v3"
 assert fact["input_manifest_ref"]==current_body["input_manifest_ref"]
 assert fact["outside_paths"]=="unobserved_and_not_gateway_accessible"
 assert old_receipt["input_manifest_ref"]!=current_body["input_manifest_ref"]


@pytest.mark.parametrize(
 ("corruption","code"),
 [
  ("unapproved_manifest","WRITE_EVIDENCE"),
  ("plan_manifest_mismatch","WRITE_EVIDENCE"),
  ("outside_original_scope","WRITE_EVIDENCE"),
  ("broken_approval_lineage","INPUT_APPROVAL_STALE"),
 ],
)
def test_acceptance_rejects_forged_historical_selected_authority(project,corruption,code):
 store,started,old_receipt,_,body,checked=expanded_verified(project)
 if corruption=="broken_approval_lineage":
  first=json.loads(store.read_artifact(body["input_approval_lineage"][0]))
  first.update(action="expand",previous_manifest_ref=digest(b"not the lineage root"))
  forged_approval=store.artifact(first)
  body["input_approval_lineage"]=[forged_approval,*body["input_approval_lineage"]]
  with store.transaction() as db:
   row=db.execute("SELECT revision FROM tasks WHERE id=?",(started["task_id"],)).fetchone()
   db.execute("UPDATE tasks SET body=?,revision=revision+1 WHERE id=? AND revision=?",(canonical(body),started["task_id"],row["revision"]))
 else:
  forged=dict(old_receipt)
  if corruption=="unapproved_manifest":
   forged["input_manifest_ref"]=digest(b"unapproved historical selected manifest")
  elif corruption=="plan_manifest_mismatch":
   forged["input_manifest_ref"]=body["input_manifest_ref"]
  else:
   details=json.loads(store.read_artifact(forged["details_ref"]))
   details["path"]="unrelated.txt";forged["details_ref"]=store.artifact(details)
  forged_ref=store.artifact(forged)
  with store.transaction() as db:
   db.execute("INSERT INTO tool_receipts VALUES(?,?,?,?)",(forged_ref,"forged-"+corruption,started["task_id"],canonical(forged)))
 with pytest.raises(Mark2Error) as error:
  accept(store,started["task_id"],alignment=alignment(store,started,checked["receipt"]))
 assert error.value.code==code
