"""Unit tests for Milestone 1 / R06 Single-Pass Semantic Context Rendering."""
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import pytest

from .conftest import authorized, write_new, run_check, prepared
from .test_dispatch import route, worker_packet
from mark2.contracts import plan_hash, validate
from mark2.context import compile_packet
from mark2.dispatch import compose_input, context_tokens, invoke_role
from mark2.errors import Mark2Error
from mark2.prompt_rendering import (
    render_semantic_context,
    serialize_codex_prompt,
    deduplicate_model_input,
    compact_tool_results,
    compute_rendered_hash,
    verify_rendered_context,
)
from mark2.providers.base import Invocation, InvocationResult, TokenUsage
from mark2.resources import load, manifest
from mark2.review import review_packet
from mark2.util import canonical, digest


def compile_worker(store, packet):
    with store.connect() as db:
        grants = {row["key"].split(":", 1)[1]: json.loads(row["value"]) for row in db.execute("SELECT key,value FROM metadata WHERE key LIKE 'reference-grant:%'")}
    return compile_packet(store, packet, grants)


def test_rendered_context_schema_valid_and_in_manifest():
    """R1: rendered-context.v1.json is valid and registered in manifest."""
    mf = manifest()
    assert "schemas/rendered-context.v1.json" in mf["assets"]
    assert "rendered-context/v1" in mf["compatible_schemas"]
    schema = load("schemas/rendered-context.v1.json")
    assert schema["properties"]["schema"]["const"] == "rendered-context/v1"


def test_deterministic_rendering(project):
    """R1/R3: Identical inputs yield byte-identical canonical renders and digests."""
    store, _, started, plan = authorized(project)
    selected = route("implementer")
    packet = worker_packet(store, started, plan, selected)
    compiled = compile_worker(store, packet)

    render1 = render_semantic_context(
        store,
        started["task_id"],
        "implementer",
        compiled,
        contract="worker-result/v1",
        tools=["filesystem.read", "patch.apply"],
    )
    render2 = render_semantic_context(
        store,
        started["task_id"],
        "implementer",
        compiled,
        contract="worker-result/v1",
        tools=["filesystem.read", "patch.apply"],
    )

    assert canonical(render1) == canonical(render2)
    assert render1["rendered_hash"] == render2["rendered_hash"]
    assert render1["component_hashes"] == render2["component_hashes"]


def test_component_hash_bindings(project):
    """R1: All rendered components bind their exact SHA-256 hashes."""
    store, _, started, plan = authorized(project)
    selected = route("implementer")
    packet = worker_packet(store, started, plan, selected)
    compiled = compile_worker(store, packet)

    rendered = render_semantic_context(
        store,
        started["task_id"],
        "implementer",
        compiled,
        contract="worker-result/v1",
        tools=["filesystem.read", "patch.apply"],
    )

    hashes = rendered["component_hashes"]
    assert hashes["objective"] == digest(rendered["objective"])
    assert hashes["applicable_criteria"] == digest(rendered["applicable_criteria"])
    assert hashes["constraints"] == digest(rendered["constraints"])
    assert hashes["frozen_decision"] == digest(rendered["frozen_decision"])
    assert hashes["selected_source_evidence"] == digest(rendered["selected_source_evidence"])
    assert hashes["allowed_gateway_operations"] == digest(rendered["allowed_gateway_operations"])
    assert hashes["output_contract"] == digest(rendered["output_contract"])

    without_hash = {k: v for k, v in rendered.items() if k != "rendered_hash"}
    assert rendered["rendered_hash"] == digest(without_hash)
    validate(rendered, "rendered-context/v1")


def test_preflight_missing_constraints_rejection(project):
    """R3: Missing or null constraints cause preflight rejection."""
    store, _, started, plan = authorized(project)
    selected = route("implementer")
    packet = worker_packet(store, started, plan, selected)
    compiled = compile_worker(store, packet)

    body_no_constraints = {"constraints": None}
    compiled_no_constraints = {
        **compiled,
        "protected": {**compiled["protected"], "constraints": None},
    }
    with pytest.raises(Mark2Error) as exc_info:
        render_semantic_context(
            store,
            started["task_id"],
            "implementer",
            compiled_no_constraints,
            body=body_no_constraints,
            plan=plan,
        )
    assert exc_info.value.code == "CONSTRAINT_REQUIRED"


def test_preflight_missing_oracle_criteria_rejection(project):
    """R3: Missing or empty oracle / criteria causes preflight rejection."""
    store, _, started, plan = authorized(project)
    selected = route("implementer")
    packet = worker_packet(store, started, plan, selected)
    compiled = compile_worker(store, packet)

    plan_no_criteria = {**plan, "criteria": []}
    compiled_no_criteria = {
        **compiled,
        "packet": {**compiled["packet"], "acceptance_criteria": []},
        "criteria": [],
    }
    with pytest.raises(Mark2Error) as exc_info:
        render_semantic_context(
            store,
            started["task_id"],
            "implementer",
            compiled_no_criteria,
            plan=plan_no_criteria,
        )
    assert exc_info.value.code == "ORACLE_REQUIRED"


