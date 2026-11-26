"""Authoritative selected-input start never inventories unselected surroundings."""
import json
import sys

import pytest

import mark2.project as project_module
import mark2.runtime as runtime_module
from mark2.contracts import plan_hash, validate
from mark2.continuation import checkpoint
from mark2.errors import Mark2Error
from mark2.inputs import MODE, manifest, scope_info, selection, snapshot_hash, task_inventory
from mark2.resources import resource_hash
from mark2.runtime import Runtime
from mark2.state import Store
from mark2.util import digest

from .conftest import authorized, write_new


def proposal(paths=("value.txt",), *, status="owner_reviewed", unresolved=()):
 return {"schema":"input-selection/v1","paths":list(paths),"dependency_status":status,"dependency_basis":"Owner reviewed the exact task inputs; this declaration does not prove semantic dependency closure","unresolved_inputs":list(unresolved),"limitations":["Only declared paths are observed"],"outside_paths":"unobserved_and_not_gateway_accessible"}


def selected_prepared(project):
 store=Store(project);runtime=Runtime(store)
 started=runtime.start("Replace old with new",[{"id":"AC-01","statement":"value.txt contains new newline"}],paths=["value.txt"],input_selection=proposal(),input_selection_source="owner approved initial selected coverage")
 base=started["base_snapshot"]
 method={"schema":"verification-method/v1","id":"V-01","criterion_id":"AC-01","behavior_under_test":"exact requested text","method_kind":"exact_text","oracle_source":{"kind":"user_requirement","ref":"task:AC-01","hash":digest(b"new\n")},"required_inputs":["value.txt"],"fixture_or_environment":"disposable snapshot","expected_observation":"new newline","counterexample_or_negative_control":"old newline fails","coverage_limits":["exact text only"],"independence_level":"requirement_based","snapshot_ref":base,"result_receipt_refs":[]}
 check={"id":"C-01","argv":[sys.executable,"-c","from pathlib import Path; assert Path('value.txt').read_text()=='new\\n'"],"cwd":".","timeout_seconds":10,"expected_exit_code":0,"method_refs":["V-01"],"required_inputs":["value.txt"],"environment":{"kind":"docker","image":"python@sha256:a6e34c598f2467ed0e9a8d349809fcd8b5c603269512df273a0bb1784edc11b1"},"expectations":[{"kind":"file_equals","path":"value.txt","value":"new\n"}]}
 decision=store.artifact({"schema":"decision/v1","question":"How should the exact selected file change?","considered_options":[{"id":"exact","benefits":["Matches the criterion"],"downside":["Selected scope only"],"assumptions":["Reviewed selected coverage is sufficient"]}],"choice":"exact","rationale":"Apply the exact requested text","invariants":["Preserve unselected surroundings as unobserved"],"allowed_local_choices":[],"unresolved_decisions":[]})
 plan={"schema":"change-plan/v3","project_id":store.project_id,"task_id":started["task_id"],"original_request_hash":started["brief"]["original_request_hash"],"steering_version":0,"base_snapshot":base,"decision_ref":decision,"resource_hash":resource_hash(),"policy_version":"gateway/v1","size":started["route"]["size"],"risk":started["route"]["risk"],"scope":["value.txt"],"required_writes":["value.txt"],"criteria":started["brief"]["criteria"],"methods":[method],"tasks":[{"id":"W-1","role":"implementer","objective":"Update value.txt","ownership":["value.txt"],"dependencies":[],"checks":[]}],"checks":[check],"unresolved_decisions":[],"rollback":"Restore the exact preimage through a separately authorized plan","input_manifest_ref":started["input_manifest_ref"]}
 return store,runtime,started,plan


def selected_authorized(project):
 store,runtime,started,plan=selected_prepared(project)
 pin=runtime.submit_plan(plan)["plan_hash"]
 grant=runtime.authorize(started["task_id"],pin,source="selected expansion fixture authority",execution_mode="docker")
 return store,runtime,started,plan,grant


def rewrite_task(store,task_id,change):
 with store.transaction() as db:
  row=db.execute("SELECT * FROM tasks WHERE id=?",(task_id,)).fetchone();body=json.loads(row["body"]);change(body)
  db.execute("UPDATE tasks SET body=?,revision=revision+1 WHERE id=? AND revision=?",(json.dumps(body,sort_keys=True,separators=(",",":")),task_id,row["revision"]))
 return store.task(task_id)


