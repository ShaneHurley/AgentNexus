"""Tests for verification strength, file_sha256, and evidence classification."""
from __future__ import annotations

import sys
import pytest
from pathlib import Path

from mark2.errors import Mark2Error
from mark2.planning import validate_plan
from mark2.util import digest
from mark2.verification import command_kind, qualifying_observation_indexes, evidence_kind, observe
from tests.conftest import prepared, authorized


def test_observe_file_sha256_correct_bytes(tmp_path):
    target = tmp_path / "hello.txt"
    target.write_bytes(b"hello world\n")
    check = {
        "id": "C-01",
        "argv": [sys.executable, "-B", "-c", "pass"],
        "expected_exit_code": 0,
        "expectations": [
            {"kind": "file_sha256", "path": "hello.txt", "value": digest(b"hello world\n")}
        ],
    }
    result = {
        "stdout": b"",
        "stderr": b"",
        "exit_code": 0,
        "outcome": "final",
        "truncated": False,
        "elapsed_seconds": 0.01,
    }
    obs = observe(check, result, tmp_path)
    assert obs["passed"] is True
    assert obs["observations"][0]["passed"] is True


def test_observe_file_sha256_wrong_bytes(tmp_path):
    target = tmp_path / "hello.txt"
    target.write_bytes(b"WRONG\n")
    check = {
        "id": "C-01",
        "argv": [sys.executable, "-B", "-c", "print('sha256:...')"],
        "expected_exit_code": 0,
        "expectations": [
            {"kind": "file_sha256", "path": "hello.txt", "value": digest(b"hello world\n")}
        ],
    }
    result = {
        "stdout": digest(b"hello world\n").encode(),
        "stderr": b"",
        "exit_code": 0,
        "outcome": "final",
        "truncated": False,
        "elapsed_seconds": 0.01,
    }
    obs = observe(check, result, tmp_path)
    assert obs["passed"] is False
    assert obs["observations"][0]["passed"] is False


def test_observe_file_sha256_missing_file(tmp_path):
    check = {
        "id": "C-01",
        "argv": [sys.executable, "-B", "-c", "pass"],
        "expected_exit_code": 0,
        "expectations": [
            {"kind": "file_sha256", "path": "missing.txt", "value": digest(b"hello world\n")}
        ],
    }
    result = {
        "stdout": b"",
        "stderr": b"",
        "exit_code": 0,
        "outcome": "final",
        "truncated": False,
        "elapsed_seconds": 0.01,
    }
    obs = observe(check, result, tmp_path)
    assert obs["passed"] is False
    assert obs["observations"][0]["passed"] is False


def test_observe_file_sha256_escaped_path(tmp_path):
    check = {
        "id": "C-01",
        "argv": [sys.executable, "-B", "-c", "pass"],
        "expected_exit_code": 0,
        "expectations": [
            {"kind": "file_sha256", "path": "../escaped.txt", "value": digest(b"hello\n")}
        ],
    }
    result = {
        "stdout": b"",
        "stderr": b"",
        "exit_code": 0,
        "outcome": "final",
        "truncated": False,
        "elapsed_seconds": 0.01,
    }
    with pytest.raises(Mark2Error) as exc_info:
        observe(check, result, tmp_path)
    assert exc_info.value.code in {"INVALID_PATH", "PATH_ESCAPE", "EXPECTATION_INVALID", "PATH_INVALID"}


def test_validate_plan_file_sha256_valid(project):
    store, runtime, started, plan = prepared(project)
    plan["checks"][0]["expectations"] = [
        {"kind": "file_sha256", "path": "value.txt", "value": digest(b"new\n")}
    ]
    validated = validate_plan(plan)
    assert validated["plan_hash"].startswith("sha256:")


def test_validate_plan_file_sha256_malformed(project):
    store, runtime, started, plan = prepared(project)
    for bad in ["not-a-hash", "sha256:123", "sha256:" + "A" * 64, "sha256:" + "g" * 64]:
        plan["checks"][0]["expectations"] = [
            {"kind": "file_sha256", "path": "value.txt", "value": bad}
        ]
        with pytest.raises(Mark2Error) as exc_info:
            validate_plan(plan)
        assert exc_info.value.code == "EXPECTATION_INVALID"


def test_validate_plan_file_sha256_missing_path(project):
    store, runtime, started, plan = prepared(project)
    plan["checks"][0]["expectations"] = [
        {"kind": "file_sha256", "path": None, "value": digest(b"new\n")}
    ]
    with pytest.raises(Exception):  # Schema contract or validate_plan rejects null path
        validate_plan(plan)


