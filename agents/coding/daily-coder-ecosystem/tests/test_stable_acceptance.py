"""Negative gate tests: a successful unrelated command is never proof."""
import copy
import hashlib
import pytest
from daily_coder.acceptance import evaluate
from daily_coder.context import build_packet


def fixture():
    digest=hashlib.sha256(b"hello\n").hexdigest()
    snapshot={"sha256":"snapshot","files":{"approved.py":{"sha256":digest}}}
    run={"run_id":"run","plan_hash":"plan","repo":"/repo","revision":"revision"}
    plan={"file_allowlist":["approved.py"],"unresolved_questions":[],
          "verification_commands":[{"argv":["python3","approved.py"],"stdout":"hello\n",
                                     "files":[{"path":"approved.py","content":"hello\n"}]}]}
    packet={"plan":plan,"decide":{"acceptance_criteria":["hello"]},"plan_review":{"verdict":"pass"},
            "implement":{"changed_files":["approved.py"]},"test_execute":{"verdict":"pass","commands":[{"argv":["python3","approved.py"],"returncode":0}]},
            "code_review":{"verdict":"pass"},"alignment":{"verdict":"pass"}}
    evidence={"baseline_available":True,"approval_decided":1,"changed_paths":["approved.py"],
              "worker_image":"pinned","workspace_snapshot":snapshot,
              "writes":[{"run_id":"run","plan_hash":"plan","path":"/repo/approved.py","updated":2,"expected_output_hash":digest}]}
    receipt={"run_id":"run","plan_hash":"plan","operation_id":"op","created":3,
             "arguments":{"argv":["python3","approved.py"]},"argv":["python3","approved.py"],
             "decision":"allow","returncode":0,"stdout":"hello\n","workspace_snapshot":snapshot,"worker_image":"pinned"}
    from daily_coder.util import canonical_json,sha256_text
    plan_hash=sha256_text(canonical_json(plan))
    run["plan_hash"]=receipt["plan_hash"]=evidence["writes"][0]["plan_hash"]=plan_hash
    return run,packet,evidence,receipt


def check(run,packet,evidence,receipt):
    return evaluate(run=run,packet=packet,execution_evidence=evidence,
                    verification_results=(receipt if isinstance(receipt,list) else [receipt]) if receipt else [],approvals_ok=True,live=True,config={},
                    artifacts=[{"kind":kind} for kind in ("decide","plan","plan_review")])


def test_exact_evidence_passes():
    result=check(*fixture())
    assert result["verdict"]=="pass",result
    assert result["gate_version"]==2


@pytest.mark.parametrize("defect",["unrelated","missing","stale_plan","other_run","before_write","snapshot","stdout","file_content","omitted_write","hidden_scope","blocked","image","arguments","truncated"])
def test_invalid_evidence_never_passes(defect):
    run,packet,evidence,receipt=copy.deepcopy(fixture())
    if defect=="unrelated": receipt["argv"]=["python3","-c","pass"];receipt["arguments"]["argv"]=receipt["argv"]
    elif defect=="missing":receipt=None
    elif defect=="stale_plan":receipt["plan_hash"]="old"
    elif defect=="other_run":receipt["run_id"]="other"
    elif defect=="before_write":receipt["created"]=1
    elif defect=="snapshot":receipt["workspace_snapshot"]={"sha256":"old","files":{}}
    elif defect=="stdout":receipt["stdout"]="wrong"
    elif defect=="file_content":packet["plan"]["verification_commands"][0]["files"][0]["content"]="wrong"
    elif defect=="omitted_write":evidence["writes"]=[];packet["implement"]["changed_files"]=[]
    elif defect=="hidden_scope":evidence["changed_paths"].append("outside.py")
    elif defect=="blocked":packet["implement"]["blocked"]=True
    elif defect=="image":receipt["worker_image"]="unreviewed"
    elif defect=="arguments":receipt["arguments"]={}
    elif defect=="truncated":receipt["output_truncated"]=True
    result=check(run,packet,evidence,receipt)
    assert result["verdict"]=="fail",(defect,result)


@pytest.mark.parametrize("role",["plan_reviewer","implementer","test_executor","code_reviewer","alignment_checker"])
def test_every_execution_role_receives_complete_plan(role):
    plan={"content":"x"*7000,"verification_commands":[["python3","approved.py"]]}
    assert build_packet(role,{"plan":plan})["plan"]==plan
    with pytest.raises(ValueError,match="split the plan"):
        build_packet(role,{"plan":{"content":"x"*24001}})


def test_stale_failed_receipt_does_not_poison_current_verified_repair():
    run,packet,evidence,receipt=fixture()
    old=copy.deepcopy(receipt);old['created']=1;old['returncode']=1;old['operation_id']='old'
    assert check(run,packet,evidence,[old,receipt])['verdict']=='pass'
    latest=copy.deepcopy(receipt);latest['created']=4;latest['returncode']=1;latest['operation_id']='latest'
    assert check(run,packet,evidence,[receipt,latest])['verdict']=='fail'


def test_planned_write_cannot_disappear_from_report_and_inventory():
    from daily_coder.util import canonical_json,sha256_text
    run,packet,evidence,receipt=fixture()
    packet['plan']['change_units']=[{'file':'approved.py','operation':'create'}]
    plan_hash=sha256_text(canonical_json(packet['plan']))
    run['plan_hash']=receipt['plan_hash']=plan_hash
    evidence['writes']=[];evidence['changed_paths']=[];packet['implement']['changed_files']=[]
    result=check(run,packet,evidence,receipt)
    assert result['verdict']=='fail' and not result['checks']['planned_mutations_audited']
