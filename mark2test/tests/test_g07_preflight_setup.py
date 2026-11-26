"""Comprehensive tests for G07: Guided setup and readiness preflight."""
import json
import os
from pathlib import Path
import tempfile
import pytest

from mark2 import bootstrap, controller
from mark2.cli import main
from mark2.preflight import check_preflight
from mark2.state import Store


def test_successful_guided_setup(tmp_path):
    """Test successful guided setup initialization and preflight readiness."""
    root = tmp_path / "guided_proj"
    root.mkdir()

    res = bootstrap.setup(root, host="generic", allow_local_checks=True)
    assert res["status"] == "INITIALIZED"
    assert res["offline_ready"] is True
    assert res["execution_ready"] is True
    assert (root / ".mark2/local.json").is_file()
    assert (root / ".mark2/policies.json").is_file()

    pf = res["preflight"]
    assert pf["conditions"]["installation"]["status"] == "READY"
    assert pf["conditions"]["project"]["status"] == "READY"
    assert pf["conditions"]["verification"]["status"] == "READY"
    assert pf["conditions"]["budget"]["status"] == "READY"
    assert len(pf["blockers"]) == 0


def test_missing_installation_handling(tmp_path, monkeypatch):
    """Test preflight reporting when installation validation fails."""
    root = tmp_path / "missing_inst_proj"
    root.mkdir()
    bootstrap.setup(root)

    # Simulate broken resource validation
    import mark2.preflight as pf_mod
    monkeypatch.setattr(pf_mod, "validate_resources", lambda: {"status": "CORRUPT"})

    # In preflight.py, when validate_resources fails or returns invalid status:
    # If validate_resources() is monkeypatched to raise an exception or invalid
    def broken_validate():
        raise RuntimeError("Missing installation resources")
    monkeypatch.setattr(pf_mod, "validate_resources", broken_validate)

    report = check_preflight(root)
    assert report["conditions"]["installation"]["status"] == "INVALID"
    assert report["offline_ready"] is False
    assert any("installation" in b for b in report["blockers"])
    assert report["conditions"]["installation"]["corrective_action"] is not None


def test_corrupt_config_handling(tmp_path):
    """Test preflight and doctor reporting on corrupt project configuration."""
    root = tmp_path / "corrupt_proj"
    root.mkdir()
    bootstrap.setup(root)

    # Corrupt local.json
    (root / ".mark2/local.json").write_text("{malformed json")

    report = check_preflight(root)
    assert report["conditions"]["project"]["status"] == "INVALID"
    assert report["offline_ready"] is False
    assert any("corrupt project" in b for b in report["blockers"])
    assert "rebind" in report["conditions"]["project"]["corrective_action"]


def test_unavailable_provider_mismatch(tmp_path):
    """Test preflight reporting on provider/model config mismatch."""
    root = tmp_path / "provider_mismatch_proj"
    root.mkdir()
    bootstrap.setup(root)

    routes = [{"id": "route-1", "model": "gpt-5-preview", "authorized": True}]
    provider_configs = {"route-1": {"model": "gpt-4o", "provider": "openai"}}

    report = check_preflight(root, routes=routes, provider_configs=provider_configs)
    assert report["conditions"]["provider"]["status"] == "INVALID"
    assert any("mismatch" in b for b in report["blockers"])
    assert "matches route" in report["conditions"]["provider"]["corrective_action"].lower()


def test_missing_verification_tools_in_docker_mode(tmp_path, monkeypatch):
    """Test preflight reporting when docker executable is missing in docker mode."""
    root = tmp_path / "docker_proj"
    root.mkdir()
    bootstrap.setup(root)

    import shutil
    orig_which = shutil.which
    monkeypatch.setattr(shutil, "which", lambda cmd: None if cmd == "docker" else orig_which(cmd))

    report = check_preflight(root, execution_mode="docker")
    assert report["conditions"]["verification"]["status"] == "MISSING"
    assert report["offline_ready"] is False
    assert any("docker" in b for b in report["blockers"])
    assert "local" in report["conditions"]["verification"]["corrective_action"]