def test_selected_start_binds_exact_reviewed_inputs_without_full_inventory(project,monkeypatch):
 store=Store(project);runtime=Runtime(store)
 def full_inventory_forbidden(_root):
  raise AssertionError("selected start must not read the full project inventory")
 monkeypatch.setattr(runtime_module,"inventory",full_inventory_forbidden)
 monkeypatch.setattr(project_module,"inventory",full_inventory_forbidden)
 submitted=proposal()
 started=runtime.start("Replace old with new",[{"id":"AC-01","statement":"value.txt contains new newline"}],paths=["value.txt"],input_selection=submitted,input_selection_source="owner approved exact selected coverage")
 body=json.loads(store.task(started["task_id"])["body"])
 assert body["input_mode"]==MODE
 assert set(body["base_inventory"])==set(body["current_inventory"])=={"value.txt"}
 assert "unrelated.txt" not in body["current_inventory"]
 captured=manifest(store,body,intent=True)
 assert selection(store,captured)["paths"]==["value.txt"]
 approval=validate(json.loads(store.read_artifact(body["input_selection_approval_ref"])),"input-approval/v1")
 assert approval["project_id"]==store.project_id and approval["task_id"]==started["task_id"]
 assert approval["manifest_ref"]==body["input_manifest_ref"]==started["input_manifest_ref"]
 assert approval["root_binding_hash"]==captured["root_binding_hash"]
 assert approval["original_request_hash"]==body["original_request_hash"]
 assert approval["steering_version"]==body["steering_version"]
 assert approval["project_policy_hash"]==digest((project/".mark2/policies.json").read_bytes())
 assert approval["input_selection_ref"]==captured["input_selection_ref"]==store.artifact(submitted)
 assert approval["paths"]==approval["added_paths"]==["value.txt"]
 assert approval["authority_source"]=="owner approved exact selected coverage"
 assert body["input_approval_lineage"]==[started["input_selection_approval_ref"]]
 assert started["base_snapshot"]==snapshot_hash(store,body,body["base_inventory"])
 assert started["next_action"].startswith("submit an exact change-plan/v3")
 assert scope_info(store,body)["outside_paths"]=="unobserved_and_not_gateway_accessible"


def test_full_start_retains_full_inventory_and_v2_contract(project):
 store=Store(project)
 started=Runtime(store).start("Inspect the ordinary full project",[{"id":"AC-01","statement":"Full mode remains unchanged"}],paths=["value.txt"])
 body=json.loads(store.task(started["task_id"])["body"])
 assert "input_mode" not in body and "input_manifest_ref" not in body and "input_selection_approval_ref" not in body
 assert {"value.txt","unrelated.txt"}<=set(body["base_inventory"])==set(body["current_inventory"])
 assert started["next_action"]=="submit an exact change-plan/v2; documents and model proposals do not confer execution authority"


@pytest.mark.parametrize(
 ("selection_value","source","paths","code"),
 [
  (proposal(),None,["value.txt"],"INPUT_APPROVAL_REQUIRED"),
  (proposal(status="provisional"),"owner source",["value.txt"],"INPUT_COVERAGE_INCOMPLETE"),
  (proposal(unresolved=("unrelated.txt",)),"owner source",["value.txt"],"INPUT_COVERAGE_INCOMPLETE"),
  (proposal(),"owner source",["unrelated.txt"],"UNSELECTED_INPUT"),
  (proposal((".git/config",)),"owner source",[],"UNSUPPORTED_GIT_INPUT"),
 ],
)
def test_selected_start_rejects_unreviewed_or_unsafe_coverage_before_task_creation(project,selection_value,source,paths,code):
 store=Store(project)
 with pytest.raises(Mark2Error) as error:
  Runtime(store).start("Unsafe selected request",[{"id":"AC-01","statement":"Must not start"}],paths=paths,input_selection=selection_value,input_selection_source=source)
 assert error.value.code==code
 with store.connect() as db:assert db.execute("SELECT count(*) FROM tasks").fetchone()[0]==0


