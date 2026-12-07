"""Mark 3 Session 01 direct acceptance & verification enforcement tests."""
from __future__ import annotations

import copy
import hashlib
import json
import shutil
import subprocess
from pathlib import Path

import jsonschema
import pytest

from agent_core.contracts import ContractDenied
from agent_core.providers.base import InvocationResult, ToolCall
from daily_coder.acceptance import criterion_entries, evaluate, validate_plan_bindings
from daily_coder.orchestrator import Orchestrator
from daily_coder.providers.mock import MockProvider
from daily_coder.state_store import StateStore
from daily_coder.util import canonical_json, sha256_text

ECOSYSTEM_ROOT = Path(__file__).resolve().parents[1]


def _git(repo: Path, *args: str) -> str:
    cp = subprocess.run(
        ["git", "-c", "user.name=Nexus Test", "-c", "user.email=nexus@example.invalid", *args],
        cwd=repo,
        capture_output=True,
        text=True,
        check=True,
    )
    return cp.stdout.strip()


def _copy_package(root: Path) -> Path:
    package = root / "package"
    for folder in ("agents", "schemas", "skills", "config"):
        shutil.copytree(ECOSYSTEM_ROOT / folder, package / folder)
    return package


def _make_repo(root: Path, files: dict[str, str]) -> Path:
    repo = root / "workspace"
    repo.mkdir(parents=True, exist_ok=True)
    _git(repo, "init")
    for rel, content in files.items():
        target = repo / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
        _git(repo, "add", rel)
    _git(repo, "commit", "-m", "initial fixture")
    return repo


def _approve_and_resume(engine: Orchestrator, state: StateStore, run_id: str) -> dict:
    waiting = engine.run(run_id)
    assert waiting["status"] == "WAITING_HUMAN"
    assert waiting["plan_hash"]
    assert state.decide_approval(run_id, "plan", waiting["plan_hash"], "approved", "test-reviewer")
    return engine.run(run_id)


class ScriptedDirectProvider(MockProvider):
    """Offline scripted provider for Mark 3 direct acceptance tests."""

    def __init__(
        self,
        *,
        criteria: list[str],
        verification_commands: list,
        file_allowlist: list[str] | None = None,
        change_units: list[dict] | None = None,
        patch_spec: dict[str, str] | None = None,
        diagnostician_action: str = "stop",
    ):
        self.criteria = list(criteria)
        self.verification_commands = copy.deepcopy(verification_commands)
        self.file_allowlist = list(file_allowlist or [])
        self.change_units = copy.deepcopy(change_units or [])
        self.patch_spec = dict(patch_spec) if patch_spec else None
        self.diagnostician_action = diagnostician_action
        self.calls: list[tuple[str, int, str]] = []

    def invoke(self, request):
        self.calls.append((request.role, request.turn, request.idempotency_key))
        role = request.role

        if role == "master":
            return InvocationResult(
                output={
                    "intent": "Verify and satisfy calculator criteria",
                    "non_goals": ["Unrelated refactors"],
                    "invariants": ["Preserve existing repository behavior"],
                    "chosen_approach": "Run bound verification checks and edit only if required",
                    "rejected_alternatives": [],
                    "scope": list(self.file_allowlist),
                    "risk": "low",
                    "acceptance_criteria": list(self.criteria),
                    "unresolved_questions": [],
                },
                input_tokens=20,
                output_tokens=20,
                model=request.model,
            )

        if role == "planner":
            return InvocationResult(
                output={
                    "change_units": copy.deepcopy(self.change_units),
                    "file_allowlist": list(self.file_allowlist),
                    "verification_commands": copy.deepcopy(self.verification_commands),
                    "rollback": "git checkout -- .",
                    "unresolved_questions": [],
                },
                input_tokens=20,
                output_tokens=20,
                model=request.model,
            )

        if role == "plan_reviewer":
            return InvocationResult(
                output={
                    "verdict": "pass",
                    "findings": [],
                    "checked": ["Verification commands and scope checked"],
                },
                input_tokens=10,
                output_tokens=10,
                model=request.model,
            )

        if role == "implementer":
            if self.patch_spec is None:
                return InvocationResult(
                    output={
                        "changed_files": [],
                        "commands": [],
                        "observations": ["No edits made"],
                    },
                    input_tokens=10,
                    output_tokens=10,
                    model=request.model,
                )
            if request.turn == 0:
                return InvocationResult(
                    output=None,
                    tool_calls=[
                        ToolCall("filesystem.read", {"path": self.patch_spec["path"]}, "read-target"),
                    ],
                    input_tokens=10,
                    output_tokens=10,
                    model=request.model,
                )
            if request.turn == 1:
                read_res = request.tool_results[-1]["result"]
                return InvocationResult(
                    output=None,
                    tool_calls=[
                        ToolCall(
                            "patch.apply",
                            {
                                "path": self.patch_spec["path"],
                                "find": self.patch_spec["find"],
                                "replace": self.patch_spec["replace"],
                                "expected_sha256": read_res["sha256"],
                            },
                            "patch-target",
                        )
                    ],
                    input_tokens=10,
                    output_tokens=10,
                    model=request.model,
                )
            return InvocationResult(
                output={
                    "changed_files": [self.patch_spec["path"]],
                    "commands": [],
                    "observations": ["Applied targeted fix"],
                },
                input_tokens=10,
                output_tokens=10,
                model=request.model,
            )

        if role == "test_executor":
            job_ev = request.input_packet.get("job_evidence") or {}
            cmds = job_ev.get("commands") or []
            passed = all(
                isinstance(c, dict)
                and c.get("returncode") == 0
                and not c.get("timeout", False)
                and not c.get("cancelled", False)
                for c in cmds
            )
            return InvocationResult(
                output={
                    "verdict": "pass" if passed else "fail",
                    "commands": [
                        {"argv": c["argv"], "returncode": c["returncode"] if c.get("returncode") is not None else 1}
                        for c in cmds
                    ],
                    "evidence": ["Observed isolated worker command results"],
                    "limitations": [],
                },
                input_tokens=10,
                output_tokens=10,
                model=request.model,
            )

        if role == "code_reviewer":
            return InvocationResult(
                output={
                    "verdict": "pass",
                    "findings": [],
                    "reviewed_diff_first": True,
                    "limitations": [],
                },
                input_tokens=10,
                output_tokens=10,
                model=request.model,
            )

        if role == "alignment_checker":
            return InvocationResult(
                output={
                    "verdict": "pass",
                    "checks": {
                        "intent_to_decision": True,
                        "decision_to_plan": True,
                        "plan_to_diff": True,
                        "diff_to_tests": True,
                        "diff_to_docs": True,
                    },
                    "findings": [],
                },
                input_tokens=10,
                output_tokens=10,
                model=request.model,
            )

        if role == "failure_diagnostician":
            return InvocationResult(
                output={
                    "failure_class": "test",
                    "first_failing_signal": "Verification command failed in TEST_EXECUTE",
                    "evidence": [
                        {
                            "claim": "Isolated test command exited non-zero",
                            "locator": "phase:TEST_EXECUTE",
                            "label": "VERIFIED",
                        }
                    ],
                    "recommended_action": self.diagnostician_action,
                    "rationale": "Stop run when verification fails",
                },
                input_tokens=10,
                output_tokens=10,
                model=request.model,
            )

        return super().invoke(request)


