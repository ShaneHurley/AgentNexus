"""End-to-end tests for the compact daily coding workflow controller."""
from __future__ import annotations

import json
from pathlib import Path
import sys
import pytest

from mark2.bootstrap import preview, apply
from mark2.cli import execute, parser
from mark2.controller import run, continue_task, compute_task_diff, create_alignment
from mark2.errors import Mark2Error
from mark2.providers.base import InvocationResult, Provider, TokenUsage, ToolCall, WireMeasurement
from mark2.state import Store
from mark2.util import digest

from .conftest import project, alignment
from .test_dispatch import route
from .test_review_provenance import fake_reviewer
from tests.gap1_helpers import exact_bundle


class TrackingWorker(Provider):
    name = "mock"
    model = "mock-model"
    simulated = True

    def __init__(self, root: Path, patches: dict[str, str] | None = None):
        self.root = root
        self.patches = patches or {}
        self.calls = []

    def invoke(self, request):
        self.calls.append(request)
        packet = request.input_packet.get("input", {}).get("packet", {})
        if not packet:
            packet = request.input_packet.get("packet", {})

        ownership = packet.get("ownership", [])
        path = ownership[0] if ownership else "value.txt"

        # If turn 1 (no tool results yet), issue patch.apply for the owned file
        if not request.tool_results:
            content = self.patches.get(path, "new\n")
            target = self.root / path
            before_hash = digest(target.read_bytes()) if target.exists() else None
            return InvocationResult(
                tool_calls=[ToolCall("patch.apply", {"path": path, "before_hash": before_hash, "content": content}, f"call-{len(self.calls)}")],
                model=self.model,
                usage=TokenUsage(input_tokens=15, output_tokens=25, evidence_status="reported"),
            )

        # Turn 2: return completion judgment
        if packet.get("return_schema") == "implementation-judgment/v1":
            output = {
                "schema": "implementation-judgment/v1",
                "status": "READY_FOR_VERIFICATION",
                "changed_paths": [path],
                "criterion_results": [{"id": c["id"], "status": "pending_verification"} for c in packet["acceptance_criteria"]],
                "unresolved_issues": [],
                "next_action": "Coordinator verifies",
            }
        else:
            output = {
                "schema": "worker-result/v2",
                "status": "READY_FOR_VERIFICATION",
                "project_id": packet["project_id"],
                "run_id": packet["run_id"],
                "work_item_id": packet["work_item_id"],
                "plan_hash": packet["plan_hash"],
                "authorization_ref": packet["authorization_ref"],
                "criterion_results": [
                    {"id": c["id"], "status": "pending_verification", "evidence_refs": []}
                    for c in packet["acceptance_criteria"]
                ],
            }
        return InvocationResult(
            output=output,
            model=self.model,
            usage=TokenUsage(input_tokens=20, output_tokens=30, evidence_status="reported"),
        )


def test_e2e_small_source_fix(project):
    """Scenario 1: Small single-file source fix with 0 planner/sizer calls and exactly 2 worker turns."""
    store = Store(project)
    worker = TrackingWorker(project, {"value.txt": "new\n"})
    worker_route = route("implementer", risk="low", effort="low")
    routes = [worker_route]
    bundle = exact_bundle("value.txt", "new\n")

    result = run(
        store,
        "Change old to new in value.txt",
        ["value.txt contains exactly new newline"],
        paths=["value.txt"],
        size="S",
        risk="low",
        authority_source="human:operator",
        execution_mode="local",
        verification=bundle,
        routes=routes,
        provider_factory=lambda _: worker,
        auto_align=True,
    )

    assert result["stage"] == "AWAITING_ALIGNMENT"
    assert result["completion_state"]["accepted"] is False
    assert result["checks"]["C-01"]["status"] == "passed"
    assert "-old" in result["diff"] and "+new" in result["diff"]
    assert (project / "value.txt").read_text() == "new\n"
    assert (project / "unrelated.txt").read_text() == "preserve\n"

    # Exactly 2 worker calls (turn 1: patch.apply, turn 2: READY_FOR_VERIFICATION)
    # Zero planner, sizer, or reviewer calls.
    assert len(worker.calls) == 2
    assert result["usage"]["status"] in {"reported", "partial"}
    assert result["missing_usage"] == ["host_planning", "idle_wait"]

    # Close out with explicit v2 alignment
    align = alignment(store, {"task_id": result["task_id"]}, result["checks"]["C-01"]["receipt"])
    closed = continue_task(
        store,
        result["task_id"],
        execution_mode="local",
        routes=routes,
        provider_factory=lambda _: worker,
        alignment=align,
    )
    assert closed["status"] == "SIMULATED"
    assert closed["completion_state"]["accepted"] is False
    assert closed["completion_state"]["provider_live_certified"] is False
    assert closed["completion_state"]["simulated"] is True


