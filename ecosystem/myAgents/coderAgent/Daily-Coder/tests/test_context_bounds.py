"""Regressions for complete serialized tool-context bounds."""
import json
import pytest
from daily_coder.context import project_tool_results


def test_reviewer_sees_complete_plan_or_clear_size_error():
    from daily_coder.context import build_packet
    plan={"file_allowlist":["hello_world.py"],
          "change_units":[{"summary":"x"*8000}],
          "verification_commands":[["python3","hello_world.py"]]}
    assert build_packet("plan_reviewer",{"plan":plan})["plan"] == plan
    with pytest.raises(ValueError,match="split the plan"):
        build_packet("plan_reviewer",{"plan":{"change_units":["x"*24001]}})


def test_planner_receives_review_findings_and_repair_evidence():
    from daily_coder.context import build_packet
    packet={"ORIGINAL_REQUEST":"create hello world", "plan_review":{"verdict":"revise", "findings":[{"claim":"test target absent"}]},
            "diagnosis":{"recommended_action":"repair"},
            "repair_reason":{"phase":"PLAN_REVIEW", "reason":"test target absent"}}
    sliced=build_packet("planner",packet)
    assert sliced["plan_review"] == packet["plan_review"]
    assert sliced["diagnosis"] == packet["diagnosis"]
    assert sliced["repair_reason"] == packet["repair_reason"]


def test_compacted_read_preserves_both_hashes_and_expansion_instruction():
    item={"call_id":"c","tool":"filesystem.read","operation_ref":"r:read:1","ok":True,
          "arguments":{"path":"a.txt"},"result":{"content":"x"*50000}}
    ref=project_tool_results([item])[0]
    assert ref["expand_receipt"]["arguments"] == {"operation_ref":"r:read:1","offset":0,"limit":2000}
    assert ref["arguments_hash"] and ref["result_hash"]


def test_compacted_read_error_keeps_message_and_cannot_expand():
    item={"call_id":"c","tool":"filesystem.read","operation_ref":"r:read:1","ok":False,
          "error":"file_not_found","message":"missing a.txt","arguments":{"path":"a.txt"},
          "result":{"error":"file_not_found","message":"missing a.txt","content":"x"*50000}}
    ref=project_tool_results([item])[0]
    assert ref["error"] == "file_not_found" and ref["message"] == "missing a.txt"
    assert "expand_receipt" not in ref

@pytest.mark.parametrize("text", ["x" * 50000, "\U0001f642" * 10000], ids=["ascii", "unicode"])
def test_single_large_failed_result_keeps_receipt_and_status_within_bound(text):
    item={"call_id":"call-1","operation_ref":"run-1:turn-0:tool:0","tool":"tests.run", "ok":True,
          "arguments":{"command":"pytest"}, "result":{"stdout":text,"stderr":"failure details", "returncode":7,"timeout":False,"cancelled":False}}
    original=json.dumps(item,sort_keys=True)
    projected=project_tool_results([item])
    assert len(json.dumps(projected,sort_keys=True,default=str)) <= 24000
    assert projected[0]["call_id"] == "call-1"
    assert projected[0]["operation_ref"] == "run-1:turn-0:tool:0"
    assert projected[0]["result"]["returncode"] == 7
    assert projected[0]["truncated"] is True
    assert projected[0]["result_hash"]
    assert json.dumps(item,sort_keys=True) == original

def test_large_old_arguments_do_not_escape_projection_bound():
    items=[{"call_id":f"call-{i}","operation_ref":f"run:tool:{i}","tool":"filesystem.read","ok":False,
            "arguments":{"path":"x"*20000},"error":"denied","result":{}} for i in range(20)]
    projected=project_tool_results(items,max_chars=12000,recent=2)
    assert len(json.dumps(projected,sort_keys=True,default=str)) <= 12000
    assert projected[0]["compacted"] is True
    assert len(projected[0]["evidence"]) == 18
    assert projected[0]["evidence"][0]["operation_ref"] == "run:tool:0"
    assert projected[0]["evidence"][0]["error"] == "denied"