def test_preflight_missing_objective_rejection(project):
    """R3: Missing or empty objective causes preflight rejection."""
    store, _, started, plan = authorized(project)
    selected = route("implementer")
    packet = worker_packet(store, started, plan, selected)
    compiled = compile_worker(store, packet)

    compiled_no_obj = {
        **compiled,
        "packet": {**compiled["packet"], "objective": "   "},
        "objective": "",
    }
    with pytest.raises(Mark2Error) as exc_info:
        render_semantic_context(
            store,
            started["task_id"],
            "implementer",
            compiled_no_obj,
            body={"original_request": ""},
            plan={**plan, "tasks": []},
        )
    assert exc_info.value.code == "OBJECTIVE_REQUIRED"


def test_source_change_invalidates_render(project):
    """R3: Unreceipted source change invalidates semantic context preflight."""
    store, _, started, plan = authorized(project)
    selected = route("implementer")
    packet = worker_packet(store, started, plan, selected)
    compiled = compile_worker(store, packet)

    (project / "value.txt").write_text("tampered content\n")
    with pytest.raises(Mark2Error) as exc_info:
        render_semantic_context(
            store,
            started["task_id"],
            "implementer",
            compiled,
        )
    assert exc_info.value.code == "WORKSPACE_STALE"


def test_golden_semantic_equivalence_worker(project):
    """R1: Rendered context contains canonical objective, criteria, constraints, frozen decision."""
    store, _, started, plan = authorized(project)
    selected = route("implementer")
    packet = worker_packet(store, started, plan, selected)
    body = json.loads(store.task(started["task_id"])["body"])
    compiled = compile_worker(store, packet)

    rendered = compiled["rendered_context"]
    assert rendered["schema"] == "rendered-context/v1"
    assert rendered["objective"] == packet["objective"]
    assert rendered["applicable_criteria"] == plan["criteria"]
    assert rendered["constraints"] == sorted(body["constraints"])
    assert rendered["allowed_gateway_operations"] == sorted(packet["tools"])
    assert rendered["output_contract"] == packet["return_schema"]
    assert rendered["component_hashes"]["objective"] == digest(packet["objective"])
    assert "reference_access" in rendered["selected_source_evidence"]


def test_golden_semantic_equivalence_reviewer(project):
    """R1/R2: Reviewer role semantic render includes actual diff, decisive sources, and checks."""
    store, _, started, plan = authorized(project, risk="high")
    write_new(store, started)
    check = run_check(store, started)
    selected = route("code_reviewer", "high", "high")

    rev_packet = review_packet(store, started["task_id"], contract="review-judgment/v1")
    body = json.loads(store.task(started["task_id"])["body"])
    rendered = render_semantic_context(
        store,
        started["task_id"],
        "code_reviewer",
        rev_packet,
        body=body,
        plan=plan,
        contract="review-judgment/v1",
    )

    assert rendered["schema"] == "rendered-context/v1"
    assert rendered["output_contract"] == "review-judgment/v1"
    evidence = rendered["selected_source_evidence"]
    assert "-old" in evidence["actual_diff"] and "+new" in evidence["actual_diff"]
    assert evidence["diff_ref"] == rev_packet["diff_ref"]
    assert len(evidence["decisive_sources"]) > 0
    assert len(evidence["checks"]) > 0
    assert evidence["required_evidence_refs"] == [rev_packet["diff_ref"]]
    assert set(evidence["allowed_evidence_refs"]) == set(rev_packet["allowed_evidence_refs"])


def test_fake_provider_capture_deduplication(project):
    """R2/R3: Model dispatch payload contains clean semantic view without duplicate blocks."""
    store, _, started, plan = authorized(project)
    selected = route("implementer")
    packet = worker_packet(store, started, plan, selected)
    body = json.loads(store.task(started["task_id"])["body"])

    captured_requests = []

    class CapturingObserver:
        name = "mock"
        model = "mock-model"
        reasoning_effort = "low"
        simulated = True

        def invoke(self, request):
            captured_requests.append(request)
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
                    "next_action": "Done",
                },
                model=self.model,
                usage=TokenUsage(input_tokens=10, output_tokens=20, evidence_status="reported"),
            )

    provider = CapturingObserver()
    invoke_role(
        store,
        started["task_id"],
        "implementer",
        packet,
        [selected],
        provider=provider,
        route_id=selected["id"],
        operation_key="test-capture",
    )

    assert len(captured_requests) == 1
    req = captured_requests[0]
    prompt = serialize_codex_prompt(req)
    prompt_obj = json.loads(prompt)

    # Check order: stable role and tool instructions before dynamic task/source/results
    keys = list(prompt_obj.keys())
    assert keys.index("instructions") < keys.index("input_packet")
    assert keys.index("allowed_tool_requests") < keys.index("input_packet")
    assert keys.index("instructions_for_tools") < keys.index("input_packet")

    # Native gateway tools advertised in tool instructions without legacy filesystem.write
    tool_instructions = prompt_obj["instructions_for_tools"]
    assert "filesystem.read" in tool_instructions
    assert "filesystem.write" not in tool_instructions

    # Semantic context is bound with component hashes
    input_packet = prompt_obj["input_packet"]
    assert "rendered_context" in input_packet
    rc = input_packet["rendered_context"]
    assert rc["schema"] == "rendered-context/v1"
    assert "component_hashes" in rc
    assert rc["objective"] == packet["objective"]


