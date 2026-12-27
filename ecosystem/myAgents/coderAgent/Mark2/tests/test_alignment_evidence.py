"""Tests for alignment/v2 schema, packets, templates, and validation."""
from __future__ import annotations

import copy
import pytest

from mark2.contracts import validate
from mark2.errors import Mark2Error


def sample_v2_blocked_draft():
    return {
        "schema": "alignment/v2",
        "packet_ref": "sha256:" + "a" * 64,
        "original_request_hash": "sha256:" + "b" * 64,
        "steering_version": 0,
        "verdict": "BLOCKED",
        "unresolved_issues": ["A separate intent assessment is required."],
        "criterion_results": [
            {
                "id": "AC-01",
                "status": "blocked",
                "evidence": [],
                "rationale": None,
                "source_refs": [],
                "limitations": [],
            }
        ],
    }


def sample_v2_pass():
    return {
        "schema": "alignment/v2",
        "packet_ref": "sha256:" + "a" * 64,
        "original_request_hash": "sha256:" + "b" * 64,
        "steering_version": 0,
        "verdict": "PASS",
        "unresolved_issues": [],
        "criterion_results": [
            {
                "id": "AC-01",
                "status": "satisfied",
                "evidence": [
                    {
                        "receipt_ref": "sha256:" + "c" * 64,
                        "observation_indexes": [0],
                    }
                ],
                "rationale": "Matches requested value.txt content exactly.",
                "source_refs": ["sha256:" + "d" * 64],
                "limitations": [],
            }
        ],
    }


def test_schema_validates_blocked_and_pass():
    blocked = sample_v2_blocked_draft()
    assert validate(blocked, "alignment/v2")["verdict"] == "BLOCKED"

    passed = sample_v2_pass()
    assert validate(passed, "alignment/v2")["verdict"] == "PASS"


def test_schema_rejects_extra_fields():
    doc = sample_v2_pass()
    doc["extra"] = "bad"
    with pytest.raises(Mark2Error) as exc_info:
        validate(doc, "alignment/v2")
    assert exc_info.value.code == "CONTRACT_INVALID"

    doc2 = sample_v2_pass()
    doc2["criterion_results"][0]["extra"] = "bad"
    with pytest.raises(Mark2Error) as exc_info:
        validate(doc2, "alignment/v2")
    assert exc_info.value.code == "CONTRACT_INVALID"


def test_schema_rejects_invalid_refs():
    for bad_ref in ["not-a-hash", "sha256:123", "sha256:" + "A" * 64]:
        doc = sample_v2_pass()
        doc["packet_ref"] = bad_ref
        with pytest.raises(Mark2Error):
            validate(doc, "alignment/v2")

        doc2 = sample_v2_pass()
        doc2["criterion_results"][0]["evidence"][0]["receipt_ref"] = bad_ref
        with pytest.raises(Mark2Error):
            validate(doc2, "alignment/v2")


def test_schema_rejects_unsupported_status():
    doc = sample_v2_pass()
    doc["criterion_results"][0]["status"] = "unsatisfied"  # Not in satisfied/blocked/deferred
    with pytest.raises(Mark2Error):
        validate(doc, "alignment/v2")


def test_schema_rejects_empty_observation_indexes():
    doc = sample_v2_pass()
    doc["criterion_results"][0]["evidence"][0]["observation_indexes"] = []
    with pytest.raises(Mark2Error):
        validate(doc, "alignment/v2")


def test_alignment_packet_and_template(project):
    from mark2.alignment import alignment_packet, alignment_template
    from mark2.controller import make_compact_plan, create_alignment
    from mark2.runtime import Runtime
    from mark2.state import Store
    from mark2.tools import Gateway
    from mark2.util import digest
    from tests.gap1_helpers import exact_bundle

    store = Store(project)
    runtime = Runtime(store)
    started = runtime.start(
        "Update value.txt",
        [{"id": "AC-01", "statement": "value.txt is new"}],
        paths=["value.txt"],
        size="S",
        risk="low",
    )
    task_id = started["task_id"]
    bundle = exact_bundle(path="value.txt", expected="new\n", criterion_id="AC-01")
    plan = make_compact_plan(store, started, paths=["value.txt"], verification=bundle)
    pin = runtime.submit_plan(plan)["plan_hash"]
    runtime.authorize(task_id, pin, source="test", execution_mode="local")

    gateway = Gateway(store, task_id)
    gateway.perform("w1", "implementer", "W-1", "patch.apply", {
        "path": "value.txt",
        "before_hash": digest(b"old\n"),
        "content": "new\n",
    })
    r1 = gateway.perform("c1", "test_executor", "verification", "tests.run", {"check_id": "C-01"})

    # 1. Packet hash stability across rereads
    p1 = alignment_packet(store, task_id)
    p2 = alignment_packet(store, task_id)
    assert p1["packet_ref"] == p2["packet_ref"]
    assert p1["packet"]["original_request_hash"] == started["brief"]["original_request_hash"]

    # 2. Template is BLOCKED with null rationales
    draft = alignment_template(store, task_id)
    assert draft["verdict"] == "BLOCKED"
    assert draft["packet_ref"] == p1["packet_ref"]
    assert all(r["status"] == "blocked" and r["rationale"] is None for r in draft["criterion_results"])

    # 3. create_alignment compatibility wrapper
    assert create_alignment(store, task_id)["verdict"] == "BLOCKED"
    with pytest.raises(Mark2Error) as exc_info:
        create_alignment(store, task_id, verdict="PASS")
    assert exc_info.value.code == "ALIGNMENT_JUDGMENT_REQUIRED"


