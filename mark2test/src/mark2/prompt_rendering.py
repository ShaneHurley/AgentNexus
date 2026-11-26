"""Single-pass semantic context rendering with component hash binding and deduplication."""
from __future__ import annotations

import json
from typing import Any, Dict, List, Optional

from .contracts import validate
from .errors import Mark2Error, require
from .util import canonical, digest


def render_semantic_context(
    store,
    task_id: str,
    role: str,
    input_packet: Dict[str, Any],
    *,
    body: Optional[Dict[str, Any]] = None,
    plan: Optional[Dict[str, Any]] = None,
    grant: Optional[Dict[str, Any]] = None,
    context_id: Optional[str] = None,
    contract: Optional[str] = None,
    tools: Optional[Any] = None,
) -> Dict[str, Any]:
    """Build a deterministic, model-facing semantic view containing exactly one canonical copy
    of task objective, applicable criteria, constraints, frozen decision, selected source evidence,
    allowed gateway operations, and output contract. Binds component SHA-256 hashes.
    """
    if body is None:
        if store:
            task = store.task(task_id)
            body = json.loads(task["body"])
        else:
            body = {}

    # Source freshness preflight check if store and body with current_inventory available
    if store and body and "current_inventory" in body:
        from .inputs import task_inventory
        from .project import inventory
        observed = task_inventory(store, body, full_inventory=inventory)
        require(
            observed == body["current_inventory"],
            "WORKSPACE_STALE",
            "Refresh changed source evidence before spending on inference",
        )

    if (plan is None or grant is None) and store:
        from .authority import Authority
        try:
            _, _, plan_rec, grant_rec = Authority(store, task_id).records()
            plan = plan or plan_rec
            grant = grant or grant_rec
        except Exception:
            pass

    inner_input = input_packet.get("input") if (isinstance(input_packet, dict) and isinstance(input_packet.get("input"), dict)) else None

    # Extract objective
    objective = None
    if role == "code_reviewer":
        objective = (body.get("original_request") if body else None)
    elif role in {"planner", "researcher", "sizer", "alignment_checker", "brainstormer"}:
        objective = (body.get("original_request") if body else None) or (
            input_packet.get("objective") if isinstance(input_packet, dict) else None
        ) or (inner_input.get("objective") if inner_input else None)
    if not objective and isinstance(input_packet, dict):
        if "packet" in input_packet and isinstance(input_packet["packet"], dict):
            objective = input_packet["packet"].get("objective")
        elif "objective" in input_packet:
            objective = input_packet.get("objective")
        elif inner_input:
            if "packet" in inner_input and isinstance(inner_input["packet"], dict):
                objective = inner_input["packet"].get("objective")
            elif "objective" in inner_input:
                objective = inner_input.get("objective")
    if not objective and plan and "tasks" in plan:
        work_item_id = (input_packet.get("packet") or {}).get("work_item_id")
        if not work_item_id and inner_input:
            work_item_id = (inner_input.get("packet") or {}).get("work_item_id")
        if work_item_id:
            for item in plan["tasks"]:
                if item.get("id") == work_item_id:
                    objective = item.get("objective")
                    break
        if not objective and role not in {"code_reviewer", "planner", "researcher", "sizer", "alignment_checker", "brainstormer"}:
            if plan["tasks"]:
                objective = plan["tasks"][0].get("objective")
    if not objective:
        objective = (body.get("original_request") if body else "") or ""

    require(
        isinstance(objective, str) and bool(objective.strip()),
        "OBJECTIVE_REQUIRED",
        "Canonical task objective is required for semantic context rendering",
    )

    # Extract applicable criteria (oracles)
    applicable_criteria = None
    if isinstance(input_packet, dict):
        if "packet" in input_packet and isinstance(input_packet["packet"], dict):
            applicable_criteria = input_packet["packet"].get("acceptance_criteria")
        elif "criteria" in input_packet:
            applicable_criteria = input_packet.get("criteria")
        elif "applicable_criteria" in input_packet:
            applicable_criteria = input_packet.get("applicable_criteria")
        elif inner_input:
            if "packet" in inner_input and isinstance(inner_input["packet"], dict):
                applicable_criteria = inner_input["packet"].get("acceptance_criteria")
            elif "criteria" in inner_input:
                applicable_criteria = inner_input.get("criteria")
            elif "applicable_criteria" in inner_input:
                applicable_criteria = inner_input.get("applicable_criteria")
    if applicable_criteria is None and plan and "criteria" in plan:
        applicable_criteria = plan.get("criteria")

    require(
        applicable_criteria is not None and isinstance(applicable_criteria, list) and len(applicable_criteria) > 0,
        "ORACLE_REQUIRED",
        "Applicable acceptance criteria or oracle verification required before inference",
    )

    # Extract constraints
    if body is not None and "constraints" in body:
        constraints = body["constraints"]
    elif isinstance(input_packet, dict) and "protected" in input_packet and isinstance(input_packet["protected"], dict):
        constraints = input_packet["protected"].get("constraints")
    elif isinstance(input_packet, dict) and "constraints" in input_packet:
        constraints = input_packet.get("constraints")
    elif inner_input:
        if "protected" in inner_input and isinstance(inner_input["protected"], dict):
            constraints = inner_input["protected"].get("constraints")
        elif "constraints" in inner_input:
            constraints = inner_input.get("constraints")
    else:
        constraints = None

    require(
        constraints is not None and isinstance(constraints, list),
        "CONSTRAINT_REQUIRED",
        "Task constraints are required for semantic rendering preflight",
    )

    # Extract exclusions
    exclusions = None
    if body and "exclusions" in body:
        exclusions = body["exclusions"]
    elif isinstance(input_packet, dict) and "protected" in input_packet and isinstance(input_packet["protected"], dict) and "exclusions" in input_packet["protected"]:
        exclusions = input_packet["protected"].get("exclusions")
    elif isinstance(input_packet, dict) and "exclusions" in input_packet:
        exclusions = input_packet.get("exclusions")
    elif inner_input:
        if "protected" in inner_input and isinstance(inner_input["protected"], dict) and "exclusions" in inner_input["protected"]:
            exclusions = inner_input["protected"].get("exclusions")
        elif "exclusions" in inner_input:
            exclusions = inner_input.get("exclusions")
    elif plan and "exclusions" in plan:
        exclusions = plan.get("exclusions")

    if exclusions is None:
        exclusions = []
    elif isinstance(exclusions, tuple):
        exclusions = list(exclusions)

    require(
        exclusions is not None and isinstance(exclusions, list),
        "EXCLUSIONS_REQUIRED",
        "Task exclusions are required for semantic rendering preflight",
    )

    # Extract frozen decision
    frozen_decision = None
    decision = None
    if plan and "decision_ref" in plan:
        ref = plan.get("decision_ref")
        if ref:
            require(store is not None, "STORE_REQUIRED", "Store is required to resolve frozen decision")
            from .decisions import frozen_decision as get_frozen_decision
            decision = get_frozen_decision(store, plan)
            frozen_decision = {
                "decision_ref": ref,
                "choice": decision.get("choice"),
                "rationale": decision.get("rationale"),
                "invariants": sorted(decision.get("invariants", [])),
                "allowed_local_choices": sorted(decision.get("allowed_local_choices", [])),
            }
        else:
            frozen_decision = None
    elif isinstance(input_packet, dict):
        source_packet = input_packet
        if "protected" not in source_packet and "frozen_decision" not in source_packet and inner_input:
            source_packet = inner_input
        if "protected" in source_packet and isinstance(source_packet["protected"], dict):
            dec = source_packet["protected"].get("frozen_decision")
            if dec:
                frozen_decision = {
                    "decision_ref": source_packet["protected"].get("decision_ref") or (dec.get("decision_ref") if isinstance(dec, dict) else None),
                    "choice": dec.get("choice") if isinstance(dec, dict) else None,
                    "rationale": dec.get("rationale") if isinstance(dec, dict) else None,
                    "invariants": sorted(dec.get("invariants", [])) if isinstance(dec, dict) else [],
                    "allowed_local_choices": sorted(dec.get("allowed_local_choices", [])) if isinstance(dec, dict) else [],
                }
        elif "frozen_decision" in source_packet:
            dec = source_packet["frozen_decision"]
            if dec:
                frozen_decision = {
                    "decision_ref": source_packet.get("decision_ref") or (dec.get("decision_ref") if isinstance(dec, dict) else None),
                    "choice": dec.get("choice") if isinstance(dec, dict) else None,
                    "rationale": dec.get("rationale") if isinstance(dec, dict) else None,
                    "invariants": sorted(dec.get("invariants", [])) if isinstance(dec, dict) else [],
                    "allowed_local_choices": sorted(dec.get("allowed_local_choices", [])) if isinstance(dec, dict) else [],
                }

    # Extract selected source evidence
    selected_source_evidence: Dict[str, Any] = {}
    if role == "code_reviewer":
        rev_packet = input_packet.get("input") if (isinstance(input_packet, dict) and "input" in input_packet) else input_packet
        selected_source_evidence = {
            "actual_diff": rev_packet.get("actual_diff", ""),
            "diff_ref": rev_packet.get("diff_ref"),
            "decisive_sources": rev_packet.get("decisive_sources", []),
            "checks": rev_packet.get("checks", []),
            "source_refs": sorted(rev_packet.get("source_refs", [])),
            "required_evidence_refs": sorted(rev_packet.get("required_evidence_refs", [])),
            "allowed_evidence_refs": sorted(rev_packet.get("allowed_evidence_refs", [])),
        }
        if rev_packet.get("input_scope"):
            selected_source_evidence["input_scope"] = rev_packet.get("input_scope")
    else:
        protected = (input_packet.get("protected") or {}) if isinstance(input_packet, dict) else {}
        selected_source_evidence = {
            "reference_access": input_packet.get("reference_access", []) if isinstance(input_packet, dict) else [],
            "conventions": (protected.get("conventions", {}) or {}).get("convention_sources", []),
            "input_scope": protected.get("input_scope") or (input_packet.get("input_scope") if isinstance(input_packet, dict) else None),
        }
        if protected.get("repository_map"):
            selected_source_evidence["repository_map"] = protected.get("repository_map")
        if isinstance(input_packet, dict) and input_packet.get("navigation_status"):
            selected_source_evidence["navigation_status"] = input_packet.get("navigation_status")

    if selected_source_evidence.get("input_scope") is None and store and body:
        from .inputs import scope_info
        selected_source_evidence["input_scope"] = scope_info(store, body)

    # Allowed gateway operations
    allowed_gateway_operations = []
    if role == "code_reviewer":
        allowed_gateway_operations = []
    elif tools is not None:
        allowed_gateway_operations = sorted(t["name"] if isinstance(t, dict) else t for t in tools)
    elif isinstance(input_packet, dict) and "packet" in input_packet and "tools" in input_packet["packet"]:
        allowed_gateway_operations = sorted(input_packet["packet"]["tools"])
    elif isinstance(input_packet, dict) and "tools" in input_packet and isinstance(input_packet["tools"], list):
        allowed_gateway_operations = sorted(t["name"] if isinstance(t, dict) else t for t in input_packet["tools"])
    elif inner_input:
        if "packet" in inner_input and "tools" in inner_input["packet"]:
            allowed_gateway_operations = sorted(inner_input["packet"]["tools"])
        elif "tools" in inner_input and isinstance(inner_input["tools"], list):
            allowed_gateway_operations = sorted(t["name"] if isinstance(t, dict) else t for t in inner_input["tools"])
        elif grant and "tools" in grant:
            allowed_gateway_operations = sorted(grant["tools"])
    elif grant and "tools" in grant:
        allowed_gateway_operations = sorted(grant["tools"])

    # Output contract
    output_contract = contract
    if not output_contract and isinstance(input_packet, dict):
        output_contract = input_packet.get("output_contract")
        if not output_contract and "packet" in input_packet:
            output_contract = input_packet["packet"].get("return_schema")
    if not output_contract:
        from .dispatch import ROLE_OUTPUT
        output_contract = ROLE_OUTPUT.get(role, "worker-result/v1")

    require(
        isinstance(output_contract, str) and bool(output_contract),
        "OUTPUT_CONTRACT_REQUIRED",
        "Output contract is required for semantic context rendering",
    )

    project_id = store.project_id if store else (body.get("project_id") or "unspecified_project")

    # Canonical component hashes
    component_hashes = {
        "objective": digest(objective),
        "applicable_criteria": digest(applicable_criteria),
        "constraints": digest(sorted(constraints)),
        "exclusions": digest(sorted(exclusions)),
        "frozen_decision": digest(frozen_decision),
        "selected_source_evidence": digest(selected_source_evidence),
        "allowed_gateway_operations": digest(allowed_gateway_operations),
        "output_contract": digest(output_contract),
    }

    rendered = {
        "schema": "rendered-context/v1",
        "task_id": task_id,
        "project_id": project_id,
        "role": role,
        "objective": objective,
        "applicable_criteria": applicable_criteria,
        "constraints": sorted(constraints),
        "exclusions": sorted(exclusions),
        "frozen_decision": frozen_decision,
        "selected_source_evidence": selected_source_evidence,
        "allowed_gateway_operations": allowed_gateway_operations,
        "output_contract": output_contract,
        "component_hashes": component_hashes,
    }

    rendered["rendered_hash"] = compute_rendered_hash(rendered)
    validate(rendered, "rendered-context/v1")
    return rendered