def test_legacy_worker_contract_backward_compatibility(project):
    """R2: Legacy worker cards retain criteria/constraints/exclusions for existing readers."""
    store, _, started, plan = authorized(project)
    selected = route("implementer")
    packet = worker_packet(store, started, plan, selected)
    body = json.loads(store.task(started["task_id"])["body"])
    compiled = compile_worker(store, packet)

    supplied = compose_input(
        store,
        started["task_id"],
        body,
        plan,
        "implementer",
        compiled,
        "context-legacy",
        contract="worker-result/v1",
    )
    # Legacy contract retains backward compatibility fields
    assert "criteria" in supplied
    assert "constraints" in supplied
    assert "exclusions" in supplied
    assert "interpretation" in supplied
    assert "rendered_context" in supplied


def test_modern_contract_deduplication(project):
    """R2: Modern contracts eliminate redundant criteria/constraints blocks."""
    store, _, started, plan = authorized(project)
    selected = route("implementer")
    packet = worker_packet(store, started, plan, selected)
    body = json.loads(store.task(started["task_id"])["body"])
    compiled = compile_worker(store, packet)

    supplied = compose_input(
        store,
        started["task_id"],
        body,
        plan,
        "implementer",
        compiled,
        "context-modern",
        contract="implementation-judgment/v1",
    )
    # Modern contract eliminates duplicate top-level fields
    assert "criteria" not in supplied
    assert "constraints" not in supplied
    assert "exclusions" not in supplied
    assert "interpretation" not in supplied
    assert "rendered_context" in supplied
    assert supplied["rendered_context"]["applicable_criteria"] == plan["criteria"]


def test_tool_results_compaction():
    """R2: Compaction deduplicates superseded tool observations while preserving receipts."""
    results = [
        {"call_id": "c1", "tool": "filesystem.read", "result": {"receipt": "r1", "details": {"path": "a.txt"}, "content": ["first content"]}},
        {"call_id": "c2", "tool": "patch.apply", "result": {"receipt": "r2", "details": {"path": "a.txt"}}},
        {"call_id": "c3", "tool": "filesystem.read", "result": {"receipt": "r3", "details": {"path": "a.txt"}, "content": ["second content"]}},
    ]
    compacted = compact_tool_results(results)
    assert len(compacted) == 3
    # First read is marked superseded and its full content removed
    assert compacted[0]["result"].get("superseded") is True
    assert "content" not in compacted[0]["result"]
    assert compacted[0]["result"]["receipt"] == "r1"
    # Second read retains content
    assert compacted[2]["result"]["content"] == ["second content"]


def test_tool_results_compaction_superseded_by_write():
    """R2: Reads followed by writes without further reads are marked superseded."""
    results = [
        {"call_id": "c1", "tool": "filesystem.read", "result": {"receipt": "r1", "details": {"path": "b.txt"}, "content": ["old file bytes"]}},
        {"call_id": "c2", "tool": "patch.apply", "result": {"receipt": "r2", "details": {"path": "b.txt"}}},
    ]
    compacted = compact_tool_results(results)
    assert len(compacted) == 2
    # The read before the patch is superseded by the patch write
    assert compacted[0]["result"].get("superseded") is True
    assert "content" not in compacted[0]["result"]
    assert compacted[0]["result"]["receipt"] == "r1"


def test_verify_rendered_context_rejects_tampering(project):
    """R1: verify_rendered_context enforces schema and rejects altered component or rendered hashes."""
    store, _, started, plan = authorized(project)
    selected = route("implementer")
    packet = worker_packet(store, started, plan, selected)
    compiled = compile_worker(store, packet)

    rendered = render_semantic_context(
        store,
        started["task_id"],
        "implementer",
        compiled,
        contract="worker-result/v1",
        tools=["filesystem.read", "patch.apply"],
    )
    assert verify_rendered_context(rendered) is True

    # Tampered rendered hash is rejected
    tampered_rendered = {**rendered, "rendered_hash": "sha256:" + "0" * 64}
    with pytest.raises(Mark2Error) as exc_info:
        verify_rendered_context(tampered_rendered)
    assert exc_info.value.code == "RENDERED_HASH_MISMATCH"

    # Tampered component hash is rejected
    tampered_comp = {
        **rendered,
        "component_hashes": {**rendered["component_hashes"], "objective": "sha256:" + "0" * 64},
    }
    tampered_comp["rendered_hash"] = compute_rendered_hash(tampered_comp)
    with pytest.raises(Mark2Error) as exc_info:
        verify_rendered_context(tampered_comp)
    assert exc_info.value.code == "COMPONENT_HASH_MISMATCH"


