"""Tests for compact-verification.v1 schema and compact bundle validation."""
from __future__ import annotations

import copy
import pytest

from mark2.contracts import validate
from mark2.errors import Mark2Error
from tests.gap1_helpers import exact_bundle


def test_exact_bundle_validates():
    bundle = exact_bundle()
    validated = validate(bundle, "compact-verification/v1")
    assert validated["schema"] == "compact-verification/v1"
    assert len(validated["checks"]) == 1
    assert len(validated["methods"]) == 1


def test_compact_verification_rejects_top_level_extras():
    bundle = exact_bundle()
    bundle["task_id"] = "12345"
    with pytest.raises(Mark2Error) as exc_info:
        validate(bundle, "compact-verification/v1")
    assert exc_info.value.code == "CONTRACT_INVALID"

    bundle = exact_bundle()
    bundle["unknown_field"] = "bad"
    with pytest.raises(Mark2Error) as exc_info:
        validate(bundle, "compact-verification/v1")
    assert exc_info.value.code == "CONTRACT_INVALID"


def test_compact_verification_rejects_empty_arrays():
    b1 = exact_bundle()
    b1["checks"] = []
    with pytest.raises(Mark2Error) as exc_info:
        validate(b1, "compact-verification/v1")
    assert exc_info.value.code == "CONTRACT_INVALID"

    b2 = exact_bundle()
    b2["methods"] = []
    with pytest.raises(Mark2Error) as exc_info:
        validate(b2, "compact-verification/v1")
    assert exc_info.value.code == "CONTRACT_INVALID"


def test_compact_verification_rejects_runtime_owned_method_fields():
    # Method templates must NOT contain schema, snapshot_ref, or result_receipt_refs
    bundle = exact_bundle()
    bundle["methods"][0]["schema"] = "verification-method/v1"
    with pytest.raises(Mark2Error) as exc_info:
        validate(bundle, "compact-verification/v1")
    assert exc_info.value.code == "CONTRACT_INVALID"

    bundle = exact_bundle()
    bundle["methods"][0]["snapshot_ref"] = "sha256:" + "0" * 64
    with pytest.raises(Mark2Error) as exc_info:
        validate(bundle, "compact-verification/v1")
    assert exc_info.value.code == "CONTRACT_INVALID"

    bundle = exact_bundle()
    bundle["methods"][0]["result_receipt_refs"] = []
    with pytest.raises(Mark2Error) as exc_info:
        validate(bundle, "compact-verification/v1")
    assert exc_info.value.code == "CONTRACT_INVALID"


def test_compact_verification_rejects_missing_required_method_fields():
    for field in [
        "oracle_source",
        "expected_observation",
        "counterexample_or_negative_control",
        "behavior_under_test",
        "criterion_id",
    ]:
        bundle = exact_bundle()
        del bundle["methods"][0][field]
        with pytest.raises(Mark2Error) as exc_info:
            validate(bundle, "compact-verification/v1")
        assert exc_info.value.code == "CONTRACT_INVALID"


def test_make_compact_plan_with_bundle(project):
    from mark2.state import Store
    from mark2.runtime import Runtime
    from mark2.controller import make_compact_plan

    store = Store(project)
    runtime = Runtime(store)
    started = runtime.start(
        "Update value.txt",
        [{"id": "AC-01", "statement": "value.txt is new"}],
        paths=["value.txt"],
        size="S",
        risk="low",
    )
    bundle = exact_bundle(path="value.txt", expected="new\n", criterion_id="AC-01")
    bundle_copy = copy.deepcopy(bundle)

    plan = make_compact_plan(store, started, paths=["value.txt"], verification=bundle)

    # Caller bundle is unmodified
    assert bundle == bundle_copy
    # Runtime method fields bound
    assert plan["methods"][0]["schema"] == "verification-method/v1"
    assert plan["methods"][0]["snapshot_ref"] == started["base_snapshot"]
    assert plan["methods"][0]["result_receipt_refs"] == []
    # Checks preserved
    assert plan["checks"][0]["id"] == "C-01"
    assert plan["checks"][0]["method_refs"] == ["V-01"]
    assert plan["checks"][0]["expectations"][0]["kind"] == "file_equals"