def test_validate_alignment_rejections_and_success(project):
    from mark2.alignment import alignment_packet, validate_alignment
    from mark2.controller import make_compact_plan
    from mark2.runtime import Runtime
    from mark2.state import Store
    from mark2.tools import Gateway
    from mark2.util import digest
    from tests.gap1_helpers import exact_bundle

    store = Store(project)
    runtime = Runtime(store)
    started = runtime.start(
        "Update value.txt",
        [{"id": "AC-01", "statement": "value.txt is new"}],
        paths=["value.txt"],
        size="S",
        risk="low",
    )
    task_id = started["task_id"]
    bundle = exact_bundle(path="value.txt", expected="new\n", criterion_id="AC-01")
    plan = make_compact_plan(store, started, paths=["value.txt"], verification=bundle)
    pin = runtime.submit_plan(plan)["plan_hash"]
    runtime.authorize(task_id, pin, source="test", execution_mode="local")

    gateway = Gateway(store, task_id)
    gateway.perform("w1", "implementer", "W-1", "patch.apply", {
        "path": "value.txt",
        "before_hash": digest(b"old\n"),
        "content": "new\n",
    })
    r1 = gateway.perform("c1", "test_executor", "verification", "tests.run", {"check_id": "C-01"})
    receipt_ref = r1["receipt"]

    info = alignment_packet(store, task_id)
    packet_ref = info["packet_ref"]
    packet = info["packet"]

    valid_judgment = {
        "schema": "alignment/v2",
        "packet_ref": packet_ref,
        "original_request_hash": packet["original_request_hash"],
        "steering_version": 0,
        "verdict": "PASS",
        "unresolved_issues": [],
        "criterion_results": [
            {
                "id": "AC-01",
                "status": "satisfied",
                "evidence": [
                    {"receipt_ref": receipt_ref, "observation_indexes": [0]}
                ],
                "rationale": "value.txt contains exactly new newline as required",
                "source_refs": [packet["diff_ref"]],
                "limitations": [],
            }
        ],
    }

    # 1. Successful validation
    res = validate_alignment(store, task_id, valid_judgment, evidence={})
    assert res["judgment_ref"].startswith("sha256:")
    assert res["packet_ref"] == packet_ref

    # 2. Reject v1
    v1_doc = {"schema": "alignment/v1", "original_request_hash": packet["original_request_hash"], "steering_version": 0, "verdict": "PASS", "criterion_results": []}
    with pytest.raises(Mark2Error) as exc_info:
        validate_alignment(store, task_id, v1_doc, evidence={})
    assert exc_info.value.code == "ALIGNMENT_VERSION_REQUIRED"

    # 3. Reject stale packet_ref
    bad_p = copy.deepcopy(valid_judgment)
    bad_p["packet_ref"] = "sha256:" + "0" * 64
    with pytest.raises(Mark2Error) as exc_info:
        validate_alignment(store, task_id, bad_p, evidence={})
    assert exc_info.value.code == "ALIGNMENT_STALE"

    # 4. Reject BLOCKED verdict
    blocked_j = copy.deepcopy(valid_judgment)
    blocked_j["verdict"] = "BLOCKED"
    with pytest.raises(Mark2Error) as exc_info:
        validate_alignment(store, task_id, blocked_j, evidence={})
    assert exc_info.value.code == "ALIGNMENT_FAILED"

    # 5. Reject unresolved issues
    issue_j = copy.deepcopy(valid_judgment)
    issue_j["unresolved_issues"] = ["Something is not right"]
    with pytest.raises(Mark2Error) as exc_info:
        validate_alignment(store, task_id, issue_j, evidence={})
    assert exc_info.value.code == "ALIGNMENT_FAILED"

    # 6. Reject blank rationale
    blank_r = copy.deepcopy(valid_judgment)
    blank_r["criterion_results"][0]["rationale"] = "   "
    with pytest.raises(Mark2Error) as exc_info:
        validate_alignment(store, task_id, blank_r, evidence={})
    assert exc_info.value.code == "ALIGNMENT_FAILED"

    # 7. Reject empty source_refs
    no_src = copy.deepcopy(valid_judgment)
    no_src["criterion_results"][0]["source_refs"] = []
    with pytest.raises(Mark2Error) as exc_info:
        validate_alignment(store, task_id, no_src, evidence={})
    assert exc_info.value.code == "ALIGNMENT_FAILED"

    # 8. Reject invalid source citation
    bad_src = copy.deepcopy(valid_judgment)
    bad_src["criterion_results"][0]["source_refs"] = ["sha256:" + "9" * 64]
    with pytest.raises(Mark2Error) as exc_info:
        validate_alignment(store, task_id, bad_src, evidence={})
    assert exc_info.value.code == "ALIGNMENT_EVIDENCE"

    # 9. Reject unrelated receipt
    bad_rec = copy.deepcopy(valid_judgment)
    bad_rec["criterion_results"][0]["evidence"][0]["receipt_ref"] = "sha256:" + "8" * 64
    with pytest.raises(Mark2Error) as exc_info:
        validate_alignment(store, task_id, bad_rec, evidence={})
    assert exc_info.value.code == "ALIGNMENT_EVIDENCE"

    # 10. Reject non-qualifying/invalid observation index
    bad_idx = copy.deepcopy(valid_judgment)
    bad_idx["criterion_results"][0]["evidence"][0]["observation_indexes"] = [99]
    with pytest.raises(Mark2Error) as exc_info:
        validate_alignment(store, task_id, bad_idx, evidence={})
    assert exc_info.value.code == "ALIGNMENT_EVIDENCE"