def test_reviewer_objective_uses_task_original_request(project):
    """R1: Reviewer role objective reflects canonical task original_request, not first worker work item."""
    store, _, started, plan = authorized(project, paths=["value.txt", "unrelated.txt"])
    write_new(store, started, path="value.txt", item="W-1", content="new\n")
    rev_packet = review_packet(store, started["task_id"], contract="review-judgment/v1")
    body = json.loads(store.task(started["task_id"])["body"])

    rendered = render_semantic_context(
        store,
        started["task_id"],
        "code_reviewer",
        rev_packet,
        body=body,
        plan=plan,
        contract="review-judgment/v1",
    )
    # Reviewer objective must match the task request, not W-1's 'Update value.txt'
    assert rendered["objective"] == body["original_request"]
    assert rendered["objective"] != plan["tasks"][0]["objective"]


def test_reviewer_prompt_deduplication_of_diff_and_sources(project):
    """R2: Reviewer prompt envelope contains diff and decisive sources in rendered_context only once."""
    store, _, started, plan = authorized(project, risk="high")
    write_new(store, started)
    check = run_check(store, started)
    rev_packet = review_packet(store, started["task_id"], contract="review-judgment/v1")
    body = json.loads(store.task(started["task_id"])["body"])

    supplied = compose_input(
        store,
        started["task_id"],
        body,
        plan,
        "code_reviewer",
        rev_packet,
        "c-rev-dedup",
        contract="review-judgment/v1",
    )
    req = Invocation(
        run_id="r1",
        model_tier="standard",
        idempotency_key="k1",
        role="code_reviewer",
        prompt="review prompt",
        input_packet=supplied,
        output_schema={},
        max_output_tokens=1000,
    )
    prompt = serialize_codex_prompt(req)
    prompt_obj = json.loads(prompt)

    # Diff is canonical in rendered_context.selected_source_evidence
    evidence = prompt_obj["input_packet"]["rendered_context"]["selected_source_evidence"]
    assert bool(evidence.get("actual_diff")) is True
    assert len(evidence.get("decisive_sources", [])) > 0

    # Diff, decisive sources, and criteria are stripped from input_packet["input"]
    clean_input = prompt_obj["input_packet"]["input"]
    assert "actual_diff" not in clean_input
    assert "decisive_sources" not in clean_input
    assert "criteria" not in clean_input
    assert "frozen_decision" not in clean_input
    assert all("receipt" not in c and "verification" not in c for c in clean_input.get("checks", []))

    # Citations references remain accessible in input_packet["input"]
    assert "diff_ref" in clean_input
    assert "source_refs" in clean_input
    assert "required_evidence_refs" in clean_input
    assert "allowed_evidence_refs" in clean_input

    # Serialized prompt contains diff marker exactly once
    assert prompt.count("--- before/value.txt") == 1


def test_worker_prompt_deduplication_of_objective_and_context(project):
    """R2: Worker prompt envelope does not duplicate rendered_context or task objective."""
    store, _, started, plan = authorized(project)
    selected = route("implementer")
    packet = worker_packet(store, started, plan, selected)
    compiled = compile_worker(store, packet)
    body = json.loads(store.task(started["task_id"])["body"])

    supplied = compose_input(
        store,
        started["task_id"],
        body,
        plan,
        "implementer",
        compiled,
        "c-impl-dedup",
        contract="implementation-judgment/v1",
    )
    req = Invocation(
        run_id="r1",
        model_tier="standard",
        idempotency_key="k1",
        role="implementer",
        prompt="impl prompt",
        input_packet=supplied,
        output_schema={},
        max_output_tokens=1000,
    )
    prompt = serialize_codex_prompt(req)
    prompt_obj = json.loads(prompt)

    # Top-level input_packet contains rendered_context
    assert "rendered_context" in prompt_obj["input_packet"]

    # Nested input does NOT duplicate rendered_context or component hashes
    clean_input = prompt_obj["input_packet"]["input"]
    assert "rendered_context" not in clean_input
    assert "component_hashes" not in clean_input
    assert "rendered_hash" not in clean_input

    # Nested protected block does not duplicate criteria/constraints/objective
    assert "criteria" not in clean_input["protected"]
    assert "constraints" not in clean_input["protected"]
    assert "original_request" not in clean_input["protected"]
    assert "reference_access" not in clean_input


def test_reviewer_objective_precedence_over_transient_input_objective(project):
    """R1: Reviewer role objective strictly resolves to canonical body original_request even when input has objective."""
    store, _, started, plan = authorized(project, paths=["value.txt"])
    write_new(store, started, path="value.txt", item="W-1", content="new\n")
    rev_packet = review_packet(store, started["task_id"], contract="review-judgment/v1")
    rev_packet_with_transient = {**rev_packet, "objective": "transient worker item objective"}
    body = json.loads(store.task(started["task_id"])["body"])

    rendered = render_semantic_context(
        store,
        started["task_id"],
        "code_reviewer",
        rev_packet_with_transient,
        body=body,
        plan=plan,
        contract="review-judgment/v1",
    )
    assert rendered["objective"] == body["original_request"]
    assert rendered["objective"] != "transient worker item objective"