def test_make_compact_plan_conflicting_inputs(project):
    from mark2.state import Store
    from mark2.runtime import Runtime
    from mark2.controller import make_compact_plan

    store = Store(project)
    runtime = Runtime(store)
    started = runtime.start("test", [{"id": "AC-01", "statement": "test"}], paths=["value.txt"])
    bundle = exact_bundle()

    with pytest.raises(Mark2Error) as exc_info:
        make_compact_plan(store, started, paths=["value.txt"], verification=bundle, check_command="pytest")
    assert exc_info.value.code == "INPUT_CONFLICT"

    with pytest.raises(Mark2Error) as exc_info:
        make_compact_plan(store, started, paths=["value.txt"], verification=bundle, checks=[])
    assert exc_info.value.code == "INPUT_CONFLICT"


def test_make_compact_plan_no_invented_checks_or_defaults(project):
    from mark2.state import Store
    from mark2.runtime import Runtime
    from mark2.controller import make_compact_plan

    store = Store(project)
    runtime = Runtime(store)
    started = runtime.start("test", [{"id": "AC-01", "statement": "test"}], paths=["value.txt"])

    # No verification supplied -> raises VERIFICATION_REQUIRED
    with pytest.raises(Mark2Error) as exc_info:
        make_compact_plan(store, started, paths=["value.txt"])
    assert exc_info.value.code == "VERIFICATION_REQUIRED"

    # check_command alone without expectations/methods -> raises VERIFICATION_REQUIRED
    with pytest.raises(Mark2Error) as exc_info:
        make_compact_plan(store, started, paths=["value.txt"], check_command="pytest")
    assert exc_info.value.code == "VERIFICATION_REQUIRED"

    # checks without methods -> raises VERIFICATION_REQUIRED
    with pytest.raises(Mark2Error) as exc_info:
        make_compact_plan(store, started, paths=["value.txt"], checks=[{"id": "C-01", "argv": ["true"], "cwd": ".", "timeout_seconds": 10, "expected_exit_code": 0, "method_refs": ["V-01"], "required_inputs": [], "environment": {"kind": "local", "image": None}, "expectations": [{"kind": "stdout_contains", "path": None, "value": "OK"}]}])
    assert exc_info.value.code == "VERIFICATION_REQUIRED"


def test_make_compact_plan_multi_file_no_intermediate_checks(project):
    from mark2.state import Store
    from mark2.runtime import Runtime
    from mark2.controller import make_compact_plan

    store = Store(project)
    runtime = Runtime(store)
    started = runtime.start(
        "Update two files",
        [
            {"id": "AC-01", "statement": "value.txt is new"},
            {"id": "AC-02", "statement": "unrelated.txt is updated"},
        ],
        paths=["value.txt", "unrelated.txt"],
        size="S",
        risk="low",
    )
    b1 = exact_bundle(path="value.txt", expected="new\n", criterion_id="AC-01", check_id="C-01", method_id="V-01")
    b2 = exact_bundle(path="unrelated.txt", expected="preserve\n", criterion_id="AC-02", check_id="C-02", method_id="V-02")
    bundle = {
        "schema": "compact-verification/v1",
        "checks": [b1["checks"][0], b2["checks"][0]],
        "methods": [b1["methods"][0], b2["methods"][0]],
    }

    plan = make_compact_plan(store, started, paths=["value.txt", "unrelated.txt"], verification=bundle)

    # Exactly the supplied checks and methods (no extra invented checks!)
    assert len(plan["checks"]) == 2
    assert {c["id"] for c in plan["checks"]} == {"C-01", "C-02"}
    assert len(plan["methods"]) == 2
    assert {m["id"] for m in plan["methods"]} == {"V-01", "V-02"}

    # W-1 and W-2 checks are assigned to matching path requirements
    tasks = {t["id"]: t for t in plan["tasks"]}
    assert tasks["W-1"]["checks"] == ["C-01"]
    assert tasks["W-2"]["checks"] == ["C-02"]


