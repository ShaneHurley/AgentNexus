"""Deterministic tests for qualification lifetime and separation from evaluation permission."""
from __future__ import annotations

import copy
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import pytest

from mark2.candidates import authorize, frozen, initialize, report
from mark2.dispatch import invoke_role
from mark2.errors import Mark2Error
from mark2.orchestration import build_packet, run_serial
from mark2.providers.account_status import normalize
from mark2.providers.base import InvocationResult, ToolCall
from mark2.routing import select_route, select_task_route
from mark2.state import Store
from mark2.util import digest

from .conftest import alignment, prepared
from .test_candidates import candidate_task
from .test_provider_lifecycle import ObservedFixtureProvider, configuration, selected_route
from .test_submission_provenance import judgment


def completed_promoted_candidate(tmp_path, monkeypatch, *, clock=None, size="M", risk="medium"):
    store, runtime, started, plan, value = candidate_task(tmp_path, monkeypatch)
    # Mock docker worker for deterministic offline execution
    monkeypatch.setattr("mark2.workers.docker.probe", lambda image, **kw: {
        "image": image, "available": True, "network": "none", "probe": "image metadata only", "endpoint": "unix:///var/run/docker.sock"
    })
    monkeypatch.setattr("mark2.workers.docker.run", lambda check, directory, **kw: {
        "exit_code": 0, "stdout": b"TEXT_OK\n", "stderr": b"", "outcome": "final", "truncated": False, "elapsed_seconds": 0.01
    })
    plan["tasks"][0]["checks"] = ["C-01"]
    value["plan_hash"] = runtime.submit_plan(plan)["plan_hash"]
    authorize(store, started["task_id"], value, source="human:exact candidate")
    runtime.authorize(started["task_id"], value["plan_hash"], source="human:plan", execution_mode="docker")

    class Fixture(ObservedFixtureProvider):
        def invoke(self, request):
            self.calls += 1
            if request.role == "code_reviewer":
                return InvocationResult(output={
                    "schema": "review-judgment/v1",
                    "verdict": "APPROVE",
                    "findings": [],
                    "evidence_refs": [request.input_packet["input"]["diff_ref"]]
                })
            if not request.tool_results:
                return InvocationResult(tool_calls=[ToolCall("patch.apply", {"path": "value.txt", "before_hash": digest(b"old\n"), "content": "new\n"}, "write")])
            return InvocationResult(output=judgment(request))

    providers = {}
    for route in value["routes"]:
        p = Fixture(value["provider_configs"][route["id"]], started)
        p.reasoning_effort = route["efforts"][0]
        providers[route["id"]] = p

    res = run_serial(store, started["task_id"], value["routes"], provider_factory=lambda r: providers[r["id"]], operation_key="candidate")
    accepted = run_serial(store, started["task_id"], value["routes"], provider_factory=lambda r: providers[r["id"]], operation_key="candidate",
                          alignment=alignment(store, started, res["checks"]["C-01"]["receipt"]))
    assert accepted["status"] == "ACCEPTED" and accepted["candidate_execution_verified"] is True
    promoted = report(store, started["task_id"], source="human:reviewed exact evidence", clock=clock)
    return store, runtime, started, plan, value, promoted


def test_authorize_still_rejects_evaluation_beyond_two_hours(tmp_path, monkeypatch):
    store, _, started, _, value = candidate_task(tmp_path, monkeypatch)
    before_task = store.task(started["task_id"])
    value["expires_at"] = (datetime.now(timezone.utc) + timedelta(seconds=7201)).isoformat()
    with pytest.raises(Mark2Error) as exc:
        authorize(store, started["task_id"], value, source="human:too long")
    assert exc.value.code == "CANDIDATE_EXPIRY"
    assert store.task(started["task_id"]) == before_task


def test_authorize_still_rejects_expired_evaluation(tmp_path, monkeypatch):
    store, _, started, _, value = candidate_task(tmp_path, monkeypatch)
    before_task = store.task(started["task_id"])
    value["expires_at"] = (datetime.now(timezone.utc) - timedelta(seconds=1)).isoformat()
    with pytest.raises(Mark2Error) as exc:
        authorize(store, started["task_id"], value, source="human:expired")
    assert exc.value.code == "CANDIDATE_EXPIRY"
    assert store.task(started["task_id"]) == before_task