def test_legacy_code_review_v2_deduplicates_diff_and_sources(project):
    """R2: Legacy code-review/v2 prompt deduplicates diff and decisive sources from input_packet[input]."""
    store, _, started, plan = authorized(project, risk="high")
    write_new(store, started)
    check = run_check(store, started)
    rev_packet = review_packet(store, started["task_id"], contract="code-review/v2")
    body = json.loads(store.task(started["task_id"])["body"])

    supplied = compose_input(
        store,
        started["task_id"],
        body,
        plan,
        "code_reviewer",
        rev_packet,
        "c-rev-legacy-dedup",
        contract="code-review/v2",
    )
    req = Invocation(
        run_id="r1",
        model_tier="standard",
        idempotency_key="k1",
        role="code_reviewer",
        prompt="review prompt",
        input_packet=supplied,
        output_schema={},
        max_output_tokens=1000,
    )
    prompt = serialize_codex_prompt(req)
    prompt_obj = json.loads(prompt)

    # Diff is canonical in rendered_context.selected_source_evidence
    evidence = prompt_obj["input_packet"]["rendered_context"]["selected_source_evidence"]
    assert bool(evidence.get("actual_diff")) is True
    assert len(evidence.get("decisive_sources", [])) > 0

    # Diff and decisive sources are stripped from input_packet["input"]
    clean_input = prompt_obj["input_packet"]["input"]
    assert "actual_diff" not in clean_input
    assert "decisive_sources" not in clean_input
    assert all("receipt" not in c and "verification" not in c for c in clean_input.get("checks", []))

    # Citations references remain accessible in input_packet["input"]
    assert "diff_ref" in clean_input
    assert "source_refs" in clean_input

    # Serialized prompt contains diff marker exactly once
    assert prompt.count("--- before/value.txt") == 1


def test_schema_requires_frozen_decision():
    """R1: rendered-context/v1 schema requires frozen_decision to be present (null or object)."""
    obj = {
        "schema": "rendered-context/v1",
        "task_id": "T-1",
        "project_id": "P-1",
        "role": "implementer",
        "objective": "do something",
        "applicable_criteria": [{"id": "AC-1", "statement": "stmt"}],
        "constraints": ["c1"],
        "exclusions": ["ex1"],
        # frozen_decision missing
        "selected_source_evidence": {},
        "allowed_gateway_operations": ["filesystem.read"],
        "output_contract": "worker-result/v1",
        "component_hashes": {
            "objective": "sha256:" + "a" * 64,
            "applicable_criteria": "sha256:" + "a" * 64,
            "constraints": "sha256:" + "a" * 64,
            "exclusions": "sha256:" + "a" * 64,
            "frozen_decision": "sha256:" + "a" * 64,
            "selected_source_evidence": "sha256:" + "a" * 64,
            "allowed_gateway_operations": "sha256:" + "a" * 64,
            "output_contract": "sha256:" + "a" * 64,
        },
        "rendered_hash": "sha256:" + "a" * 64,
    }
    with pytest.raises(Mark2Error) as exc_info:
        validate(obj, "rendered-context/v1")
    assert "frozen_decision" in str(exc_info.value)

    # With frozen_decision=None, validation succeeds
    obj["frozen_decision"] = None
    assert validate(obj, "rendered-context/v1") == obj


def test_serialize_codex_prompt_compacts_tool_results():
    """R2: serialize_codex_prompt automatically applies compact_tool_results to tool_results."""
    req = Invocation(
        run_id="r1",
        role="implementer",
        prompt="instructions",
        input_packet={"output_contract": "implementation-judgment/v1", "rendered_context": {"schema": "rendered-context/v1", "role": "implementer"}},
        model_tier="standard",
        max_output_tokens=1000,
        idempotency_key="k1",
        tool_results=(
            {"call_id": "c1", "tool": "filesystem.read", "result": {"receipt": "r1", "details": {"path": "a.txt"}, "content": ["stale content"]}},
            {"call_id": "c2", "tool": "patch.apply", "result": {"receipt": "r2", "details": {"path": "a.txt"}}},
        ),
    )
    prompt = serialize_codex_prompt(req)
    parsed = json.loads(prompt)
    assert parsed["tool_results"][0]["result"].get("superseded") is True
    assert "content" not in parsed["tool_results"][0]["result"]


def test_context_tokens_compacts_tool_results():
    """R2: context_tokens uses compacted tool results for accurate token budgeting."""
    supplied = {
        "output_contract": "worker-result/v1",
        "rendered_context": {"schema": "rendered-context/v1"},
    }
    tools = []
    tool_results = [
        {"call_id": f"c{i}", "tool": "filesystem.read", "result": {"receipt": f"r{i}", "details": {"path": "a.txt"}, "content": ["x" * 5000]}}
        for i in range(5)
    ]
    tokens = context_tokens(supplied, "implementer", tools, tool_results)
    # Compacted tokens should be significantly smaller than 5 * 5000 bytes estimate
    assert tokens < 4000


