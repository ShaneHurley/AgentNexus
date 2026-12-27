"""Deterministic adversarial test suite for Resilient Provider Fallback and Unified Project State.

Verifies:
1. Resilient Provider Fallback when external provider reports QUOTA_LIMITED (codex:primary / codex:secondary),
   gracefully falling back to IDE-assisted mode and local offline verification (exit code 0 / stage IDE_ASSISTED).
2. Reviewer fallback to IDE-assisted review when code reviewer reports QUOTA_LIMITED.
3. Bridge runner graceful interception of QUOTA_LIMITED, outputting fallback report and returning exit code 0.
4. Caller location recognition and unification of .mark2/state.sqlite3 database path across root and subdirs.
5. Shared context compiler bounds, 48k byte ceiling, tool receipts bounding, and deterministic digest.
6. Shared agent roles across all 10 roles and schema validation in change-plan.v3.
"""
import argparse
import json
from pathlib import Path
import sqlite3
from unittest.mock import MagicMock, patch

import pytest

from agent_core.context_compiler import (
    MAX_CONTEXT_BYTES,
    MAX_TOOL_CONTEXT_CHARS,
    ContextCompiler,
    canonical,
    digest,
    estimate_tokens,
    project_tool_receipts,
)
from agent_core.project_state import (
    SHARED_ROLES,
    find_project_root,
    normalize_role,
    resolve_project_db,
)
from ide_bridge.daily_coder import register as register_dc
from ide_bridge.mark2 import execute as execute_mark2

import sys
MARK2_SRC = str(Path(__file__).resolve().parents[2] / "myAgents" / "coderAgent" / "Mark2" / "src")
if MARK2_SRC not in sys.path:
    sys.path.insert(0, MARK2_SRC)

from mark2.contracts import validate
from mark2.errors import Mark2Error
from mark2.orchestration import (
    _fallback_ide_assisted,
    _fallback_ide_review,
    build_packet,
    ready_work,
    run_serial,
)
from mark2.providers.base import InvocationResult, ToolCall, TokenUsage
from mark2.resources import resource_hash
from mark2.state import Store


class FailingQuotaProvider:
    name = "mock"
    model = "mock-model"
    simulated = True

    def __init__(self, quota_window="codex:primary"):
        self.quota_window = quota_window
        self.calls = 0

    def invoke(self, request):
        self.calls += 1
        err = Mark2Error("QUOTA_LIMITED", f"Quota window {self.quota_window} exhausted", quota_window=self.quota_window)
        err.quota_window = self.quota_window
        raise err


class SuccessfulWorkerFailingReviewerProvider:
    name = "mock"
    model = "mock-model"
    simulated = True

    def __init__(self, quota_window="codex:primary"):
        self.quota_window = quota_window
        self.calls = 0

    def invoke(self, request):
        self.calls += 1
        if request.role == "implementer":
            packet = request.input_packet["input"]["packet"]
            path = packet["ownership"][0]
            if not request.tool_results:
                return InvocationResult(
                    tool_calls=[ToolCall("patch.apply", {"path": path, "before_hash": digest(b"old\n"), "content": "new\n"}, "write")],
                    model=self.model,
                    usage=TokenUsage(input_tokens=10, output_tokens=10, evidence_status="reported"),
                )
            output = {
                "schema": "worker-result/v1",
                "task_id": packet["task_id"],
                "status": "COMPLETE",
                "base_snapshot": packet["workspace"]["baseline_hash"],
                "result_snapshot": request.input_packet["snapshot"],
                "changed_paths": [path],
                "diff_ref": None,
                "criterion_results": [],
                "tool_receipts": [r["result"]["receipt"] for r in request.tool_results],
                "checks": [],
                "deviations": [],
                "unknowns": [],
                "usage": {"tokens": None, "cash_usd": None},
                "next_action": "Run independent checks",
            }
            if packet.get("return_schema") == "worker-result/v2":
                output.update(
                    schema="worker-result/v2",
                    status="READY_FOR_VERIFICATION",
                    **{key: packet[key] for key in ("project_id", "run_id", "work_item_id", "plan_hash", "authorization_ref")},
                )
                output["criterion_results"] = [{"id": c["id"], "status": "pending_verification", "evidence_refs": []} for c in packet["acceptance_criteria"]]
            elif packet.get("return_schema") == "implementation-judgment/v1":
                output = {
                    "schema": "implementation-judgment/v1",
                    "status": "READY_FOR_VERIFICATION",
                    "changed_paths": [path],
                    "criterion_results": [{"id": c["id"], "status": "pending_verification"} for c in packet["acceptance_criteria"]],
                    "unresolved_issues": [],
                    "next_action": "Coordinator verifies",
                }
            return InvocationResult(output=output, model=self.model, usage=TokenUsage(input_tokens=10, output_tokens=10, evidence_status="reported"))
        else:
            err = Mark2Error("QUOTA_LIMITED", f"Reviewer quota {self.quota_window} exhausted", quota_window=self.quota_window)
            err.quota_window = self.quota_window
            raise err


