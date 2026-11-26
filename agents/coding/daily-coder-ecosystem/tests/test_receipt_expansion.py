import uuid
import pytest
from daily_coder.tool_broker import ToolBroker, ToolDenied
from daily_coder.policy import PolicyGateway
from daily_coder.state_store import StateStore


def gateway(tmp_path):
    state = StateStore(tmp_path / "state.sqlite")
    run = str(uuid.uuid4())
    state.create(run, "inspect", str(tmp_path), "config", "created")
    tools = {"role_allowlists": {"researcher": ["filesystem.read"], "planner": ["filesystem.read"]},
             "disabled_until_adapter_configured": []}
    broker = ToolBroker(tmp_path, tools, {"path_policy": {"deny": [], "write_requires_plan_allowlist": True}})
    return PolicyGateway(broker, state, {}, True), run


def test_approved_absolute_path_inside_repository_matches_relative_write(tmp_path):
    service,_ = gateway(tmp_path)
    allowed=str(tmp_path / "hello_world.py")
    assert service.broker.safe_path("hello_world.py",write=True,plan_allowlist=[allowed]) == tmp_path / "hello_world.py"
    assert service.broker.safe_path(allowed,write=True,plan_allowlist=["hello_world.py"]) == tmp_path / "hello_world.py"
    with pytest.raises(ToolDenied):
        service.broker.safe_path("hello_world.py",write=True,plan_allowlist=[str(tmp_path.parent / "other.py")])
    with pytest.raises(ToolDenied):
        service.broker.safe_path("hello_world.py",write=True,plan_allowlist=["../hello_world.py"])


def test_receipt_expansion_reauthorizes_run_role_and_current_tools(tmp_path):
    service, run = gateway(tmp_path)
    (tmp_path / "note.txt").write_text("public evidence\n")
    service.execute(run, "researcher", "RESEARCH", "filesystem.read", {"path": "note.txt"}, operation_id="read-1")
    result = service.execute(run, "researcher", "RESEARCH", "filesystem.read", {"operation_ref": "read-1", "limit": 30})
    assert result["historical_receipt"] and len(result["content"]) <= 30
    assert result["operation_ref"] == "read-1"
    with pytest.raises(ToolDenied):
        service.execute(run, "planner", "PLAN", "filesystem.read", {"operation_ref": "read-1"})
    service.broker.tools["role_allowlists"]["researcher"] = []
    with pytest.raises(ToolDenied):
        service.execute(run, "researcher", "RESEARCH", "filesystem.read", {"operation_ref": "read-1"})


def test_outline_is_gateway_owned_and_does_not_import_source(tmp_path):
    service, run = gateway(tmp_path)
    (tmp_path / "source.py").write_text("raise RuntimeError('must not run')\ndef sample(x:int): return x\n")
    result = service.execute(run, "researcher", "RESEARCH", "filesystem.read", {"path": "source.py", "view": "outline"})
    assert result["symbols"][0]["name"] == "sample"
    assert result["source_hash"]


def test_receipt_from_another_run_is_denied(tmp_path):
    service, run = gateway(tmp_path)
    (tmp_path / "note.txt").write_text("public evidence\n")
    service.execute(run, "researcher", "RESEARCH", "filesystem.read", {"path": "note.txt"}, operation_id="read-1")
    other = str(uuid.uuid4())
    service.state.create(other, "other", str(tmp_path), "config", "other-created")
    with pytest.raises(ToolDenied):
        service.execute(other, "researcher", "RESEARCH", "filesystem.read", {"operation_ref": "read-1"})


def test_completed_worker_output_expands_without_running_again(tmp_path,monkeypatch):
    service,run=gateway(tmp_path)
    service.broker.tools["role_allowlists"]["implementer"]=["tests.run","filesystem.read"]
    calls=[]
    def worker(role,tool,args,**kwargs):
        calls.append((role,tool))
        return {"argv":["python3","hello_world.py"],"returncode":0,"stdout":"Hello, World!\n","stderr":"","timeout":False}
    monkeypatch.setattr(service.broker,"execute",worker)
    service.execute(run,"implementer","IMPLEMENT","tests.run",{"argv":["python3","hello_world.py"]},operation_id="worker-result")
    saved=service.execute(run,"implementer","IMPLEMENT","filesystem.read",{"operation_ref":"worker-result","limit":2000})
    assert "Hello, World!" in saved["content"]
    assert saved["historical_receipt"]
    assert calls==[("implementer","tests.run")]