def test_codex_subscription_has_role_instructions_ast_constant():
    """R2: codex_subscription module exposes the AST constant required by check_readiness_transport."""
    import ast
    from mark2.providers import codex_subscription
    tree = ast.parse(Path(codex_subscription.__file__).read_text())
    instruction = next(
        n.value for n in ast.walk(tree)
        if isinstance(n, ast.Constant) and isinstance(n.value, str) and n.value.startswith("Return anx_codex_role_v2: output_json")
    )
    assert "Available gateway operations: {ops}" in instruction


def test_code_reviewer_has_empty_allowed_gateway_operations(project):
    """R1: code_reviewer role strictly receives empty allowed_gateway_operations regardless of task grant tools."""
    store, _, started, plan = authorized(project, risk="high")
    rev_packet = review_packet(store, started["task_id"], contract="review-judgment/v1")
    body = json.loads(store.task(started["task_id"])["body"])

    rendered = render_semantic_context(
        store,
        started["task_id"],
        "code_reviewer",
        rev_packet,
        body=body,
        plan=plan,
        contract="review-judgment/v1",
    )
    assert rendered["allowed_gateway_operations"] == []
    assert rendered["component_hashes"]["allowed_gateway_operations"] == digest([])


def test_non_worker_role_objective_does_not_corrupt_to_worker_subtask(project):
    """R1: Non-worker roles (planner, researcher, sizer, etc.) retain task original_request even when plan tasks exist."""
    store, _, started, plan = authorized(project)
    body = json.loads(store.task(started["task_id"])["body"])

    planner_render = render_semantic_context(
        store,
        started["task_id"],
        "planner",
        {"criteria": plan["criteria"], "constraints": body["constraints"]},
        body=body,
        plan=plan,
        contract="change-plan/v3",
    )
    assert planner_render["objective"] == body["original_request"]
    assert planner_render["objective"] != plan["tasks"][0]["objective"]


def test_schema_rejects_extraneous_component_hashes():
    """R1: rendered-context/v1 schema strictly rejects extraneous keys in component_hashes."""
    valid_hashes = {
        "objective": "sha256:" + "a" * 64,
        "applicable_criteria": "sha256:" + "a" * 64,
        "constraints": "sha256:" + "a" * 64,
        "exclusions": "sha256:" + "a" * 64,
        "frozen_decision": "sha256:" + "a" * 64,
        "selected_source_evidence": "sha256:" + "a" * 64,
        "allowed_gateway_operations": "sha256:" + "a" * 64,
        "output_contract": "sha256:" + "a" * 64,
    }
    obj = {
        "schema": "rendered-context/v1",
        "task_id": "T-1",
        "project_id": "P-1",
        "role": "implementer",
        "objective": "do something",
        "applicable_criteria": [{"id": "AC-1", "statement": "stmt"}],
        "constraints": ["c1"],
        "exclusions": ["ex1"],
        "frozen_decision": None,
        "selected_source_evidence": {},
        "allowed_gateway_operations": ["filesystem.read"],
        "output_contract": "worker-result/v1",
        "component_hashes": {**valid_hashes, "injected_extraneous": "sha256:" + "0" * 64},
        "rendered_hash": "sha256:" + "a" * 64,
    }
    with pytest.raises(Mark2Error) as exc_info:
        validate(obj, "rendered-context/v1")
    assert "injected_extraneous" in str(exc_info.value) or "additional" in str(exc_info.value).lower()


def test_compose_input_re_renders_on_role_mismatch(project):
    """R2: compose_input invalidates and re-renders semantic context if cached role differs."""
    store, _, started, plan = authorized(project)
    body = json.loads(store.task(started["task_id"])["body"])
    selected = route("implementer")
    packet = worker_packet(store, started, plan, selected)
    compiled = compile_worker(store, packet)

    #compiled has role="implementer"
    assert compiled["rendered_context"]["role"] == "implementer"

    # Call compose_input with role="documenter"
    supplied = compose_input(
        store,
        started["task_id"],
        body,
        plan,
        "documenter",
        compiled,
        "ctx-doc-mismatch",
        contract="worker-result/v1",
    )
    assert supplied["rendered_context"]["role"] == "documenter"


def test_wrapped_input_packet_extracts_criteria_constraints_and_decision():
    """R1: render_semantic_context properly extracts criteria, constraints, and decision from wrapped input envelopes."""
    wrapped_packet = {
        "input": {
            "objective": "Target sub-task",
            "criteria": [{"id": "c1", "statement": "statement 1"}],
            "constraints": ["con1"],
            "frozen_decision": {"invariants": ["inv1"], "allowed_local_choices": []},
            "decision_ref": "dec-1",
            "tools": ["filesystem.read"],
        }
    }
    rendered = render_semantic_context(
        None,
        "T-wrap",
        "implementer",
        wrapped_packet,
        contract="worker-result/v1",
    )
    assert rendered["objective"] == "Target sub-task"
    assert rendered["applicable_criteria"] == [{"id": "c1", "statement": "statement 1"}]
    assert rendered["constraints"] == ["con1"]
    assert rendered["frozen_decision"]["decision_ref"] == "dec-1"
    assert rendered["allowed_gateway_operations"] == ["filesystem.read"]