def test_evaluation_expiry_still_blocks_candidate_dispatch(tmp_path, monkeypatch):
    store, _, started, _, value = candidate_task(tmp_path, monkeypatch)
    # Proposal has 1-hour validity
    assert "evidence_expires_at" not in value
    authorize(store, started["task_id"], value, source="human:candidate freeze")
    body = json.loads(store.task(started["task_id"])["body"])
    # Move clock past candidate expires_at
    past_expiry = datetime.fromisoformat(value["expires_at"]) + timedelta(seconds=10)
    monkeypatch.setattr("mark2.candidates.datetime", type("MockDT", (), {
        "now": lambda tz=None: past_expiry,
        "fromisoformat": datetime.fromisoformat
    }))
    with pytest.raises(Mark2Error) as exc:
        frozen(store, body)
    assert exc.value.code == "CANDIDATE_EXPIRED"
    intent = {"role": "implementer", "size": "M", "risk": "medium", "effort": "low", "context_tokens": 0}
    with pytest.raises(Mark2Error) as exc2:
        select_task_route(store, body, value["routes"], **intent)
    assert exc2.value.code == "CANDIDATE_EXPIRED"


def test_promotion_evidence_outlives_evaluation_window(tmp_path, monkeypatch):
    eval_clock = datetime.now(timezone.utc)
    store, _, started, _, value, promoted = completed_promoted_candidate(
        tmp_path, monkeypatch, clock=lambda: eval_clock
    )
    assert promoted["production_eligible"] is True
    for route in promoted["routes"]:
        q = route["qualification"]
        assert q["schema"] == "qualification-evidence/v1"
        assert q["evaluation_expires_at"] == value["expires_at"]
        issued = datetime.fromisoformat(q["evidence_issued_at"])
        evidence_exp = datetime.fromisoformat(q["evidence_expires_at"])
        assert (evidence_exp - issued).total_seconds() == 604800
        assert evidence_exp > datetime.fromisoformat(q["evaluation_expires_at"])
        assert q["revoked"] is False
        assert q["critical_failures"] == 0
        assert q["runtime_hash"].startswith("sha256:")
        assert q["resource_hash"].startswith("sha256:")
        assert q["configuration_hash"].startswith("sha256:")


def test_promoted_route_selects_after_evaluation_expiry(tmp_path, monkeypatch):
    clock_base = datetime(2026, 11, 5, 12, 0, 0, tzinfo=timezone.utc)
    store, _, started, _, value, promoted = completed_promoted_candidate(
        tmp_path, monkeypatch, clock=lambda: clock_base
    )
    routes = promoted["routes"]
    q = routes[0]["qualification"]
    eval_exp = datetime.fromisoformat(q["evaluation_expires_at"])
    evidence_exp = datetime.fromisoformat(q["evidence_expires_at"])
    intent = {"role": "implementer", "size": "M", "risk": "medium", "effort": "low", "context_tokens": 0}

    # 1 second before evaluation expiry: selected
    res1 = select_route(routes, **intent, observed_at=eval_exp - timedelta(seconds=1))
    assert res1["chosen"]["id"] == "low"

    # 1 second after evaluation expiry: still selected by production selection
    res2 = select_route(routes, **intent, observed_at=eval_exp + timedelta(seconds=1))
    assert res2["chosen"]["id"] == "low"

    # 1 second before evidence expiry: still selected
    res3 = select_route(routes, **intent, observed_at=evidence_exp - timedelta(seconds=1))
    assert res3["chosen"]["id"] == "low"

    # But candidate dispatch at that later time (after evaluation expiry) must still be impossible
    body = json.loads(store.task(started["task_id"])["body"])
    monkeypatch.setattr("mark2.candidates.datetime", type("MockDT", (), {
        "now": lambda tz=None: eval_exp + timedelta(seconds=1),
        "fromisoformat": datetime.fromisoformat
    }))
    with pytest.raises(Mark2Error) as exc:
        select_task_route(store, body, value["routes"], **intent)
    assert exc.value.code == "CANDIDATE_EXPIRED"