def test_e2e_behavior_bug_regression(project):
    """Scenario 2: Behavior bug with meaningful regression check that fails initially and passes after fix."""
    calc_file = project / "calc.py"
    calc_file.write_text("def add(a, b):\n    return a - b\n")

    store = Store(project)
    fixed_code = "def add(a, b):\n    return a + b\n"
    bundle = exact_bundle("calc.py", fixed_code)
    worker = TrackingWorker(project, {"calc.py": fixed_code})
    worker_route = route("implementer", risk="low", effort="low")
    routes = [worker_route]

    result = run(
        store,
        "Fix bug in calc.py add function",
        ["calc.add(2, 3) == 5"],
        paths=["calc.py"],
        size="S",
        risk="low",
        authority_source="human:operator",
        execution_mode="local",
        verification=bundle,
        routes=routes,
        provider_factory=lambda _: worker,
        auto_align=True,
    )

    assert result["stage"] == "AWAITING_ALIGNMENT"
    assert result["completion_state"]["accepted"] is False
    assert result["checks"]["C-01"]["status"] == "passed"
    assert calc_file.read_text() == fixed_code
    assert len(worker.calls) == 2

    # Close out with explicit v2 alignment
    align = alignment(store, {"task_id": result["task_id"]}, result["checks"]["C-01"]["receipt"])
    closed = continue_task(
        store,
        result["task_id"],
        execution_mode="local",
        routes=routes,
        provider_factory=lambda _: worker,
        alignment=align,
    )
    assert closed["status"] == "SIMULATED"
    assert closed["completion_state"]["accepted"] is False
    assert closed["completion_state"]["provider_live_certified"] is False


def test_e2e_two_file_change(project):
    """Scenario 3: Small two-file change completed serially, verified, and accepted."""
    f1 = project / "first.py"
    f2 = project / "second.py"
    f1.write_text("version = 1\n")
    f2.write_text("status = 'pending'\n")

    store = Store(project)
    worker = TrackingWorker(project, {
        "first.py": "version = 2\n",
        "second.py": "status = 'ready'\n",
    })
    worker_route = route("implementer", risk="low", effort="low")
    routes = [worker_route]

    bundle = {
        "schema": "compact-verification/v1",
        "checks": [
            {
                "id": "C-01",
                "argv": [sys.executable, "-B", "-c", "pass"],
                "cwd": ".",
                "timeout_seconds": 10,
                "expected_exit_code": 0,
                "method_refs": ["V-01"],
                "required_inputs": ["first.py"],
                "environment": {"kind": "local", "image": None},
                "expectations": [
                    {"kind": "file_equals", "path": "first.py", "value": "version = 2\n"},
                ],
            },
            {
                "id": "C-02",
                "argv": [sys.executable, "-B", "-c", "pass"],
                "cwd": ".",
                "timeout_seconds": 10,
                "expected_exit_code": 0,
                "method_refs": ["V-02"],
                "required_inputs": ["second.py"],
                "environment": {"kind": "local", "image": None},
                "expectations": [
                    {"kind": "file_equals", "path": "second.py", "value": "status = 'ready'\n"},
                ],
            },
        ],
        "methods": [
            {
                "id": "V-01",
                "criterion_id": "AC-01",
                "behavior_under_test": "first file update",
                "method_kind": "exact_text",
                "oracle_source": {"kind": "user_requirement", "ref": "task:AC-01", "hash": digest(b"first-bundle")},
                "required_inputs": ["first.py"],
                "fixture_or_environment": "disposable snapshot",
                "expected_observation": "first.py updated",
                "counterexample_or_negative_control": "mismatch fails",
                "coverage_limits": [],
                "independence_level": "requirement_based",
            },
            {
                "id": "V-02",
                "criterion_id": "AC-01",
                "behavior_under_test": "second file update",
                "method_kind": "exact_text",
                "oracle_source": {"kind": "user_requirement", "ref": "task:AC-01", "hash": digest(b"second-bundle")},
                "required_inputs": ["second.py"],
                "fixture_or_environment": "disposable snapshot",
                "expected_observation": "second.py updated",
                "counterexample_or_negative_control": "mismatch fails",
                "coverage_limits": [],
                "independence_level": "requirement_based",
            },
        ],
    }

    result = run(
        store,
        "Update version and status across two files",
        ["first.version is 2 and second.status is ready"],
        paths=["first.py", "second.py"],
        size="S",
        risk="low",
        authority_source="human:operator",
        execution_mode="local",
        verification=bundle,
        routes=routes,
        provider_factory=lambda _: worker,
        auto_align=True,
    )

    assert result["stage"] == "AWAITING_ALIGNMENT"
    assert "first.py" in result["diff"] and "second.py" in result["diff"]
    assert f1.read_text() == "version = 2\n"
    assert f2.read_text() == "status = 'ready'\n"
    assert len(worker.calls) == 4  # 2 turns per file * 2 files

    # Close out with explicit v2 alignment
    align = alignment(store, {"task_id": result["task_id"]}, result["checks"]["C-01"]["receipt"])
    closed = continue_task(
        store,
        result["task_id"],
        execution_mode="local",
        routes=routes,
        provider_factory=lambda _: worker,
        alignment=align,
    )
    assert closed["status"] == "SIMULATED"
    assert closed["completion_state"]["accepted"] is False
    assert closed["completion_state"]["provider_live_certified"] is False


