"""Tests for R07: Exact Wire Admission and Request Preflight."""
import json
from pathlib import Path
import pytest

from mark2.errors import Mark2Error
from mark2.prompt_rendering import serialize_codex_prompt
from mark2.providers.base import Invocation, InvocationResult, Provider, TokenUsage, WireMeasurement
from mark2.providers.codex_subscription import CodexCLIProvider
from mark2.resources import read, load
from mark2.review import forecast_reviewer_growth

from .conftest import authorized, prepared, write_new, run_check
from .test_dispatch import route, worker_packet
from mark2.context import compile_packet


def compile_worker(store, packet):
    with store.connect() as db:
        grants = {row["key"].split(":", 1)[1]: json.loads(row["value"]) for row in db.execute("SELECT key,value FROM metadata WHERE key LIKE 'reference-grant:%'")}
    return compile_packet(store, packet, grants)


def test_measure_envelope_exact_bytes_unicode_and_escaping(tmp_path):
    """R07: Unicode multi-byte and JSON escaping are measured as actually serialized."""
    unicode_str = "Unicode: 🚀 éàç 日本語 €100 \"quotes\" and \n\t newlines"
    inv = Invocation(
        run_id="run-u",
        role="implementer",
        prompt="Instructions with " + unicode_str,
        input_packet={"key": unicode_str, "nested": {"list": [unicode_str]}},
        model_tier="tier1",
        max_output_tokens=2048,
        idempotency_key="key-u",
        model="gpt-5",
        output_schema={"type": "object", "title": unicode_str},
    )
    dummy_exe = tmp_path / "codex"
    dummy_exe.touch()
    dummy_exe.chmod(0o755)
    dummy_cat = tmp_path / "catalog.json"
    dummy_cat.write_text("{}")
    provider = CodexCLIProvider(
        executable=str(dummy_exe),
        expected_version="codex-cli 0.162.0-alpha.2",
        model="gpt-5",
        expected_executable_sha256="0" * 64,
        catalog_path=str(dummy_cat),
        expected_catalog_sha256="0" * 64,
        reasoning_effort="low",
    )
    measurement = provider.measure_envelope(inv)

    # Verify that total_wire_bytes matches exact byte encoding of serialized prompt + schema
    serialized_prompt = serialize_codex_prompt(inv, envelope_version="anx_codex_role_v2")
    expected_prompt_bytes = len(serialized_prompt.encode("utf-8"))
    assert measurement.prompt_bytes == expected_prompt_bytes
    assert measurement.total_wire_bytes == measurement.prompt_bytes + measurement.schema_bytes

    # Component breakdown is present and non-zero
    assert measurement.component_bytes["instructions"] > 0
    assert measurement.component_bytes["input_packet"] > 0
    assert measurement.component_bytes["output_schema"] > 0
    assert measurement.estimated_input_tokens > 0
    assert measurement.output_reserve_tokens == 2048


def test_oversize_request_rejected_before_provider_call(project):
    """R07: Oversized wire request is rejected before any provider invocation."""
    store, _, started, plan = authorized(project)
    selected = route("implementer")

    packet = worker_packet(store, started, plan, selected)

    from mark2.dispatch import invoke_role

    calls = []
    class TrackingProvider(Provider):
        name = selected["provider"]
        model = selected["model"]
        simulated = True
        def measure_envelope(self, req, context_limit=None):
            return WireMeasurement(
                prompt_bytes=500000,
                schema_bytes=50000,
                total_wire_bytes=550000,
                component_bytes={"input_packet": 500000},
                estimated_input_tokens=150000,
                output_reserve_tokens=8192,
                total_estimated_context=158192,
                context_limit=context_limit,
                fits=False,
                diagnostic="Wire envelope exceeds route limit",
            )
        def invoke(self, req):
            calls.append(req)
            raise AssertionError("Provider must NOT be invoked when envelope overflows")

    with pytest.raises(Mark2Error) as exc:
        invoke_role(
            store,
            started["task_id"],
            "implementer",
            packet,
            [selected],
            provider=TrackingProvider(),
            route_id=selected["id"],
            operation_key="overflow-op",
        )

    assert exc.value.code == "ROUTE_CONTEXT"
    assert len(calls) == 0, "Zero provider invocations must occur on overflow"
    assert "measurement" in exc.value.details
    meas = exc.value.details["measurement"]
    assert meas["total_wire_bytes"] == 550000
    assert not meas["fits"]