def test_check_modifying_own_inputs_fails_verification(project):
    store, runtime, started, plan = prepared(
        project,
        command=[sys.executable, "-c", "from pathlib import Path; Path('value.txt').write_text('tampered\\n')"],
        expectations=[{"kind": "file_sha256", "path": "value.txt", "value": digest(b"tampered\n")}],
    )
    from mark2.tools import Gateway
    pin = runtime.submit_plan(plan)["plan_hash"]
    runtime.authorize(started["task_id"], pin, source="test source mutation", execution_mode="local")
    receipt = Gateway(store, started["task_id"]).perform("check-mutate", "test_executor", "verification", "tests.run", {"check_id": "C-01"})
    assert receipt["details"]["verification"]["passed"] is False
    assert "source inputs" in receipt["details"]["verification"]["reason"].lower()


def test_command_kind_recognition():
    assert command_kind(["python", "-B", "-m", "py_compile", "foo.py"]) == "syntax"
    assert command_kind(["python3.10", "-I", "-s", "-m", "compileall", "."]) == "syntax"
    assert command_kind(["/usr/bin/python", "-B", "-u", "-m", "pytest", "tests/"]) == "tests"
    assert command_kind(["python", "-m", "unittest", "discover"]) == "tests"
    assert command_kind(["pytest", "-q"]) == "tests"
    assert command_kind(["py.test", "-v"]) == "tests"
    assert command_kind(["/usr/local/bin/pytest", "test_foo.py"]) == "tests"

    # Other / rejected forms
    assert command_kind(["python", "-c", "print('1 passed')"]) == "other"
    assert command_kind(["python", "-Werror", "-m", "pytest"]) == "other"  # -Werror not in allowed flags before -m
    assert command_kind(["fake-pytest", "-q"]) == "other"
    assert command_kind(["node", "test.js"]) == "other"
    assert command_kind(["bash", "-c", "pytest"]) == "other"
    assert command_kind([]) == "other"
    assert command_kind([""]) == "other"


def test_qualifying_observation_indexes_and_evidence_kind():
    # Syntax command: qualifying indexes always empty, kind is syntax
    syntax_check = {
        "id": "C-01",
        "argv": ["python", "-B", "-m", "py_compile", "foo.py"],
        "expectations": [
            {"kind": "file_equals", "path": "foo.py", "value": "code"},
            {"kind": "stderr_absent", "path": None, "value": "Traceback"},
        ],
    }
    assert command_kind(syntax_check["argv"]) == "syntax"
    assert qualifying_observation_indexes(syntax_check) == []
    assert evidence_kind(syntax_check) == "syntax"

    # Tests command with test_count_min: qualifies as criterion
    test_check = {
        "id": "C-02",
        "argv": ["pytest", "-q"],
        "expectations": [
            {"kind": "stdout_contains", "path": None, "value": "passed"},
            {"kind": "test_count_min", "path": None, "value": "1"},
        ],
    }
    assert qualifying_observation_indexes(test_check) == [1]
    assert evidence_kind(test_check) == "criterion"

    # Non-tests command with test_count_min: does not qualify
    fake_test = {
        "id": "C-03",
        "argv": ["python", "-c", "print('1 passed')"],
        "expectations": [
            {"kind": "test_count_min", "path": None, "value": "1"},
            {"kind": "stdout_contains", "path": None, "value": "1 passed"},
        ],
    }
    assert qualifying_observation_indexes(fake_test) == []
    assert evidence_kind(fake_test) == "smoke"

    # Non-tests command with exact file check: qualifies as criterion
    exact_file = {
        "id": "C-04",
        "argv": [sys.executable, "-B", "-c", "pass"],
        "expectations": [
            {"kind": "file_equals", "path": "value.txt", "value": "new\n"},
            {"kind": "file_sha256", "path": "value.txt", "value": digest(b"new\n")},
            {"kind": "file_absent", "path": "old.txt", "value": "absent"},
        ],
    }
    assert qualifying_observation_indexes(exact_file) == [0, 1, 2]
    assert evidence_kind(exact_file) == "criterion"

    # Smoke only (stderr_absent, stdout_contains)
    smoke_check = {
        "id": "C-05",
        "argv": [sys.executable, "-c", "print('OK')"],
        "expectations": [
            {"kind": "stdout_contains", "path": None, "value": "OK"},
            {"kind": "stderr_absent", "path": None, "value": "Traceback"},
        ],
    }
    assert qualifying_observation_indexes(smoke_check) == []
    assert evidence_kind(smoke_check) == "smoke"