# ---------------------------------------------------------------------------
# End-to-end Orchestrator(live=True) scenarios (R3.1 - R3.6)
# ---------------------------------------------------------------------------


def test_live_noop_passing_c1_missing_c2_fails_at_acceptance(tmp_path):
    package = _copy_package(tmp_path)
    repo = _make_repo(
        tmp_path,
        {
            "calc.py": (
                "def add(a, b):\n"
                "    return a + b\n\n"
                "def sub(a, b):\n"
                "    return a + b\n"
            )
        },
    )
    state = StateStore(tmp_path / "state.sqlite")
    provider = ScriptedDirectProvider(
        criteria=["add(2, 3) returns 5", "sub(5, 2) returns 3"],
        verification_commands=[
            {"argv": ["python3", "-c", "import calc; assert calc.add(2, 3) == 5"], "criteria": ["C1"]},
        ],
    )
    engine = Orchestrator(package, state, provider, live=True)
    run_id = engine.create("Fix single-line math helper behavior", repo)

    result = _approve_and_resume(engine, state, run_id)
    assert result["status"] == "FAILED"
    assert result["phase"] != "COMPLETE"

    acceptance = engine.artifacts.load(run_id, "acceptance")
    assert acceptance is not None
    assert acceptance["verdict"] == "fail"
    assert acceptance["already_satisfied"] is False
    assert acceptance["unchanged_candidate"] is True
    assert acceptance["checks"]["approved_commands_verified"] is True
    assert acceptance["checks"]["criteria_verified"] is False

    by_id = {c["id"]: c for c in acceptance["criteria"]}
    assert by_id["C1"]["status"] == "passed"
    assert by_id["C2"]["status"] == "unbound"
    assert any("C2" in failure for failure in acceptance["failures"])


def test_live_noop_empty_verification_commands_withholds_complete(tmp_path):
    package = _copy_package(tmp_path)
    repo = _make_repo(tmp_path, {"calc.py": "def add(a, b):\n    return a + b\n"})
    state = StateStore(tmp_path / "state.sqlite")
    provider = ScriptedDirectProvider(
        criteria=["add(2, 3) returns 5"],
        verification_commands=[],
    )
    engine = Orchestrator(package, state, provider, live=True)
    run_id = engine.create("Fix single-line math helper behavior", repo)

    result = _approve_and_resume(engine, state, run_id)
    assert result["status"] == "FAILED"
    assert result["phase"] != "COMPLETE"

    acceptance = engine.artifacts.load(run_id, "acceptance")
    assert acceptance is not None
    assert acceptance["verdict"] == "fail"
    assert acceptance["already_satisfied"] is False
    assert acceptance["unchanged_candidate"] is True
    assert acceptance["checks"]["approved_verification_present"] is False
    assert acceptance["checks"]["criteria_verified"] is False
    assert acceptance["criteria"][0]["status"] == "missing"
    assert any("C1" in failure for failure in acceptance["failures"])