def test_last_role_turn_removes_tools_and_requests_an_honest_final_output(tmp_path):
    from daily_coder.orchestrator import Orchestrator
    from daily_coder.providers.mock import MockProvider
    from agent_core.providers.base import InvocationResult, ToolCall
    import shutil
    source = __import__("pathlib").Path(__file__).resolve().parents[1]
    package = tmp_path / "package"
    for folder in ("agents", "schemas", "skills", "config"):
        shutil.copytree(source / folder, package / folder)
    calls = []
    class Provider(MockProvider):
        def invoke(self, request):
            calls.append(request)
            if request.turn == 0:
                return InvocationResult(model="mock", input_tokens=10, output_tokens=10,
                                        tool_calls=[ToolCall("filesystem.read", {"path": "note.txt"}, "read")])
            assert not request.tools
            assert request.input_packet["TOOL_TURN_BUDGET"]["remaining_tool_rounds"] == 0
            return super().invoke(request)
    state = StateStore(tmp_path / "native.sqlite")
    engine = Orchestrator(package, state, Provider(), live=True)
    engine.config["role_tool_turns"]["researcher"] = 1
    run = engine.create("Inspect without writing", tmp_path)
    (tmp_path / "note.txt").write_text("public evidence")
    broker = ToolBroker(tmp_path, engine.tools_config, engine.policies)
    service = PolicyGateway(broker, state, engine.policies, True)
    result = engine._invoke(run, "researcher", "RESEARCH", {"ORIGINAL_REQUEST": "Inspect without writing"}, 0, "S", service)
    assert result["unknowns"] and len(calls) == 2


def test_missing_file_has_terminal_failed_receipt(tmp_path):
    import json
    service, run = gateway(tmp_path)
    outcome = service.safe_execute(run, "researcher", "RESEARCH", "filesystem.read",
                                   {"path": "new.py"}, operation_id="missing")
    assert outcome["ok"] is False and outcome["error"] == "file_not_found"
    assert outcome["operation_id"] == "missing"
    receipt = service.state.tool_operation("missing")
    assert receipt["state"] == "failed"
    assert json.loads(receipt["result"])["error"] == "file_not_found"
    assert not service.state.pending_tool_operations(run)
    assert service.state.get(run)["status"] == "ACTIVE"


def test_failed_read_replays_without_dispatch(tmp_path, monkeypatch):
    service, run = gateway(tmp_path)
    arguments = {"path": "new.py"}
    first = service.safe_execute(run, "researcher", "RESEARCH", "filesystem.read",
                                 arguments, operation_id="missing")
    (tmp_path / "new.py").write_text("now present")
    def unexpected(*args, **kwargs):
        raise AssertionError("failed read must never be dispatched again")
    monkeypatch.setattr(service.broker, "execute", unexpected)
    replay = service.safe_execute(run, "researcher", "RESEARCH", "filesystem.read",
                                  arguments, operation_id="missing")
    assert replay == first
    assert not service.state.pending_tool_operations(run)


def test_directory_read_is_terminal_error(tmp_path):
    service, run = gateway(tmp_path)
    outcome = service.safe_execute(run, "researcher", "RESEARCH", "filesystem.read",
                                   {"path": "."}, operation_id="directory")
    assert outcome["error"] == "is_a_directory" and not outcome["ok"]
    assert service.state.tool_operation("directory")["state"] == "failed"


def test_filesystem_permission_error_is_terminal(tmp_path, monkeypatch):
    from pathlib import Path
    service, run = gateway(tmp_path)
    target = tmp_path / "denied.txt"
    target.write_text("evidence")
    original = Path.read_text
    def denied(path, *args, **kwargs):
        if path == target:
            raise PermissionError("filesystem permission denied")
        return original(path, *args, **kwargs)
    monkeypatch.setattr(Path, "read_text", denied)
    outcome = service.safe_execute(run, "researcher", "RESEARCH", "filesystem.read",
                                   {"path": "denied.txt"}, operation_id="denied-read")
    assert outcome["error"] == "permission_denied"
    assert service.state.tool_operation("denied-read")["state"] == "failed"


