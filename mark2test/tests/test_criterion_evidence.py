"""Tests for criterion_evidence mapping and eligibility."""
from __future__ import annotations

import json
import sys
import pytest

from mark2.evidence import criterion_evidence
from mark2.state import Store
from mark2.runtime import Runtime
from mark2.tools import Gateway
from mark2.util import digest
from tests.conftest import prepared, authorized, write_new, run_check
from tests.gap1_helpers import exact_bundle


def test_criterion_evidence_mapping_two_criteria(project):
    store = Store(project)
    runtime = Runtime(store)
    started = runtime.start(
        "Update two criteria",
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
    from mark2.controller import make_compact_plan
    plan = make_compact_plan(store, started, paths=["value.txt", "unrelated.txt"], verification=bundle)
    pin = runtime.submit_plan(plan)["plan_hash"]
    runtime.authorize(started["task_id"], pin, source="test authority", execution_mode="local")

    gateway = Gateway(store, started["task_id"])
    gateway.perform("w1", "implementer", "W-1", "patch.apply", {
        "path": "value.txt",
        "before_hash": digest(b"old\n"),
        "content": "new\n",
    })
    # Run C-01 only
    r1 = gateway.perform("c1", "test_executor", "verification", "tests.run", {"check_id": "C-01"})
    assert r1["details"]["verification"]["passed"] is True

    task = store.task(started["task_id"])
    body = json.loads(task["body"])
    evidence = criterion_evidence(store, started["task_id"], body, plan)

    # AC-01 has C-01 receipt and observation index 0
    assert len(evidence["AC-01"]) == 1
    assert evidence["AC-01"][0]["check_id"] == "C-01"
    assert evidence["AC-01"][0]["receipt_ref"] == r1["receipt"]
    assert evidence["AC-01"][0]["observation_indexes"] == [0]

    # AC-02 is present as a key with an empty list (C-02 has not run yet)
    assert "AC-02" in evidence
    assert evidence["AC-02"] == []

    # Now run C-02
    r2 = gateway.perform("c2", "test_executor", "verification", "tests.run", {"check_id": "C-02"})
    assert r2["details"]["verification"]["passed"] is True

    evidence2 = criterion_evidence(store, started["task_id"], body, plan)
    assert len(evidence2["AC-01"]) == 1
    assert evidence2["AC-01"][0]["check_id"] == "C-01"
    assert len(evidence2["AC-02"]) == 1
    assert evidence2["AC-02"][0]["check_id"] == "C-02"
    assert evidence2["AC-02"][0]["receipt_ref"] == r2["receipt"]
    assert evidence2["AC-02"][0]["observation_indexes"] == [0]


def test_criterion_evidence_excludes_syntax_and_smoke(project):
    store, runtime, started, plan = prepared(project)
    # Add a syntax check to the plan alongside C-01
    plan["methods"].append({
        "schema": "verification-method/v1",
        "id": "V-SYNTAX",
        "criterion_id": "AC-01",
        "behavior_under_test": "compilation",
        "method_kind": "source_review",
        "oracle_source": {"kind": "user_requirement", "ref": "task:AC-01", "hash": digest(b"syntax")},
        "required_inputs": ["value.txt"],
        "fixture_or_environment": "local",
        "expected_observation": "no traceback",
        "counterexample_or_negative_control": "syntax error fails",
        "coverage_limits": ["syntax only"],
        "independence_level": "requirement_based",
        "snapshot_ref": started["base_snapshot"],
        "result_receipt_refs": [],
    })
    plan["checks"].append({
        "id": "C-SYNTAX",
        "argv": [sys.executable, "-B", "-m", "py_compile", "value.txt"],
        "cwd": ".",
        "timeout_seconds": 10,
        "expected_exit_code": 0,
        "method_refs": ["V-SYNTAX"],
        "required_inputs": ["value.txt"],
        "environment": {"kind": "local", "image": None},
        "expectations": [{"kind": "stderr_absent", "path": None, "value": "Traceback"}],
    })
    pin = runtime.submit_plan(plan)["plan_hash"]
    runtime.authorize(started["task_id"], pin, source="test", execution_mode="local")

    gateway = Gateway(store, started["task_id"])
    r_syntax = gateway.perform("c-syn", "test_executor", "verification", "tests.run", {"check_id": "C-SYNTAX"})
    assert r_syntax["details"]["verification"]["passed"] is True

    task = store.task(started["task_id"])
    body = json.loads(task["body"])
    evidence = criterion_evidence(store, started["task_id"], body, plan)

    # Syntax check has no qualifying observations, so evidence for AC-01 must be empty
    assert evidence["AC-01"] == []