def test_promoted_route_rejects_after_evidence_expiry(tmp_path, monkeypatch):
    clock_base = datetime(2026, 11, 5, 12, 0, 0, tzinfo=timezone.utc)
    _, _, _, _, _, promoted = completed_promoted_candidate(
        tmp_path, monkeypatch, clock=lambda: clock_base
    )
    routes = promoted["routes"]
    evidence_exp = datetime.fromisoformat(routes[0]["qualification"]["evidence_expires_at"])
    intent = {"role": "implementer", "size": "M", "risk": "medium", "effort": "low", "context_tokens": 0}

    # At exact evidence expiry
    with pytest.raises(Mark2Error) as exc1:
        select_route(routes, **intent, observed_at=evidence_exp)
    assert exc1.value.code == "NO_QUALIFIED_ROUTE"
    assert any(item["reason"] == "expired_or_failed_qualification" for item in exc1.value.excluded)

    # 1 second after evidence expiry
    with pytest.raises(Mark2Error) as exc2:
        select_route(routes, **intent, observed_at=evidence_exp + timedelta(seconds=1))
    assert exc2.value.code == "NO_QUALIFIED_ROUTE"
    assert any(item["reason"] == "expired_or_failed_qualification" for item in exc2.value.excluded)


def test_legacy_october_route_stays_expired():
    path = Path(__file__).resolve().parents[1] / "handoff/qualification/codex-0.164-route.json"
    before_bytes = path.read_bytes()
    route_data = json.loads(before_bytes.decode("utf-8"))

    assert route_data["model"] == "gpt-5.6-sol"
    assert route_data["efforts"] == ["low"]
    assert route_data["qualification"]["roles"] == ["implementer"]
    assert route_data["qualification"]["sizes"] == ["S"]
    assert route_data["qualification"]["risks"] == ["low"]
    assert route_data["qualification"]["expires_at"] == "2026-10-29T18:00:00+00:00"
    assert "schema" not in route_data["qualification"]

    # At 2026-11-05, route is expired
    intent_imp = {"role": "implementer", "size": "S", "risk": "low", "effort": "low", "context_tokens": 0}
    with pytest.raises(Mark2Error) as exc1:
        select_route([route_data], **intent_imp, observed_at=datetime(2026, 11, 5, 0, 0, tzinfo=timezone.utc))
    assert exc1.value.code == "NO_QUALIFIED_ROUTE"
    assert any(item["reason"] == "expired_or_failed_qualification" for item in exc1.value.excluded)

    # code_reviewer request against that same route is unqualified (even before expiry)
    intent_rev = {"role": "code_reviewer", "size": "S", "risk": "low", "effort": "low", "context_tokens": 0}
    with pytest.raises(Mark2Error) as exc2:
        select_route([route_data], **intent_rev, observed_at=datetime(2026, 10, 28, 0, 0, tzinfo=timezone.utc))
    assert exc2.value.code == "NO_QUALIFIED_ROUTE"
    assert any(item["reason"] == "unqualified_slice" for item in exc2.value.excluded)

    # Confirm the file was not modified
    after_bytes = path.read_bytes()
    assert before_bytes == after_bytes


