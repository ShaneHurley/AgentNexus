"""Tests asserting Mark 2 bridge runtime selection, fail-closed validation, and containment."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import subprocess
from unittest.mock import patch
import pytest

from ide_bridge.daily_coder import register
from ide_bridge.mark2 import (
    execute,
    selected_installation_info,
    _resolve_launcher,
    _validate_launcher,
    _resolve_selected_installation,
)


def run_bridge(*command, cwd="."):
    parser = argparse.ArgumentParser()
    register(parser.add_subparsers(required=True))
    args = parser.parse_args(["daily-coder", "mark2", "--cwd", str(cwd), "--", *command])
    return args.handler(args)


def create_test_installation(
    target: Path,
    *,
    status: str = "VALID",
    validate_exit_code: int = 0,
    validate_stdout: str | None = None,
    source_root: str | None = None,
    runtime_hash: str = "sha256:23a7ec119aed9dfe59bddaf8686d6ef375d3914efb831837412418fd9f281457",
    resource_hash: str = "sha256:57446f4bfe12d383b7d1fb5c2335d2db3efc2626dabb9074d35fdb3ea509a112",
    meta_runtime_hash: str | None = None,
    meta_resource_hash: str | None = None,
    meta_package: str | None = None,
    executable_symlink: Path | None = None,
    hang: bool = False,
) -> Path:
    venv_bin = target / "venv/bin"
    venv_bin.mkdir(parents=True, exist_ok=True)
    launcher = venv_bin / "mark2"

    src_root = source_root or str(target / "site-packages/mark2")
    if validate_stdout is None:
        val_data = {
            "status": status,
            "resource_hash": resource_hash,
            "runtime_hash": runtime_hash,
            "assets": 111,
            "installation_path": str(target),
            "source_root": src_root,
        }
        val_str = json.dumps(val_data)
    else:
        val_str = validate_stdout

    if executable_symlink:
        launcher.symlink_to(executable_symlink)
    else:
        script_body = f"""#!/bin/sh
if [ "$1" = "validate" ]; then
    {"sleep 30" if hang else ""}
    cat << 'EOF'
{val_str}
EOF
    exit {validate_exit_code}