def test_path_denial_retains_existing_reconciliation_semantics(tmp_path):
    from agent_core.lifecycle import ReconciliationRequired
    service, run = gateway(tmp_path)
    with pytest.raises(ReconciliationRequired) as caught:
        service.safe_execute(run, "researcher", "RESEARCH", "filesystem.read",
                             {"path": "../outside.txt"}, operation_id="escape")
    assert isinstance(caught.value.__cause__, ToolDenied)
    assert service.state.tool_operation("escape")["state"] == "pending"
    assert service.state.get(run)["status"] == "RECONCILIATION_REQUIRED"


def test_role_denial_is_distinct_from_filesystem_permission_error(tmp_path):
    service, run = gateway(tmp_path)
    outcome = service.safe_execute(run, "unknown-role", "RESEARCH", "filesystem.read",
                                   {"path": "new.py"}, operation_id="unauthorized")
    assert outcome["error"] == "denied"
    assert service.state.tool_operation("unauthorized") is None
    assert not service.state.pending_tool_operations(run)


def test_unexpected_read_exception_retains_uncertain_receipt(tmp_path, monkeypatch):
    from agent_core.lifecycle import ReconciliationRequired
    service, run = gateway(tmp_path)
    def unexpected(*args, **kwargs):
        raise RuntimeError("unexpected reader failure")
    monkeypatch.setattr(service.broker, "_t_filesystem_read", unexpected)
    with pytest.raises(ReconciliationRequired):
        service.safe_execute(run, "researcher", "RESEARCH", "filesystem.read",
                             {"path": "new.py"}, operation_id="unknown-read")
    assert service.state.tool_operation("unknown-read")["state"] == "pending"
    assert service.state.get(run)["status"] == "RECONCILIATION_REQUIRED"


def test_uncertain_write_is_not_reclassified_as_read_error(tmp_path, monkeypatch):
    from agent_core.lifecycle import ReconciliationRequired
    service, run = gateway(tmp_path)
    service.approvals_required = False
    service.broker.tools["role_allowlists"]["implementer"] = ["filesystem.write"]
    def uncertain(*args, **kwargs):
        (tmp_path / "new.py").write_text("possibly completed")
        raise RuntimeError("write response lost")
    monkeypatch.setattr(service.broker, "execute", uncertain)
    with pytest.raises(ReconciliationRequired):
        service.safe_execute(run, "implementer", "IMPLEMENT", "filesystem.write",
                             {"path": "new.py", "content": "possibly completed"},
                             plan_allowlist=["new.py"], operation_id="uncertain-write")
    assert service.state.tool_operation("uncertain-write")["state"] == "pending"
    assert service.state.get(run)["status"] == "RECONCILIATION_REQUIRED"


def test_cross_role_saved_evidence_requires_explicit_hash_bound_grant(tmp_path,monkeypatch):
    from daily_coder.util import sha256_text
    service,run=gateway(tmp_path)
    service.broker.tools["role_allowlists"]["implementer"]=["tests.run","filesystem.read"]
    service.broker.tools["role_allowlists"]["code_reviewer"]=["filesystem.read"]
    monkeypatch.setattr(service.broker,"execute",lambda *args,**kw:{"stdout":"saved output"+"x"*7000,"returncode":0})
    service.execute(run,"implementer","IMPLEMENT","tests.run",{"argv":["python3","a.py"]},operation_id="worker")
    with pytest.raises(ToolDenied):service.execute(run,"code_reviewer","CODE_REVIEW","filesystem.read",{"operation_ref":"worker"})
    receipt=service.state.tool_operation("worker")
    service.state.grant_receipt(run,"code_reviewer","worker",sha256_text(receipt["result"]))
    result=service.execute(run,"code_reviewer","CODE_REVIEW","filesystem.read",{"operation_ref":"worker","offset":6000,"limit":2000})
    assert result["historical_receipt"] and "x" in result["content"]
    with pytest.raises(ToolDenied):service.execute(run,"code_reviewer","CODE_REVIEW","tests.run",{"argv":["python3","a.py"]})
    with service.state._connect() as connection:
        connection.execute("UPDATE tool_operations SET result='{}' WHERE operation_id='worker'")
    with pytest.raises(ToolDenied):service.execute(run,"code_reviewer","CODE_REVIEW","filesystem.read",{"operation_ref":"worker"})