def test_live_already_satisfied_unchanged_candidate_passes(tmp_path):
    package = _copy_package(tmp_path)
    repo = _make_repo(
        tmp_path,
        {
            "calc.py": (
                "def add(a, b):\n"
                "    return a + b\n\n"
                "def sub(a, b):\n"
                "    return a - b\n"
            )
        },
    )
    state = StateStore(tmp_path / "state.sqlite")
    provider = ScriptedDirectProvider(
        criteria=["add(2, 3) returns 5", "sub(5, 2) returns 3"],
        verification_commands=[
            {"argv": ["python3", "-c", "import calc; assert calc.add(2, 3) == 5"], "criteria": ["C1"]},
            {"argv": ["python3", "-c", "import calc; assert calc.sub(5, 2) == 3"], "criteria": ["C2"]},
        ],
    )
    engine = Orchestrator(package, state, provider, live=True)
    run_id = engine.create("Fix single-line math helper behavior", repo)

    result = _approve_and_resume(engine, state, run_id)
    assert result["status"] == "COMPLETE", engine.artifacts.load(run_id, "acceptance")
    assert result["phase"] == "COMPLETE"

    acceptance = engine.artifacts.load(run_id, "acceptance")
    assert acceptance["verdict"] == "pass"
    assert acceptance["unchanged_candidate"] is True
    assert acceptance["already_satisfied"] is True
    assert acceptance["candidate_digest"]
    assert acceptance["inventory_hash"]
    assert acceptance["workspace_snapshot_sha256"]
    assert len(acceptance["commands"]) == 2
    assert all(cmd["status"] == "passed" for cmd in acceptance["commands"])
    assert len(acceptance["observations"]) == 2
    assert all(obs["valid"] is True and obs["status"] == "valid" for obs in acceptance["observations"])
    assert [c["id"] for c in acceptance["criteria"]] == ["C1", "C2"]
    assert all(c["status"] == "passed" and c["operation_ids"] for c in acceptance["criteria"])


def test_live_positive_fix_clears_already_satisfied_and_completes(tmp_path):
    package = _copy_package(tmp_path)
    repo = _make_repo(
        tmp_path,
        {
            "calc.py": (
                "def add(a, b):\n"
                "    return a + b\n\n"
                "def sub(a, b):\n"
                "    return a + b  # bug\n"
            )
        },
    )
    state = StateStore(tmp_path / "state.sqlite")
    provider = ScriptedDirectProvider(
        criteria=["add(2, 3) returns 5", "sub(5, 2) returns 3"],
        file_allowlist=["calc.py"],
        change_units=[
            {
                "id": "fix-sub",
                "file": "calc.py",
                "operation": "modify",
                "summary": "Subtract b from a in sub",
                "verification": "python3 -c 'import calc; assert calc.sub(5, 2) == 3'",
            }
        ],
        verification_commands=[
            {"argv": ["python3", "-c", "import calc; assert calc.add(2, 3) == 5"], "criteria": ["C1"]},
            {"argv": ["python3", "-c", "import calc; assert calc.sub(5, 2) == 3"], "criteria": ["C2"]},
        ],
        patch_spec={
            "path": "calc.py",
            "find": "return a + b  # bug",
            "replace": "return a - b",
        },
    )
    engine = Orchestrator(package, state, provider, live=True)
    run_id = engine.create("Fix single-line math helper behavior", repo)

    result = _approve_and_resume(engine, state, run_id)
    assert result["status"] == "COMPLETE", engine.artifacts.load(run_id, "acceptance")
    assert result["phase"] == "COMPLETE"
    assert "return a - b" in (repo / "calc.py").read_text(encoding="utf-8")

    acceptance = engine.artifacts.load(run_id, "acceptance")
    assert acceptance["verdict"] == "pass"
    assert acceptance["unchanged_candidate"] is False
    assert acceptance["already_satisfied"] is False
    assert acceptance["checks"]["writes_match_snapshot"] is True
    assert all(c["status"] == "passed" for c in acceptance["criteria"])


def test_live_early_check_failure_stops_before_acceptance(tmp_path):
    package = _copy_package(tmp_path)
    repo = _make_repo(
        tmp_path,
        {
            "calc.py": (
                "def add(a, b):\n"
                "    return a + b\n\n"
                "def sub(a, b):\n"
                "    return a + b\n"
            )
        },
    )
    state = StateStore(tmp_path / "state.sqlite")
    provider = ScriptedDirectProvider(
        criteria=["add(2, 3) returns 5", "sub(5, 2) returns 3"],
        verification_commands=[
            {"argv": ["python3", "-c", "import calc; assert calc.add(2, 3) == 5"], "criteria": ["C1"]},
            {"argv": ["python3", "-c", "import calc; assert calc.sub(5, 2) == 3"], "criteria": ["C2"]},
        ],
    )
    engine = Orchestrator(package, state, provider, live=True)
    run_id = engine.create("Fix single-line math helper behavior", repo)

    result = _approve_and_resume(engine, state, run_id)
    assert result["status"] == "FAILED"
    assert result["phase"] != "COMPLETE"
    assert result["phase"] != "ACCEPTANCE"
    assert engine.artifacts.load(run_id, "acceptance") is None

    events = state.events(run_id)
    assert not any(ev["new_phase"] in {"ACCEPTANCE", "COMPLETE"} for ev in events)
    failed_events = [ev for ev in events if ev["new_phase"] == "FAILED"]
    assert failed_events
    failed_payload = json.loads(failed_events[-1]["payload"])
    assert failed_payload["detail"]["phase"] == "TEST_EXECUTE"
    assert failed_payload["reason"] == "noop_check_failed"