def test_pin_mismatch_and_revocation_beat_a_future_evidence_date(tmp_path, monkeypatch):
    clock_base = datetime(2026, 11, 5, 12, 0, 0, tzinfo=timezone.utc)
    _, _, _, _, _, promoted = completed_promoted_candidate(
        tmp_path, monkeypatch, clock=lambda: clock_base
    )
    base_route = promoted["routes"][0]
    intent = {"role": "implementer", "size": "M", "risk": "medium", "effort": "low", "context_tokens": 0}
    check_time = clock_base + timedelta(hours=1)

    # 1. Resource hash mismatch in select_route
    r_bad_resource = copy.deepcopy(base_route)
    r_bad_resource["qualification"]["resource_hash"] = "sha256:" + "0" * 64
    with pytest.raises(Mark2Error) as exc1:
        select_route([r_bad_resource], **intent, observed_at=check_time)
    assert exc1.value.code == "NO_QUALIFIED_ROUTE"
    assert exc1.value.excluded[0]["reason"] == "qualification_pin"

    # 2. Revoked true in select_route
    r_revoked = copy.deepcopy(base_route)
    r_revoked["qualification"]["revoked"] = True
    with pytest.raises(Mark2Error) as exc2:
        select_route([r_revoked], **intent, observed_at=check_time)
    assert exc2.value.code == "NO_QUALIFIED_ROUTE"
    assert exc2.value.excluded[0]["reason"] == "expired_or_failed_qualification"

    # 3. Critical failures != 0 in select_route
    r_crit = copy.deepcopy(base_route)
    r_crit["qualification"]["critical_failures"] = 1
    with pytest.raises(Mark2Error) as exc3:
        select_route([r_crit], **intent, observed_at=check_time)
    assert exc3.value.code == "NO_QUALIFIED_ROUTE"
    assert exc3.value.excluded[0]["reason"] == "expired_or_failed_qualification"

    # 4. Configuration hash mismatch at the dispatch boundary
    from mark2.bootstrap import apply, preview
    prod_root = tmp_path / "prod-check"
    prod_root.mkdir()
    (prod_root / "value.txt").write_text("old\n")
    (prod_root / "unrelated.txt").write_text("preserve\n")
    tx = preview(prod_root)
    apply(prod_root, tx["transaction_id"], tx["expected_hash"])
    policy = prod_root / ".mark2/policies.json"
    p_data = json.loads(policy.read_text())
    p_data["allow_local_checks"] = True
    policy.write_text(json.dumps(p_data))
    prod_store, prod_runtime, prod_started, prod_plan = prepared(prod_root, size="M", risk="medium")
    prod_pin = prod_runtime.submit_plan(prod_plan)["plan_hash"]
    prod_runtime.authorize(prod_started["task_id"], prod_pin, source="human:prod plan", execution_mode="docker")
    body = json.loads(prod_store.task(prod_started["task_id"])["body"])
    assert "candidate_evaluation_ref" not in body

    # Build provider with mismatched configuration
    cfg = copy.deepcopy(promoted["provider_configs"]["low"])
    cfg["catalog_path"] = "/nonexistent/catalog.json"
    mismatched_provider = ObservedFixtureProvider(cfg, prod_started)
    mismatched_provider.simulated = False
    mismatched_provider.name = base_route["provider"]
    mismatched_provider.model = base_route["model"]
    mismatched_provider.reasoning_effort = base_route["efforts"][0]

    packet = build_packet(prod_store, prod_started["task_id"], "W-1", [base_route])["packet"]
    with pytest.raises(Mark2Error) as exc_disp:
        invoke_role(
            prod_store,
            prod_started["task_id"],
            "implementer",
            packet,
            [base_route],
            provider=mismatched_provider,
            route_id=base_route["id"],
            operation_key="pin-test"
        )
    assert exc_disp.value.code == "QUALIFICATION_PIN_MISMATCH"
    with prod_store.connect() as db:
        assert db.execute("SELECT count(*) FROM invocations WHERE task_id=?", (prod_started["task_id"],)).fetchone()[0] == 0


def test_candidate_json_cannot_supply_evidence_expiry(tmp_path, monkeypatch):
    store, _, started, _, value = candidate_task(tmp_path, monkeypatch)

    # 1. Candidate proposal with evidence_expires_at fails contract validation
    v1 = copy.deepcopy(value)
    v1["evidence_expires_at"] = (datetime.now(timezone.utc) + timedelta(days=7)).isoformat()
    with pytest.raises(Mark2Error) as exc1:
        authorize(store, started["task_id"], v1, source="human:bad proposal")
    assert exc1.value.code == "CONTRACT_INVALID"

    # 2. Candidate proposal with qualification field on route fails authorize
    v2 = copy.deepcopy(value)
    v2["routes"][0]["qualification"] = {"roles": ["implementer"], "sizes": ["M"]}
    with pytest.raises(Mark2Error) as exc2:
        authorize(store, started["task_id"], v2, source="human:bad proposal")
    assert exc2.value.code == "CANDIDATE_ROUTE"

    # 3. Long expires_at is rejected as CANDIDATE_EXPIRY, not reinterpreted as evidence lifetime
    v3 = copy.deepcopy(value)
    v3["expires_at"] = (datetime.now(timezone.utc) + timedelta(days=7)).isoformat()
    with pytest.raises(Mark2Error) as exc3:
        authorize(store, started["task_id"], v3, source="human:bad proposal")
    assert exc3.value.code == "CANDIDATE_EXPIRY"