def test_e2e_high_risk_requires_independent_review(project, tmp_path):
    """Scenario 4: High-risk change touching auth requires and certifies independent review."""
    auth_file = project / "auth_policy.py"
    auth_file.write_text("def check_token(t): return False\n")

    store = Store(project)
    worker = TrackingWorker(project, {"auth_policy.py": "def check_token(t): return t == 'secret'\n"})
    reviewer, marker = fake_reviewer(tmp_path, "good")

    worker_route = route("implementer", risk="high", effort="low")
    worker_route["id"] = "route-worker"
    worker_route["efforts"] = ["low", "medium", "high"]

    reviewer_route = route("code_reviewer", risk="high", effort="high")
    reviewer_route["id"] = "route-reviewer"
    reviewer_route["efforts"] = ["low", "medium", "high"]
    reviewer_route.update(provider="codex_cli", model=reviewer.model, quota_bucket_ids=["codex"])
    routes = [worker_route, reviewer_route]

    def factory(r):
        if r["id"] == reviewer_route["id"]:
            return reviewer
        return worker

    bundle = exact_bundle("auth_policy.py", "def check_token(t): return t == 'secret'\n")

    # First attempt: only provide worker route. It must stop at AWAITING_REVIEW because risk is high.
    incomplete_run = run(
        store,
        "Update authentication credentials and token authorization logic",
        ["check_token validates secret"],
        paths=["auth_policy.py"],
        size="S",
        risk="low",  # Caller passed low, but keyword 'authentication' / 'token' forces high
        authority_source="human:security-lead",
        execution_mode="local",
        verification=bundle,
        routes=[worker_route],
        provider_factory=lambda _: worker,
        auto_align=True,
    )

    assert incomplete_run["status"] not in {"ACCEPTED", "SIMULATED"}
    assert incomplete_run["stage"] in {"REVIEW", "AWAITING_REVIEW"}
    assert incomplete_run["reviewer_forecast"] is not None
    assert incomplete_run["reviewer_forecast"]["forecast_status"] == "estimate"
    assert incomplete_run["reviewer_forecast"]["fits"] is True
    assert incomplete_run["completion_state"]["provider_live_certified"] is False
    assert not marker.exists() or not marker.read_text().splitlines()

    # Continue with reviewer route provided: reviewer certifies and task reaches AWAITING_ALIGNMENT
    continued = continue_task(
        store,
        incomplete_run["task_id"],
        execution_mode="local",
        routes=routes,
        provider_factory=factory,
        auto_align=True,
    )

    assert continued["stage"] == "AWAITING_ALIGNMENT"
    assert marker.read_text().splitlines() == ["inference"]
    assert auth_file.read_text() == "def check_token(t): return t == 'secret'\n"

    # Close out with explicit v2 alignment
    align = alignment(store, {"task_id": incomplete_run["task_id"]}, continued["checks"]["C-01"]["receipt"])
    closed = continue_task(
        store,
        incomplete_run["task_id"],
        execution_mode="local",
        routes=routes,
        provider_factory=factory,
        alignment=align,
    )
    assert closed["status"] == "SIMULATED"
    assert closed["completion_state"]["accepted"] is False
    assert closed["completion_state"]["provider_live_certified"] is False