def test_run_and_continue_alignment_flow(project):
    from mark2.alignment import alignment_packet
    from mark2.controller import run, continue_task
    from mark2.state import Store
    from tests.gap1_helpers import exact_bundle
    from tests.test_compact_controller import TrackingWorker
    from tests.test_dispatch import route

    store = Store(project)
    worker = TrackingWorker(project, {"value.txt": "new\n"})
    bundle = exact_bundle(path="value.txt", expected="new\n", criterion_id="AC-01")

    # 1. run with auto_align=True stops at AWAITING_ALIGNMENT and exposes draft without auto-accepting
    res = run(
        store,
        "Update value.txt",
        ["value.txt is new"],
        paths=["value.txt"],
        verification=bundle,
        authority_source="test operator authority",
        execution_mode="local",
        routes=[route("implementer", risk="low", effort="low")],
        provider_factory=lambda _: worker,
        auto_align=True,
    )
    assert res["stage"] == "AWAITING_ALIGNMENT"
    assert res["completion_state"]["accepted"] is False
    assert res["alignment_packet_ref"]
    assert res["alignment_template"]["verdict"] == "BLOCKED"
    initial_calls = len(worker.calls)
    assert initial_calls > 0

    task_id = res["task_id"]

    # 2. Repeated continue without alignment judgment stays at AWAITING_ALIGNMENT with zero new worker calls
    cont_res = continue_task(
        store,
        task_id,
        routes=[route("implementer", risk="low", effort="low")],
        provider_factory=lambda _: worker,
        auto_align=True,
    )
    assert cont_res["stage"] == "AWAITING_ALIGNMENT"
    assert cont_res["completion_state"]["accepted"] is False
    assert len(worker.calls) == initial_calls

    # 3. Explicit v2 alignment supplied closes out without extra worker calls
    info = alignment_packet(store, task_id)
    passed_receipt = res["checks"]["C-01"]["receipt"]
    valid_judgment = {
        "schema": "alignment/v2",
        "packet_ref": info["packet_ref"],
        "original_request_hash": info["packet"]["original_request_hash"],
        "steering_version": 0,
        "verdict": "PASS",
        "unresolved_issues": [],
        "criterion_results": [
            {
                "id": "AC-01",
                "status": "satisfied",
                "evidence": [
                    {"receipt_ref": passed_receipt, "observation_indexes": [0]}
                ],
                "rationale": "value.txt contains new newline",
                "source_refs": [info["packet"]["diff_ref"]],
                "limitations": [],
            }
        ],
    }

    final_res = continue_task(
        store,
        task_id,
        routes=[route("implementer", risk="low", effort="low")],
        provider_factory=lambda _: worker,
        alignment=valid_judgment,
    )
    assert final_res["status"] == "SIMULATED"
    assert len(worker.calls) == initial_calls


