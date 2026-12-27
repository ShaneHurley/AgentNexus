"""Failing regression tests for G07/G09 audit findings.

Reproduces:
1. Canonical policy enforcement before discovery reads (zero reads of restricted files, case-folding).
2. Malformed policies.json blocks before source-content access.
3. Discovery scan file/byte limits (4,096 scan files) and candidate hard cap (16 files).
4. Character budget enforcement.
5. Preflight blocks provider mismatch with status=BLOCKED, execution_ready=false.
6. Newly set-up project with no provider configuration reports live_ready=false.
7. controller.run resolves routes_file and provider_configs before preflight and blocks before effects.
"""
import json
import os
from pathlib import Path
import tempfile
from unittest.mock import patch
import pytest

from mark2 import bootstrap
from mark2.controller import run
from mark2.discovery import discover_scope
from mark2.errors import Mark2Error
from mark2.policy import denied
from mark2.preflight import check_preflight
from mark2.state import Store


def test_case_normalized_policy_and_zero_reads_of_restricted_files(tmp_path):
    """G09: Restricted file 'Private/parser.py' with deny_paths=['private'] must NEVER be read or returned."""
    root = tmp_path / "proj"
    root.mkdir()
    bootstrap.setup(root)

    # Add restricted file with distinct case
    restricted = root / "Private/parser.py"
    restricted.parent.mkdir()
    restricted.write_text("def restricted_parser():\n    return 42\n")

    # Add regular allowed file
    allowed = root / "public.py"
    allowed.write_text("def public_func():\n    return 1\n")

    policy_file = root / ".mark2/policies.json"
    policy = json.loads(policy_file.read_text())
    policy["deny_paths"] = ["private"]
    policy_file.write_text(json.dumps(policy))

    assert denied("Private/parser.py", policy) is True, "Canonical policy must deny Private/parser.py"

    reads = set()
    orig_read_bytes = Path.read_bytes

    def tracked_read(path):
        if path.is_relative_to(root):
            reads.add(path.relative_to(root).as_posix())
        return orig_read_bytes(path)

    with patch.object(Path, "read_bytes", tracked_read):
        proposal = discover_scope(root, "Fix restricted_parser and public_func")

    # Assert restricted file was NEVER read
    assert "Private/parser.py" not in reads, "Restricted file was read from disk!"
    assert "Private/parser.py" not in proposal["files"], "Restricted file was included in proposed scope!"
    assert "public.py" in proposal["files"], "Allowed file should be included in proposed scope"

    # Preflight scope check must also report INVALID for the restricted file
    pf = check_preflight(root, execution_mode="local", paths=["Private/parser.py"])
    assert pf["conditions"]["scope"]["status"] == "INVALID"
    assert "scope path denied by policy" in pf["blockers"]


def test_malformed_policy_blocks_before_source_reads(tmp_path):
    """G09: Malformed policies.json must raise Mark2Error('POLICY_INVALID') before any source access."""
    root = tmp_path / "proj"
    root.mkdir()
    bootstrap.setup(root)

    source_file = root / "service.py"
    source_file.write_text("def run_service():\n    return 1\n")

    policy_file = root / ".mark2/policies.json"
    policy_file.write_text("{ malformed JSON")

    reads = set()
    orig_read_bytes = Path.read_bytes

    def tracked_read(path):
        if path.is_relative_to(root):
            reads.add(path.relative_to(root).as_posix())
        return orig_read_bytes(path)

    with patch.object(Path, "read_bytes", tracked_read):
        with pytest.raises(Mark2Error) as exc_info:
            discover_scope(root, "Fix run_service")
        assert exc_info.value.code == "POLICY_INVALID"

    # Source file must NEVER have been read
    assert "service.py" not in reads, "Source file was read despite malformed policy!"

    # Preflight must also report project INVALID
    pf = check_preflight(root, execution_mode="local")
    assert pf["conditions"]["project"]["status"] == "INVALID"
    assert "corrupt project configuration" in pf["blockers"]


def test_discovery_scan_and_candidate_bounds(tmp_path):
    """G09: Traversal must enforce 4096 scan files and 16-candidate hard cap."""
    root = tmp_path / "proj"
    root.mkdir()
    bootstrap.setup(root)

    scan_dir = root / "scan"
    scan_dir.mkdir()
    # Create 4,100 files
    for i in range(4100):
        (scan_dir / f"service_{i:04d}.py").write_text("def service(): return 1\n")

    reads = set()
    orig_read_bytes = Path.read_bytes

    def tracked_read(path):
        if path.is_relative_to(root):
            reads.add(path.relative_to(root).as_posix())
        return orig_read_bytes(path)

    with patch.object(Path, "read_bytes", tracked_read):
        proposal = discover_scope(root, "Fix service", max_files=32)

    # 1. Unique scan files read must not exceed scan ceiling (4096)
    scan_reads = sum(p.startswith("scan/") for p in reads)
    assert scan_reads <= 4096, f"Scan file limit exceeded: {scan_reads} > 4096"
    assert proposal.get("scan_truncated") is True, "scan_truncated should be True"

    # 2. Returned candidates must not exceed hard cap of 16 even when max_files=32 was passed
    assert len(proposal["files"]) <= 16, f"Hard candidate cap exceeded: {len(proposal['files'])} > 16"
    assert proposal["bounded"] is True