fi
echo '{{"status": "EXECUTED", "args": "$@"}}'
exit 0
"""
        launcher.write_text(script_body)
        launcher.chmod(0o755)

    meta = {
        "installation": {
            "schema": "installation/v1",
            "package": meta_package or src_root,
            "package_version": "0.1.0",
            "resource_hash": meta_resource_hash or resource_hash,
            "runtime_hash": meta_runtime_hash or runtime_hash,
            "launch_argv": [str(launcher)],
        },
        "resources": {
            "resource_hash": meta_resource_hash or resource_hash,
            "runtime_hash": meta_runtime_hash or runtime_hash,
            "assets": 111,
            "installation_path": str(target),
            "source_root": src_root,
        },
    }
    (target / "installation.json").write_text(json.dumps(meta, indent=2))
    return target


def test_1_valid_selected_installation(tmp_path, monkeypatch):
    """1. Valid selected installation validates, runs, and reports diagnostics."""
    inst_dir = tmp_path / "valid_install"
    create_test_installation(inst_dir)
    monkeypatch.setenv("MARK2_INSTALLATION_DIR", str(inst_dir))

    info = selected_installation_info()
    assert info["status"] == "SELECTED_AND_VALIDATED"
    assert info["selected_installation"] == str(inst_dir)
    assert info["executable"] == str(inst_dir / "venv/bin/mark2")

    code = run_bridge("inspect", "--project", str(tmp_path), "--json")
    assert code == 0


def test_2_nonzero_validator_exit_fails_closed(tmp_path, monkeypatch):
    """2. Nonzero validator exit (code 23) fails closed without metadata fallback."""
    inst_dir = tmp_path / "code23_install"
    create_test_installation(inst_dir, validate_exit_code=23)
    monkeypatch.setenv("MARK2_INSTALLATION_DIR", str(inst_dir))

    with pytest.raises(ValueError) as exc:
        run_bridge("doctor")
    assert "failed validation check with exit code 23" in str(exc.value)


def test_3_validator_timeout_or_execution_failure(tmp_path, monkeypatch):
    """3. Validator timeout or execution failure fails closed."""
    inst_dir = tmp_path / "fail_exec_install"
    create_test_installation(inst_dir)
    # Remove execute permissions to simulate execution failure
    (inst_dir / "venv/bin/mark2").chmod(0o644)
    monkeypatch.setenv("MARK2_INSTALLATION_DIR", str(inst_dir))

    with pytest.raises(ValueError) as exc:
        run_bridge("doctor")
    assert any(msg in str(exc.value) for msg in ("missing an executable launcher", "validation execution failed", "not executable"))


def test_4_invalid_json_or_missing_identity_fields(tmp_path, monkeypatch):
    """4. Validator emitting invalid JSON, missing fields, or non-VALID status fails closed."""
    # 4a: Malformed JSON
    inst_dir1 = tmp_path / "bad_json"
    create_test_installation(inst_dir1, validate_stdout="NOT_VALID_JSON")
    monkeypatch.setenv("MARK2_INSTALLATION_DIR", str(inst_dir1))
    with pytest.raises(ValueError) as exc1:
        run_bridge("doctor")
    assert "returned invalid JSON" in str(exc1.value)

    # 4b: Missing required identity field
    inst_dir2 = tmp_path / "missing_fields"
    bad_dict = {
        "status": "VALID",
        "resource_hash": "sha256:abc",
        "source_root": str(inst_dir2 / "site-packages/mark2"),
    }
    create_test_installation(inst_dir2, validate_stdout=json.dumps(bad_dict))
    monkeypatch.setenv("MARK2_INSTALLATION_DIR", str(inst_dir2))
    with pytest.raises(ValueError) as exc2:
        run_bridge("doctor")
    assert "missing required fields" in str(exc2.value)

    # 4c: Status != VALID
    inst_dir3 = tmp_path / "unverified_status"
    bad_status = {
        "status": "UNVERIFIED",
        "resource_hash": "sha256:57446f4bfe12d383b7d1fb5c2335d2db3efc2626dabb9074d35fdb3ea509a112",
        "runtime_hash": "sha256:23a7ec119aed9dfe59bddaf8686d6ef375d3914efb831837412418fd9f281457",
        "assets": 111,
        "installation_path": str(inst_dir3),
        "source_root": str(inst_dir3 / "site-packages/mark2"),
    }
    create_test_installation(inst_dir3, validate_stdout=json.dumps(bad_status))
    monkeypatch.setenv("MARK2_INSTALLATION_DIR", str(inst_dir3))
    with pytest.raises(ValueError) as exc3:
        run_bridge("doctor")
    assert "expected 'VALID'" in str(exc3.value)


def test_5_changed_runtime_or_resource_hashes(tmp_path, monkeypatch):
    """5. Runtime or resource hash discrepancies between launcher and metadata fail closed."""
    inst_dir = tmp_path / "hash_mismatch"
    # Metadata has official hash, but validator returns tampered hash
    create_test_installation(
        inst_dir,
        runtime_hash="sha256:tampered_runtime_hash_00000000000000000000000000000000000000000",
        meta_runtime_hash="sha256:23a7ec119aed9dfe59bddaf8686d6ef375d3914efb831837412418fd9f281457",
    )
    monkeypatch.setenv("MARK2_INSTALLATION_DIR", str(inst_dir))

    with pytest.raises(ValueError) as exc:
        run_bridge("doctor")
    assert "Runtime hash mismatch" in str(exc.value)


def test_6_forged_or_stale_installation_metadata(tmp_path, monkeypatch):
    """6. Valid metadata cannot establish an executable that fails or exits nonzero."""
    inst_dir = tmp_path / "forged_metadata"
    # Metadata is valid, but executable exits with error
    create_test_installation(inst_dir, validate_exit_code=1, validate_stdout="Error: internal failure")
    monkeypatch.setenv("MARK2_INSTALLATION_DIR", str(inst_dir))

    with pytest.raises(ValueError) as exc:
        run_bridge("doctor")
    assert "failed validation check with exit code 1" in str(exc.value)


def test_7_symlink_or_path_containment_escape(tmp_path, monkeypatch):
    """7. Launcher executable or package symlink escaping containment is rejected."""
    outside_script = tmp_path / "outside_script.sh"
    outside_script.write_text("#!/bin/sh\nexit 0\n")
    outside_script.chmod(0o755)

    inst_dir = tmp_path / "escape_install"
    inst_dir.mkdir()
    venv_bin = inst_dir / "venv/bin"
    venv_bin.mkdir(parents=True)
    symlink_bin = venv_bin / "mark2"
    symlink_bin.symlink_to(outside_script)

    (inst_dir / "installation.json").write_text(json.dumps({
        "installation": {"launch_argv": [str(symlink_bin)], "package": str(outside_script.parent)}
    }))
    monkeypatch.setenv("MARK2_INSTALLATION_DIR", str(inst_dir))

    with pytest.raises(ValueError) as exc:
        run_bridge("doctor")
    assert "escapes installation directory" in str(exc.value) or "escapes containment" in str(exc.value)


def test_8_wrong_source_root_identity_rejection(tmp_path, monkeypatch):
    """8. Rejection when launcher source_root points to legacy 'mark 2' or outside mark2test."""
    # 8a: points to legacy 'mark 2'
    inst_dir_legacy = tmp_path / "legacy_source"
    create_test_installation(inst_dir_legacy, source_root="/Users/shurley/Documents/AgentNexus/mark 2/src/mark2")
    monkeypatch.setenv("MARK2_INSTALLATION_DIR", str(inst_dir_legacy))
    with pytest.raises(ValueError) as exc1:
        run_bridge("doctor")
    assert "mark 2" in str(exc1.value)

    # 8b: points outside mark2test and outside installation
    inst_dir_outside = tmp_path / "outside_source"
    create_test_installation(inst_dir_outside, source_root="/var/arbitrary/third_party/mark2")
    monkeypatch.setenv("MARK2_INSTALLATION_DIR", str(inst_dir_outside))
    with pytest.raises(ValueError) as exc2:
        run_bridge("doctor")
    assert "reports invalid source_root" in str(exc2.value)


def test_9_execution_from_another_working_directory(tmp_path, monkeypatch):
    """9. Bridge execution with --cwd outside repository root resolves project and containment correctly."""
    inst_dir = tmp_path / "test_install"
    create_test_installation(inst_dir)
    monkeypatch.setenv("MARK2_INSTALLATION_DIR", str(inst_dir))

    outside_dir = tmp_path / "completely_outside_cwd"
    outside_dir.mkdir()

    code = run_bridge("inspect", "--project", str(outside_dir), "--json", cwd=outside_dir)
    assert code == 0


def test_10_inherited_environment_values_sanitized(tmp_path, monkeypatch):
    """10. Inherited PYTHONPATH and PATH do not affect selected launcher execution."""
    inst_dir = tmp_path / "clean_install"
    create_test_installation(inst_dir)
    monkeypatch.setenv("MARK2_INSTALLATION_DIR", str(inst_dir))

    # Poison environment with legacy PYTHONPATH and fake mark2 on PATH
    fake_path_dir = tmp_path / "fake_path"
    fake_path_dir.mkdir()
    fake_mark2 = fake_path_dir / "mark2"
    fake_mark2.write_text("#!/bin/sh\nexit 99\n")
    fake_mark2.chmod(0o755)

    monkeypatch.setenv("PYTHONPATH", "/Users/shurley/Documents/AgentNexus/mark 2/src")
    monkeypatch.setenv("PATH", f"{fake_path_dir}:{os.environ.get('PATH', '')}")

    # Bridge executes the verified installation without interference
    code = run_bridge("inspect", "--project", str(tmp_path), "--json")
    assert code == 0