def test_expansion_is_strict_approved_scoped_and_preserves_baseline_evidence_and_budget(project,monkeypatch):
 def full_inventory_forbidden(_root):
  raise AssertionError("selected expansion must not read the full project inventory")
 monkeypatch.setattr(runtime_module,"inventory",full_inventory_forbidden)
 monkeypatch.setattr(project_module,"inventory",full_inventory_forbidden)
 store,runtime,started,plan,grant=selected_authorized(project)
 write_result=write_new(store,started)
 before=store.task(started["task_id"]);before_body=json.loads(before["body"])
 old_manifest=manifest(store,before_body,intent=True)
 old_observations=json.loads(store.read_artifact(old_manifest["baseline_observations_ref"]))
 with store.connect() as db:
  preserved_before={table:[tuple(row) for row in db.execute("SELECT * FROM "+table+" ORDER BY rowid")] for table in ("plans","authorizations","invocations","tool_receipts","budget_reservations")}
  events_before=[tuple(row) for row in db.execute("SELECT * FROM events ORDER BY seq")]
 result=runtime.expand_inputs(started["task_id"],proposal(("value.txt","unrelated.txt")),source="owner approved exact added dependency")
 after=store.task(started["task_id"]);body=json.loads(after["body"])
 expanded=manifest(store,body,intent=True)
 observations=json.loads(store.read_artifact(expanded["baseline_observations_ref"]))
 approval=validate(json.loads(store.read_artifact(body["input_selection_approval_ref"])),"input-approval/v1")
 assert result["added_paths"]==approval["added_paths"]==["unrelated.txt"]
 assert expanded["capture_generation"]==old_manifest["capture_generation"]+1==2
 assert expanded["previous_manifest_ref"]==before_body["input_manifest_ref"]
 assert approval["action"]=="expand" and approval["manifest_ref"]==body["input_manifest_ref"]
 assert approval["previous_manifest_ref"]==before_body["input_manifest_ref"]
 assert approval["authority_source"]=="owner approved exact added dependency"
 assert body["input_approval_lineage"]==before_body["input_approval_lineage"]+[body["input_selection_approval_ref"]]
 assert {name:observations[name] for name in old_observations}==old_observations
 assert observations["unrelated.txt"]["first_observed_generation"]==2
 assert body["base_inventory"]["value.txt"]==before_body["base_inventory"]["value.txt"]
 assert body["base_inventory"]["unrelated.txt"]["hash"]==digest(b"preserve\n")
 assert body["current_inventory"]["value.txt"]["hash"]==digest(b"new\n")
 assert set(body["current_inventory"])=={"value.txt","unrelated.txt"} and "input_mode" in body
 assert after["remaining"]==before["remaining"]==99 and after["deadline"]==before["deadline"] and after["epoch"]==before["epoch"]
 assert body["baseline_contents"]==before_body["baseline_contents"]
 assert body["authorization_lineage"]==before_body["authorization_lineage"]==[grant["id"]]
 assert body["plan_hash"] is None and body["authorization_ref"] is None and after["status"]=="READY" and after["revision"]==before["revision"]+1
 assert before_body["plan_hash"]==plan_hash(plan) and before_body["authorization_ref"]==grant["id"]
 assert store.read_artifact(write_result["receipt"])
 with store.connect() as db:
  preserved_after={table:[tuple(row) for row in db.execute("SELECT * FROM "+table+" ORDER BY rowid")] for table in preserved_before}
  events_after=[tuple(row) for row in db.execute("SELECT * FROM events ORDER BY seq")]
  assert db.execute("SELECT status FROM work_items WHERE task_id=?",(started["task_id"],)).fetchone()[0]=="SUPERSEDED"
 assert preserved_after==preserved_before
 assert events_after[:-1]==events_before and json.loads(events_after[-1][3])["event"]=="input_expanded"
 with pytest.raises(Mark2Error) as error:runtime.submit_plan(plan)
 assert error.value.code=="INPUT_MANIFEST_STALE"
 with pytest.raises(Mark2Error) as error:runtime.authorize(started["task_id"],plan_hash(plan),source="attempt old authorization reuse",execution_mode="docker")
 assert error.value.code=="PLAN_STALE"
 replacement=json.loads(json.dumps(plan));replacement["input_manifest_ref"]=body["input_manifest_ref"];replacement["base_snapshot"]=result["base_snapshot"]
 replacement["methods"][0]["snapshot_ref"]=result["base_snapshot"]
 replacement_pin=runtime.submit_plan(replacement)["plan_hash"]
 replacement_grant=runtime.authorize(started["task_id"],replacement_pin,source="new expanded-plan authority",execution_mode="docker")
 rebound=json.loads(store.task(started["task_id"])["body"])
 assert rebound["authorization_lineage"]==[grant["id"],replacement_grant["id"]]
 task=store.task(started["task_id"]);owner="old-authority-reuse-test";fence=store.acquire(started["task_id"],owner)
 try:
  with pytest.raises(Mark2Error) as error:store.admit(started["task_id"],"old-authority-effect",digest({"attempt":"old"}),owner,fence,task["epoch"],expected_plan_hash=plan_hash(plan),expected_authorization=grant["id"])
  assert error.value.code=="PLAN_STALE"
 finally:
  store.release(started["task_id"],owner,fence)