def compute_rendered_hash(rendered: Dict[str, Any]) -> str:
    """Compute canonical SHA-256 digest of rendered context view excluding rendered_hash."""
    without_hash = {k: v for k, v in rendered.items() if k != "rendered_hash"}
    return digest(without_hash)


def verify_rendered_context(rendered: Dict[str, Any]) -> bool:
    """Verify that rendered context is valid against schema and all component/rendered hashes match."""
    validate(rendered, "rendered-context/v1")
    expected_hash = compute_rendered_hash(rendered)
    require(
        rendered.get("rendered_hash") == expected_hash,
        "RENDERED_HASH_MISMATCH",
        "Rendered context hash does not match canonical view digest",
    )
    hashes = rendered.get("component_hashes", {})
    require(hashes.get("objective") == digest(rendered.get("objective")), "COMPONENT_HASH_MISMATCH", "Objective component hash mismatch")
    require(hashes.get("applicable_criteria") == digest(rendered.get("applicable_criteria")), "COMPONENT_HASH_MISMATCH", "Applicable criteria component hash mismatch")
    require(hashes.get("constraints") == digest(rendered.get("constraints")), "COMPONENT_HASH_MISMATCH", "Constraints component hash mismatch")
    require(hashes.get("exclusions") == digest(rendered.get("exclusions")), "COMPONENT_HASH_MISMATCH", "Exclusions component hash mismatch")
    require(hashes.get("frozen_decision") == digest(rendered.get("frozen_decision")), "COMPONENT_HASH_MISMATCH", "Frozen decision component hash mismatch")
    require(hashes.get("selected_source_evidence") == digest(rendered.get("selected_source_evidence")), "COMPONENT_HASH_MISMATCH", "Selected source evidence component hash mismatch")
    require(hashes.get("allowed_gateway_operations") == digest(rendered.get("allowed_gateway_operations")), "COMPONENT_HASH_MISMATCH", "Allowed gateway operations component hash mismatch")
    require(hashes.get("output_contract") == digest(rendered.get("output_contract")), "COMPONENT_HASH_MISMATCH", "Output contract component hash mismatch")
    return True