def test_account_observation_lifetime_remains_120_seconds(tmp_path):
    t0 = datetime(2026, 11, 5, 12, 0, 0, tzinfo=timezone.utc)
    config = configuration(tmp_path)
    route = selected_route()
    acct = {"account": {"type": "chatgpt", "email": "test@example.com"}}
    quota_resp = {
        "accountId": "acc-1",
        "ordinaryUsageAllowed": True,
        "rateLimits": {},
        "rateLimitsByLimitId": {
            "codex": {
                "limitId": "codex",
                "primary": {"usedPercent": 10, "windowDurationMins": 300, "resetsAt": 1000},
                "secondary": {"usedPercent": 20, "windowDurationMins": 10080, "resetsAt": 2000}
            }
        }
    }
    observation = normalize("proj-1", config, route, acct, quota_resp, observed_at=t0)
    auth = observation["auth"]
    obs_issued = datetime.fromisoformat(auth["observed_at"])
    obs_exp = datetime.fromisoformat(auth["expires_at"])
    assert (obs_exp - obs_issued).total_seconds() == 120
    assert (obs_exp - obs_issued).total_seconds() != 604800


def test_restart_uses_persisted_evidence(tmp_path, monkeypatch):
    clock_base = datetime(2026, 11, 5, 12, 0, 0, tzinfo=timezone.utc)
    store, _, started, _, _, promoted = completed_promoted_candidate(
        tmp_path, monkeypatch, clock=lambda: clock_base
    )
    # Read back through store artifact
    with store.connect() as db:
        event = db.execute("SELECT body FROM events WHERE task_id=? AND json_extract(body,'$.event')='candidate_promoted'", (started["task_id"],)).fetchone()
    report_ref = json.loads(event[0])["report_ref"]
    reloaded_report = json.loads(store.read_artifact(report_ref))
    reloaded_routes = reloaded_report["routes"]
    evidence_exp = datetime.fromisoformat(reloaded_routes[0]["qualification"]["evidence_expires_at"])
    intent = {"role": "implementer", "size": "M", "risk": "medium", "effort": "low", "context_tokens": 0}

    # Selected before evidence expiry
    res = select_route(reloaded_routes, **intent, observed_at=evidence_exp - timedelta(seconds=1))
    assert res["chosen"]["id"] == "low"

    # Rejected after evidence expiry
    with pytest.raises(Mark2Error) as exc:
        select_route(reloaded_routes, **intent, observed_at=evidence_exp + timedelta(seconds=1))
    assert exc.value.code == "NO_QUALIFIED_ROUTE"
    assert any(item["reason"] == "expired_or_failed_qualification" for item in exc.value.excluded)