def test_character_budget_enforcement(tmp_path):
    """G09: Character budget must bound candidate file admission."""
    root = tmp_path / "proj"
    root.mkdir()
    bootstrap.setup(root)

    # Create 5 files with 500 characters each matching query token "service"
    for i in range(5):
        (root / f"service_{i}.py").write_text(f"def service_{i}():\n    pass\n" + ("# filler line\n" * 35))

    # With max_characters=800, not all 5 files can be admitted
    proposal = discover_scope(root, "Fix service", max_characters=800)
    assert 0 < len(proposal["files"]) < 5
    assert proposal.get("character_budget_exhausted") is True


def test_preflight_blocks_provider_mismatch(tmp_path):
    """G07: Subscription mock route with model mismatch must yield BLOCKED, execution_ready=false."""
    root = tmp_path / "proj"
    root.mkdir()
    bootstrap.setup(root)

    routes = [{
        "id": "mock-route",
        "provider": "mock",
        "model": "expected-model",
        "billing": "subscription",
        "authorized": True,
        "available": True,
    }]
    configs = {
        "mock-route": {
            "provider": "mock",
            "model": "wrong-model",
            "offline": True,
        }
    }

    report = check_preflight(root, execution_mode="local", routes=routes, provider_configs=configs)
    assert report["conditions"]["provider"]["status"] == "INVALID"
    assert report["status"] == "BLOCKED"
    assert report["execution_ready"] is False
    assert "provider/model configuration mismatch" in report["blockers"]
    assert report["offline_ready"] is False
    assert report["live_ready"] is False


def test_no_provider_config_reports_live_ready_false(tmp_path):
    """G07: A newly set-up local project with no provider configuration must report live_ready=false."""
    root = tmp_path / "proj"
    root.mkdir()
    bootstrap.setup(root)

    report = check_preflight(root, execution_mode="local")
    assert report["execution_ready"] is True
    assert report["offline_ready"] is True
    assert report["live_ready"] is False, "live_ready must be False when no provider configuration is supplied"


def test_controller_run_routes_file_resolution_and_preflight_blocking(tmp_path):
    """G07: run must resolve routes_file before preflight and fail closed on invalid configuration."""
    proj = tmp_path / "proj"
    proj.mkdir()
    bootstrap.setup(proj)
    store = Store(proj)

    (proj / "code.py").write_text("x = 1\n")

    # 1. Missing routes file
    missing_routes = tmp_path / "nonexistent_routes.json"
    res_miss = run(
        store, "Objective", ["Criterion"],
        paths=["code.py"],
        routes_file=missing_routes,
        execution_mode="local",
    )
    assert res_miss["status"] == "BLOCKED"
    assert res_miss["error"]["code"] in {"CONFIGURATION_MISSING", "PREFLIGHT_FAILED"}

    # 2. Malformed routes file
    malformed_routes = tmp_path / "malformed_routes.json"
    malformed_routes.write_text("{ not json")
    res_mal = run(
        store, "Objective", ["Criterion"],
        paths=["code.py"],
        routes_file=malformed_routes,
        execution_mode="local",
    )
    assert res_mal["status"] == "BLOCKED"
    assert res_mal["error"]["code"] in {"CONFIGURATION_INVALID", "PREFLIGHT_FAILED"}

    # 3. Model mismatch in routes_file + provider_configs
    valid_routes = tmp_path / "routes.json"
    valid_routes.write_text(json.dumps([{
        "id": "mock-route",
        "provider": "mock",
        "model": "expected-model",
        "billing": "subscription",
        "authorized": True,
        "available": True,
    }]))
    wrong_configs = tmp_path / "configs.json"
    wrong_configs.write_text(json.dumps({
        "mock-route": {
            "provider": "mock",
            "model": "wrong-model",
            "offline": True,
        }
    }))

    res_mismatch = run(
        store, "Objective", ["Criterion"],
        paths=["code.py"],
        routes_file=valid_routes,
        provider_configs=wrong_configs,
        execution_mode="local",
    )
    assert res_mismatch["status"] == "BLOCKED"
    assert res_mismatch["error"]["code"] == "PREFLIGHT_FAILED"
    assert "provider/model configuration mismatch" in res_mismatch["blockers"]

    # Verify NO task was created
    with store.connect() as db:
        tasks = db.execute("SELECT count(*) FROM tasks").fetchone()[0]
    assert tasks == 0, "No task should be created when preflight blocks!"
