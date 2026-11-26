"""Selected-input authority propagates across execution and continuation generations."""
import json
from pathlib import Path

import pytest

import mark2.authority as authority_module
import mark2.continuation as continuation_module
import mark2.orchestration as orchestration_module
import mark2.project as project_module
import mark2.runtime as runtime_module
import mark2.tools as tools_module
from mark2.context import compile_packet
from mark2.continuation import checkpoint, resume
from mark2.errors import Mark2Error
from mark2.inputs import MODE, manifest, observe_paths, receipt_scope_matches
from mark2.orchestration import build_packet
from mark2.tools import Gateway
from mark2.util import digest

from .test_dispatch import route
from .test_selected_inputs import proposal, selected_authorized, selected_prepared


def replacement_plan(plan, body, snapshot):
 value=json.loads(json.dumps(plan))
 value["input_manifest_ref"]=body["input_manifest_ref"];value["base_snapshot"]=snapshot
 for method in value["methods"]:method["snapshot_ref"]=snapshot
 return value


def docker_selected_authorized(project):
 store,runtime,started,plan=selected_prepared(project)
 plan["checks"][0]["argv"][0]="python"
 pin=runtime.submit_plan(plan)["plan_hash"]
 grant=runtime.authorize(started["task_id"],pin,source="selected propagation Docker authority",execution_mode="docker")
 return store,runtime,started,plan,grant