def test_run_missing_verification_preserves_task_without_execution(project):
    from mark2.state import Store
    from mark2.controller import run
    from tests.gap1_helpers import assert_no_execution
    from tests.test_compact_controller import TrackingWorker
    from tests.test_dispatch import route

    store = Store(project)
    worker = TrackingWorker(project, {"value.txt": "WRONG\n"})
    result = run(
        store,
        "Update value.txt",
        ["value.txt contains new"],
        paths=["value.txt"],
        authority_source="offline operator test authority",
        execution_mode="local",
        routes=[route("implementer", risk="low", effort="low")],
        provider_factory=lambda _: worker,
    )

    assert result["status"] == "NEEDS_VERIFICATION"
    assert result["stage"] == "NEEDS_VERIFICATION"
    task_id = result["task_id"]
    assert store.task(task_id)["status"] == "READY"
    assert result["completion_state"]["accepted"] is False
    assert result["missing_verification"]
    assert "plan --file" in result["next_action"] or "plan" in result["next_action"]
    assert "authorize" in result["next_action"]
    assert len(worker.calls) == 0
    assert_no_execution(store, task_id)


def test_cli_verification_file_parsing_and_execution(project, tmp_path):
    import json
    from mark2.cli import execute, parser

    vfile = tmp_path / "verification.json"
    bundle = exact_bundle(path="value.txt", expected="new\n", criterion_id="AC-01")
    vfile.write_text(json.dumps(bundle))

    # Case 1: valid bundle file executes and prepares plan
    args = parser().parse_args([
        "run",
        "--project", str(project),
        "--objective", "Change value.txt to new",
        "--criterion", "value.txt is new",
        "--path", "value.txt",
        "--verification-file", str(vfile),
    ])
    res = execute(args)
    assert res["status"] in {"AWAITING_AUTHORIZATION", "WAITING_APPROVAL"}
    assert res["completion_state"]["plan_hash"]

    # Case 2: missing verification file raises FILE_NOT_FOUND
    missing_file = tmp_path / "nonexistent.json"
    args_missing = parser().parse_args([
        "run",
        "--project", str(project),
        "--objective", "Change value.txt to new",
        "--criterion", "value.txt is new",
        "--path", "value.txt",
        "--verification-file", str(missing_file),
    ])
    with pytest.raises(Mark2Error) as exc_info:
        execute(args_missing)
    assert exc_info.value.code == "FILE_NOT_FOUND"

    # Case 3: invalid JSON raises JSON_INVALID
    bad_json = tmp_path / "bad.json"
    bad_json.write_text("{not valid json")
    args_bad = parser().parse_args([
        "run",
        "--project", str(project),
        "--objective", "Change value.txt to new",
        "--criterion", "value.txt is new",
        "--path", "value.txt",
        "--verification-file", str(bad_json),
    ])
    with pytest.raises(Mark2Error) as exc_info:
        execute(args_bad)
    assert exc_info.value.code == "JSON_INVALID"

    # Case 4: no verification returns NEEDS_VERIFICATION
    args_none = parser().parse_args([
        "run",
        "--project", str(project),
        "--objective", "Change value.txt to new",
        "--criterion", "value.txt is new",
        "--path", "value.txt",
    ])
    res_none = execute(args_none)
    assert res_none["status"] == "NEEDS_VERIFICATION"
    assert res_none["missing_verification"]

    # Case 5: command-only invocation returns NEEDS_VERIFICATION
    args_cmd = parser().parse_args([
        "run",
        "--project", str(project),
        "--objective", "Change value.txt to new",
        "--criterion", "value.txt is new",
        "--path", "value.txt",
        "--check-command", "pytest",
    ])
    res_cmd = execute(args_cmd)
    assert res_cmd["status"] == "NEEDS_VERIFICATION"
    assert res_cmd["missing_verification"]

    # Case 6: conflict --verification-file with --check-command
    args_conflict = parser().parse_args([
        "run",
        "--project", str(project),
        "--objective", "Change value.txt to new",
        "--criterion", "value.txt is new",
        "--path", "value.txt",
        "--verification-file", str(vfile),
        "--check-command", "pytest",
    ])
    with pytest.raises(Mark2Error) as exc_info:
        execute(args_conflict)
    assert exc_info.value.code == "INPUT_CONFLICT"