def test_context_tokens_measures_deduplicated_model_input():
    """R2: context_tokens accounts for the exact deduplicated model view including citation references."""
    supplied = {
        "output_contract": "review-judgment/v1",
        "input_scope": {"mode": "full"},
        "context_id": "ctx-1",
        "author_context_id": "auth-1",
        "project_id": "proj-1",
        "task_id": "T-1",
        "plan_hash": "h1",
        "snapshot": "s1",
        "original_request": "Req",
        "steering_version": 1,
        "tools": "none",
        "input": {
            "diff_ref": "sha256:" + "d" * 64,
            "source_refs": ["sha256:" + "s" * 64],
            "checks": [{"id": "chk-1", "status": "PASSED", "receipt_ref": "sha256:" + "r" * 64}],
        },
        "rendered_context": {
            "schema": "rendered-context/v1",
            "task_id": "T-1",
            "project_id": "proj-1",
            "role": "code_reviewer",
            "objective": "Req",
            "applicable_criteria": [{"id": "c1", "statement": "s1"}],
            "constraints": ["c1"],
            "exclusions": ["ex1"],
            "frozen_decision": None,
            "selected_source_evidence": {"actual_diff": "diff bytes...", "decisive_sources": [], "checks": []},
            "allowed_gateway_operations": [],
            "output_contract": "review-judgment/v1",
            "component_hashes": {
                "objective": "sha256:" + "a" * 64,
                "applicable_criteria": "sha256:" + "a" * 64,
                "constraints": "sha256:" + "a" * 64,
                "exclusions": "sha256:" + "a" * 64,
                "frozen_decision": "sha256:" + "a" * 64,
                "selected_source_evidence": "sha256:" + "a" * 64,
                "allowed_gateway_operations": "sha256:" + "a" * 64,
                "output_contract": "sha256:" + "a" * 64,
            },
            "rendered_hash": "sha256:" + "a" * 64,
        },
        "component_hashes": {},
        "rendered_hash": "sha256:" + "a" * 64,
    }
    tokens = context_tokens(supplied, "code_reviewer", [])
    assert tokens > 1000


def test_serialized_codex_prompt_preserves_frozen_decision_choice_rationale_and_exclusions_worker(project):
    """R06 regression: Modern worker prompt retains decision choice, rationale, and explicit exclusions."""
    store, runtime, started, plan = prepared(project)
    task_id = started["task_id"]
    sentinel_choice = "SENTINEL_CHOICE_ATOMIC_SWAP"
    sentinel_rationale = "SENTINEL_RATIONALE_AVOIDS_CORRUPTION"
    sentinel_exclusion = "SENTINEL_EXCLUSION_PRESERVE_DB"
    sentinel_invariant = "SENTINEL_INVARIANT_KEEP_API"

    decision_ref = store.artifact({
        "schema": "decision/v1",
        "question": "How to handle file updates?",
        "considered_options": [
            {"id": sentinel_choice, "benefits": ["Atomic"], "downside": ["Extra temp file"], "assumptions": ["POSIX fs"]},
            {"id": "direct-write", "benefits": ["Simple"], "downside": ["Risky"], "assumptions": []},
        ],
        "choice": sentinel_choice,
        "rationale": sentinel_rationale,
        "invariants": [sentinel_invariant],
        "allowed_local_choices": ["local_var_names"],
        "unresolved_decisions": [],
    })
    plan["decision_ref"] = decision_ref

    # Update body exclusions
    with store.transaction() as db:
        body = json.loads(store.task(task_id)["body"])
        body["exclusions"] = [sentinel_exclusion]
        db.execute("UPDATE tasks SET body=? WHERE id=?", (json.dumps(body), task_id))

    pin = runtime.submit_plan(plan)["plan_hash"]
    runtime.authorize(task_id, pin, source="test operator authority", execution_mode="local")

    selected = route("implementer")
    packet = worker_packet(store, started, plan, selected)
    packet["invariants"] = [sentinel_invariant]
    packet["allowed_local_choices"] = ["local_var_names"]
    compiled = compile_worker(store, packet)
    body = json.loads(store.task(task_id)["body"])

    supplied = compose_input(
        store,
        task_id,
        body,
        plan,
        "implementer",
        compiled,
        "ctx-worker-r06",
        contract="implementation-judgment/v1",
    )

    request = Invocation(
        run_id="run-1",
        role="implementer",
        prompt="Role instructions...",
        input_packet=supplied,
        model_tier="tier1",
        max_output_tokens=4096,
        idempotency_key="key-1",
        model="test-model",
        tools=(),
        tool_results=(),
    )
    serialized = serialize_codex_prompt(request)
    assert sentinel_choice in serialized, "Selected frozen choice was omitted from serialized worker prompt"
    assert sentinel_rationale in serialized, "Frozen choice rationale was omitted from serialized worker prompt"
    assert sentinel_exclusion in serialized, "Task exclusion was omitted from serialized worker prompt"
    assert sentinel_invariant in serialized, "Frozen invariant was omitted from serialized worker prompt"