@pytest.mark.parametrize(
 ("expanded","source","code"),
 [
  (proposal(),"owner source","INPUT_EXPANSION"),
  (proposal(("unrelated.txt",)),"owner source","INPUT_EXPANSION"),
  (proposal(("value.txt","unrelated.txt")),None,"INPUT_APPROVAL_REQUIRED"),
  (proposal(("value.txt","unrelated.txt"),status="provisional"),"owner source","INPUT_COVERAGE_INCOMPLETE"),
  (proposal(("value.txt","unrelated.txt"),unresolved=("missing.txt",)),"owner source","INPUT_COVERAGE_INCOMPLETE"),
  (proposal(("value.txt",".git/config")),"owner source","UNSUPPORTED_GIT_INPUT"),
 ],
)
def test_expansion_rejects_non_authoritative_or_non_superset_requests_without_state_change(project,expanded,source,code):
 store=Store(project);runtime=Runtime(store)
 started=runtime.start("Selected task",[{"id":"AC-01","statement":"Selected behavior"}],input_selection=proposal(),input_selection_source="initial owner authority")
 before=store.task(started["task_id"])
 with pytest.raises(Mark2Error) as error:runtime.expand_inputs(started["task_id"],expanded,source=source)
 assert error.value.code==code and store.task(started["task_id"])==before


def test_expansion_rejects_full_mode_and_stale_policy_or_intent_without_state_change(project):
 store=Store(project);runtime=Runtime(store)
 full=runtime.start("Full task",[{"id":"AC-01","statement":"Full behavior"}])
 before=store.task(full["task_id"])
 with pytest.raises(Mark2Error) as error:runtime.expand_inputs(full["task_id"],proposal(("value.txt","unrelated.txt")),source="owner source")
 assert error.value.code=="INPUT_MODE" and store.task(full["task_id"])==before

 selected_start=runtime.start("Selected task",[{"id":"AC-01","statement":"Selected behavior"}],input_selection=proposal(),input_selection_source="initial owner authority")
 policy=project/".mark2/policies.json";policy.write_text(policy.read_text()+"\n")
 before=store.task(selected_start["task_id"])
 with pytest.raises(Mark2Error) as error:runtime.expand_inputs(selected_start["task_id"],proposal(("value.txt","unrelated.txt")),source="owner source")
 assert error.value.code=="INPUT_MANIFEST_STALE" and store.task(selected_start["task_id"])==before

 other_root=project.parent/"other selected";other_root.mkdir()
 (other_root/"value.txt").write_text("old\n");(other_root/"unrelated.txt").write_text("preserve\n")
 from mark2.bootstrap import apply, preview
 transaction=preview(other_root);apply(other_root,transaction["transaction_id"],transaction["expected_hash"])
 other_store=Store(other_root);other_runtime=Runtime(other_store)
 intent_start=other_runtime.start("Selected task",[{"id":"AC-01","statement":"Selected behavior"}],input_selection=proposal(),input_selection_source="initial owner authority")
 other_runtime.steering(intent_start["task_id"],"Steered interpretation",[{"id":"AC-01","statement":"Selected behavior"}])
 before=other_store.task(intent_start["task_id"])
 with pytest.raises(Mark2Error) as error:other_runtime.expand_inputs(intent_start["task_id"],proposal(("value.txt","unrelated.txt")),source="owner source")
 assert error.value.code=="INPUT_MANIFEST_STALE" and other_store.task(intent_start["task_id"])==before


def test_expansion_rejects_out_of_band_change_to_earlier_selected_path(project):
 store,runtime,started,_,_=selected_authorized(project)
 write_new(store,started)
 (project/"value.txt").write_text("out-of-band\n")
 before=store.task(started["task_id"])
 with pytest.raises(Mark2Error) as error:runtime.expand_inputs(started["task_id"],proposal(("value.txt","unrelated.txt")),source="owner source")
 assert error.value.code=="WORKSPACE_STALE" and store.task(started["task_id"])==before