def test_live_identical_argv_commands_execute_distinctly_without_sharing(tmp_path):
    package = _copy_package(tmp_path)
    repo = _make_repo(tmp_path, {"calc.py": "def add(a, b):\n    return a + b\n"})
    state = StateStore(tmp_path / "state.sqlite")
    shared_argv = ["python3", "-c", "import calc; assert calc.add(2, 3) == 5"]
    provider = ScriptedDirectProvider(
        criteria=["Criterion one", "Criterion two"],
        verification_commands=[
            {"argv": list(shared_argv), "criteria": ["C1"]},
            {"argv": list(shared_argv), "criteria": ["C2"]},
        ],
    )
    engine = Orchestrator(package, state, provider, live=True)
    run_id = engine.create("Fix single-line math helper behavior", repo)

    result = _approve_and_resume(engine, state, run_id)
    assert result["status"] == "COMPLETE", engine.artifacts.load(run_id, "acceptance")

    test_ops = [
        op for op in state.completed_tool_operations(run_id) if op["tool"] == "tests.run"
    ]
    assert len(test_ops) == 2
    assert len({op["operation_id"] for op in test_ops}) == 2

    acceptance = engine.artifacts.load(run_id, "acceptance")
    assert len(acceptance["commands"]) == 2
    op_ids = [cmd["operation_id"] for cmd in acceptance["commands"]]
    assert op_ids[0] and op_ids[1] and op_ids[0] != op_ids[1]
    assert acceptance["criteria"][0]["operation_ids"] != acceptance["criteria"][1]["operation_ids"]


# ---------------------------------------------------------------------------
# Direct acceptance.evaluate & validation tests (R3.6 - R3.7)
# ---------------------------------------------------------------------------