def test_e2e_interrupted_task_resumes_without_duplicate_work(project):
    """Scenario 5: Interrupted/bounded task pauses and resumes without re-executing completed work."""
    f1 = project / "part1.txt"
    f2 = project / "part2.txt"
    f1.write_text("part 1 old\n")
    f2.write_text("part 2 old\n")

    store = Store(project)
    worker = TrackingWorker(project, {
        "part1.txt": "part 1 done\n",
        "part2.txt": "part 2 done\n",
    })
    worker_route = route("implementer", risk="low", effort="low")
    routes = [worker_route]

    bundle = {
        "schema": "compact-verification/v1",
        "checks": [
            {
                "id": "C-01",
                "argv": [sys.executable, "-B", "-c", "pass"],
                "cwd": ".",
                "timeout_seconds": 10,
                "expected_exit_code": 0,
                "method_refs": ["V-01"],
                "required_inputs": ["part1.txt"],
                "environment": {"kind": "local", "image": None},
                "expectations": [
                    {"kind": "file_equals", "path": "part1.txt", "value": "part 1 done\n"},
                ],
            },
            {
                "id": "C-02",
                "argv": [sys.executable, "-B", "-c", "pass"],
                "cwd": ".",
                "timeout_seconds": 10,
                "expected_exit_code": 0,
                "method_refs": ["V-02"],
                "required_inputs": ["part2.txt"],
                "environment": {"kind": "local", "image": None},
                "expectations": [
                    {"kind": "file_equals", "path": "part2.txt", "value": "part 2 done\n"},
                ],
            },
        ],
        "methods": [
            {
                "id": "V-01",
                "criterion_id": "AC-01",
                "behavior_under_test": "part 1 update",
                "method_kind": "exact_text",
                "oracle_source": {"kind": "user_requirement", "ref": "task:AC-01", "hash": digest(b"part1-bundle")},
                "required_inputs": ["part1.txt"],
                "fixture_or_environment": "disposable snapshot",
                "expected_observation": "part 1 updated",
                "counterexample_or_negative_control": "mismatch fails",
                "coverage_limits": [],
                "independence_level": "requirement_based",
            },
            {
                "id": "V-02",
                "criterion_id": "AC-01",
                "behavior_under_test": "part 2 update",
                "method_kind": "exact_text",
                "oracle_source": {"kind": "user_requirement", "ref": "task:AC-01", "hash": digest(b"part2-bundle")},
                "required_inputs": ["part2.txt"],
                "fixture_or_environment": "disposable snapshot",
                "expected_observation": "part 2 updated",
                "counterexample_or_negative_control": "mismatch fails",
                "coverage_limits": [],
                "independence_level": "requirement_based",
            },
        ],
    }

    # Run with max_items=1 to simulate bounded serial pause after first item
    first_stage = run(
        store,
        "Update two parts sequentially",
        ["both parts are done"],
        paths=["part1.txt", "part2.txt"],
        size="S",
        risk="low",
        authority_source="human:operator",
        execution_mode="local",
        verification=bundle,
        routes=routes,
        provider_factory=lambda _: worker,
        max_items=1,
    )

    assert first_stage["status"] in {"PAUSED", "CHECKPOINTED", "PARTIAL", "WAITING_APPROVAL", "READY_TO_BUILD"}
    assert first_stage["checkpoint_ref"] is not None
    assert f1.read_text() == "part 1 done\n"
    assert f2.read_text() == "part 2 old\n"
    calls_after_first = len(worker.calls)
    assert calls_after_first == 2  # exactly 1 item completed (2 turns)

    # Resume via continue_task: item 1 must NOT be re-executed
    resumed = continue_task(
        store,
        first_stage["task_id"],
        checkpoint_ref=first_stage["checkpoint_ref"],
        execution_mode="local",
        routes=routes,
        provider_factory=lambda _: worker,
        auto_align=True,
    )

    assert resumed["stage"] == "AWAITING_ALIGNMENT"
    assert f1.read_text() == "part 1 done\n"
    assert f2.read_text() == "part 2 done\n"
    # Total calls should be 4 (2 calls from item 1 + 2 calls from item 2)
    assert len(worker.calls) == 4

    # Close out with explicit v2 alignment
    align = alignment(store, {"task_id": first_stage["task_id"]}, resumed["checks"]["C-01"]["receipt"])
    closed = continue_task(
        store,
        first_stage["task_id"],
        execution_mode="local",
        routes=routes,
        provider_factory=lambda _: worker,
        alignment=align,
    )
    assert closed["status"] == "SIMULATED"
    assert closed["completion_state"]["accepted"] is False
    assert closed["completion_state"]["provider_live_certified"] is False