def test_expansion_rejects_new_project_denied_path_without_state_change(project):
 policy=project/".mark2/policies.json";policy_data=json.loads(policy.read_text());policy_data["deny_paths"].append("unrelated.txt");policy.write_text(json.dumps(policy_data))
 store=Store(project);runtime=Runtime(store)
 started=runtime.start("Selected task",[{"id":"AC-01","statement":"Selected behavior"}],input_selection=proposal(),input_selection_source="initial owner authority")
 before=store.task(started["task_id"])
 with pytest.raises(Mark2Error) as error:runtime.expand_inputs(started["task_id"],proposal(("value.txt","unrelated.txt")),source="owner source")
 assert error.value.code=="PROJECT_DENIED" and store.task(started["task_id"])==before


def test_expansion_preserves_cancel_checkpoint_and_unresolved_effect_fences(project):
 store=Store(project);runtime=Runtime(store)
 cancelled=runtime.start("Cancelled selected task",[{"id":"AC-01","statement":"No expansion"}],input_selection=proposal(),input_selection_source="initial owner authority")
 runtime.cancel(cancelled["task_id"]);before=store.task(cancelled["task_id"])
 with pytest.raises(Mark2Error) as error:runtime.expand_inputs(cancelled["task_id"],proposal(("value.txt","unrelated.txt")),source="owner source")
 assert error.value.code=="INPUT_EXPANSION_INELIGIBLE" and store.task(cancelled["task_id"])==before

 checkpoint_root=project.parent/"checkpoint selected";checkpoint_root.mkdir()
 (checkpoint_root/"value.txt").write_text("old\n");(checkpoint_root/"unrelated.txt").write_text("preserve\n")
 from mark2.bootstrap import apply, preview
 transaction=preview(checkpoint_root);apply(checkpoint_root,transaction["transaction_id"],transaction["expected_hash"])
 policy=checkpoint_root/".mark2/policies.json";policy_data=json.loads(policy.read_text());policy_data["allow_local_checks"]=True;policy.write_text(json.dumps(policy_data))
 checkpoint_store,checkpoint_runtime,checkpoint_start,_,_=selected_authorized(checkpoint_root)
 checkpoint(checkpoint_store,checkpoint_start["task_id"],"Await owner expansion decision")
 before=checkpoint_store.task(checkpoint_start["task_id"])
 with pytest.raises(Mark2Error) as error:checkpoint_runtime.expand_inputs(checkpoint_start["task_id"],proposal(("value.txt","unrelated.txt")),source="owner source")
 assert error.value.code=="INPUT_EXPANSION_INELIGIBLE" and checkpoint_store.task(checkpoint_start["task_id"])==before

 pending_root=project.parent/"pending selected";pending_root.mkdir()
 (pending_root/"value.txt").write_text("old\n");(pending_root/"unrelated.txt").write_text("preserve\n")
 transaction=preview(pending_root);apply(pending_root,transaction["transaction_id"],transaction["expected_hash"])
 policy=pending_root/".mark2/policies.json";policy_data=json.loads(policy.read_text());policy_data["allow_local_checks"]=True;policy.write_text(json.dumps(policy_data))
 pending_store,pending_runtime,pending_start,_,_=selected_authorized(pending_root)
 pending_task=pending_store.task(pending_start["task_id"]);pending_body=json.loads(pending_task["body"]);owner="expansion-fence-test"
 fence=pending_store.acquire(pending_start["task_id"],owner)
 try:
  pending_store.admit(pending_start["task_id"],"pending-effect",digest({"effect":"pending"}),owner,fence,pending_task["epoch"],expected_plan_hash=pending_body["plan_hash"],expected_authorization=pending_body["authorization_ref"])
 finally:
  pending_store.release(pending_start["task_id"],owner,fence)
 before=pending_store.task(pending_start["task_id"])
 with pytest.raises(Mark2Error) as error:pending_runtime.expand_inputs(pending_start["task_id"],proposal(("value.txt","unrelated.txt")),source="owner source")
 assert error.value.code=="RECONCILIATION_REQUIRED" and pending_store.task(pending_start["task_id"])==before