def _eval_fixture(*, changed: bool = False):
    content = "def ok():\n    return 1\n"
    digest = hashlib.sha256(content.encode("utf-8")).hexdigest()
    snapshot = {"sha256": "snap-1", "files": {"calc.py": {"sha256": digest, "executable": False}}}
    inventory = {"calc.py": {"sha256": digest, "executable": False}}
    inv_hash = hashlib.sha256(
        json.dumps(inventory, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()

    plan = {
        "file_allowlist": ["calc.py"],
        "unresolved_questions": [],
        "verification_commands": [
            {"argv": ["python3", "-c", "import calc; assert calc.ok() == 1"], "criteria": ["C1"]},
            {"argv": ["python3", "-c", "import calc; assert calc.ok() > 0"], "criteria": ["C2"]},
        ],
    }
    plan_hash = sha256_text(canonical_json(plan))
    run = {"run_id": "run-1", "plan_hash": plan_hash, "repo": "/repo", "revision": "rev-1"}
    packet = {
        "decide": {"acceptance_criteria": ["ok returns 1", "ok is positive"]},
        "plan": plan,
        "plan_review": {"verdict": "pass"},
        "implement": {"changed_files": ["calc.py"] if changed else []},
        "test_execute": {
            "verdict": "pass",
            "commands": [
                {"argv": plan["verification_commands"][0]["argv"], "returncode": 0},
                {"argv": plan["verification_commands"][1]["argv"], "returncode": 0},
            ],
        },
        "code_review": {"verdict": "pass"},
        "alignment": {"verdict": "pass"},
    }
    writes = (
        [
            {
                "run_id": "run-1",
                "plan_hash": plan_hash,
                "path": "/repo/calc.py",
                "created": 2,
                "updated": 2,
                "expected_output_hash": digest,
            }
        ]
        if changed
        else []
    )
    evidence = {
        "baseline_available": True,
        "baseline_inventory_hash": inv_hash,
        "current_inventory": inventory,
        "inventory_hash": inv_hash,
        "changed_paths": ["calc.py"] if changed else [],
        "approval_decided": 1,
        "strict_criterion_binding": True,
        "worker_image": "sha256:" + "a" * 64,
        "workspace_snapshot": snapshot,
        "writes": writes,
        "expected_operation_ids": ["op-0", "op-1"],
    }
    receipts = [
        {
            "run_id": "run-1",
            "plan_hash": plan_hash,
            "operation_id": "op-0",
            "command_index": 0,
            "created": 5,
            "arguments": {"argv": plan["verification_commands"][0]["argv"]},
            "argv": plan["verification_commands"][0]["argv"],
            "decision": "allow",
            "returncode": 0,
            "timeout": False,
            "cancelled": False,
            "workspace_snapshot": snapshot,
            "worker_image": evidence["worker_image"],
        },
        {
            "run_id": "run-1",
            "plan_hash": plan_hash,
            "operation_id": "op-1",
            "command_index": 1,
            "created": 6,
            "arguments": {"argv": plan["verification_commands"][1]["argv"]},
            "argv": plan["verification_commands"][1]["argv"],
            "decision": "allow",
            "returncode": 0,
            "timeout": False,
            "cancelled": False,
            "workspace_snapshot": snapshot,
            "worker_image": evidence["worker_image"],
        },
    ]
    artifacts = [{"kind": k} for k in ("decide", "plan", "plan_review")]
    return run, packet, evidence, receipts, artifacts


def test_direct_identical_argv_cannot_share_one_receipt():
    run, packet, evidence, receipts, artifacts = _eval_fixture(changed=False)
    shared = ["python3", "-c", "import calc; assert calc.ok() == 1"]
    packet["plan"]["verification_commands"] = [
        {"argv": shared, "criteria": ["C1"]},
        {"argv": list(shared), "criteria": ["C2"]},
    ]
    plan_hash = sha256_text(canonical_json(packet["plan"]))
    run["plan_hash"] = plan_hash
    receipts[0]["plan_hash"] = plan_hash
    receipts[1]["plan_hash"] = plan_hash
    receipts[1]["argv"] = list(shared)
    receipts[1]["arguments"] = {"argv": list(shared)}

    # Even without expected_operation_ids/command_index, 1 receipt cannot satisfy 2 identical-argv entries.
    ev_no_idx = copy.deepcopy(evidence)
    ev_no_idx.pop("expected_operation_ids")
    r0_no_idx = copy.deepcopy(receipts[0])
    r0_no_idx.pop("command_index")
    res_one = evaluate(
        run=run,
        packet=packet,
        artifacts=artifacts,
        approvals_ok=True,
        live=True,
        config={},
        verification_results=[r0_no_idx],
        execution_evidence=ev_no_idx,
    )
    assert res_one["verdict"] == "fail"
    assert res_one["commands"][0]["status"] == "passed"
    assert res_one["commands"][1]["status"] == "missing"
    assert res_one["criteria"][0]["status"] == "passed"
    assert res_one["criteria"][1]["status"] == "missing"

    # With 1 passing (index 0) and 1 failing (index 1) receipt, the failing index and criterion fail.
    receipts[1]["returncode"] = 1
    res_fail_second = evaluate(
        run=run,
        packet=packet,
        artifacts=artifacts,
        approvals_ok=True,
        live=True,
        config={},
        verification_results=receipts,
        execution_evidence=evidence,
    )
    assert res_fail_second["verdict"] == "fail"
    assert res_fail_second["commands"][0]["status"] == "passed"
    assert res_fail_second["commands"][1]["status"] == "failed"
    assert res_fail_second["criteria"][0]["status"] == "passed"
    assert res_fail_second["criteria"][1]["status"] == "failed"


def test_direct_missing_receipt_and_generic_job_cannot_substitute():
    run, packet, evidence, receipts, artifacts = _eval_fixture(changed=False)
    res = evaluate(
        run=run,
        packet=packet,
        artifacts=artifacts,
        approvals_ok=True,
        live=True,
        config={},
        verification_results=[receipts[0]],
        job_results=[{"kind": "tests", "state": "succeeded", "exit_code": 0}],
        execution_evidence=evidence,
    )
    assert res["verdict"] == "fail"
    assert res["already_satisfied"] is False
    assert res["checks"]["approved_commands_verified"] is False
    assert res["checks"]["criteria_verified"] is False
    assert res["commands"][1]["status"] == "missing"
    assert res["criteria"][1]["status"] == "missing"


@pytest.mark.parametrize(
    "defect",
    ["created_before_write", "snapshot_sha", "snapshot_files", "plan_hash", "worker_image"],
)
def test_direct_stale_receipt_verdicts(defect):
    run, packet, evidence, receipts, artifacts = _eval_fixture(changed=True)
    bad = receipts[1]
    if defect == "created_before_write":
        bad["created"] = 1
    elif defect == "snapshot_sha":
        bad["workspace_snapshot"] = {**bad["workspace_snapshot"], "sha256": "stale-sha"}
    elif defect == "snapshot_files":
        bad["workspace_snapshot"] = {**bad["workspace_snapshot"], "files": {}}
    elif defect == "plan_hash":
        bad["plan_hash"] = "old-plan-hash"
    elif defect == "worker_image":
        bad["worker_image"] = "sha256:" + "b" * 64

    res = evaluate(
        run=run,
        packet=packet,
        artifacts=artifacts,
        approvals_ok=True,
        live=True,
        config={},
        verification_results=receipts,
        execution_evidence=evidence,
    )
    assert res["verdict"] == "fail"
    assert res["commands"][1]["status"] == "stale"
    assert res["criteria"][1]["status"] == "stale"
    assert res["observations"][1]["status"] == "stale"


@pytest.mark.parametrize("mode", ["cancelled", "timeout_flag", "returncode_none"])
def test_direct_cancelled_and_timed_out_receipts(mode):
    run, packet, evidence, receipts, artifacts = _eval_fixture(changed=False)
    if mode == "cancelled":
        receipts[1]["cancelled"] = True
        expected = "cancelled"
    elif mode == "timeout_flag":
        receipts[1]["timeout"] = True
        expected = "timed_out"
    else:
        receipts[1]["returncode"] = None
        expected = "timed_out"

    res = evaluate(
        run=run,
        packet=packet,
        artifacts=artifacts,
        approvals_ok=True,
        live=True,
        config={},
        verification_results=receipts,
        execution_evidence=evidence,
    )
    assert res["verdict"] == "fail"
    assert res["already_satisfied"] is False
    assert res["commands"][1]["status"] == expected
    assert res["criteria"][1]["status"] == expected


def test_direct_failed_detached_job_blocks_even_when_unchanged():
    run, packet, evidence, receipts, artifacts = _eval_fixture(changed=False)
    res = evaluate(
        run=run,
        packet=packet,
        artifacts=artifacts,
        approvals_ok=True,
        live=True,
        config={},
        verification_results=receipts,
        job_results=[{"kind": "tests", "state": "failed", "exit_code": 1}],
        execution_evidence=evidence,
    )
    assert res["verdict"] == "fail"
    assert res["already_satisfied"] is False
    assert res["checks"]["tests_recorded_results_pass"] is False


def test_direct_writes_match_snapshot_uses_latest_updated_created_regardless_of_order():
    run, packet, evidence, receipts, artifacts = _eval_fixture(changed=True)
    good_digest = evidence["workspace_snapshot"]["files"]["calc.py"]["sha256"]
    plan_hash = run["plan_hash"]

    old_bad = {
        "run_id": "run-1",
        "plan_hash": plan_hash,
        "path": "/repo/calc.py",
        "created": 1,
        "updated": 1,
        "expected_output_hash": "0" * 64,
    }
    new_good = {
        "run_id": "run-1",
        "plan_hash": plan_hash,
        "path": "./calc.py",
        "created": 2,
        "updated": 2,
        "expected_output_hash": good_digest,
    }
    for ordered_writes in ([old_bad, new_good], [new_good, old_bad]):
        ev = copy.deepcopy(evidence)
        ev["writes"] = ordered_writes
        res = evaluate(
            run=run,
            packet=packet,
            artifacts=artifacts,
            approvals_ok=True,
            live=True,
            config={},
            verification_results=receipts,
            execution_evidence=ev,
        )
        assert res["checks"]["writes_match_snapshot"] is True
        assert res["verdict"] == "pass"

    # Tie on updated=2 broken by created=3 vs created=2: latest is bad -> must fail regardless of order.
    older_good = {**new_good, "created": 2, "updated": 2}
    newer_bad = {**old_bad, "created": 3, "updated": 2}
    for ordered_writes in ([older_good, newer_bad], [newer_bad, older_good]):
        ev = copy.deepcopy(evidence)
        ev["writes"] = ordered_writes
        res = evaluate(
            run=run,
            packet=packet,
            artifacts=artifacts,
            approvals_ok=True,
            live=True,
            config={},
            verification_results=receipts,
            execution_evidence=ev,
        )
        assert res["checks"]["writes_match_snapshot"] is False
        assert res["verdict"] == "fail"


def test_direct_already_satisfied_false_when_baseline_missing_or_changed():
    run, packet, evidence, receipts, artifacts = _eval_fixture(changed=False)
    ev_no_base = copy.deepcopy(evidence)
    ev_no_base["baseline_available"] = False
    res_no_base = evaluate(
        run=run,
        packet=packet,
        artifacts=artifacts,
        approvals_ok=True,
        live=True,
        config={},
        verification_results=receipts,
        execution_evidence=ev_no_base,
    )
    assert res_no_base["verdict"] == "fail"
    assert res_no_base["already_satisfied"] is False
    assert res_no_base["unchanged_candidate"] is False

    run_c, packet_c, ev_c, receipts_c, artifacts_c = _eval_fixture(changed=True)
    res_changed = evaluate(
        run=run_c,
        packet=packet_c,
        artifacts=artifacts_c,
        approvals_ok=True,
        live=True,
        config={},
        verification_results=receipts_c,
        execution_evidence=ev_c,
    )
    assert res_changed["verdict"] == "pass"
    assert res_changed["unchanged_candidate"] is False
    assert res_changed["already_satisfied"] is False


def test_runtime_binding_validation_rejects_invalid_bindings_and_criteria():
    criteria, err = criterion_entries({"acceptance_criteria": ["First", "Second"]})
    assert err is None
    assert criteria == [{"id": "C1", "text": "First"}, {"id": "C2", "text": "Second"}]

    invalid_plans = [
        {"verification_commands": [{"argv": ["pytest"], "criteria": ["C99"]}]},
        {"verification_commands": [{"argv": ["pytest"], "criteria": []}]},
        {"verification_commands": [{"argv": ["pytest"], "criteria": ["C1", "C1"]}]},
        {"verification_commands": [{"argv": ["pytest"], "criteria": "C1"}]},
        {"verification_commands": [{"argv": ["pytest"], "criteria": ["C1"], "extra_key": True}]},
    ]
    for bad_plan in invalid_plans:
        ok, _, errors = validate_plan_bindings(bad_plan, criteria)
        assert ok is False, bad_plan
        assert errors

        run, packet, evidence, receipts, artifacts = _eval_fixture(changed=False)
        packet["plan"] = {**packet["plan"], **bad_plan}
        run["plan_hash"] = sha256_text(canonical_json(packet["plan"]))
        res = evaluate(
            run=run,
            packet=packet,
            artifacts=artifacts,
            approvals_ok=True,
            live=True,
            config={},
            verification_results=receipts,
            execution_evidence=evidence,
        )
        assert res["verdict"] == "fail"
        assert res["checks"]["verification_bindings_valid"] is False

    for bad_decide in (
        {},
        {"acceptance_criteria": []},
        {"acceptance_criteria": "C1"},
        {"acceptance_criteria": ["  "]},
    ):
        entries, c_err = criterion_entries(bad_decide)
        assert entries == [] and c_err is not None
        run, packet, evidence, receipts, artifacts = _eval_fixture(changed=False)
        packet["decide"] = bad_decide
        res = evaluate(
            run=run,
            packet=packet,
            artifacts=artifacts,
            approvals_ok=True,
            live=True,
            config={},
            verification_results=receipts,
            execution_evidence=evidence,
        )
        assert res["verdict"] == "fail"
        assert res["checks"]["decision_has_criteria"] is False


# ---------------------------------------------------------------------------
# Schema-change resume guard, jsonschema validation, and legacy compatibility
# ---------------------------------------------------------------------------


def test_schema_change_resume_guard_raises_contract_denied(tmp_path):
    package = _copy_package(tmp_path)
    repo = _make_repo(tmp_path, {"calc.py": "def add(a, b):\n    return a + b\n"})
    state = StateStore(tmp_path / "state.sqlite")
    engine = Orchestrator(package, state, MockProvider(), live=True)
    run_id = engine.create("Fix single-line math helper behavior", repo)

    schema_path = package / "schemas" / "change_plan.schema.json"
    schema_obj = json.loads(schema_path.read_text(encoding="utf-8"))
    schema_obj["description"] = "mutated schema after create"
    schema_path.write_text(json.dumps(schema_obj, indent=2), encoding="utf-8")

    with pytest.raises(ContractDenied):
        engine.run(run_id)


def test_change_plan_jsonschema_criteria_validation():
    schema = json.loads((ECOSYSTEM_ROOT / "schemas" / "change_plan.schema.json").read_text(encoding="utf-8"))
    base_plan = {
        "change_units": [],
        "file_allowlist": ["calc.py"],
        "unresolved_questions": [],
        "verification_commands": [],
    }

    with_criteria = {
        **base_plan,
        "verification_commands": [{"argv": ["python3", "calc.py"], "criteria": ["C1"]}],
    }
    without_criteria_obj = {
        **base_plan,
        "verification_commands": [{"argv": ["python3", "calc.py"]}],
    }
    legacy_bare = {
        **base_plan,
        "verification_commands": [["python3", "calc.py"]],
    }
    jsonschema.validate(instance=with_criteria, schema=schema)
    jsonschema.validate(instance=without_criteria_obj, schema=schema)
    jsonschema.validate(instance=legacy_bare, schema=schema)

    unexpected_prop = {
        **base_plan,
        "verification_commands": [
            {"argv": ["python3", "calc.py"], "criteria": ["C1"], "unexpected": "nope"}
        ],
    }
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate(instance=unexpected_prop, schema=schema)


def test_legacy_unbound_plan_passes_with_already_satisfied_false():
    run, packet, evidence, receipts, artifacts = _eval_fixture(changed=False)
    legacy_argv = ["python3", "-c", "import calc; assert calc.ok() == 1"]
    packet["plan"]["verification_commands"] = [legacy_argv]
    plan_hash = sha256_text(canonical_json(packet["plan"]))
    run["plan_hash"] = plan_hash
    receipts[0]["plan_hash"] = plan_hash
    evidence["expected_operation_ids"] = ["op-0"]
    evidence["strict_criterion_binding"] = False

    res = evaluate(
        run=run,
        packet=packet,
        artifacts=artifacts,
        approvals_ok=True,
        live=True,
        config={},
        verification_results=[receipts[0]],
        execution_evidence=evidence,
    )
    assert res["verdict"] == "pass"
    assert res["checks"]["approved_commands_verified"] is True
    assert res["checks"]["criteria_verified"] is True
    assert res["already_satisfied"] is False
    assert all(c["status"] == "legacy_unbound" for c in res["criteria"])


def test_direct_snapshot_files_none_entry_fails_without_attribute_error():
    run, packet, evidence, receipts, artifacts = _eval_fixture(changed=True)
    packet["plan"]["verification_commands"][0]["files"] = [
        {"path": "calc.py", "content": "def ok():\n    return 1\n"}
    ]
    plan_hash = sha256_text(canonical_json(packet["plan"]))
    run["plan_hash"] = plan_hash
    evidence["writes"][0]["plan_hash"] = plan_hash
    evidence["workspace_snapshot"]["files"]["calc.py"] = None
    for receipt in receipts:
        receipt["plan_hash"] = plan_hash
        receipt["workspace_snapshot"] = copy.deepcopy(evidence["workspace_snapshot"])

    res = evaluate(
        run=run,
        packet=packet,
        artifacts=artifacts,
        approvals_ok=True,
        live=True,
        config={},
        verification_results=receipts,
        execution_evidence=evidence,
    )
    assert res["verdict"] == "fail"
    assert res["commands"][0]["status"] == "failed"
    assert res["criteria"][0]["status"] == "failed"
    assert res["checks"]["writes_match_snapshot"] is False


@pytest.mark.parametrize("dotfile_path", [".editorconfig", ".github/ci.yml"])
def test_direct_escaping_path_fails_while_excluded_dotfile_is_unverified(dotfile_path):
    # Escaping path must evaluate to "failed", never "unverified".
    run, packet, evidence, receipts, artifacts = _eval_fixture(changed=False)
    packet["plan"]["verification_commands"][1]["files"] = [
        {"path": "../secret", "content": "secret\n"}
    ]
    plan_hash = sha256_text(canonical_json(packet["plan"]))
    run["plan_hash"] = plan_hash
    for receipt in receipts:
        receipt["plan_hash"] = plan_hash

    res_escape = evaluate(
        run=run,
        packet=packet,
        artifacts=artifacts,
        approvals_ok=True,
        live=True,
        config={},
        verification_results=receipts,
        execution_evidence=evidence,
    )
    assert res_escape["verdict"] == "fail"
    assert res_escape["already_satisfied"] is False
    assert res_escape["commands"][1]["status"] == "failed"
    assert res_escape["criteria"][1]["status"] == "failed"

    # Snapshot-excluded dotfile must evaluate to "unverified".
    run_d, packet_d, evidence_d, receipts_d, artifacts_d = _eval_fixture(changed=False)
    packet_d["plan"]["verification_commands"][1]["files"] = [
        {"path": dotfile_path, "content": "root = true\n"}
    ]
    plan_hash_d = sha256_text(canonical_json(packet_d["plan"]))
    run_d["plan_hash"] = plan_hash_d
    for receipt in receipts_d:
        receipt["plan_hash"] = plan_hash_d

    res_dotfile = evaluate(
        run=run_d,
        packet=packet_d,
        artifacts=artifacts_d,
        approvals_ok=True,
        live=True,
        config={},
        verification_results=receipts_d,
        execution_evidence=evidence_d,
    )
    assert res_dotfile["verdict"] == "fail"
    assert res_dotfile["already_satisfied"] is False
    assert res_dotfile["commands"][1]["status"] == "unverified"
    assert res_dotfile["criteria"][1]["status"] == "unverified"
    assert "excluded from worker snapshot" in res_dotfile["commands"][1]["reason"]


def test_direct_decision_deny_receipt_marks_command_and_criterion_failed():
    run, packet, evidence, receipts, artifacts = _eval_fixture(changed=False)
    receipts[1]["decision"] = "deny"

    res = evaluate(
        run=run,
        packet=packet,
        artifacts=artifacts,
        approvals_ok=True,
        live=True,
        config={},
        verification_results=receipts,
        execution_evidence=evidence,
    )
    assert res["verdict"] == "fail"
    assert res["already_satisfied"] is False
    assert res["checks"]["approved_commands_verified"] is False
    assert res["checks"]["criteria_verified"] is False
    assert res["commands"][0]["status"] == "passed"
    assert res["commands"][1]["status"] == "failed"
    assert res["criteria"][0]["status"] == "passed"
    assert res["criteria"][1]["status"] == "failed"
    assert res["observations"][1]["status"] == "denied"


def test_01b_strict_plain_argv_covering_only_c1_cannot_complete(tmp_path: Path):
    """Strict mode: C1 and C2, no file changes, one plain argv command -> must NOT reach COMPLETE."""
    pkg = _copy_package(tmp_path)
    repo = _make_repo(
        tmp_path,
        {
            "calc.py": "def run(items):\n    return 0\n\ndef extra():\n    return 1\n",
        },
    )
    state = StateStore(tmp_path / "state.sqlite")
    provider = ScriptedDirectProvider(
        criteria=["C1: run returns 0", "C2: extra returns 2"],
        verification_commands=[
            ["python3", "-c", "import calc; assert calc.run([]) == 0"],
        ],
        file_allowlist=["calc.py"],
        change_units=[],
    )
    engine = Orchestrator(pkg, state, provider, live=True, strict_criteria=True)
    run_id = engine.create("Verify calc", repo)
    res = engine.run(run_id)
    assert res["status"] != "COMPLETE"


def test_01b_strict_linked_check_plus_plain_regression_check_completes(tmp_path: Path):
    """Strict mode: one linked check + one plain regression check on a correct fix -> COMPLETE."""
    pkg = _copy_package(tmp_path)
    repo = _make_repo(
        tmp_path,
        {
            "calc.py": "def run(items):\n    return None\n",
        },
    )
    state = StateStore(tmp_path / "state.sqlite")
    provider = ScriptedDirectProvider(
        criteria=["run returns 0"],
        verification_commands=[
            {"argv": ["python3", "-c", "import calc; assert calc.run([]) == 0"], "criteria": ["C1"]},
            ["python3", "-c", "import calc; assert callable(calc.run)"],
        ],
        file_allowlist=["calc.py"],
        change_units=[{"id": "u1", "file": "calc.py", "operation": "modify", "summary": "Return 0", "verification": "run"}],
        patch_spec={"path": "calc.py", "find": "return None", "replace": "return 0"},
    )
    engine = Orchestrator(pkg, state, provider, live=True, strict_criteria=True)
    run_id = engine.create("Fix calc", repo)
    res = _approve_and_resume(engine, state, run_id)
    assert res["status"] == "COMPLETE"


def test_01b_noop_failing_check_repairs_to_plan_with_approval(tmp_path: Path):
    """No change_units and an honest failing check -> repair goes to PLAN, new plan needs approval."""
    pkg = _copy_package(tmp_path)
    repo = _make_repo(
        tmp_path,
        {
            "calc.py": "def run(items):\n    return None\n",
        },
    )
    state = StateStore(tmp_path / "state.sqlite")
    provider = ScriptedDirectProvider(
        criteria=["run returns 0"],
        verification_commands=[
            ["python3", "-c", "import calc; assert calc.run([]) == 0"],
        ],
        file_allowlist=["calc.py"],
        change_units=[],
        diagnostician_action="retry",
    )
    engine = Orchestrator(pkg, state, provider, live=True)
    run_id = engine.create("Verify calc", repo)
    res = _approve_and_resume(engine, state, run_id)
    assert res["status"] == "FAILED"
    failed_events = [ev for ev in state.events(run_id) if ev["new_phase"] == "FAILED"]
    assert failed_events
    failed_payload = json.loads(failed_events[-1]["payload"])
    assert failed_payload.get("reason") == "noop_check_failed"
    detail = failed_payload.get("detail") or {}
    assert "The plan said nothing needs changing, but its check failed. The problem is still there. Start a new run." in (detail.get("detail") or "")
    assert detail.get("failed_commands")
    assert len([c for c in provider.calls if c[0] == "planner"]) == 1
    assert len([c for c in provider.calls if c[0] == "failure_diagnostician"]) == 0
    assert state.approval_state(run_id, "plan", res["plan_hash"]) == "approved"


def test_01c_gate_returns_criterion_entries_error_string_directly(tmp_path: Path):
    """_gate() must return criterion_entries() error string directly, not '; '.join(c_errors)."""
    pkg = _copy_package(tmp_path)
    repo = _make_repo(tmp_path, {"calc.py": "def run():\n    return 0\n"})
    state = StateStore(tmp_path / "state.sqlite")
    engine = Orchestrator(pkg, state, MockProvider(), live=True, strict_criteria=True)
    run_id = engine.create("Verify", repo)
    outcome = engine._gate(
        run_id,
        "PLAN",
        "planner",
        {"file_allowlist": ["calc.py"], "change_units": [], "verification_commands": []},
        {"decide": {"acceptance_criteria": []}, "task_mode": "coding"},
    )
    assert outcome == ("repair", "decision has no acceptance criteria")