def test_serialized_codex_prompt_preserves_frozen_decision_choice_rationale_and_exclusions_reviewer(project):
    """R06 regression: Reviewer prompt retains decision choice, rationale, and explicit exclusions."""
    store, runtime, started, plan = prepared(project)
    task_id = started["task_id"]
    sentinel_choice = "SENTINEL_CHOICE_REVIEW_OPTION_A"
    sentinel_rationale = "SENTINEL_RATIONALE_REVIEW_JUSTIFICATION"
    sentinel_exclusion = "SENTINEL_EXCLUSION_REVIEW_OUT_OF_SCOPE"
    sentinel_invariant = "SENTINEL_INVARIANT_REVIEW_IMMUTABLE"

    decision_ref = store.artifact({
        "schema": "decision/v1",
        "question": "How to verify and review changes?",
        "considered_options": [
            {"id": sentinel_choice, "benefits": ["Rigorous"], "downside": ["Takes time"], "assumptions": ["Offline checks"]},
            {"id": "fast-track", "benefits": ["Fast"], "downside": ["Risky"], "assumptions": []},
        ],
        "choice": sentinel_choice,
        "rationale": sentinel_rationale,
        "invariants": [sentinel_invariant],
        "allowed_local_choices": ["naming"],
        "unresolved_decisions": [],
    })
    plan["decision_ref"] = decision_ref

    # Update body exclusions
    with store.transaction() as db:
        body = json.loads(store.task(task_id)["body"])
        body["exclusions"] = [sentinel_exclusion]
        db.execute("UPDATE tasks SET body=? WHERE id=?", (json.dumps(body), task_id))

    pin = runtime.submit_plan(plan)["plan_hash"]
    runtime.authorize(task_id, pin, source="test operator authority", execution_mode="local")

    write_new(store, started)
    run_check(store, started)

    rev_packet = review_packet(store, task_id, contract="review-judgment/v1")
    body = json.loads(store.task(task_id)["body"])

    supplied = compose_input(
        store,
        task_id,
        body,
        plan,
        "code_reviewer",
        rev_packet,
        "ctx-reviewer-r06",
        contract="review-judgment/v1",
    )

    request = Invocation(
        run_id="run-rev",
        role="code_reviewer",
        prompt="Reviewer instructions...",
        input_packet=supplied,
        model_tier="tier1",
        max_output_tokens=4096,
        idempotency_key="key-rev",
        model="test-model",
        tools=(),
        tool_results=(),
    )
    serialized = serialize_codex_prompt(request)
    assert sentinel_choice in serialized, "Selected frozen choice was omitted from serialized reviewer prompt"
    assert sentinel_rationale in serialized, "Frozen choice rationale was omitted from serialized reviewer prompt"
    assert sentinel_exclusion in serialized, "Task exclusion was omitted from serialized reviewer prompt"
    assert sentinel_invariant in serialized, "Frozen invariant was omitted from serialized reviewer prompt"


def test_tampering_decisive_fields_invalidates_rendered_binding(project):
    """R06 regression: Changing choice, rationale, or exclusions invalidates hashes."""
    store, _, started, plan = authorized(project)
    selected = route("implementer")
    packet = worker_packet(store, started, plan, selected)
    compiled = compile_worker(store, packet)

    rendered = render_semantic_context(
        store,
        started["task_id"],
        "implementer",
        compiled,
        contract="worker-result/v1",
        tools=["filesystem.read"],
    )

    # Tampering exclusions invalidates hash
    tampered_exclusions = dict(rendered)
    tampered_exclusions["exclusions"] = ["injected_tampered_exclusion"]
    with pytest.raises(Mark2Error) as exc:
        verify_rendered_context(tampered_exclusions)
    assert "MISMATCH" in exc.value.code or "match" in str(exc.value).lower()

    # Tampering frozen decision choice invalidates hash
    if rendered.get("frozen_decision"):
        tampered_dec = dict(rendered)
        tampered_dec["frozen_decision"] = dict(rendered["frozen_decision"])
        tampered_dec["frozen_decision"]["choice"] = "tampered_choice"
        with pytest.raises(Mark2Error) as exc:
            verify_rendered_context(tampered_dec)
        assert "MISMATCH" in exc.value.code or "match" in str(exc.value).lower()


def test_invalid_essential_decision_fails_before_inference(project):
    """R06 regression: Unavailable or invalid essential decision must fail before inference."""
    store, runtime, started, plan = authorized(project)
    selected = route("implementer")
    packet = worker_packet(store, started, plan, selected)
    compiled = compile_worker(store, packet)

    # Tamper plan decision_ref to non-existent artifact
    tampered_plan = dict(plan)
    tampered_plan["decision_ref"] = "sha256:" + "0" * 64

    with pytest.raises(Mark2Error) as exc:
        render_semantic_context(
            store,
            started["task_id"],
            "implementer",
            compiled,
            plan=tampered_plan,
            contract="worker-result/v1",
        )
    assert exc.value.code in {"NOT_FOUND", "DECISION_VERSION", "DECISION_CHOICE", "DECISION_INCOMPLETE", "DECISION_CONTEXT_OVERFLOW", "ARTIFACT_NOT_FOUND", "ARTIFACT_MISSING"}