def test_reviewer_growth_forecasting_and_exact_admission(project):
    """R07: Forecast reviewer growth labeled as estimate; exact admission on completion."""
    store, runtime, started, plan = authorized(project)
    body = json.loads(store.task(started["task_id"])["body"])

    forecast = forecast_reviewer_growth(store, started["task_id"], plan, body, max_bytes=48000)
    assert forecast["forecast_status"] == "estimate"
    assert forecast["forecast_bytes"] > 0
    assert forecast["fits"] is True

    # When scope exceeds limit, forecast flags it without failing
    tiny_forecast = forecast_reviewer_growth(store, started["task_id"], plan, body, max_bytes=100)
    assert tiny_forecast["fits"] is False
    assert tiny_forecast["warning"] is not None


def test_preflight_invoked_request_agreement_spy(project):
    """S2: Spy records request to measure_envelope and invoke; asserts model-visible request agreement."""
    store, _, started, plan = authorized(project)
    selected = route("implementer")
    packet = worker_packet(store, started, plan, selected)

    from mark2.dispatch import invoke_role
    from mark2.providers.base import TokenUsage, InvocationResult

    class SpyProvider(Provider):
        name = selected["provider"]
        model = selected["model"]
        simulated = True
        def __init__(self):
            self.measured_requests = []
            self.invoked_requests = []
        def measure_envelope(self, req, context_limit=None):
            self.measured_requests.append(req)
            return super().measure_envelope(req, context_limit=context_limit)
        def invoke(self, req):
            self.invoked_requests.append(req)
            return InvocationResult(
                output={
                    "schema": "worker-result/v1",
                    "task_id": started["task_id"],
                    "status": "PARTIAL",
                    "base_snapshot": started["base_snapshot"],
                    "result_snapshot": started["base_snapshot"],
                    "changed_paths": [],
                    "diff_ref": None,
                    "criterion_results": [],
                    "tool_receipts": [],
                    "checks": [],
                    "deviations": [],
                    "unknowns": ["proposal only"],
                    "usage": {"tokens": None, "cash_usd": None},
                    "next_action": "Host submits exact gateway patch",
                },
                model=self.model,
                usage=TokenUsage(input_tokens=10, output_tokens=20, evidence_status="reported"),
            )

    spy = SpyProvider()
    res = invoke_role(
        store,
        started["task_id"],
        "implementer",
        packet,
        [selected],
        provider=spy,
        route_id=selected["id"],
        operation_key="spy-op-1",
    )
    assert len(spy.measured_requests) == 1
    assert len(spy.invoked_requests) == 1
    measured = spy.measured_requests[0]
    invoked = spy.invoked_requests[0]

    assert measured.max_output_tokens == 8192, f"measured max_output_tokens was {measured.max_output_tokens}, expected 8192"
    assert invoked.max_output_tokens == 8192
    assert measured.run_id == invoked.run_id
    assert measured.idempotency_key == invoked.idempotency_key
    assert measured.model_tier == invoked.model_tier
    from mark2.prompt_rendering import serialize_codex_prompt
    assert serialize_codex_prompt(measured) == serialize_codex_prompt(invoked)
    assert measured.output_schema == invoked.output_schema


def test_boundary_4096_fits_but_8192_overflows_blocks_before_invoke(project):
    """S2: Request that fits with 4096 reserve but overflows with 8192 reserve must be rejected before invoke."""
    store, _, started, plan = authorized(project)
    selected = dict(route("implementer"))
    packet = worker_packet(store, started, plan, selected)

    from mark2.dispatch import invoke_role, compose_input, tool_requests
    from mark2.context import compile_packet

    class DummyProv(Provider):
        def invoke(self, req):
            raise NotImplementedError()

    base_prov = DummyProv()
    body = json.loads(store.task(started["task_id"])["body"])
    with store.connect() as db:
        grants = {row["key"].split(":", 1)[1]: json.loads(row["value"]) for row in db.execute("SELECT key,value FROM metadata WHERE key LIKE 'reference-grant:%'")}
    compiled = compile_packet(store, packet, grants)
    supplied = compose_input(store, started["task_id"], body, plan, "implementer", compiled, "c1", contract="worker-result/v1")
    tools = tool_requests(compiled["packet"]["tools"])
    inv = Invocation(
        run_id="probe",
        role="implementer",
        prompt=read("roles/implementer.md"),
        input_packet=supplied,
        model_tier="qualified",
        max_output_tokens=8192,
        idempotency_key="probe-key",
        model=selected["model"],
        tools=tuple(tools),
        output_schema=load("schemas/worker-result.v1.json"),
    )
    measurement = base_prov.measure_envelope(inv)
    input_est = measurement.estimated_input_tokens

    # Set route context_tokens so input_est + 4096 fits (context_limit=input_est + 6000), but input_est + 8192 overflows!
    selected["context_tokens"] = input_est + 6000
    from mark2.util import digest
    packet["route_pin"]["capability_manifest_hash"] = digest(selected)

    class TrackingProvider(Provider):
        name = selected["provider"]
        model = selected["model"]
        simulated = True
        simulated = True
        def __init__(self):
            self.calls = 0
        def invoke(self, req):
            self.calls += 1
            raise AssertionError("Invoke must not be called when 8192 reserve overflows context limit!")

    tracker = TrackingProvider()
    with pytest.raises(Mark2Error) as exc:
        invoke_role(
            store,
            started["task_id"],
            "implementer",
            packet,
            [selected],
            provider=tracker,
            route_id=selected["id"],
            operation_key="boundary-op-1",
        )
    assert exc.value.code == "ROUTE_CONTEXT"
    assert tracker.calls == 0
    with store.connect() as db:
        row = db.execute("SELECT state FROM invocations WHERE key=?", ("boundary-op-1",)).fetchone()
        assert row is None or row["state"] != "complete"


