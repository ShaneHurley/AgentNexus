"""Offline candidate isolation tests. Synthetic transport is not live qualification."""
from datetime import datetime, timedelta, timezone
import json
import os
from types import SimpleNamespace

import pytest

from mark2.candidates import initialize, authorize, frozen, report, require_provider
from mark2.cli import main
from mark2.errors import Mark2Error
from mark2.routing import select_route, select_task_route
from mark2.util import digest
from .conftest import prepared, alignment
from .test_provider_lifecycle import configuration, ObservedFixtureProvider


def candidate_task(tmp_path, monkeypatch):
    root = tmp_path / "candidate Ω"
    initialize(root, source="human:disposable fixture")
    (root / "value.txt").write_text("old\n")
    (root / "unrelated.txt").write_text("preserve\n")
    store, runtime, started, plan = prepared(root, size="M", risk="medium")
    plan["checks"][0]["environment"] = {"kind": "docker", "image": os.environ.get("MARK2_DOCKER_IMAGE", "python@sha256:" + "a" * 64)}
    plan["checks"][0]["argv"][0] = "python"
    pin = runtime.submit_plan(plan)["plan_hash"]
    low = configuration(tmp_path)
    medium = {**low, "reasoning_effort": "medium"}
    routes = [{"id": effort, "provider": "codex_cli", "model": "mock-model", "billing": "subscription", "authorized": True,
               "available": True, "efforts": [effort], "context_tokens": 40000, "quota_bucket_ids": ["codex"]} for effort in ("low", "medium")]
    proposal = {"schema": "candidate-evaluation/v1", "project_id": store.project_id, "task_id": started["task_id"], "plan_hash": pin,
                "expires_at": (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat(), "routes": routes, "provider_configs": {"low": low, "medium": medium}}
    monkeypatch.setattr("mark2.dispatch.codex_provider", lambda config: SimpleNamespace(model=config["model"], reasoning_effort=config["reasoning_effort"], _pins=lambda: None))
    return store, runtime, started, plan, proposal


def test_candidate_init_refuses_existing_content_and_cli_exposes_lane(tmp_path, capsys):
    (tmp_path / "preserve.txt").write_text("keep")
    with pytest.raises(Mark2Error, match="empty disposable"):
        initialize(tmp_path, source="human")
    for command in ("candidate-init", "candidate-authorize", "candidate-report", "candidate-promote", "qualify-context"):
        with pytest.raises(SystemExit) as exit:
            main([command, "--help"])
        assert exit.value.code == 0
        assert "--project" in capsys.readouterr().out


def test_candidate_routes_are_ineligible_in_production_and_exactly_bound_in_fixture(tmp_path, monkeypatch):
    store, _, started, _, value = candidate_task(tmp_path, monkeypatch)
    intent = {"role": "implementer", "size": "M", "risk": "medium", "effort": "low", "context_tokens": 0}
    with pytest.raises(Mark2Error) as error:
        select_route(value["routes"], **intent)
    assert error.value.code == "NO_QUALIFIED_ROUTE"
    body = json.loads(store.task(started["task_id"])["body"])
    with pytest.raises(Mark2Error) as error:
        select_task_route(store, body, value["routes"], **intent)
    assert error.value.code == "CANDIDATE_BINDING"
    result = authorize(store, started["task_id"], value, source="human:exact candidate")
    assert result["production_eligible"] is False
    assert [(row["role"], row["effort"]) for row in result["coverage"]] == [("code_reviewer", "medium"), ("implementer", "low")]
    body = json.loads(store.task(started["task_id"])["body"])
    assert select_task_route(store, body, value["routes"], **intent)["chosen"]["id"] == "low"
    with pytest.raises(Mark2Error) as error:
        select_task_route(store, body, value["routes"], **{**intent, "role": "documenter"})
    assert error.value.code == "NO_QUALIFIED_ROUTE"
    changed = json.loads(json.dumps(value["routes"])); changed[0]["context_tokens"] += 1
    with pytest.raises(Mark2Error) as error:
        select_task_route(store, body, changed, **intent)
    assert error.value.code == "CANDIDATE_ROUTE"
    assert report(store, started["task_id"])["production_eligible"] is False
    with pytest.raises(Mark2Error) as error:
        report(store, started["task_id"], source="human:premature promotion")
    assert error.value.code == "CANDIDATE_NOT_QUALIFIED"


@pytest.mark.parametrize("case,code", [("qualified", "CANDIDATE_ROUTE"), ("wrong-task", "CANDIDATE_BINDING"),
                                      ("expired", "CANDIDATE_EXPIRY"), ("extra-effort", "CANDIDATE_CONFIG"),
                                      ("wrong-model", "CANDIDATE_CONFIG"), ("unused", "CONTRACT_INVALID")])
def test_candidate_authority_rejects_widening_and_mismatched_pins(tmp_path, monkeypatch, case, code):
    store, _, started, _, value = candidate_task(tmp_path, monkeypatch)
    if case == "qualified": value["routes"][0]["qualification"] = {"roles": ["implementer"], "sizes": ["M"]}
    elif case == "wrong-task": value["task_id"] = "other-task"
    elif case == "expired": value["expires_at"] = (datetime.now(timezone.utc)-timedelta(seconds=1)).isoformat()
    elif case == "extra-effort": value["routes"][0]["efforts"].append("high")
    elif case == "wrong-model": value["routes"][0]["model"] = "unfrozen-model"
    else: value["provider_configs"]["unused"] = value["provider_configs"]["low"]
    before = store.task(started["task_id"])
    with pytest.raises(Mark2Error) as error: authorize(store, started["task_id"], value, source="human:must fail")
    assert error.value.code == code and store.task(started["task_id"]) == before


def test_frozen_candidate_rechecks_configuration_policy_and_task_intent(tmp_path, monkeypatch):
    store, _, started, _, value = candidate_task(tmp_path, monkeypatch)
    authorize(store, started["task_id"], value, source="human:exact candidate")
    body = json.loads(store.task(started["task_id"])["body"])
    provider = ObservedFixtureProvider(value["provider_configs"]["low"], started)
    require_provider(store, body, value["routes"][0], provider)
    provider.config = {**provider.config, "catalog_path": "/moved/catalog.json"}
    with pytest.raises(Mark2Error) as error: require_provider(store, body, value["routes"][0], provider)
    assert error.value.code == "CANDIDATE_CONFIG"
    with pytest.raises(Mark2Error) as error: frozen(store, {**body, "steering_version": 1})
    assert error.value.code == "CANDIDATE_STALE"
    policy = store.directory / "policies.json"; policy.write_text(policy.read_text()+"\n")
    with pytest.raises(Mark2Error) as error: frozen(store, body)
    assert error.value.code == "CANDIDATE_STALE"


def test_candidate_unknown_effect_is_retained_and_cannot_be_promoted(tmp_path, monkeypatch):
    store, runtime, started, _, value = candidate_task(tmp_path, monkeypatch)
    authorize(store, started["task_id"], value, source="human:exact candidate")
    runtime.authorize(started["task_id"], value["plan_hash"], source="human:plan", execution_mode="docker")
    from mark2.dispatch import invoke_role
    from mark2.orchestration import build_packet
    from mark2.providers.base import ProviderError
    provider = ObservedFixtureProvider(value["provider_configs"]["low"], started)
    def unknown(request):
        provider.calls += 1
        raise ProviderError("offline synthetic unknown", remote_acceptance="unknown")
    provider.invoke = unknown
    packet = build_packet(store, started["task_id"], "W-1", value["routes"])["packet"]
    with pytest.raises(ProviderError):
        invoke_role(store, started["task_id"], "implementer", packet, value["routes"], provider=provider, route_id="low", operation_key="unknown")
    with pytest.raises(Mark2Error):
        invoke_role(store, started["task_id"], "implementer", packet, value["routes"], provider=provider, route_id="low", operation_key="unknown")
    assert provider.calls == 1 and store.task(started["task_id"])["status"] == "UNCERTAIN"
    assert report(store, started["task_id"])["attempts"][0]["state"] == "uncertain"
    with pytest.raises(Mark2Error): report(store, started["task_id"], source="human:cannot erase unknown")
    with store.connect() as db:
        assert db.execute("SELECT status FROM budget_reservations").fetchone()[0] == "uncertain"


@pytest.mark.parametrize("status", ["PARTIAL", "FAILED", "BLOCKED", "contradictory_complete"])
def test_nonterminal_worker_output_never_establishes_qualified_coverage(tmp_path, monkeypatch, status):
    from mark2.dispatch import invoke_role
    from mark2.orchestration import build_packet
    store, runtime, started, _, value = candidate_task(tmp_path, monkeypatch)
    authorize(store, started["task_id"], value, source="human:exact candidate")
    runtime.authorize(started["task_id"], value["plan_hash"], source="human:plan", execution_mode="docker")
    provider = ObservedFixtureProvider(value["provider_configs"]["low"], started)
    original = provider.invoke
    def output(request):
        result = original(request); result.output["status"] = "COMPLETE" if status == "contradictory_complete" else status
        if status == "contradictory_complete": result.output["criterion_results"] = [{"id":"AC-01", "status":"failed", "evidence_refs":[]}]
        return result
    provider.invoke = output
    packet = build_packet(store, started["task_id"], "W-1", value["routes"])["packet"]
    packet.update(schema="worker-task/v2",return_schema="worker-result/v1");packet.pop("input_manifest_ref");packet.pop("input_snapshot_ref")
    invoke_role(store, started["task_id"], "implementer", packet, value["routes"], provider=provider, route_id="low", operation_key="nonterminal")
    evidence = report(store, started["task_id"])
    assert evidence["tested_coverage"] == []
    assert evidence["failed_or_unknown_attempts"]


def test_context_witness_is_metadata_only_and_retains_denied_eligibility(project, tmp_path, monkeypatch):
    from mark2.candidates import qualify_context
    from mark2.providers.account_status import auth_source_context
    from mark2.state import Store
    from .test_provider_lifecycle import selected_route
    store = Store(project); config = configuration(tmp_path); route = selected_route()
    provider = ObservedFixtureProvider(config, {})
    provider._pins = lambda: None
    provider.diagnostics = lambda: SimpleNamespace(version_matches=True, chatgpt_login=True)
    provider.security_settings = lambda: {"forced_login_method":"chatgpt"}
    provider.security_config_sha256 = "a" * 64
    monkeypatch.setattr("mark2.dispatch.codex_provider", lambda _:provider)
    witness = qualify_context(store, config, route, source="human:metadata witness")
    assert witness["provider_dispatch"] is False and provider.calls == 0
    assert witness["context_case"]["source_context"] == auth_source_context(os.environ)
    provider.quota["ordinaryUsageAllowed"] = False
    with pytest.raises(Mark2Error) as error: qualify_context(store, config, route, source="human:blocked witness")
    assert error.value.code == "QUOTA_LIMITED" and error.value.evidence_refs
    assert json.loads(store.read_artifact(error.value.evidence_refs[-1]))["ordinary_usage_allowed"] is False


@pytest.mark.skipif(not os.environ.get("MARK2_DOCKER_IMAGE"), reason="explicit existing pinned image required")
@pytest.mark.parametrize("rejected_review", [False, True])
def test_candidate_acceptance_stays_separate_until_explicit_evidence_promotion(tmp_path, monkeypatch, rejected_review):
    from mark2.orchestration import run_serial
    from mark2.providers.base import InvocationResult, ToolCall
    store, runtime, started, plan, value = candidate_task(tmp_path, monkeypatch)
    plan["tasks"][0]["checks"]=["C-01"];value["plan_hash"]=runtime.submit_plan(plan)["plan_hash"]
    authorize(store, started["task_id"], value, source="human:exact candidate")
    runtime.authorize(started["task_id"], value["plan_hash"], source="human:plan", execution_mode="docker")
    class Fixture(ObservedFixtureProvider):
        def invoke(self, request):
            self.calls += 1
            if request.role == "code_reviewer":
                return InvocationResult(output={"schema":"review-judgment/v1",
                    "verdict":"APPROVE", "findings":[{"location":"value.txt", "condition":"Unresolved fixture finding", "consequence":"Incomplete judgment", "required_fix":"Resolve separately", "priority":2, "resolved":False}] if getattr(self,"unresolved",False) else [], "evidence_refs":[request.input_packet["input"]["diff_ref"]]})
            if not request.tool_results:
                return InvocationResult(tool_calls=[ToolCall("patch.apply", {"path":"value.txt", "before_hash":digest(b"old\n"), "content":"new\n"}, "write")])
            from .test_submission_provenance import judgment
            return InvocationResult(output=judgment(request))
    providers = {}
    for route in value["routes"]:
        provider = Fixture(value["provider_configs"][route["id"]], started); provider.reasoning_effort = route["efforts"][0]
        providers[route["id"]] = provider
    result = run_serial(store, started["task_id"], value["routes"], provider_factory=lambda route:providers[route["id"]], operation_key="candidate")
    assert result["stage"] == "AWAITING_ALIGNMENT"
    if rejected_review:
        from mark2.dispatch import invoke_role
        providers["medium"].unresolved = True
        invoke_role(store, started["task_id"], "code_reviewer", {}, value["routes"], provider=providers["medium"], route_id="medium", operation_key="unresolved-review")
        providers["medium"].unresolved = False
        invoke_role(store, started["task_id"], "code_reviewer", {}, value["routes"], provider=providers["medium"], route_id="medium", operation_key="later-clean-review")
    accepted = run_serial(store, started["task_id"], value["routes"], provider_factory=lambda route:providers[route["id"]], operation_key="candidate",
                          alignment=alignment(started, result["checks"]["C-01"]["receipt"]))
    assert accepted["status"] == "ACCEPTED" and accepted["provider_live_certified"] is False and accepted["candidate_execution_verified"] is True
    assert report(store, started["task_id"])["production_eligible"] is False
    if rejected_review:
        with pytest.raises(Mark2Error) as error: report(store, started["task_id"], source="human:cannot hide earlier finding")
        assert error.value.code == "CANDIDATE_FAILED_ATTEMPT"
        assert report(store, started["task_id"])["failed_or_unknown_attempts"][0]["key"] == "provider:unresolved-review"
        return
    promoted = report(store, started["task_id"], source="human:reviewed exact evidence")
    assert promoted["production_eligible"] is True
    assert promoted["routes"][0]["qualification"]["roles"] == ["implementer"]
    assert promoted["routes"][1]["qualification"]["roles"] == ["code_reviewer"]
    assert all(route["qualification"]["sizes"] == ["M"] and route["qualification"]["risks"] == ["medium"] for route in promoted["routes"])