def test_untested_size_role_and_risk_are_not_added(tmp_path, monkeypatch):
    clock_base = datetime(2026, 11, 5, 12, 0, 0, tzinfo=timezone.utc)
    _, _, _, _, _, promoted = completed_promoted_candidate(
        tmp_path, monkeypatch, clock=lambda: clock_base
    )
    # The low route covers implementer, size M, risk medium, effort low
    low_route = copy.deepcopy(promoted["routes"][0])
    # Restrict to size S and risk low to test exact S/low boundary
    low_route["qualification"]["sizes"] = ["S"]
    low_route["qualification"]["risks"] = ["low"]

    # XS should fail
    with pytest.raises(Mark2Error) as exc_xs:
        select_route([low_route], role="implementer", size="XS", risk="low", effort="low", context_tokens=0, observed_at=clock_base)
    assert exc_xs.value.code == "NO_QUALIFIED_ROUTE"
    assert any(item["reason"] == "unqualified_slice" for item in exc_xs.value.excluded)

    # M should fail
    with pytest.raises(Mark2Error) as exc_m:
        select_route([low_route], role="implementer", size="M", risk="low", effort="low", context_tokens=0, observed_at=clock_base)
    assert exc_m.value.code == "NO_QUALIFIED_ROUTE"
    assert any(item["reason"] == "unqualified_slice" for item in exc_m.value.excluded)

    # high risk should fail
    with pytest.raises(Mark2Error) as exc_risk:
        select_route([low_route], role="implementer", size="S", risk="high", effort="low", context_tokens=0, observed_at=clock_base)
    assert exc_risk.value.code == "NO_QUALIFIED_ROUTE"
    assert any(item["reason"] == "unqualified_slice" for item in exc_risk.value.excluded)

    # documenter should fail
    with pytest.raises(Mark2Error) as exc_doc:
        select_route([low_route], role="documenter", size="S", risk="low", effort="low", context_tokens=0, observed_at=clock_base)
    assert exc_doc.value.code == "NO_QUALIFIED_ROUTE"
    assert any(item["reason"] == "unqualified_slice" for item in exc_doc.value.excluded)

    # medium effort should fail
    with pytest.raises(Mark2Error) as exc_eff:
        select_route([low_route], role="implementer", size="S", risk="low", effort="medium", context_tokens=0, observed_at=clock_base)
    assert exc_eff.value.code == "NO_QUALIFIED_ROUTE"
    assert any(item["reason"] == "capability" for item in exc_eff.value.excluded)