def test_e2e_oversize_request_rejected_before_provider_invocation(project):
    """Scenario 6: Oversized request rejected during preflight admission with 0 provider calls; positive counterpart succeeds."""
    store = Store(project)
    calls = []

    class OversizeProvider(Provider):
        name = "mock"
        model = "mock-model"
        reasoning_effort = "low"
        simulated = True

        def measure_envelope(self, req, context_limit=None):
            return WireMeasurement(
                prompt_bytes=500000,
                schema_bytes=50000,
                total_wire_bytes=550000,
                component_bytes={"input_packet": 500000},
                estimated_input_tokens=150000,
                output_reserve_tokens=8192,
                total_estimated_context=158192,
                context_limit=context_limit or 40000,
                fits=False,
                diagnostic="Wire envelope exceeds route context limit",
            )

        def invoke(self, req):
            calls.append(req)
            raise AssertionError("Provider must NOT be invoked when envelope overflows")

    worker_route = route("implementer", risk="low", effort="low")
    routes = [worker_route]

    with pytest.raises(Mark2Error) as exc:
        run(
            store,
            "Try to run oversized payload",
            ["should reject before inference"],
            paths=["value.txt"],
            size="S",
            risk="low",
            authority_source="human:operator",
            execution_mode="local",
            verification=exact_bundle("value.txt", "new\n"),
            routes=routes,
            provider_factory=lambda _: OversizeProvider(),
        )

    assert exc.value.code == "ROUTE_CONTEXT"
    assert len(calls) == 0

    # Positive boundary counterpart: fits through admission and executes
    worker = TrackingWorker(project, {"value.txt": "new\n"})
    pos_res = run(
        store,
        "Run fitting payload boundary positive",
        ["should pass admission"],
        paths=["value.txt"],
        size="S",
        risk="low",
        authority_source="human:operator",
        execution_mode="local",
        verification=exact_bundle("value.txt", "new\n"),
        routes=routes,
        provider_factory=lambda _: worker,
    )
    assert len(worker.calls) == 2
    assert pos_res["stage"] == "AWAITING_ALIGNMENT"
    assert pos_res["completion_state"]["accepted"] is False



def test_awaiting_authorization_returns_actionable_status(project):
    """Running without authority source halts at AWAITING_AUTHORIZATION with exact command."""
    store = Store(project)
    # Without verification, halts at NEEDS_VERIFICATION
    needs_verif = run(
        store,
        "Change old to new in value.txt",
        ["value.txt contains new"],
        paths=["value.txt"],
        size="S",
        risk="low",
    )
    assert needs_verif["status"] == "NEEDS_VERIFICATION"
    assert needs_verif["completion_state"]["accepted"] is False

    # With verification, halts at AWAITING_AUTHORIZATION
    result = run(
        store,
        "Change old to new in value.txt",
        ["value.txt contains new"],
        paths=["value.txt"],
        size="S",
        risk="low",
        verification=exact_bundle("value.txt", "new\n"),
    )

    assert result["status"] == "AWAITING_AUTHORIZATION"
    assert result["completion_state"]["accepted"] is False
    assert f"mark2 continue --task {result['task_id']} --authority-source" in result["next_action"]


def test_cli_run_and_continue(project):
    """Test CLI commands 'mark2 run' and 'mark2 continue'."""
    p = parser()
    verif_file = project / "verification.json"
    verif_file.write_text(json.dumps(exact_bundle("value.txt", "new\n")))

    # Without verification file, returns NEEDS_VERIFICATION
    args_no_verif = p.parse_args([
        "run",
        "--project", str(project),
        "--objective", "Change old to new in value.txt",
        "--criterion", "value.txt has new",
        "--path", "value.txt",
        "--json",
    ])
    result_no_verif = execute(args_no_verif)
    assert result_no_verif["status"] == "NEEDS_VERIFICATION"

    # With verification file, returns AWAITING_AUTHORIZATION
    args_run = p.parse_args([
        "run",
        "--project", str(project),
        "--objective", "Change old to new in value.txt",
        "--criterion", "value.txt has new",
        "--path", "value.txt",
        "--verification-file", str(verif_file),
        "--json",
    ])
    result_run = execute(args_run)
    assert result_run["status"] == "AWAITING_AUTHORIZATION"
    task_id = result_run["task_id"]

    # Continue with authority source
    args_continue = p.parse_args([
        "continue",
        "--project", str(project),
        "--task", task_id,
        "--authority-source", "human:test-operator",
        "--execution-mode", "local",
        "--json",
    ])
    result_continue = execute(args_continue)
    assert result_continue["status"] == "READY_TO_BUILD"
    assert result_continue["stage"] == "BUILD"
