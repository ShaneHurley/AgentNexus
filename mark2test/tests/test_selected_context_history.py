"""Selected context, history, and answers never observe outside exact task inputs."""
import json
from pathlib import Path

import pytest

import mark2.project as project_module
from mark2.cli import execute, parser
from mark2.context import fresh_context
from mark2.errors import Mark2Error
from mark2.history import History
from mark2.inputs import scope_info, snapshot_hash
from mark2.runtime import Runtime
from mark2.state import Store
from mark2.util import digest

from .test_selected_inputs import proposal


def selected_question(project):
 store=Store(project);runtime=Runtime(store)
 started=runtime.start("Explain selected value",[{"id":"A","statement":"Cite selected source"}],request_type="question",input_selection=proposal(),input_selection_source="owner approved exact question sources")
 body=json.loads(store.task(started["task_id"])["body"])
 answer={"schema":"answer/v2","original_request_hash":body["original_request_hash"],"steering_version":body["steering_version"],"input_manifest_ref":body["input_manifest_ref"],"input_snapshot_ref":snapshot_hash(store,body,body["current_inventory"]),"answer":"The selected value is old.","sources":[{"path":"value.txt","hash":digest(b"old\n")}],"criterion_sources":[{"criterion_id":"A","paths":["value.txt"]}],"unknowns":[]}
 return store,runtime,started,body,answer


def test_selected_cli_context_and_history_are_exact_scoped(project,monkeypatch):
 store,_,started,body,_=selected_question(project)
 History(store).add("Selected old compatible fact","lesson",{"value.txt":digest(b"old\n")})
 History(store).add("Unselected present fact","lesson",{"unrelated.txt":digest(b"preserve\n")})
 History(store).add("Unselected absence fact","lesson",{},absent_paths=["outside.txt"])
 History(store).add("Mixed unselected absence fact","lesson",{"value.txt":digest(b"old\n")},absent_paths=["outside.txt"])
 History(store).add("Current selected authority","lesson",{"value.txt":digest(b"old\n")},input_scope=scope_info(store,body))
 stale_scope={**scope_info(store,body),"input_manifest_ref":"sha256:"+"0"*64}
 History(store).add("Stale selected authority","lesson",{"value.txt":digest(b"old\n")},input_scope=stale_scope)
 def full_inventory_forbidden(_root):raise AssertionError("selected context must not inventory the full project")
 monkeypatch.setattr(project_module,"inventory",full_inventory_forbidden)
 original_exists=Path.exists;original_symlink=Path.is_symlink
 def guarded_exists(path):
  if path.name=="outside.txt":raise AssertionError("unselected absence must not be probed")
  return original_exists(path)
 def guarded_symlink(path):
  if path.name=="outside.txt":raise AssertionError("unselected absence ancestors must not be probed")
  return original_symlink(path)
 monkeypatch.setattr(Path,"exists",guarded_exists);monkeypatch.setattr(Path,"is_symlink",guarded_symlink)

 context=fresh_context(store,task_id=started["task_id"])
 assert context["input_scope"]["input_manifest_ref"]==body["input_manifest_ref"]
 assert context["input_snapshot_ref"]==snapshot_hash(store,body,body["current_inventory"])
 assert context["input_scope"]["outside_paths"]=="unobserved_and_not_gateway_accessible"
 assert {fact["statement"] for fact in context["facts"]}=={"Selected old compatible fact","Current selected authority"}
 assert {entry["path"] for entry in context["repository_map"]["entries"]}=={"value.txt"}
 for command in ("context","history"):
  args=parser().parse_args([command,"--project",str(project),"--task",started["task_id"]])
  result=execute(args)
  assert result["input_scope"]["input_manifest_ref"]==body["input_manifest_ref"]
  assert result["input_snapshot_ref"]==context["input_snapshot_ref"]
  assert all(set(fact["source_hashes"])<= {"value.txt"} and set(fact["absent_paths"])<= {"value.txt"} for fact in result["facts"])


def test_selected_answer_rejects_unselected_and_stale_authority_then_persists_scoped_fact(project):
 store,runtime,started,body,answer=selected_question(project)
 original_read=Path.read_bytes
 def guarded_read(path):
  if path.name=="unrelated.txt":raise AssertionError("unselected answer source must not be read")
  return original_read(path)
 from pytest import MonkeyPatch
 guard=MonkeyPatch();guard.setattr(Path,"read_bytes",guarded_read)
 unselected=json.loads(json.dumps(answer));unselected["sources"]=[{"path":"unrelated.txt","hash":digest(b"preserve\n")}];unselected["criterion_sources"][0]["paths"]=["unrelated.txt"]
 try:
  with pytest.raises(Mark2Error) as error:runtime.record_answer(started["task_id"],unselected)
 finally:guard.undo()
 assert error.value.code=="UNSELECTED_INPUT" and store.task(started["task_id"])["status"]=="READY"
 stale=json.loads(json.dumps(answer));stale["input_snapshot_ref"]="sha256:"+"0"*64
 with pytest.raises(Mark2Error) as error:runtime.record_answer(started["task_id"],stale)
 assert error.value.code=="INPUT_MANIFEST_STALE" and store.task(started["task_id"])["status"]=="READY"
 result=runtime.record_answer(started["task_id"],answer)
 context=fresh_context(store,task_id=started["task_id"])
 fact=next(item for item in context["facts"] if item["kind"]=="answer_summary")
 assert result["status"]=="ANSWERED" and fact["schema"]=="history-fact/v3"
 assert fact["input_manifest_ref"]==body["input_manifest_ref"] and fact["input_coverage"]=="selected_exact_paths"
 assert fact["outside_paths"]=="unobserved_and_not_gateway_accessible"


def test_expansion_invalidates_old_selected_answer_authority(project):
 store,runtime,started,old_body,old_answer=selected_question(project)
 History(store).add("Old selected generation","lesson",{"value.txt":digest(b"old\n")},input_scope=scope_info(store,old_body))
 expanded=runtime.expand_inputs(started["task_id"],proposal(("value.txt","unrelated.txt")),source="owner approved expanded question sources")
 body=json.loads(store.task(started["task_id"])["body"])
 assert all(fact["statement"]!="Old selected generation" for fact in fresh_context(store,task_id=started["task_id"])["facts"])
 with pytest.raises(Mark2Error) as error:runtime.record_answer(started["task_id"],old_answer)
 assert error.value.code=="INPUT_MANIFEST_STALE"
 current=json.loads(json.dumps(old_answer));current["input_manifest_ref"]=body["input_manifest_ref"];current["input_snapshot_ref"]=expanded["base_snapshot"]
 current["sources"].append({"path":"unrelated.txt","hash":digest(b"preserve\n")})
 assert runtime.record_answer(started["task_id"],current)["status"]=="ANSWERED"
 facts=fresh_context(store,task_id=started["task_id"])["facts"]
 assert any(fact["kind"]=="answer_summary" and fact["input_manifest_ref"]==body["input_manifest_ref"] for fact in facts)