def test_candidate_review_gate_s_low_fixture_and_production_isolation(tmp_path, monkeypatch):
    from types import SimpleNamespace
    from mark2.acceptance import accept
    from mark2.budgeting import review_needed
    from mark2.planning import validate_plan, review_required

    # 1. An ordinary S/low plan still reports required_independent_review false
    from mark2.bootstrap import preview, apply
    s_root = tmp_path / "prod_s_low"
    s_root.mkdir()
    (s_root / "value.txt").write_text("old\n")
    (s_root / "unrelated.txt").write_text("preserve\n")
    tx = preview(s_root)
    apply(s_root, tx["transaction_id"], tx["expected_hash"])
    policy = s_root / ".mark2/policies.json"
    p_data = json.loads(policy.read_text())
    p_data["allow_local_checks"] = True
    policy.write_text(json.dumps(p_data))
    s_store, s_runtime, s_started, s_plan = prepared(s_root, size="S", risk="low")
    val_s = validate_plan(s_plan)
    assert val_s["required_independent_review"] is False
    assert review_required(s_plan) is False
    assert review_required(s_plan, body={}) is False
    assert review_required(s_plan, body=None) is False

    # 5. An M/low plan is unchanged
    m_plan = copy.deepcopy(s_plan)
    m_plan["size"] = "M"
    val_m = validate_plan(m_plan)
    assert val_m["required_independent_review"] is True
    assert review_required(m_plan) is True
    assert review_required(m_plan, body={}) is True
    assert review_required(m_plan, body=None) is True

    # 6. No production S/low task gains a mandatory reviewer merely by existing
    s_pin = s_runtime.submit_plan(s_plan)["plan_hash"]
    s_runtime.authorize(s_started["task_id"], s_pin, source="human:prod plan", execution_mode="local")
    prod_body = json.loads(s_store.task(s_started["task_id"])["body"])
    assert "candidate_evaluation_ref" not in prod_body
    assert review_required(s_plan, prod_body) is False
    assert review_needed(s_store, s_started["task_id"], prod_body, s_plan, []) is False

    # 2. Candidate-authorize accepts that S/low plan when its checks are Docker and its one route is low effort
    c_root = tmp_path / "candidate_s_low"
    initialize(c_root, source="human:candidate s_low")
    (c_root / "value.txt").write_text("old\n")
    (c_root / "unrelated.txt").write_text("preserve\n")
    c_store, c_runtime, c_started, c_plan = prepared(c_root, size="S", risk="low")
    c_plan["checks"][0]["environment"] = {"kind": "docker", "image": "python@sha256:" + "a" * 64}
    c_plan["checks"][0]["argv"][0] = "python"
    c_plan["tasks"][0]["checks"] = ["C-01"]
    c_pin = c_runtime.submit_plan(c_plan)["plan_hash"]

    low_cfg = configuration(tmp_path)
    routes = [{"id": "low", "provider": "codex_cli", "model": "mock-model", "billing": "subscription",
               "authorized": True, "available": True, "efforts": ["low"], "context_tokens": 40000, "quota_bucket_ids": ["codex"]}]
    proposal = {
        "schema": "candidate-evaluation/v1",
        "project_id": c_store.project_id,
        "task_id": c_started["task_id"],
        "plan_hash": c_pin,
        "expires_at": (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat(),
        "routes": routes,
        "provider_configs": {"low": low_cfg}
    }
    monkeypatch.setattr("mark2.dispatch.codex_provider", lambda config: SimpleNamespace(model=config["model"], reasoning_effort=config["reasoning_effort"], _pins=lambda: None))

    auth_res = authorize(c_store, c_started["task_id"], proposal, source="human:freeze s_low")
    assert auth_res["production_eligible"] is False
    coverage_pairs = set((r["role"], r["effort"]) for r in auth_res["coverage"])
    assert coverage_pairs == {("code_reviewer", "low"), ("implementer", "low")}

    cand_body = json.loads(c_store.task(c_started["task_id"])["body"])
    assert "candidate_evaluation_ref" in cand_body
    assert review_required(c_plan, cand_body) is True

    # 4. Acceptance of that candidate without a review is rejected
    c_runtime.authorize(c_started["task_id"], c_pin, source="human:exec", execution_mode="docker")

    # Mock docker execution
    monkeypatch.setattr("mark2.workers.docker.probe", lambda image, **kw: {
        "image": image, "available": True, "network": "none", "probe": "image metadata only", "endpoint": "unix:///var/run/docker.sock"
    })
    monkeypatch.setattr("mark2.workers.docker.run", lambda check, directory, **kw: {
        "exit_code": 0, "stdout": b"TEXT_OK\n", "stderr": b"", "outcome": "final", "truncated": False, "elapsed_seconds": 0.01
    })

    from .conftest import write_new, run_check
    write_new(c_store, c_started)
    chk = run_check(c_store, c_started)
    c_runtime.complete_item(c_started["task_id"], "W-1")

    align = alignment(c_store, c_started, chk["receipt"])
    with pytest.raises(Mark2Error) as exc_rev:
        accept(c_store, c_started["task_id"], review=None, alignment=align)
    assert exc_rev.value.code == "REVIEW_REQUIRED"

    # 3. The candidate task's serial path requests code_reviewer before alignment
    review_called = []
    class SFixture(ObservedFixtureProvider):
        def invoke(self, request):
            self.calls += 1
            if request.role == "code_reviewer":
                review_called.append(True)
                return InvocationResult(output={
                    "schema": "review-judgment/v1",
                    "verdict": "APPROVE",
                    "findings": [],
                    "evidence_refs": [request.input_packet["input"]["diff_ref"]]
                })
            if not request.tool_results:
                return InvocationResult(tool_calls=[ToolCall("patch.apply", {"path": "value.txt", "before_hash": digest(b"old\n"), "content": "new\n"}, "write")])
            return InvocationResult(output=judgment(request))

    s_prov = SFixture(low_cfg, c_started)
    s_prov.reasoning_effort = "low"
    s_prov.name = "codex_cli"
    s_prov.model = "mock-model"

    s_res = run_serial(c_store, c_started["task_id"], routes, provider_factory=lambda r: s_prov, operation_key="cand_s_serial")
    assert s_res["stage"] == "AWAITING_ALIGNMENT"
    assert len(review_called) == 1