def test_invalid_scope_containment_and_policy(tmp_path):
    """Test preflight reporting on escaping paths and policy-denied paths."""
    root = tmp_path / "scope_proj"
    root.mkdir()
    bootstrap.setup(root)

    # 1. Path containment escape
    report_escape = check_preflight(root, paths=["../outside.py"])
    assert report_escape["conditions"]["scope"]["status"] == "INVALID"
    assert any("containment" in b for b in report_escape["blockers"])

    # 2. Denied path (.git or .mark2)
    report_denied = check_preflight(root, paths=[".git/config"])
    assert report_denied["conditions"]["scope"]["status"] == "INVALID"
    assert any("denied" in b for b in report_denied["blockers"])


def test_insufficient_budget(tmp_path):
    """Test preflight reporting on negative/zero budget allowances."""
    root = tmp_path / "budget_proj"
    root.mkdir()
    bootstrap.setup(root)

    report = check_preflight(root, budget_operations=0)
    assert report["conditions"]["budget"]["status"] == "INVALID"
    assert report["offline_ready"] is False
    assert any("budget" in b for b in report["blockers"])


def test_stale_or_missing_authorization(tmp_path):
    """Test preflight reporting when a task's plan is not authorized."""
    root = tmp_path / "auth_stale_proj"
    root.mkdir()
    bootstrap.setup(root)
    store = Store(root)

    # Start a task and submit a plan without authorizing
    (root / "file.py").write_text("x = 1\n")
    from mark2.runtime import Runtime
    rt = Runtime(store)
    started = rt.start("Sample task", [{"id": "AC-01", "statement": "works"}], paths=["file.py"])
    task_id = started["task_id"]

    # Plan submitted but NOT authorized
    from mark2.controller import make_compact_plan
    compact_plan = make_compact_plan(
        store,
        started,
        paths=["file.py"],
        verification={
            "schema": "compact-verification/v1",
            "methods": [{"id": "VM-01", "criterion_id": "AC-01", "behavior_under_test": "b", "method_kind": "exact_text", "oracle_source": {"kind": "user_requirement", "ref": "r", "hash": "sha256:0000000000000000000000000000000000000000000000000000000000000000"}, "required_inputs": ["file.py"], "fixture_or_environment": "f", "expected_observation": "e", "counterexample_or_negative_control": "c", "coverage_limits": [], "independence_level": "requirement_based"}],
            "checks": [{"id": "CHK-01", "argv": ["true"], "cwd": ".", "timeout_seconds": 10, "expected_exit_code": 0, "method_refs": ["VM-01"], "required_inputs": ["file.py"], "environment": {"kind": "local", "image": None}, "expectations": [{"kind": "file_equals", "path": "file.py", "value": "x = 1\n"}]}],
        }
    )
    rt.submit_plan(compact_plan)

    report = check_preflight(store, task_id=task_id)
    assert report["conditions"]["budget"]["status"] == "MISSING"
    assert any("authorization" in b for b in report["blockers"])
    assert "authorize" in report["conditions"]["budget"]["corrective_action"]


def test_interrupted_setup_atomic_rollback(tmp_path, monkeypatch):
    """Test that failed setup transaction cleanly rolls back and preserves existing state."""
    root = tmp_path / "rollback_proj"
    root.mkdir()
    (root / "existing.txt").write_text("important user file")

    # Simulate an error in apply
    import mark2.bootstrap as b_mod
    orig_ensure = b_mod.ensure_private

    def fail_ensure(r):
        raise RuntimeError("Interrupted disk write during setup")

    monkeypatch.setattr(b_mod, "ensure_private", fail_ensure)

    with pytest.raises(RuntimeError, match="Interrupted disk write"):
        bootstrap.setup(root)

    # Verify existing file preserved and partial setup rolled back
    assert (root / "existing.txt").read_text() == "important user file"
    assert not (root / ".mark2/local.json").exists()


def test_preflight_blocks_run_before_worker_dispatch(tmp_path):
    """Verify that controller.run halts closed on preflight failure without dispatching workers or creating tasks."""
    root = tmp_path / "uninitialized_run_proj"
    root.mkdir()

    # Attempt to run in an uninitialized directory
    res = controller.run(
        root,
        "Fix the code",
        ["AC-01"],
        execution_mode="local",
    )

    assert res["status"] == "BLOCKED"
    assert res["stage"] == "PREFLIGHT_BLOCKED"
    assert any("project is not initialized" in b for b in res["blockers"])
    assert res["task_id"] is None
    assert "mark2 init" in res["next_action"] or "mark2 setup" in res["next_action"]
    assert not (root / ".mark2").exists()