def test_plan_requires_qualifying_verification_coverage(project):
    store, runtime, started, plan = prepared(project)

    # 1. Syntax-only check fails VERIFICATION_REQUIRED
    syntax_plan = dict(plan)
    syntax_plan["checks"] = [{
        "id": "C-01",
        "argv": [sys.executable, "-B", "-m", "py_compile", "value.txt"],
        "cwd": ".",
        "timeout_seconds": 10,
        "expected_exit_code": 0,
        "method_refs": ["V-01"],
        "required_inputs": ["value.txt"],
        "environment": {"kind": "local", "image": None},
        "expectations": [{"kind": "stderr_absent", "path": None, "value": "Traceback"}],
    }]
    with pytest.raises(Mark2Error) as exc_info:
        validate_plan(syntax_plan)
    assert exc_info.value.code == "VERIFICATION_REQUIRED"
    assert exc_info.value.details["missing_criteria"] == ["AC-01"]

    # 2. Smoke-only check fails VERIFICATION_REQUIRED
    smoke_plan = dict(plan)
    smoke_plan["checks"] = [{
        "id": "C-01",
        "argv": [sys.executable, "-c", "print('OK')"],
        "cwd": ".",
        "timeout_seconds": 10,
        "expected_exit_code": 0,
        "method_refs": ["V-01"],
        "required_inputs": ["value.txt"],
        "environment": {"kind": "local", "image": None},
        "expectations": [{"kind": "stdout_contains", "path": None, "value": "OK"}],
    }]
    with pytest.raises(Mark2Error) as exc_info:
        validate_plan(smoke_plan)
    assert exc_info.value.code == "VERIFICATION_REQUIRED"

    # 3. Two criteria, one missing qualifying check
    two_crit_plan = dict(plan)
    two_crit_plan["criteria"] = [
        {"id": "AC-01", "statement": "Criterion 1"},
        {"id": "AC-02", "statement": "Criterion 2"},
    ]
    two_crit_plan["methods"] = [
        dict(plan["methods"][0], id="V-01", criterion_id="AC-01"),
        dict(plan["methods"][0], id="V-02", criterion_id="AC-02"),
    ]
    two_crit_plan["checks"] = [
        dict(plan["checks"][0], id="C-01", method_refs=["V-01"]),
        {
            "id": "C-02",
            "argv": [sys.executable, "-B", "-m", "py_compile", "value.txt"],
            "cwd": ".",
            "timeout_seconds": 10,
            "expected_exit_code": 0,
            "method_refs": ["V-02"],
            "required_inputs": ["value.txt"],
            "environment": {"kind": "local", "image": None},
            "expectations": [{"kind": "stderr_absent", "path": None, "value": "Traceback"}],
        },
    ]
    with pytest.raises(Mark2Error) as exc_info:
        validate_plan(two_crit_plan)
    assert exc_info.value.code == "VERIFICATION_REQUIRED"
    assert exc_info.value.details["missing_criteria"] == ["AC-02"]

    # 4. Syntax check plus an actual qualifying check passes
    combined_plan = dict(plan)
    combined_plan["checks"] = [
        {
            "id": "C-01",
            "argv": [sys.executable, "-B", "-m", "py_compile", "value.txt"],
            "cwd": ".",
            "timeout_seconds": 10,
            "expected_exit_code": 0,
            "method_refs": ["V-01"],
            "required_inputs": ["value.txt"],
            "environment": {"kind": "local", "image": None},
            "expectations": [{"kind": "stderr_absent", "path": None, "value": "Traceback"}],
        },
        dict(plan["checks"][0], id="C-02", method_refs=["V-01"]),
    ]
    val = validate_plan(combined_plan)
    assert val["plan_hash"].startswith("sha256:")

    # 5. file_equals path missing from check required_inputs
    bad_inputs_plan = dict(plan)
    bad_inputs_plan["checks"] = [dict(plan["checks"][0], required_inputs=[])]
    with pytest.raises(Mark2Error) as exc_info:
        validate_plan(bad_inputs_plan)
    assert exc_info.value.code == "METHOD_INPUT"

    # 6. file_absent path in check required_inputs
    bad_absent_plan = dict(plan)
    bad_absent_plan["checks"] = [{
        "id": "C-01",
        "argv": [sys.executable, "-B", "-c", "pass"],
        "cwd": ".",
        "timeout_seconds": 10,
        "expected_exit_code": 0,
        "method_refs": ["V-01"],
        "required_inputs": ["value.txt"],
        "environment": {"kind": "local", "image": None},
        "expectations": [{"kind": "file_absent", "path": "value.txt", "value": "absent"}],
    }]
    with pytest.raises(Mark2Error) as exc_info:
        validate_plan(bad_absent_plan)
    assert exc_info.value.code == "METHOD_INPUT"

    # 7. file_absent path not in plan scope
    bad_scope_plan = dict(plan)
    bad_scope_plan["checks"] = [{
        "id": "C-01",
        "argv": [sys.executable, "-B", "-c", "pass"],
        "cwd": ".",
        "timeout_seconds": 10,
        "expected_exit_code": 0,
        "method_refs": ["V-01"],
        "required_inputs": [],
        "environment": {"kind": "local", "image": None},
        "expectations": [{"kind": "file_absent", "path": "outside.txt", "value": "absent"}],
    }]
    with pytest.raises(Mark2Error) as exc_info:
        validate_plan(bad_scope_plan)
    assert exc_info.value.code == "PLAN_SCOPE"