def table_snapshot(store):
 with store.connect() as db:
  names=[row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' AND name!='leases' ORDER BY name")]
  return {name:[tuple(row) for row in db.execute("SELECT * FROM "+name+" ORDER BY rowid")] for name in names}


@pytest.mark.docker
def test_expansion_propagates_new_manifest_to_packets_receipts_and_checkpoints(project,monkeypatch):
 surroundings=project/"large-unselected-surroundings";surroundings.mkdir()
 for index in range(200):(surroundings/f"source-{index}.txt").write_text("outside selected authority\n"*20)
 with (surroundings/"sparse-large.bin").open("wb") as stream:stream.truncate(8_000_000)

 original_inventory=project_module.inventory
 def full_inventory_forbidden(root):
  if Path(root).resolve()==project.resolve():raise AssertionError("selected propagation must not read full project inventory")
  return original_inventory(root)
 for module in (authority_module,continuation_module,orchestration_module,project_module,runtime_module,tools_module):
  monkeypatch.setattr(module,"inventory",full_inventory_forbidden)

 store,runtime,started,plan,grant=docker_selected_authorized(project)
 old_body=json.loads(store.task(started["task_id"])["body"])
 old_packet=build_packet(store,started["task_id"],"W-1",[route("implementer")])["packet"]
 old_compiled=compile_packet(store,old_packet,{})
 assert old_packet["schema"]=="worker-task/v5" and old_packet["input_manifest_ref"]==old_body["input_manifest_ref"]
 assert old_compiled["protected"]["input_scope"]["outside_paths"]=="unobserved_and_not_gateway_accessible"
 old_navigation=old_compiled["protected"].get("repository_map",{}).get("entries",[])
 assert old_navigation and {entry["path"] for entry in old_navigation}<={"value.txt"}

 gateway=Gateway(store,started["task_id"])
 gateway.perform("selected-write-old","implementer","W-1","patch.apply",{"path":"value.txt","before_hash":digest(b"old\n"),"content":"new\n"})
 old_check=gateway.perform("selected-check-old","test_executor","verification","tests.run",{"check_id":"C-01"})
 old_receipt=json.loads(store.read_artifact(old_check["receipt"]))
 assert old_receipt["schema"]=="tool-receipt/v3" and old_receipt["input_manifest_ref"]==old_body["input_manifest_ref"]
 old_details=json.loads(store.read_artifact(old_receipt["details_ref"]))
 assert old_receipt["environment"]=="docker:python@sha256:a6e34c598f2467ed0e9a8d349809fcd8b5c603269512df273a0bb1784edc11b1"
 assert old_receipt["exit_code"]==0 and old_receipt["outcome"]=="final"
 assert old_details["snapshot_inputs"]==["value.txt"] and old_details["verification"]["passed"] is True
 assert old_details["executed_input_changes"]==[]
 old_checkpoint_result=checkpoint(store,started["task_id"],"Resume exact selected work")
 old_checkpoint=json.loads(store.read_artifact(old_checkpoint_result["checkpoint"]))
 assert old_checkpoint["schema"]=="checkpoint/v3" and old_checkpoint["input_manifest_ref"]==old_body["input_manifest_ref"]
 budget_at_checkpoint=old_checkpoint["budget_remaining"];epoch_at_checkpoint=old_checkpoint["cancellation_epoch"]
 assert resume(store,started["task_id"],old_checkpoint_result["checkpoint"])["status"]=="READY_TO_BUILD"

 expanded=runtime.expand_inputs(started["task_id"],proposal(("value.txt","unrelated.txt")),source="owner approved exact expanded execution coverage")
 expanded_body=json.loads(store.task(started["task_id"])["body"])
 transition=store.task(started["task_id"])
 assert transition["status"]=="READY" and expanded_body["plan_hash"] is None and expanded_body["authorization_ref"] is None
 with pytest.raises(Mark2Error) as error:Gateway(store,started["task_id"]).perform("old-grant-after-expansion","implementer","W-1","filesystem.read",{"path":"value.txt"})
 assert error.value.code=="AUTHORIZATION_MISSING"
 next_plan=replacement_plan(plan,expanded_body,expanded["base_snapshot"])
 pin=runtime.submit_plan(next_plan)["plan_hash"]
 next_grant=runtime.authorize(started["task_id"],pin,source="expanded selected execution authority",execution_mode="docker")
 current_body=json.loads(store.task(started["task_id"])["body"])
 assert current_body["input_manifest_ref"]!=old_body["input_manifest_ref"]
 assert current_body["authorization_lineage"]==[grant["id"],next_grant["id"]]
 assert len(current_body["input_approval_lineage"])==2 and current_body["input_approval_lineage"][-1]==expanded["input_selection_approval_ref"]
 assert set(current_body["current_inventory"])=={"value.txt","unrelated.txt"}
 assert not any(path.startswith("large-unselected-surroundings/") for path in current_body["current_inventory"])

 with pytest.raises(Mark2Error) as error:compile_packet(store,old_packet,{})
 assert error.value.code=="PACKET_STALE"
 assert not receipt_scope_matches(current_body,old_receipt)
 with pytest.raises(Mark2Error) as error:runtime.submit_plan(plan)
 assert error.value.code=="INPUT_MANIFEST_STALE"
 with pytest.raises(Mark2Error) as error:resume(store,started["task_id"],old_checkpoint_result["checkpoint"])
 assert error.value.code=="CHECKPOINT_STALE"
 with store.connect() as db:
  assert db.execute("SELECT count(*) FROM plans WHERE hash=?",(grant["plan_hash"],)).fetchone()[0]==1
  assert db.execute("SELECT count(*) FROM authorizations WHERE id=?",(grant["id"],)).fetchone()[0]==1
  assert db.execute("SELECT count(*) FROM tool_receipts WHERE hash=?",(old_check["receipt"],)).fetchone()[0]==1

 new_packet=build_packet(store,started["task_id"],"W-1",[route("implementer")])["packet"]
 new_compiled=compile_packet(store,new_packet,{})
 assert new_packet["input_manifest_ref"]==current_body["input_manifest_ref"] and new_packet["input_snapshot_ref"]==expanded["base_snapshot"]
 assert new_compiled["protected"]["input_scope"]["input_count"]==2
 new_navigation=new_compiled["protected"].get("repository_map",{}).get("entries",[])
 assert new_navigation and {entry["path"] for entry in new_navigation}<={"value.txt"}
 new_read=Gateway(store,started["task_id"]).perform("selected-read-new","implementer","W-1","filesystem.read",{"path":"value.txt"})
 new_receipt=json.loads(store.read_artifact(new_read["receipt"]))
 assert new_receipt["input_manifest_ref"]==current_body["input_manifest_ref"] and receipt_scope_matches(current_body,new_receipt)
 assert new_receipt["base_snapshot"]==new_receipt["result_snapshot"]==expanded["base_snapshot"]
 new_checkpoint_result=checkpoint(store,started["task_id"],"Resume expanded selected work")
 new_checkpoint=json.loads(store.read_artifact(new_checkpoint_result["checkpoint"]))
 assert new_checkpoint["input_manifest_ref"]==current_body["input_manifest_ref"] and new_checkpoint["workspace_snapshot"]==expanded["base_snapshot"]
 assert new_checkpoint["authorization_ref"]==next_grant["id"]
 assert new_checkpoint["budget_remaining"]==budget_at_checkpoint-1 and new_checkpoint["cancellation_epoch"]==epoch_at_checkpoint
 resumed=resume(store,started["task_id"],new_checkpoint_result["checkpoint"])
 resumed_task=store.task(started["task_id"]);resumed_body=json.loads(resumed_task["body"])
 assert resumed["status"]=="READY_TO_BUILD" and resumed_body["input_manifest_ref"]==current_body["input_manifest_ref"]
 assert resumed_body["input_approval_lineage"]==current_body["input_approval_lineage"] and resumed_body["authorization_lineage"]==current_body["authorization_lineage"]
 assert resumed_task["remaining"]==new_checkpoint["budget_remaining"] and resumed_task["epoch"]==epoch_at_checkpoint


def test_expansion_transaction_failure_rolls_back_and_retry_commits_once(project,monkeypatch):
 store,runtime,started,_,_=selected_authorized(project)
 before=table_snapshot(store);before_task=store.task(started["task_id"]);original_event=store.event
 def fail_expansion_event(db,task,event,**body):
  if event=="input_expanded":raise RuntimeError("injected expansion crash")
  return original_event(db,task,event,**body)
 monkeypatch.setattr(store,"event",fail_expansion_event)
 with pytest.raises(RuntimeError,match="injected expansion crash"):
  runtime.expand_inputs(started["task_id"],proposal(("value.txt","unrelated.txt")),source="owner approved crash-test expansion")
 assert table_snapshot(store)==before and store.task(started["task_id"])==before_task

 monkeypatch.setattr(store,"event",original_event)
 result=runtime.expand_inputs(started["task_id"],proposal(("value.txt","unrelated.txt")),source="owner approved crash-test expansion")
 body=json.loads(store.task(started["task_id"])["body"]);value=manifest(store,body,intent=True)
 assert result["capture_generation"]==value["capture_generation"]==2
 with store.connect() as db:
  events=[json.loads(row[0]) for row in db.execute("SELECT body FROM events WHERE task_id=?",(started["task_id"],))]
 assert sum(event["event"]=="input_expanded" for event in events)==1


def test_selected_path_count_and_byte_bounds_fail_closed(project):
 store,_,_,_,_=selected_authorized(project)
 with pytest.raises(Mark2Error) as error:
  runtime_module.Runtime(store).start("Too many selected paths",[{"id":"AC-01","statement":"Must remain bounded"}],input_selection=proposal(tuple(format(index,"x") for index in range(50001))),input_selection_source="owner source")
 assert error.value.code=="CONTRACT_INVALID"
 with pytest.raises(Mark2Error) as error:observe_paths(store,["value.txt"],max_bytes=3)
 assert error.value.code=="SELECTED_BOUND_EXCEEDED"
 assert digest((project/"value.txt").read_bytes())==digest(b"old\n")