def serialize_codex_prompt(request, *, envelope_version="anx_codex_role_v2") -> str:
    """Serialize Codex request prompt putting stable role/tool instructions before
    dynamic task/source/results and replacing legacy filesystem.write with native
    gateway operations.
    """
    tool_names = [tool["name"] for tool in request.tools] if request.tools else []
    ops = ", ".join(tool_names) if tool_names else "none"
    instructions_for_tools = (
        "Return anx_codex_role_v2: output_json is a JSON-encoded role output string or null; "
        "tool_calls contain name, arguments_json (JSON-encoded arguments), call_id. "
        "Return either output or tool requests. Native Codex tools are unavailable. "
        "Nexus tool_calls are declarative requests only: emitting one does not execute a native tool "
        "or write in this read-only Codex sandbox. PolicyGateway separately validates approval, scope, "
        "and the effective role grant before executing any request. "
        f"Available gateway operations: {ops}. "
        "Request authorized operations through tool_calls; "
        "do not treat the native read-only sandbox as a prohibition on returning gateway requests."
    )
    input_packet = deduplicate_model_input(request.input_packet)
    tool_results = compact_tool_results(list(request.tool_results)) if request.tool_results else request.tool_results
    envelope = {
        "envelope_version": envelope_version,
        "role": request.role,
        "instructions": request.prompt,
        "allowed_tool_requests": request.tools,
        "instructions_for_tools": instructions_for_tools,
        "output_schema": request.output_schema,
        "max_output_tokens_advisory": request.max_output_tokens,
        "input_packet": input_packet,
        "tool_results": tool_results,
    }
    return json.dumps(envelope)