def test_expansion_rejects_real_uncertain_effect_and_budget_exposure(project):
 store,runtime,started,_,_=selected_authorized(project)
 task=store.task(started["task_id"]);body=json.loads(task["body"]);owner="uncertain-effect-test";fence=store.acquire(started["task_id"],owner)
 try:
  store.admit(started["task_id"],"uncertain-effect",digest({"effect":"uncertain"}),owner,fence,task["epoch"],expected_plan_hash=body["plan_hash"],expected_authorization=body["authorization_ref"])
 finally:
  store.release(started["task_id"],owner,fence)
 store.uncertain(started["task_id"],"uncertain-effect")
 before=store.task(started["task_id"])
 with pytest.raises(Mark2Error) as error:runtime.expand_inputs(started["task_id"],proposal(("value.txt","unrelated.txt")),source="owner source")
 assert error.value.code=="INPUT_EXPANSION_INELIGIBLE" and store.task(started["task_id"])==before
 with store.connect() as db:
  assert db.execute("SELECT state FROM invocations WHERE key='uncertain-effect'").fetchone()[0]=="uncertain"
  assert db.execute("SELECT status FROM budget_reservations WHERE operation_key='uncertain-effect'").fetchone()[0]=="uncertain"


def test_selected_plan_and_authorization_never_fall_back_to_full_inventory(project,monkeypatch):
 def full_inventory_forbidden(_root):
  raise AssertionError("selected lifecycle must not read full inventory")
 monkeypatch.setattr(runtime_module,"inventory",full_inventory_forbidden)
 monkeypatch.setattr(project_module,"inventory",full_inventory_forbidden)
 store,runtime,started,plan=selected_prepared(project)
 pin=runtime.submit_plan(plan)["plan_hash"]
 runtime.authorize(started["task_id"],pin,source="exact selected lifecycle authority",execution_mode="docker")
 body=json.loads(store.task(started["task_id"])["body"])
 assert set(task_inventory(store,body,full_inventory=full_inventory_forbidden))=={"value.txt"}
 assert "unrelated.txt" not in body["current_inventory"]
 assert scope_info(store,body)["outside_paths"]=="unobserved_and_not_gateway_accessible"

 missing_store,missing_runtime,missing_start,missing_plan=selected_prepared(project)
 rewrite_task(missing_store,missing_start["task_id"],lambda value:value.pop("input_manifest_ref"))
 missing_body=json.loads(missing_store.task(missing_start["task_id"])["body"])
 with pytest.raises(Mark2Error) as error:task_inventory(missing_store,missing_body,full_inventory=full_inventory_forbidden)
 assert error.value.code=="INPUT_MANIFEST_MISSING"
 with pytest.raises(Mark2Error) as error:missing_runtime.submit_plan(missing_plan)
 assert error.value.code=="INPUT_MANIFEST_MISSING"


@pytest.mark.parametrize("case",["missing","manifest_corrupt","selection_missing","selection_count","wrong_task","wrong_root"])
def test_selected_plan_rejects_missing_corrupt_or_stale_manifest_without_authority(project,case):
 store,runtime,started,plan=selected_prepared(project)
 def corrupt(body):
  if case=="missing":
   body.pop("input_manifest_ref")
   return
  current=json.loads(store.read_artifact(body["input_manifest_ref"]))
  if case=="manifest_corrupt":
   body["input_manifest_ref"]=store.artifact({"schema":"input-selection/v1","paths":["value.txt"],"dependency_status":"owner_reviewed","dependency_basis":"not a manifest","unresolved_inputs":[],"limitations":[],"outside_paths":"unobserved_and_not_gateway_accessible"})
  elif case=="selection_missing":
   current["input_selection_ref"]="sha256:"+"0"*64;body["input_manifest_ref"]=store.artifact(current)
  elif case=="selection_count":
   current["input_count"]+=1;body["input_manifest_ref"]=store.artifact(current)
  elif case=="wrong_task":
   current["task_id"]="another-task";body["input_manifest_ref"]=store.artifact(current)
  else:
   current["root_binding_hash"]="sha256:"+"0"*64;body["input_manifest_ref"]=store.artifact(current)
  plan["input_manifest_ref"]=body["input_manifest_ref"]
 before=rewrite_task(store,started["task_id"],corrupt)
 with pytest.raises(Mark2Error) as error:runtime.submit_plan(plan)
 assert error.value.code==("INPUT_MANIFEST_MISSING" if case=="missing" else "ARTIFACT_MISSING" if case=="selection_missing" else "INPUT_MANIFEST_CORRUPT" if case in {"manifest_corrupt","selection_count"} else "INPUT_MANIFEST_STALE")
 after=store.task(started["task_id"])
 assert after["body"]==before["body"] and after["remaining"]==before["remaining"] and after["epoch"]==before["epoch"] and after["status"]=="READY"
 with store.connect() as db:assert db.execute("SELECT count(*) FROM authorizations WHERE task_id=?",(started["task_id"],)).fetchone()[0]==0