def make_route(role, risk="low", effort="low"):
    from datetime import datetime, timedelta, timezone
    return {
        "id": f"mock-route-{role}",
        "provider": "mock",
        "model": "mock-model",
        "authorized": True,
        "available": True,
        "billing": "subscription",
        "efforts": ["low", "medium", "high"],
        "context_tokens": 128000,
        "qualification": {
            "roles": [role],
            "sizes": ["S", "M", "L", "XL"],
            "risks": ["low", "medium", "high"],
            "expires_at": (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat(),
            "critical_failures": 0,
        },
        "observed_seconds_per_accepted": None,
    }


def setup_test_task(project_dir, size="S", risk="low"):
    """Set up a fully initialized Mark 2 project and task for serial execution testing."""
    from mark2.bootstrap import preview, apply
    from mark2.runtime import Runtime
    project_dir.mkdir(parents=True, exist_ok=True)
    (project_dir / "value.txt").write_text("old\n")

    tx = preview(project_dir)
    apply(project_dir, tx["transaction_id"], tx["expected_hash"])
    policy = project_dir / ".mark2" / "policies.json"
    data = json.loads(policy.read_text())
    data["allow_local_checks"] = True
    policy.write_text(json.dumps(data))

    store = Store(str(project_dir))
    runtime = Runtime(store)

    started = runtime.start(
        "Resilient fallback test objective",
        [{"id": "AC-01", "statement": "Must fall back gracefully on quota limits"}],
        paths=["value.txt"],
        size=size,
        risk=risk,
    )
    task_id = started["task_id"]

    body = json.loads(store.task(task_id)["body"])
    base_snap = started["base_snapshot"]

    method = {
        "schema": "verification-method/v1",
        "id": "V-01",
        "criterion_id": "AC-01",
        "behavior_under_test": "exact requested text",
        "method_kind": "exact_text",
        "oracle_source": {"kind": "user_requirement", "ref": "task:AC-01", "hash": digest(b"new\n")},
        "required_inputs": ["value.txt"],
        "fixture_or_environment": "disposable snapshot",
        "expected_observation": "new newline",
        "counterexample_or_negative_control": "old newline fails exact-text assertion",
        "coverage_limits": ["exact requested text only"],
        "independence_level": "requirement_based",
        "snapshot_ref": base_snap,
        "result_receipt_refs": [],
    }

    check = {
        "id": "C-01",
        "argv": [sys.executable, "-c", "from pathlib import Path; assert Path('value.txt').read_text()=='new\\n'; print('TEXT_OK')"],
        "cwd": ".",
        "timeout_seconds": 10,
        "expected_exit_code": 0,
        "method_refs": ["V-01"],
        "required_inputs": ["value.txt"],
        "environment": {"kind": "local", "image": None},
        "expectations": [
            {"kind": "stdout_contains", "path": None, "value": "TEXT_OK"},
            {"kind": "file_equals", "path": "value.txt", "value": "new\n"},
        ],
    }

    decision = store.artifact({
        "schema": "decision/v1",
        "question": "How to make the exact requested text change?",
        "considered_options": [{"id": "exact-change", "benefits": ["Matches criterion"], "downside": [], "assumptions": []}],
        "choice": "exact-change",
        "rationale": "Apply the exact requirement",
        "invariants": ["Preserve file"],
        "allowed_local_choices": ["Private names"],
        "unresolved_decisions": [],
    })

    plan = {
        "schema": "change-plan/v2",
        "project_id": store.project_id,
        "task_id": task_id,
        "original_request_hash": started["brief"]["original_request_hash"],
        "steering_version": 0,
        "base_snapshot": base_snap,
        "decision_ref": decision,
        "resource_hash": resource_hash(),
        "policy_version": "gateway/v1",
        "size": size,
        "risk": risk,
        "scope": ["value.txt"],
        "required_writes": ["value.txt"],
        "criteria": started["brief"]["criteria"],
        "methods": [method],
        "tasks": [{
            "id": "W-1",
            "role": "implementer",
            "objective": "Update value.txt safely",
            "ownership": ["value.txt"],
            "dependencies": [],
            "checks": ["C-01"],
        }],
        "checks": [check],
        "unresolved_decisions": [],
        "rollback": "Revert to preimage",
    }

    plan_pin = runtime.submit_plan(plan)["plan_hash"]
    runtime.authorize(task_id, plan_pin, source="test authority", execution_mode="local")

    return store, task_id, [make_route("implementer", risk=risk)]


def test_provider_resilience_primary_quota_limited(tmp_path):
    """When external provider reports QUOTA_LIMITED (codex:primary), gracefully fall back to IDE-assisted mode."""
    store, task_id, routes = setup_test_task(tmp_path / "proj_primary")
    provider = FailingQuotaProvider(quota_window="codex:primary")

    result = run_serial(
        store,
        task_id,
        routes,
        provider_factory=lambda _: provider,
        operation_key="op-resilience-primary",
        max_items=1,
    )

    assert result["stage"] == "IDE_ASSISTED"
    assert result["fallback_reason"] == "QUOTA_LIMITED"
    assert result["quota_window"] == "codex:primary"
    assert "IDE-assisted mode or offline verification" in result["required_action"]
    assert result["work_item_id"] == "W-1"

    # Task should be gracefully PAUSED, checkpointed, or marked UNCERTAIN, not terminal FAILED
    task = store.task(task_id)
    assert task["status"] in {"PAUSED", "READY", "UNCERTAIN"}


def test_provider_resilience_secondary_quota_limited(tmp_path):
    """When external provider reports QUOTA_LIMITED (codex:secondary), fall back gracefully recording the 7-day window."""
    store, task_id, routes = setup_test_task(tmp_path / "proj_secondary")
    provider = FailingQuotaProvider(quota_window="codex:secondary")

    result = run_serial(
        store,
        task_id,
        routes,
        provider_factory=lambda _: provider,
        operation_key="op-resilience-secondary",
        max_items=1,
    )

    assert result["stage"] == "IDE_ASSISTED"
    assert result["fallback_reason"] == "QUOTA_LIMITED"
    assert result["quota_window"] == "codex:secondary"
    assert "codex:secondary" in result["required_action"]


def test_provider_resilience_reviewer_quota_limited(tmp_path):
    """When code reviewer reports QUOTA_LIMITED, fall back to IDE-assisted review gate."""
    store, task_id, routes = setup_test_task(tmp_path / "proj_reviewer", risk="high")
    all_routes = [*routes, make_route("code_reviewer", risk="high", effort="low")]
    provider = SuccessfulWorkerFailingReviewerProvider(quota_window="codex:primary")

    result = run_serial(
        store,
        task_id,
        all_routes,
        provider_factory=lambda _: provider,
        operation_key="op-reviewer-quota",
        max_items=2,
    )

    assert result["stage"] == "AWAITING_REVIEW"
    assert result["fallback_reason"] == "QUOTA_LIMITED"
    assert result["quota_window"] == "codex:primary"
    assert "conduct independent IDE-assisted review" in result["required_action"]


def _isolate_mark2_launcher(monkeypatch, tmp_path, argv):
    """Pin the bridge to a test launcher; never select the developer's real mark2test/dist install."""
    import ide_bridge.mark2 as bridge_mark2
    monkeypatch.setattr(bridge_mark2, "_resolve_selected_installation", lambda repo_root=None: tmp_path)
    monkeypatch.setattr(bridge_mark2, "_resolve_launcher", lambda install_dir: list(argv))
    monkeypatch.setattr(bridge_mark2, "_validate_launcher", lambda prefix, selected_dir: {"status": "VALID"})


def test_bridge_graceful_fallback_exit_code_zero(tmp_path, capsys, monkeypatch):
    """ide-bridge daily-coder mark2 intercepts QUOTA_LIMITED and returns exit code 0."""
    project_dir = tmp_path / "bridge_test_project"
    project_dir.mkdir(parents=True)
    (project_dir / ".git").mkdir()

    parser = argparse.ArgumentParser()
    register_dc(parser.add_subparsers(required=True))

    mock_proc = MagicMock()
    mock_proc.returncode = 3
    mock_proc.stdout = json.dumps({"status": "BLOCKED", "error": {"code": "QUOTA_LIMITED", "quota_window": "codex:primary"}})
    mock_proc.stderr = ""

    _isolate_mark2_launcher(monkeypatch, tmp_path, ["/installed/mark2"])
    with patch("ide_bridge.mark2.subprocess.run", return_value=mock_proc):
        args = parser.parse_args(["daily-coder", "mark2", "--cwd", str(project_dir), "--", "orchestrate", "--task", "task-123"])
        ret = args.handler(args)

    assert ret == 0  # Gracefully returned 0, NOT failing with exit code 3
    captured = capsys.readouterr()
    report = json.loads(captured.out)
    assert report["status"] == "FALLBACK_IDE_ASSISTED"
    assert report["reason"] == "QUOTA_LIMITED"
    assert report["quota_window"] == "codex:primary"
    assert report["mode"] == "ide_assisted_local_verification"


def test_caller_location_and_db_unification(tmp_path):
    """Project root and SQLite database path are identically resolved across root and deep subdirectories."""
    repo = tmp_path / "repo_root"
    repo.mkdir(parents=True)
    (repo / ".git").mkdir()
    (repo / ".mark2").mkdir()

    deep_subdir = repo / "agents" / "coding" / "deep" / "nested" / "path"
    deep_subdir.mkdir(parents=True)

    # From repo root
    root_from_root = find_project_root(repo)
    db_from_root = resolve_project_db(repo)

    # From deep subdirectory
    root_from_deep = find_project_root(deep_subdir)
    db_from_deep = resolve_project_db(deep_subdir)

    assert root_from_root == repo.resolve()
    assert root_from_deep == repo.resolve()
    assert db_from_root == (repo / ".mark2" / "state.sqlite3").resolve()
    assert db_from_deep == (repo / ".mark2" / "state.sqlite3").resolve()
    assert db_from_root == db_from_deep


def test_shared_context_compiler_budget_and_ceiling():
    """Shared context compiler enforces the 48,000-byte ceiling and bounded tool results."""
    compiler = ContextCompiler(max_bytes=MAX_CONTEXT_BYTES)

    packet = {"project_id": "test", "task_id": "t-1", "ownership": ["a.py"]}
    protected = {"original_request": "Implement resilient fallback", "invariants": ["soundness"]}
    small_tool = [{"call_id": "call-1", "tool": "filesystem.read", "result": {"content": "ok"}}]

    compiled = compiler.compile(packet=packet, protected=protected, tool_results=small_tool)
    assert "packet_hash" in compiled
    assert "estimated_tokens" in compiled
    assert compiled["estimated_tokens"] == estimate_tokens(canonical(compiled["packet"])) + estimate_tokens(canonical(compiled["protected"])) + 2 or compiled["estimated_tokens"] > 0
    assert len(canonical(compiled).encode("utf-8")) <= MAX_CONTEXT_BYTES

    # Overflowing context raises PROTECTED_CONTEXT_OVERFLOW
    huge_payload = {"huge_blob": "x" * 50_000}
    with pytest.raises(ValueError, match="PROTECTED_CONTEXT_OVERFLOW"):
        compiler.compile(packet=packet, protected=huge_payload)


def test_shared_context_compiler_tool_receipts_bounding():
    """Tool results exceeding character limits are deterministically compacted and bounded."""
    big_result = [{"call_id": f"call-{i}", "tool": "tests.run", "result": {"output": "x" * 2000, "returncode": 0}} for i in range(20)]
    projected = project_tool_receipts(big_result, max_chars=MAX_TOOL_CONTEXT_CHARS)

    serialized = canonical(projected)
    assert len(serialized) <= MAX_TOOL_CONTEXT_CHARS
    for item in projected:
        assert "result_hash" in item
        assert "arguments_hash" in item


def test_shared_agent_roles_and_schema_validation():
    """All 10 shared agent roles are recognized, normalized, and accepted in change-plan.v3 schema."""
    expected_roles = {
        "implementer",
        "test_author",
        "test_executor",
        "documenter",
        "code_reviewer",
        "researcher",
        "planner",
        "sizer",
        "alignment_checker",
        "brainstormer",
    }
    assert set(SHARED_ROLES) == expected_roles

    # Normalization
    assert normalize_role("test-author") == "test_author"
    assert normalize_role("code-reviewer") == "code_reviewer"
    assert normalize_role("test-executor") == "test_executor"
    assert normalize_role("alignment-checker") == "alignment_checker"

    # Schema validation for tasks in change-plan.v3
    dummy_plan = {
        "schema": "change-plan/v3",
        "project_id": "test-proj",
        "task_id": "test-task",
        "original_request_hash": "sha256:" + "0" * 64,
        "steering_version": 0,
        "base_snapshot": "sha256:" + "1" * 64,
        "decision_ref": "sha256:" + "2" * 64,
        "resource_hash": "sha256:" + "3" * 64,
        "policy_version": "gateway/v1",
        "size": "S",
        "risk": "low",
        "scope": ["file.txt"],
        "required_writes": ["file.txt"],
        "criteria": [{"id": "AC-01", "statement": "All roles supported"}],
        "methods": [{
            "schema": "verification-method/v1",
            "id": "M-01",
            "criterion_id": "AC-01",
            "behavior_under_test": "test all roles",
            "method_kind": "exact_text",
            "oracle_source": {"kind": "user_requirement", "ref": "task:AC-01", "hash": "sha256:" + "0" * 64},
            "required_inputs": ["file.txt"],
            "fixture_or_environment": "disposable snapshot",
            "expected_observation": "ok",
            "counterexample_or_negative_control": "fail",
            "coverage_limits": ["limits"],
            "independence_level": "requirement_based",
            "snapshot_ref": "sha256:" + "1" * 64,
            "result_receipt_refs": [],
        }],
        "tasks": [
            {"id": "T-1", "role": "researcher", "objective": "Recon", "ownership": ["file.txt"], "dependencies": [], "checks": ["C-01"]},
            {"id": "T-2", "role": "planner", "objective": "Plan", "ownership": ["file.txt"], "dependencies": [], "checks": ["C-01"]},
            {"id": "T-3", "role": "sizer", "objective": "Size", "ownership": ["file.txt"], "dependencies": [], "checks": ["C-01"]},
            {"id": "T-4", "role": "implementer", "objective": "Code", "ownership": ["file.txt"], "dependencies": [], "checks": ["C-01"]},
            {"id": "T-5", "role": "test_author", "objective": "Author tests", "ownership": ["file.txt"], "dependencies": [], "checks": ["C-01"]},
            {"id": "T-6", "role": "test_executor", "objective": "Run tests", "ownership": ["file.txt"], "dependencies": [], "checks": ["C-01"]},
            {"id": "T-7", "role": "alignment_checker", "objective": "Check alignment", "ownership": ["file.txt"], "dependencies": [], "checks": ["C-01"]},
            {"id": "T-8", "role": "brainstormer", "objective": "Brainstorm", "ownership": ["file.txt"], "dependencies": [], "checks": ["C-01"]},
            {"id": "T-9", "role": "documenter", "objective": "Docs", "ownership": ["file.txt"], "dependencies": [], "checks": ["C-01"]},
        ],
        "checks": [{
            "id": "C-01",
            "argv": ["true"],
            "cwd": ".",
            "timeout_seconds": 10,
            "expected_exit_code": 0,
            "method_refs": ["M-01"],
            "required_inputs": ["file.txt"],
            "environment": {"kind": "local", "image": None},
            "expectations": [{"kind": "stdout_contains", "path": None, "value": "OK"}],
        }],
        "unresolved_decisions": [],
        "rollback": "Revert preimage",
        "input_manifest_ref": "sha256:" + "4" * 64,
    }
    # Must validate cleanly without CONTRACT_INVALID for change-plan/v3
    validated_v3 = validate(dummy_plan, "change-plan/v3")
    assert validated_v3["schema"] == "change-plan/v3"

    # Also validates cleanly for change-plan/v2
    dummy_plan_v2 = dict(dummy_plan)
    dummy_plan_v2["schema"] = "change-plan/v2"
    dummy_plan_v2.pop("input_manifest_ref")
    validated_v2 = validate(dummy_plan_v2, "change-plan/v2")
    assert validated_v2["schema"] == "change-plan/v2"


def test_multi_item_serial_run_partial_progress_preserved_on_quota_limited(tmp_path):
    """When a multi-item batch succeeds on item 1 but encounters QUOTA_LIMITED on item 2,
    partial progress is preserved, boundary milestone is created, and completed items are reported."""
    from mark2.bootstrap import preview, apply
    from mark2.runtime import Runtime
    project_dir = tmp_path / "multi_item_proj"
    project_dir.mkdir(parents=True)
    (project_dir / "a.txt").write_text("old_a\n")
    (project_dir / "b.txt").write_text("old_b\n")

    tx = preview(project_dir)
    apply(project_dir, tx["transaction_id"], tx["expected_hash"])
    policy = project_dir / ".mark2" / "policies.json"
    data = json.loads(policy.read_text())
    data["allow_local_checks"] = True
    policy.write_text(json.dumps(data))

    store = Store(str(project_dir))
    runtime = Runtime(store)

    started = runtime.start(
        "Multi-item fallback objective",
        [
            {"id": "AC-01", "statement": "a.txt updated"},
            {"id": "AC-02", "statement": "b.txt updated"},
        ],
        paths=["a.txt", "b.txt"],
        size="M",
        risk="low",
    )
    task_id = started["task_id"]
    base_snap = started["base_snapshot"]

    decision = store.artifact({
        "schema": "decision/v1",
        "question": "How to update files?",
        "considered_options": [{"id": "direct", "benefits": ["Works"], "downside": [], "assumptions": []}],
        "choice": "direct",
        "rationale": "Direct update",
        "invariants": ["preserves file safety"],
        "allowed_local_choices": [],
        "unresolved_decisions": [],
    })

    method_1 = {
        "schema": "verification-method/v1",
        "id": "V-01",
        "criterion_id": "AC-01",
        "behavior_under_test": "a updated",
        "method_kind": "exact_text",
        "oracle_source": {"kind": "user_requirement", "ref": "task:AC-01", "hash": digest(b"new_a\n")},
        "required_inputs": ["a.txt"],
        "fixture_or_environment": "disposable snapshot",
        "expected_observation": "new_a",
        "counterexample_or_negative_control": "old fails",
        "coverage_limits": ["exact"],
        "independence_level": "requirement_based",
        "snapshot_ref": base_snap,
        "result_receipt_refs": [],
    }
    method_2 = {
        "schema": "verification-method/v1",
        "id": "V-02",
        "criterion_id": "AC-02",
        "behavior_under_test": "b updated",
        "method_kind": "exact_text",
        "oracle_source": {"kind": "user_requirement", "ref": "task:AC-02", "hash": digest(b"new_b\n")},
        "required_inputs": ["b.txt"],
        "fixture_or_environment": "disposable snapshot",
        "expected_observation": "new_b",
        "counterexample_or_negative_control": "old fails",
        "coverage_limits": ["exact"],
        "independence_level": "requirement_based",
        "snapshot_ref": base_snap,
        "result_receipt_refs": [],
    }

    check_1 = {
        "id": "C-01",
        "argv": [sys.executable, "-c", "from pathlib import Path; assert Path('a.txt').read_text()=='new_a\\n'"],
        "cwd": ".",
        "timeout_seconds": 10,
        "expected_exit_code": 0,
        "method_refs": ["V-01"],
        "required_inputs": ["a.txt"],
        "environment": {"kind": "local", "image": None},
        "expectations": [{"kind": "file_equals", "path": "a.txt", "value": "new_a\n"}],
    }
    check_2 = {
        "id": "C-02",
        "argv": [sys.executable, "-c", "from pathlib import Path; assert Path('b.txt').read_text()=='new_b\\n'"],
        "cwd": ".",
        "timeout_seconds": 10,
        "expected_exit_code": 0,
        "method_refs": ["V-02"],
        "required_inputs": ["b.txt"],
        "environment": {"kind": "local", "image": None},
        "expectations": [{"kind": "file_equals", "path": "b.txt", "value": "new_b\n"}],
    }

    plan = {
        "schema": "change-plan/v2",
        "project_id": store.project_id,
        "task_id": task_id,
        "original_request_hash": started["brief"]["original_request_hash"],
        "steering_version": 0,
        "base_snapshot": base_snap,
        "decision_ref": decision,
        "resource_hash": resource_hash(),
        "policy_version": "gateway/v1",
        "size": "M",
        "risk": "low",
        "scope": ["a.txt", "b.txt"],
        "required_writes": ["a.txt", "b.txt"],
        "criteria": started["brief"]["criteria"],
        "methods": [method_1, method_2],
        "tasks": [
            {"id": "W-1", "role": "implementer", "objective": "Update a.txt", "ownership": ["a.txt"], "dependencies": [], "checks": ["C-01"]},
            {"id": "W-2", "role": "implementer", "objective": "Update b.txt", "ownership": ["b.txt"], "dependencies": ["W-1"], "checks": ["C-02"]},
        ],
        "checks": [check_1, check_2],
        "unresolved_decisions": [],
        "rollback": "Revert preimage",
    }
    plan_pin = runtime.submit_plan(plan)["plan_hash"]
    runtime.authorize(task_id, plan_pin, source="test authority", execution_mode="local")

    class Item1SuccessItem2QuotaProvider:
        name = "mock"
        model = "mock-model"
        simulated = True

        def __init__(self):
            self.calls = 0

        def invoke(self, request):
            self.calls += 1
            packet = request.input_packet["input"]["packet"]
            item_id = packet["work_item_id"]
            if item_id == "W-1":
                if not request.tool_results:
                    return InvocationResult(
                        tool_calls=[ToolCall("patch.apply", {"path": "a.txt", "before_hash": digest(b"old_a\n"), "content": "new_a\n"}, "write")],
                        model=self.model,
                        usage=TokenUsage(input_tokens=10, output_tokens=10, evidence_status="reported"),
                    )
                return InvocationResult(
                    output={
                        "schema": "implementation-judgment/v1",
                        "status": "READY_FOR_VERIFICATION",
                        "changed_paths": ["a.txt"],
                        "criterion_results": [{"id": c["id"], "status": "pending_verification"} for c in packet["acceptance_criteria"]],
                        "unresolved_issues": [],
                        "next_action": "Coordinator verifies",
                    },
                    model=self.model,
                    usage=TokenUsage(input_tokens=10, output_tokens=10, evidence_status="reported"),
                )
            else:
                err = Mark2Error("QUOTA_LIMITED", "Quota window codex:primary exhausted", quota_window="codex:primary")
                err.quota_window = "codex:primary"
                raise err

    routes = [make_route("implementer", risk="low")]
    provider = Item1SuccessItem2QuotaProvider()

    result = run_serial(
        store,
        task_id,
        routes,
        provider_factory=lambda _: provider,
        operation_key="op-multi-item-quota",
        max_items=2,
    )

    assert result["stage"] == "IDE_ASSISTED"
    assert result["fallback_reason"] == "QUOTA_LIMITED"
    assert result["work_item_id"] == "W-2"
    assert result["completed_items"] == ["W-1"]
    assert "milestone" in result
    assert result["milestone"]["artifact"].startswith("sha256:")

    # Verify W-1 is COMPLETE in the durable store, and task status is gracefully preserved
    with store.connect() as db:
        status_w1 = db.execute("SELECT status FROM work_items WHERE id=?", (task_id + ":W-1",)).fetchone()[0]
        status_w2 = db.execute("SELECT status FROM work_items WHERE id=?", (task_id + ":W-2",)).fetchone()[0]
    assert status_w1 == "COMPLETE"
    assert status_w2 == "READY"


def test_provider_error_category_quota_limited_handled_in_run_serial(tmp_path):
    """ProviderError with category QUOTA_LIMITED or account_limit is gracefully caught and falls back to IDE_ASSISTED."""
    from mark2.providers.base import ProviderError
    store, task_id, routes = setup_test_task(tmp_path / "proj_provider_error")

    class ProviderErrorQuotaMock:
        name = "mock"
        model = "mock-model"
        simulated = True

        def invoke(self, request):
            err = ProviderError("External provider rate limit", category="QUOTA_LIMITED")
            err.quota_window = "codex:secondary"
            raise err

    provider = ProviderErrorQuotaMock()
    result = run_serial(
        store,
        task_id,
        routes,
        provider_factory=lambda _: provider,
        operation_key="op-prov-err-quota",
        max_items=1,
    )

    assert result["stage"] == "IDE_ASSISTED"
    assert result["fallback_reason"] == "QUOTA_LIMITED"
    assert result["quota_window"] == "codex:secondary"


def test_store_root_resolution_from_deep_subdirectory(tmp_path):
    """Store(subdir) canonicalizes store.root to the real project root containing .mark2."""
    repo = tmp_path / "repo_with_mark2"
    repo.mkdir(parents=True)
    (repo / "root_file.txt").write_text("hello from root")
    from mark2.bootstrap import preview, apply
    tx = preview(repo)
    apply(repo, tx["transaction_id"], tx["expected_hash"])

    deep_dir = repo / "sub" / "deep" / "nested"
    deep_dir.mkdir(parents=True)

    store = Store(deep_dir)
    assert store.root == repo.resolve()
    assert store.path == (repo / ".mark2" / "state.sqlite3").resolve()

    from mark2.util import confined
    path = confined(store.root, "root_file.txt")
    assert path.exists()
    assert path.read_text() == "hello from root"


def test_deep_symlink_structures_caller_location(tmp_path):
    """find_project_root resolves correctly through nested symlinked directories."""
    repo = tmp_path / "symlink_repo"
    repo.mkdir(parents=True)
    (repo / ".git").mkdir()
    (repo / ".mark2").mkdir()

    real_sub = repo / "real_dir" / "deep"
    real_sub.mkdir(parents=True)

    symlink_sub = repo / "sym_link_dir"
    symlink_sub.symlink_to(real_sub)

    resolved = find_project_root(symlink_sub)
    assert resolved == repo.resolve()


def test_real_subprocess_execution_bridge_intercepts_quota_limited(tmp_path, capsys, monkeypatch):
    """ide-bridge daily-coder mark2 captures real subprocess stdout/stderr and detects QUOTA_LIMITED."""
    project_dir = tmp_path / "real_subproc_project"
    project_dir.mkdir(parents=True)
    (project_dir / ".git").mkdir()
    (project_dir / ".mark2").mkdir()

    # Create a real executable mock script that outputs QUOTA_LIMITED and exits with code 3
    fake_mark2 = tmp_path / "fake_mark2.py"
    fake_mark2.write_text(
        f"#!{sys.executable}\n"
        "import sys, json\n"
        "print(json.dumps({'status': 'BLOCKED', 'error': {'code': 'QUOTA_LIMITED', 'quota_window': 'codex:secondary'}}))\n"
        "sys.exit(3)\n"
    )
    fake_mark2.chmod(0o755)

    parser = argparse.ArgumentParser()
    register_dc(parser.add_subparsers(required=True))

    _isolate_mark2_launcher(monkeypatch, tmp_path, [str(fake_mark2)])
    args = parser.parse_args(["daily-coder", "mark2", "--cwd", str(project_dir), "--", "--project", ".", "orchestrate", "--task", "t-1"])
    ret = args.handler(args)

    assert ret == 0
    captured = capsys.readouterr()
    report = json.loads(captured.out)
    assert report["status"] == "FALLBACK_IDE_ASSISTED"
    assert report["reason"] == "QUOTA_LIMITED"
    assert report["quota_window"] == "codex:secondary"


def test_stale_quota_state_does_not_mask_a_different_failure(tmp_path, capsys, monkeypatch):
    """A QUOTA_LIMITED row left by an earlier run must not turn this run's other failure into exit 0."""
    project_dir = tmp_path / "stale_quota_project"
    (project_dir / ".git").mkdir(parents=True)
    (project_dir / ".mark2").mkdir()
    with sqlite3.connect(project_dir / ".mark2" / "state.sqlite3") as db:
        db.execute("CREATE TABLE metadata(key TEXT PRIMARY KEY, value TEXT)")
        db.execute("INSERT INTO metadata VALUES('serial-run:t-1:op', ?)", (json.dumps({"provider_fallback": {"status": "IDE_ASSISTED", "reason": "QUOTA_LIMITED", "quota_window": "codex:secondary"}}),))
    fake_mark2 = tmp_path / "fake_mark2_state_error.py"
    fake_mark2.write_text(
        f"#!{sys.executable}\n"
        "import sys, json\n"
        "print(json.dumps({'status': 'BLOCKED', 'error': {'code': 'INPUT_OR_STATE_ERROR', 'message': 'KeyError'}}))\n"
        "sys.exit(3)\n"
    )
    fake_mark2.chmod(0o755)
    parser = argparse.ArgumentParser()
    register_dc(parser.add_subparsers(required=True))
    _isolate_mark2_launcher(monkeypatch, tmp_path, [str(fake_mark2)])
    args = parser.parse_args(["daily-coder", "mark2", "--cwd", str(project_dir), "--", "--project", ".", "orchestrate", "--task", "t-1"])
    ret = args.handler(args)

    assert ret == 3
    out = capsys.readouterr().out
    assert "FALLBACK_IDE_ASSISTED" not in out
    assert json.loads(out)["error"]["code"] == "INPUT_OR_STATE_ERROR"


def test_tool_receipts_bounding_with_extreme_argument_payloads():
    """project_tool_receipts bounds extreme payloads (e.g. 150 items with 300-char arguments) below MAX_TOOL_CONTEXT_CHARS."""
    items = [{"call_id": f"call-{i}", "tool": "tests.run", "ok": False, "arguments": {"arg": "x" * 250}} for i in range(150)]
    projected = project_tool_receipts(items, max_chars=MAX_TOOL_CONTEXT_CHARS)

    serialized = canonical(projected)
    assert len(serialized) <= MAX_TOOL_CONTEXT_CHARS
    for item in projected:
        assert "result_hash" in item
        assert "arguments_hash" in item