def deduplicate_model_input(input_packet: Any) -> Any:
    """Eliminate redundant serialized blocks across task packets, role prompts, and diffs,
    preserving backward compatibility for existing readers.
    """
    if not isinstance(input_packet, dict):
        return input_packet
    out = dict(input_packet)
    if "rendered_context" not in out:
        return out

    contract = out.get("output_contract")
    is_legacy_worker = contract in {"worker-result/v1", "worker-result/v2"}
    if not is_legacy_worker:
        # Modern contracts: eliminate duplicate top-level fields
        out.pop("criteria", None)
        out.pop("constraints", None)
        out.pop("exclusions", None)
        out.pop("interpretation", None)
        if out["rendered_context"].get("objective") == out.get("original_request"):
            out.pop("original_request", None)

    # Clean input sub-packet if present
    raw_input = out.get("input")
    if isinstance(raw_input, dict):
        clean_input = dict(raw_input)
        # Eliminate nested rendered context duplicates
        clean_input.pop("rendered_context", None)
        clean_input.pop("component_hashes", None)
        clean_input.pop("rendered_hash", None)

        role = out.get("rendered_context", {}).get("role") or out.get("role")
        if role == "code_reviewer":
            # Actual diff, decisive sources, and criteria are already
            # canonical in rendered_context; keep only citation references in input
            clean_input.pop("actual_diff", None)
            clean_input.pop("decisive_sources", None)
            clean_input.pop("criteria", None)
            clean_input.pop("frozen_decision", None)
            if "checks" in clean_input and isinstance(clean_input["checks"], list):
                clean_input["checks"] = [
                    {"id": c.get("id"), "status": c.get("status"), "receipt_ref": c.get("receipt_ref")}
                    for c in clean_input["checks"]
                    if isinstance(c, dict)
                ]
        elif not is_legacy_worker:
            # Worker tasks: deduplicate nested packet and protected blocks
            if isinstance(clean_input.get("protected"), dict):
                clean_prot = dict(clean_input["protected"])
                clean_prot.pop("constraints", None)
                clean_prot.pop("criteria", None)
                clean_prot.pop("original_request", None)
                clean_prot.pop("exclusions", None)
                clean_prot.pop("interpretation", None)
                clean_input["protected"] = clean_prot
            clean_input.pop("reference_access", None)
            clean_input.pop("navigation_status", None)

        out["input"] = clean_input

    return out


def compact_tool_results(tool_results: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Deduplicate repeated file reads in tool results when superseded by subsequent reads/writes,
    preserving full receipt references.
    """
    if not tool_results or len(tool_results) <= 1:
        return tool_results
    latest_op_indices = {}
    for idx, item in enumerate(tool_results):
        tool = item.get("tool")
        if tool in {"filesystem.read", "patch.apply"}:
            details = item.get("result", {}).get("details", {})
            path = details.get("path") or item.get("result", {}).get("path") or item.get("arguments", {}).get("path")
            if path:
                latest_op_indices[path] = idx
    compacted = []
    for idx, item in enumerate(tool_results):
        if item.get("tool") == "filesystem.read":
            details = item.get("result", {}).get("details", {})
            path = details.get("path") or item.get("result", {}).get("path") or item.get("arguments", {}).get("path")
            if path and latest_op_indices.get(path, idx) > idx:
                res = dict(item["result"])
                res["superseded"] = True
                res.pop("content", None)
                compacted.append({**item, "result": res})
                continue
        compacted.append(item)
    return compacted