@pytest.mark.parametrize("case",["policy","intent"])
def test_selected_plan_rejects_manifest_stale_against_current_policy_or_intent(project,case):
 store,runtime,started,plan=selected_prepared(project)
 if case=="policy":
  policy=project/".mark2/policies.json";policy.write_text(policy.read_text()+"\n")
 else:
  runtime.steering(started["task_id"],"Updated interpretation",[{"id":"AC-01","statement":"value.txt contains new newline"}])
 before=store.task(started["task_id"])
 with pytest.raises(Mark2Error) as error:runtime.submit_plan(plan)
 assert error.value.code=="INPUT_MANIFEST_STALE"
 after=store.task(started["task_id"])
 assert after["body"]==before["body"] and after["remaining"]==before["remaining"] and after["epoch"]==before["epoch"]
 with store.connect() as db:assert db.execute("SELECT count(*) FROM authorizations WHERE task_id=?",(started["task_id"],)).fetchone()[0]==0


@pytest.mark.parametrize("case",["missing","corrupt","stale"])
def test_selected_plan_rejects_missing_corrupt_or_stale_current_approval(project,case):
 store,runtime,started,plan=selected_prepared(project)
 def break_approval(body):
  if case=="missing":
   body.pop("input_selection_approval_ref");body.pop("input_approval_lineage")
   return
  if case=="corrupt":
   ref="sha256:"+"0"*64
  else:
   approval=json.loads(store.read_artifact(body["input_selection_approval_ref"]));approval["manifest_ref"]="sha256:"+"0"*64;ref=store.artifact(approval)
  body["input_selection_approval_ref"]=ref;body["input_approval_lineage"]=[ref]
 before=rewrite_task(store,started["task_id"],break_approval)
 with pytest.raises(Mark2Error) as error:runtime.submit_plan(plan)
 assert error.value.code=={"missing":"INPUT_APPROVAL_MISSING","corrupt":"INPUT_APPROVAL_CORRUPT","stale":"INPUT_APPROVAL_STALE"}[case]
 after=store.task(started["task_id"])
 assert after["body"]==before["body"] and after["remaining"]==before["remaining"] and after["epoch"]==before["epoch"] and after["status"]=="READY"
 with store.connect() as db:
  assert db.execute("SELECT count(*) FROM plans WHERE task_id=?",(started["task_id"],)).fetchone()[0]==0
  assert db.execute("SELECT count(*) FROM authorizations WHERE task_id=?",(started["task_id"],)).fetchone()[0]==0


def test_selected_authorize_rechecks_approval_after_valid_plan_submission(project):
 store,runtime,started,plan=selected_prepared(project)
 pin=runtime.submit_plan(plan)["plan_hash"]
 rewrite_task(store,started["task_id"],lambda body:(body.pop("input_selection_approval_ref"),body.pop("input_approval_lineage")))
 before=store.task(started["task_id"])
 with pytest.raises(Mark2Error) as error:runtime.authorize(started["task_id"],pin,source="must not bypass missing input approval",execution_mode="docker")
 assert error.value.code=="INPUT_APPROVAL_MISSING"
 after=store.task(started["task_id"])
 assert after["body"]==before["body"] and after["remaining"]==before["remaining"] and after["epoch"]==before["epoch"] and after["status"]=="WAITING_APPROVAL"
 with store.connect() as db:
  assert db.execute("SELECT count(*) FROM plans WHERE task_id=?",(started["task_id"],)).fetchone()[0]==1
  assert db.execute("SELECT count(*) FROM authorizations WHERE task_id=?",(started["task_id"],)).fetchone()[0]==0