def test_unfittable_receipt_metadata_stops_instead_of_silently_discarding():
    items=[{"call_id":f"call-{i}","tool":"inspect","ok":True,"result":{}} for i in range(1000)]
    with pytest.raises(ValueError,match="stop or split"):
        project_tool_results(items,max_chars=1000)


def test_optional_arguments_are_removed_before_rejecting_fittable_receipts():
    items=[{"call_id":f"call-{i}","operation_ref":f"run:tool:{i}","tool":"filesystem.read","ok":True,
            "arguments":{"path":"x"*800},"result":{"stdout":"y"*1000}} for i in range(30)]
    projected=project_tool_results(items)
    assert len(json.dumps(projected,sort_keys=True,default=str)) <= 24000
    refs=projected[0]["evidence"]+projected[1:]
    assert len(refs) == 30
    assert all(ref["operation_ref"] for ref in refs)
    assert all(ref["arguments_hash"] for ref in refs)


def test_small_complete_receipts_survive_compaction_without_rereads():
    from daily_coder.context import project_tool_results
    results=[{'call_id':str(index),'tool':'filesystem.read','operation_ref':'saved-'+str(index),
              'arguments':{'path':'AGENTS.md'},'ok':True,'result':{'content':'Complete repository instructions','total_lines':1}}
             for index in range(7)]
    projected=project_tool_results(results,recent=4)
    first=projected[0]['evidence'][0]
    assert first['result_retained_in_full'] is True
    assert first['result']['content']=='Complete repository instructions'
    assert not first['truncated']


def test_diagnosis_receives_complete_bounded_evidence():
    from daily_coder.context import build_packet
    evidence={'recent_tool_calls':[{'reason':'denied','arguments':'x'*7000}]}
    assert build_packet('failure_diagnostician',{}, {'evidence':evidence})['evidence']==evidence
    with pytest.raises(ValueError,match='diagnostic evidence exceeds bound'):
        build_packet('failure_diagnostician',{}, {'evidence':{'content':'x'*24001}})


def test_small_receipts_still_obey_a_tight_context_ceiling():
    from daily_coder.context import project_tool_results
    results=[{'call_id':str(i),'tool':'filesystem.read','operation_ref':'receipt-'+str(i),
              'arguments':{'path':'note'},'ok':True,'result':{'content':'x'*1800}} for i in range(4)]
    import json
    value=project_tool_results(results,max_chars=4000)
    assert len(json.dumps(value,sort_keys=True))<=4000
    assert any(item.get('truncated') for item in value)


def test_worker_manifest_does_not_evict_actual_command_outcome_or_small_status():
    from daily_coder.context import build_packet
    status = {"call_id":"status", "operation_ref":"run:status", "tool":"repository.status",
              "arguments":{}, "ok":True,
              "result":{"returncode":0,"stdout":"?? hello.py\n","timeout":False}}
    worker = {"argv":["python3","hello.py"],"returncode":0,"stdout":"Hello, World!\n",
              "stderr":"","timeout":False,"worker_image":"sha256:pinned",
              "workspace_snapshot":{"sha256":"snapshot",
                  "files":{f"file-{i}":{"sha256":"a"*64} for i in range(3000)}}}
    result = {"call_id":"test", "operation_ref":"run:test", "tool":"tests.run",
              "arguments":{"argv":["python3","hello.py"]}, "ok":True, "result":worker}
    original=json.dumps([status,result],sort_keys=True)
    projected=project_tool_results([status,result],recent=1)
    assert projected[0]["evidence"][0]["result"]["stdout"]=="?? hello.py\n"
    assert projected[-1]["result"]["stdout"]=="Hello, World!\n"
    assert projected[-1]["result"]["workspace_snapshot"]["manifest_omitted"] is True
    assert projected[-1]["expand_receipt"]["arguments"]["operation_ref"]=="run:test"
    packet=build_packet("test_executor",{}, {"job_evidence":{"commands":[worker,worker]}})
    assert len(packet["job_evidence"]["commands"])==2
    assert all(command["stdout"]=="Hello, World!\n" for command in packet["job_evidence"]["commands"])
    assert json.dumps([status,result],sort_keys=True)==original