def test_reviewer_and_tool_result_follow_up_admission(project):
    """S2: Reviewer and tool-result follow-up requests are properly measured and bounded."""
    store, _, started, plan = authorized(project, risk="high")
    write_new(store, started)
    selected = route("code_reviewer", "high", "high")

    class TrackingReviewerProvider(Provider):
        name = selected["provider"]
        model = selected["model"]
        simulated = True
        def __init__(self):
            self.measured = []
            self.invoked = []
        def measure_envelope(self, req, context_limit=None):
            self.measured.append(req)
            return super().measure_envelope(req, context_limit=context_limit)
        def invoke(self, req):
            self.invoked.append(req)
            content = req.input_packet.get("input", {})
            diff_ref = content.get("diff_ref") or req.input_packet.get("rendered_context", {}).get("selected_source_evidence", {}).get("diff_ref")
            return InvocationResult(
                output={"schema": "review-judgment/v1", "verdict": "APPROVE", "findings": [], "evidence_refs": [diff_ref] if diff_ref else []},
                model=self.model,
                usage=TokenUsage(input_tokens=15, output_tokens=30, evidence_status="reported"),
            )

    prov = TrackingReviewerProvider()
    from mark2.dispatch import invoke_role
    invoke_role(
        store,
        started["task_id"],
        "code_reviewer",
        {"diff_ref": store.artifact(b"mock diff")},
        [selected],
        provider=prov,
        route_id=selected["id"],
        operation_key="rev-adm-1",
    )
    assert len(prov.measured) == 1
    assert len(prov.invoked) == 1
    assert prov.measured[0].role == "code_reviewer"
    assert prov.invoked[0].role == "code_reviewer"

    # Also tool-result follow-up on worker
    _, _, w_started, w_plan = authorized(project)
    w_selected = route("implementer")
    w_packet = worker_packet(store, w_started, w_plan, w_selected)
    tool_results = [{"call_id": "c1", "output": {"data": "file contents"}}]

    class TrackingWorkerProvider(Provider):
        name = w_selected["provider"]
        model = w_selected["model"]
        simulated = True
        def __init__(self):
            self.measured = []
            self.invoked = []
        def measure_envelope(self, req, context_limit=None):
            self.measured.append(req)
            return super().measure_envelope(req, context_limit=context_limit)
        def invoke(self, req):
            self.invoked.append(req)
            return InvocationResult(
                output={
                    "schema": "worker-result/v1",
                    "task_id": w_started["task_id"],
                    "status": "PARTIAL",
                    "base_snapshot": w_started["base_snapshot"],
                    "result_snapshot": w_started["base_snapshot"],
                    "changed_paths": [],
                    "diff_ref": None,
                    "criterion_results": [],
                    "tool_receipts": [],
                    "checks": [],
                    "deviations": [],
                    "unknowns": ["proposal only"],
                    "usage": {"tokens": None, "cash_usd": None},
                    "next_action": "Host submits exact gateway patch",
                },
                model=self.model,
                usage=TokenUsage(input_tokens=15, output_tokens=30, evidence_status="reported"),
            )

    w_prov = TrackingWorkerProvider()
    invoke_role(
        store,
        w_started["task_id"],
        "implementer",
        w_packet,
        [w_selected],
        provider=w_prov,
        route_id=w_selected["id"],
        operation_key="worker-tool-followup-1",
        tool_results=tool_results,
    )
    assert len(w_prov.measured) == 1
    assert len(w_prov.invoked) == 1
    assert len(w_prov.measured[0].tool_results) == 1