@pytest.mark.parametrize("case",["v2","wrong_manifest","scope","check_input","method_input","cwd","local"])
def test_selected_plan_rejects_undeclared_inputs_stale_contract_and_local_verification(project,case):
 store,runtime,started,plan=selected_prepared(project)
 if case=="v2":
  plan["schema"]="change-plan/v2";plan.pop("input_manifest_ref")
 elif case=="wrong_manifest":
  plan["input_manifest_ref"]="sha256:"+"0"*64
 elif case=="scope":
  plan["scope"].append("unrelated.txt");plan["tasks"].append({"id":"W-2","role":"implementer","objective":"Unselected change","ownership":["unrelated.txt"],"dependencies":[],"checks":[]})
 elif case=="check_input":
  plan["checks"][0]["required_inputs"].append("unrelated.txt")
 elif case=="method_input":
  plan["methods"][0]["required_inputs"].append("unrelated.txt");plan["checks"][0]["required_inputs"].append("unrelated.txt")
 elif case=="cwd":
  plan["checks"][0]["cwd"]="unselected-dir"
 else:
  plan["checks"][0]["environment"]={"kind":"local","image":None}
 before=store.task(started["task_id"])
 with pytest.raises(Mark2Error) as error:runtime.submit_plan(plan)
 assert error.value.code==("INPUT_MANIFEST_STALE" if case in {"v2","wrong_manifest"} else "SELECTED_ISOLATION_REQUIRED" if case=="local" else "UNSELECTED_INPUT")
 after=store.task(started["task_id"])
 assert after["body"]==before["body"] and after["remaining"]==before["remaining"] and after["epoch"]==before["epoch"] and after["status"]=="READY"
 with store.connect() as db:
  assert db.execute("SELECT count(*) FROM plans WHERE task_id=?",(started["task_id"],)).fetchone()[0]==0
  assert db.execute("SELECT count(*) FROM authorizations WHERE task_id=?",(started["task_id"],)).fetchone()[0]==0


@pytest.mark.parametrize(
 ("unsafe","setup","code"),
 [
  (".git/config","none","UNSUPPORTED_GIT_INPUT"),
  (".mark2/project.json","none","INPUT_EXCLUDED"),
  ("folder","directory","INPUT_PATH_TYPE"),
  ("linked.txt","symlink","SYMLINK_PATH"),
  ("../outside.txt","none","CONTRACT_INVALID"),
  ("/absolute.txt","none","CONTRACT_INVALID"),
 ],
)
def test_selected_start_rejects_unsafe_sources_without_creating_task(project,unsafe,setup,code):
 if setup=="directory":(project/unsafe).mkdir()
 if setup=="symlink":(project/unsafe).symlink_to(project.parent/"outside.txt")
 store=Store(project)
 with pytest.raises(Mark2Error) as error:Runtime(store).start("Unsafe selected source",[{"id":"AC-01","statement":"No task"}],input_selection=proposal(("value.txt",unsafe)),input_selection_source="owner source")
 assert error.value.code==code
 with store.connect() as db:assert db.execute("SELECT count(*) FROM tasks").fetchone()[0]==0


def test_selected_start_requires_non_denied_profile_sources(project):
 source=project/"CONVENTIONS.md";source.write_text("Use exact behavior tests.\n")
 profile_path=project/".mark2/project.json";profile=json.loads(profile_path.read_text())
 profile["conventions"].append({"rule":"Use exact behavior tests","source":"CONVENTIONS.md","source_hash":digest(source.read_bytes()),"confidence":"observed"})
 profile_path.write_text(json.dumps(profile))
 store=Store(project)
 with pytest.raises(Mark2Error) as error:Runtime(store).start("Missing profile input",[{"id":"AC-01","statement":"No task"}],input_selection=proposal(),input_selection_source="owner source")
 assert error.value.code=="INPUT_COVERAGE_INCOMPLETE"
 with store.connect() as db:assert db.execute("SELECT count(*) FROM tasks").fetchone()[0]==0


def test_full_mode_retains_v2_local_authorization(project):
 store,_,started,plan=authorized(project)
 body=json.loads(store.task(started["task_id"])["body"])
 with store.connect() as db:grant=json.loads(db.execute("SELECT body FROM authorizations WHERE task_id=?",(started["task_id"],)).fetchone()[0])
 assert plan["schema"]=="change-plan/v2" and "input_manifest_ref" not in body
 assert grant["execution_mode"]=="local" and body["authorization_ref"]==grant["id"]
