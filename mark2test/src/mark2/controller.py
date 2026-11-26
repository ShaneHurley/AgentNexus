"""Compact daily coding controller: unified run/continue orchestration."""
from __future__ import annotations

import copy
import difflib
import json
import os
from pathlib import Path
import shlex
import sys
from typing import Any, Callable
import uuid

from .contracts import canonical, digest, plan_hash, validate
from .decisions import frozen_decision
from .errors import Mark2Error, require
from .inputs import task_inventory, snapshot_hash
from .orchestration import ready_work, run_serial
from .project import changes, inventory
from .resources import resource_hash
from .routing import risk_evidence
from .runtime import Runtime
from .state import Store
from .usage import aggregate
from .util import confined
from .continuation import resume

CANONICAL_EXECUTION_POLICIES = {
    "durable_active_budget": "durable_active_budget",
    "strict_execution_window": "strict_execution_window",
    "strict_wall_clock": "strict_execution_window",
}

CANONICAL_CLOSEOUT_POLICIES = {
    "preserve_delayed_closeout": "preserve_delayed_closeout",
    "strict_execution_window": "strict_execution_window",
}


def normalize_execution_policy(policy: str | None) -> str:
    if policy is None:
        return "durable_active_budget"
    require(
        policy in CANONICAL_EXECUTION_POLICIES,
        "POLICY_INVALID",
        f"Unknown or unsupported execution policy '{policy}'",
        allowed=sorted(list(CANONICAL_EXECUTION_POLICIES.keys())),
    )
    return CANONICAL_EXECUTION_POLICIES[policy]


def normalize_closeout_policy(policy: str | None) -> str:
    if policy is None:
        return "preserve_delayed_closeout"
    require(
        policy in CANONICAL_CLOSEOUT_POLICIES,
        "POLICY_INVALID",
        f"Unknown or unsupported closeout policy '{policy}'",
        allowed=sorted(list(CANONICAL_CLOSEOUT_POLICIES.keys())),
    )
    return CANONICAL_CLOSEOUT_POLICIES[policy]


def resolve_checkpoint(store: Store, task_id: str) -> str | None:
    """Authoritatively resolve the latest unconsumed checkpoint for a task from the continuations table."""
    with store.connect() as db:
        row = db.execute("SELECT id, body FROM continuations WHERE task_id=? ORDER BY rowid DESC", (task_id,)).fetchone()
    if not row:
        return None
    ckpt_id, body_raw = row
    try:
        continuation = json.loads(body_raw)
    except Exception as err:
        raise Mark2Error("CHECKPOINT_CORRUPT", f"Continuation record for task {task_id} is corrupt: {err}")
    if continuation.get("consumed") or continuation.get("status") in {"consumed", "settled"}:
        task = store.task(task_id)
        task_body = json.loads(task["body"])
        is_terminal = task["status"] in {"ACCEPTED", "SIMULATED", "ANSWERED", "CANCELLED", "FAILED"} or task_body.get("cancel_requested")
        from .orchestration import ready_work
        work = ready_work(store, task_id)
        work_done = not work.get("remaining_items")
        if not is_terminal and not work_done and task_body.get("resumed_from") == ckpt_id:
            return ckpt_id
        raise Mark2Error("CHECKPOINT_CONSUMED", f"Latest continuation for task {task_id} has already been consumed")
    return ckpt_id


def detect_risk(objective: str, criteria: list[dict], paths: list[str] | None = None) -> str:
    """Enforce risk floor: detect security/auth/concurrency/migrations or keep risk high."""
    text = objective + " " + " ".join(c.get("statement", "") for c in criteria)
    reasons = risk_evidence(text, paths or [])
    if reasons:
        return "high"
    return "low"


def make_compact_plan(
    store: Store,
    started: dict,
    *,
    paths: list[str] | None = None,
    size: str = "S",
    risk: str = "low",
    verification: dict | None = None,
    checks: list[dict] | None = None,
    methods: list[dict] | None = None,
    check_command: list[str] | str | None = None,
    expectations: list[dict] | None = None,
    decision: dict | str | None = None,
    rollback: str | None = None,
) -> dict:
    """Deterministic compact plan generator for XS/S tasks without model planning calls."""
    task_id = started["task_id"]
    base_snapshot = started["base_snapshot"]
    brief = started["brief"]
    paths = list(paths or [])
    req_text = brief.get("original_request") or brief.get("interpretation") or "task"

    # 1. Decision
    if decision is None:
        decision_val = {
            "schema": "decision/v1",
            "question": f"How to address objective: {req_text}?",
            "considered_options": [{
                "id": "direct-implementation",
                "benefits": ["Minimal blast radius, directly satisfies criteria"],
                "downside": ["Scope limited to specified files"],
                "assumptions": ["Approved criteria remain current"]
            }],
            "choice": "direct-implementation",
            "rationale": f"Apply minimal necessary changes to satisfy {req_text}.",
            "invariants": ["Preserve existing unrelated behavior and structure"],
            "allowed_local_choices": ["Internal helper names and formatting"],
            "unresolved_decisions": []
        }
        decision_ref = store.artifact(decision_val)
    elif isinstance(decision, dict):
        validate(decision, "decision/v1")
        decision_ref = store.artifact(decision)
    else:
        decision_ref = decision

    # 2. Checks & Methods
    if verification is not None:
        require(
            checks is None and methods is None and check_command is None and expectations is None,
            "INPUT_CONFLICT",
            "Cannot combine verification bundle with checks, methods, check_command, or expectations",
        )
        validate(verification, "compact-verification/v1")
        verification_copy = copy.deepcopy(verification)
        checks = verification_copy["checks"]
        methods = [
            {
                **m,
                "schema": "verification-method/v1",
                "snapshot_ref": base_snapshot,
                "result_receipt_refs": [],
            }
            for m in verification_copy["methods"]
        ]
    elif checks is not None:
        require(
            check_command is None,
            "INPUT_CONFLICT",
            "Cannot combine checks with check_command",
        )
        require(
            methods is not None,
            "VERIFICATION_REQUIRED",
            "Explicit methods are required when checks are supplied",
            missing_verification=["methods"],
        )
        checks = copy.deepcopy(checks)
        methods = copy.deepcopy(methods)
        require(
            all(c.get("expectations") for c in checks),
            "VERIFICATION_REQUIRED",
            "Every check requires explicit expectations",
            missing_verification=["expectations"],
        )
    elif check_command is not None:
        require(
            expectations is not None and methods is not None,
            "VERIFICATION_REQUIRED",
            "Legacy check_command shorthand requires explicit expectations and method V-01",
            missing_verification=[k for k, v in [("expectations", expectations), ("methods", methods)] if v is None],
        )
        require(
            len(methods) == 1 and methods[0].get("id") == "V-01",
            "VERIFICATION_REQUIRED",
            "Legacy check_command shorthand requires exactly one method with ID V-01",
        )
        argv = check_command if isinstance(check_command, list) else shlex.split(check_command)
        checks = [{
            "id": "C-01",
            "argv": argv,
            "cwd": ".",
            "timeout_seconds": 30,
            "expected_exit_code": 0,
            "method_refs": ["V-01"],
            "required_inputs": paths,
            "environment": {"kind": "local", "image": None},
            "expectations": copy.deepcopy(expectations),
        }]
        bound_methods = []
        for m in copy.deepcopy(methods):
            m_bound = dict(m)
            if "schema" not in m_bound:
                m_bound["schema"] = "verification-method/v1"
            if "snapshot_ref" not in m_bound:
                m_bound["snapshot_ref"] = base_snapshot
            if "result_receipt_refs" not in m_bound:
                m_bound["result_receipt_refs"] = []
            bound_methods.append(m_bound)
        methods = bound_methods
    else:
        require(
            False,
            "VERIFICATION_REQUIRED",
            "Explicit verification checks and methods are required",
            missing_verification=["checks", "methods"],
        )

    # 3. Tasks / Work Items
    if paths:
        tasks = []
        if len(paths) == 1:
            tasks.append({
                "id": "W-1",
                "role": "implementer",
                "objective": f"Update {paths[0]} for {req_text}",
                "ownership": [paths[0]],
                "dependencies": [],
                "checks": [c["id"] for c in checks]
            })
        else:
            for i, p in enumerate(paths):
                item_checks = [c["id"] for c in checks if p in c.get("required_inputs", [])]
                if not item_checks:
                    item_checks = [c["id"] for c in checks]
                tasks.append({
                    "id": f"W-{i+1}",
                    "role": "implementer",
                    "objective": f"Update {p} for {req_text}",
                    "ownership": [p],
                    "dependencies": [f"W-{i}"] if i > 0 else [],
                    "checks": item_checks
                })
    else:
        tasks = [{
            "id": "W-1",
            "role": "implementer",
            "objective": req_text,
            "ownership": [],
            "dependencies": [],
            "checks": [c["id"] for c in checks]
        }]

    plan_schema = "change-plan/v3" if started.get("input_manifest_ref") else "change-plan/v2"
    plan = {
        "schema": plan_schema,
        "project_id": store.project_id,
        "task_id": task_id,
        "original_request_hash": brief["original_request_hash"],
        "steering_version": 0,
        "base_snapshot": base_snapshot,
        "decision_ref": decision_ref,
        "resource_hash": resource_hash(),
        "policy_version": "gateway/v1",
        "size": size,
        "risk": risk,
        "scope": paths,
        "required_writes": paths,
        "criteria": brief["criteria"],
        "methods": methods,
        "tasks": tasks,
        "checks": checks,
        "unresolved_decisions": [],
        "rollback": rollback or f"Restore exact preimage before {task_id}"
    }
    if plan_schema == "change-plan/v3":
        plan["input_manifest_ref"] = started["input_manifest_ref"]

    return plan


def compute_task_diff(store: Store, task_id: str) -> str:
    """Compute unified diff between task baseline and current files."""
    task = store.task(task_id)
    body = json.loads(task["body"])
    base_inv = body.get("base_inventory", {})
    curr_inv = task_inventory(store, body, full_inventory=inventory)
    changed = changes(base_inv, curr_inv)
    baseline_contents = body.get("baseline_contents", {})
    parts = []
    for name in sorted(changed):
        ref = baseline_contents.get(name)
        before = store.read_artifact(ref).decode("utf-8") if ref else ""
        path = confined(store.root, name)
        after = path.read_text(encoding="utf-8") if path.exists() else ""
        parts.extend(difflib.unified_diff(
            before.splitlines(keepends=True),
            after.splitlines(keepends=True),
            fromfile="before/" + name,
            tofile="after/" + name
        ))
    return "".join(parts)


def create_alignment(store: Store, task_id: str, verdict: str = "BLOCKED") -> dict:
    """Create a BLOCKED alignment template; requesting PASS/PARTIAL raises ALIGNMENT_JUDGMENT_REQUIRED."""
    if verdict != "BLOCKED":
        raise Mark2Error("ALIGNMENT_JUDGMENT_REQUIRED", "Automatic PASS/PARTIAL alignment is disabled; author a substantive alignment/v2 judgment")
    from .alignment import alignment_template
    return alignment_template(store, task_id)


def _format_result(
    store: Store,
    task_id: str,
    *,
    result: dict | None = None,
    next_action: str | None = None,
    status: str | None = None,
    stage: str | None = None,
    missing_verification: list[str] | None = None,
    alignment_packet_ref: str | None = None,
    alignment_template: dict | None = None,
) -> dict:
    task = store.task(task_id)
    body = json.loads(task["body"])
    task_status = task["status"]
    effective_status = status or ("AWAITING_AUTHORIZATION" if task_status == "WAITING_APPROVAL" and not body.get("authorization_ref") else task_status)
    view = {}
    if body.get("authorization_ref"):
        view = ready_work(store, task_id)
        current_stage = view.get("stage", "UNKNOWN")
        checks = view.get("checks", {})
    else:
        current_stage = "WAITING_APPROVAL" if task_status == "WAITING_APPROVAL" else "READY"
        checks = {}
    effective_stage = stage or current_stage

    if not checks and body.get("plan_hash"):
        with store.connect() as db:
            p_row = db.execute("SELECT body FROM plans WHERE hash=?", (body["plan_hash"],)).fetchone()
        if p_row:
            from .evidence import check_states
            checks = check_states(store, task_id, body, json.loads(p_row[0]))

    if checks and body.get("plan_hash"):
        with store.connect() as db:
            p_row = db.execute("SELECT body FROM plans WHERE hash=?", (body["plan_hash"],)).fetchone()
        if p_row:
            from .verification import evidence_kind
            plan_obj = json.loads(p_row[0])
            plan_checks = {c["id"]: c for c in plan_obj.get("checks", [])}
            annotated_checks = {}
            for cid, cstate in checks.items():
                c_def = plan_checks.get(cid)
                ekind = evidence_kind(c_def) if c_def else "smoke"
                annotated_checks[cid] = {**cstate, "evidence_kind": ekind}
            checks = annotated_checks

    diff = compute_task_diff(store, task_id)
    usage = aggregate(store, task_id)
    missing_usage = ["host_planning", "idle_wait"]

    reviewer_forecast = None
    if body.get("plan_hash"):
        with store.connect() as db:
            p_row = db.execute("SELECT body FROM plans WHERE hash=?", (body["plan_hash"],)).fetchone()
        if p_row:
            plan_obj = json.loads(p_row[0])
            from .planning import validate_plan
            if validate_plan(plan_obj).get("required_independent_review"):
                from .review import forecast_reviewer_growth
                reviewer_forecast = forecast_reviewer_growth(store, task_id, plan_obj, body)

    report = None
    if task_status in {"ACCEPTED", "SIMULATED"}:
        with store.connect() as db:
            events = [json.loads(row[0]) for row in db.execute("SELECT body FROM events WHERE task_id=? ORDER BY seq DESC", (task_id,))]
        rec = next((e for e in events if e.get("event") == "acceptance"), None)
        if rec and rec.get("artifact"):
            report = json.loads(store.read_artifact(rec["artifact"]))
        elif result and result.get("status") in {"ACCEPTED", "SIMULATED"}:
            report = result

    checkpoint_ref = None
    if result and result.get("checkpoint"):
        checkpoint_ref = result["checkpoint"]
    elif task_status in {"PAUSED", "CHECKPOINTED"}:
        checkpoint_ref = resolve_checkpoint(store, task_id)

    action = next_action
    if action is None:
        if task_status == "ACCEPTED":
            action = "Task accepted; inspect the recorded evidence and limitations."
        elif task_status == "SIMULATED":
            action = "Simulation finished; no real-task acceptance is claimed."
        elif effective_stage == "AWAITING_REVIEW":
            action = "qualify a distinct reviewer with access to the actual frozen decision/diff/sources"
        elif effective_stage == "AWAITING_ALIGNMENT":
            action = "supply a separate original/steered-intent alignment judgment using the actual criterion receipts"
        elif task_status in {"PAUSED", "CHECKPOINTED"}:
            action = f"mark2 continue --task {task_id}" + (f" --checkpoint {checkpoint_ref}" if checkpoint_ref else "")
        elif task_status == "WAITING_APPROVAL":
            action = f"mark2 continue --task {task_id} --authority-source '<source>'"
        elif result and result.get("next_action"):
            action = result["next_action"]
        else:
            action = view.get("stage", "Inspect task status")

    completion_state = {
        "status": task_status,
        "accepted": (task_status == "ACCEPTED"),
        "simulated": (task_status == "SIMULATED"),
        "provider_live_certified": bool(report and report.get("provider_live_certified", False)),
        "stage": effective_stage,
        "remaining_operations": task["remaining"],
        "plan_hash": body.get("plan_hash"),
        "authorization_ref": body.get("authorization_ref"),
    }

    return {
        "task_id": task_id,
        "status": effective_status,
        "stage": effective_stage,
        "plan_hash": body.get("plan_hash"),
        "diff": diff,
        "checks": checks,
        "completion_state": completion_state,
        "usage": usage,
        "missing_usage": missing_usage,
        "next_action": action,
        "checkpoint_ref": checkpoint_ref,
        "report": report,
        "missing_verification": list(missing_verification or []),
        "alignment_packet_ref": alignment_packet_ref,
        "alignment_template": alignment_template,
        "reviewer_forecast": reviewer_forecast,
        "execution_policy": body.get("execution_policy", "durable_active_budget"),
        "closeout_policy": body.get("closeout_policy", "preserve_delayed_closeout"),
        "verification_file": body.get("verification_file"),
        "budget": task["remaining"],
        "run_descriptor": body.get("run_descriptor"),
        "run_config": {
            "execution_policy": body.get("execution_policy", "durable_active_budget"),
            "closeout_policy": body.get("closeout_policy", "preserve_delayed_closeout"),
            "execution_mode": body.get("execution_mode", "docker"),
            "operation_key": body.get("operation_key"),
            "remaining_operations": task["remaining"],
            "active_seconds_budget": body.get("active_seconds_budget"),
            "verification_file": body.get("verification_file"),
            "run_descriptor": body.get("run_descriptor"),
        },
    }


def _sanitize_provider_metadata(configs: dict | None) -> dict:
    """Extract validated, non-secret execution metadata from provider configuration.

    Credential values (api_key, token, secret, password, auth) are strictly omitted.
    """
    if not configs or not isinstance(configs, dict):
        return {}
    allowed_fields = {"model", "provider", "offline", "simulated", "adapter", "timeout_seconds", "max_turns"}
    sensitive_substrings = ("key", "secret", "token", "password", "auth", "cred", "pass")
    sanitized = {}
    for route_id, route_cfg in configs.items():
        if not isinstance(route_cfg, dict):
            continue
        clean_route = {}
        for k, v in route_cfg.items():
            lower_k = str(k).lower()
            if any(sub in lower_k for sub in sensitive_substrings):
                continue
            if k in allowed_fields:
                clean_route[k] = v
        sanitized[route_id] = clean_route
    return sanitized


def _bind_host_proposal(store: Store, started: dict, proposal: dict, *, paths: list[str], size: str, risk: str, decision: Any = None) -> dict:
    """Validate host-owned proposal fields and bind runtime-owned IDs/hashes exactly once."""
    bound = copy.deepcopy(proposal)
    task_id = started["task_id"]
    base_snapshot = started["base_snapshot"]
    brief = started["brief"]
    plan_schema = bound.get("schema")
    if not plan_schema or plan_schema not in {"change-plan/v2", "change-plan/v3"}:
        plan_schema = "change-plan/v3" if started.get("input_manifest_ref") else "change-plan/v2"

    bound["schema"] = plan_schema
    bound["project_id"] = store.project_id
    bound["task_id"] = task_id
    bound["original_request_hash"] = brief["original_request_hash"]
    bound["steering_version"] = 0
    bound["base_snapshot"] = base_snapshot
    bound["resource_hash"] = resource_hash()
    bound["policy_version"] = "gateway/v1"
    bound["size"] = bound.get("size") or size
    bound["risk"] = bound.get("risk") or risk
    bound["scope"] = bound.get("scope") or paths
    bound["required_writes"] = bound.get("required_writes") or bound["scope"]
    if bound.get("criteria"):
        bound["criteria"] = [
            {"id": f"AC-{i+1:02d}", "statement": c} if isinstance(c, str) else c
            for i, c in enumerate(bound["criteria"])
        ]
    else:
        bound["criteria"] = brief["criteria"]
    bound["unresolved_decisions"] = bound.get("unresolved_decisions", [])
    bound["rollback"] = bound.get("rollback") or f"Restore exact preimage before {task_id}"

    if "decision_ref" not in bound:
        if "decision" in bound:
            dec_obj = bound.pop("decision")
            if isinstance(dec_obj, dict):
                bound["decision_ref"] = store.artifact(dec_obj)
            else:
                bound["decision_ref"] = dec_obj
        elif decision is not None:
            if isinstance(decision, dict):
                bound["decision_ref"] = store.artifact(decision)
            else:
                bound["decision_ref"] = decision
        else:
            req_text = brief.get("original_request") or brief.get("interpretation") or "task"
            dec_val = {
                "schema": "decision/v1",
                "question": f"How to address objective: {req_text}?",
                "considered_options": [{
                    "id": "direct-implementation",
                    "benefits": ["Minimal blast radius, directly satisfies criteria"],
                    "downside": ["Scope limited to specified files"],
                    "assumptions": ["Approved criteria remain current"]
                }],
                "choice": "direct-implementation",
                "rationale": f"Apply minimal necessary changes to satisfy {req_text}.",
                "invariants": ["Preserve existing unrelated behavior and structure"],
                "allowed_local_choices": ["Internal helper names and formatting"],
                "unresolved_decisions": []
            }
            bound["decision_ref"] = store.artifact(dec_val)
    bound.pop("decision", None)

    bound_methods = []
    for m in bound.get("methods", []):
        mb = dict(m)
        if "schema" not in mb:
            mb["schema"] = "verification-method/v1"
        mb["snapshot_ref"] = base_snapshot
        mb["result_receipt_refs"] = []
        bound_methods.append(mb)
    bound["methods"] = bound_methods

    if started.get("input_manifest_ref"):
        bound["input_manifest_ref"] = started["input_manifest_ref"]

    return bound


def run(
    store_or_project: Store | str | Path,
    objective: str,
    criteria: list[dict | str],
    *,
    task_id: str | None = None,
    paths: list[str] | None = None,
    size: str = "S",
    risk: str = "low",
    request_type: str = "change",
    plan: dict | None = None,
    verification: dict | None = None,
    verification_file: str | Path | None = None,
    checks: list[dict] | None = None,
    methods: list[dict] | None = None,
    check_command: list[str] | str | None = None,
    expectations: list[dict] | None = None,
    decision: dict | str | None = None,
    authority_source: str | None = None,
    execution_policy: str = "durable_active_budget",
    closeout_policy: str = "preserve_delayed_closeout",
    execution_mode: str = "docker",
    max_operations: int = 100,
    max_seconds: int = 18000,
    chat_id: str | None = None,
    activation_id: str | None = None,
    input_selection: dict | None = None,
    input_selection_source: str | None = None,
    routes: list[dict] | None = None,
    routes_file: str | Path | None = None,
    provider_configs: str | Path | dict | None = None,
    provider_factory: Callable[[dict], Any] | None = None,
    alignment: dict | None = None,
    auto_align: bool = False,
    operation_key: str | None = None,
    max_items: int = 16,
    max_turns: int = 6,
    max_attempts: int = 2,
) -> dict:
    """Execute or prepare a compact daily coding workflow."""
    paths = list(paths or [])
    norm_criteria = [
        {"id": f"AC-{i+1:02d}", "statement": c} if isinstance(c, str) else c
        for i, c in enumerate(criteria)
    ]

    exec_policy = normalize_execution_policy(execution_policy)
    close_policy = normalize_closeout_policy(closeout_policy)

    # 0. Early configuration input resolution & preflight validation (before Store/task creation)
    if routes_file is not None and routes is None:
        r_path = Path(routes_file).resolve()
        if not r_path.is_file():
            return {
                "status": "BLOCKED",
                "stage": "PREFLIGHT_BLOCKED",
                "error": {
                    "code": "CONFIGURATION_MISSING",
                    "message": f"Routes file not found: {routes_file}",
                    "retryable": False,
                    "required_action": f"Provide a valid routes configuration file at {routes_file}",
                    "evidence_refs": [],
                },
                "next_action": f"Check file path: {routes_file}",
            }
        try:
            routes = json.loads(r_path.read_text())
        except Exception as exc:
            return {
                "status": "BLOCKED",
                "stage": "PREFLIGHT_BLOCKED",
                "error": {
                    "code": "CONFIGURATION_INVALID",
                    "message": f"Routes file {routes_file} is malformed JSON: {exc}",
                    "retryable": False,
                    "required_action": "Fix JSON syntax in routes file",
                    "evidence_refs": [],
                },
                "next_action": "Fix JSON syntax in routes file",
            }

    configs_data = None
    if provider_configs is not None:
        if isinstance(provider_configs, (str, Path)):
            c_path = Path(provider_configs).resolve()
            if not c_path.is_file():
                return {
                    "status": "BLOCKED",
                    "stage": "PREFLIGHT_BLOCKED",
                    "error": {
                        "code": "CONFIGURATION_MISSING",
                        "message": f"Provider configs file not found: {provider_configs}",
                        "retryable": False,
                        "required_action": f"Provide a valid provider configuration file at {provider_configs}",
                        "evidence_refs": [],
                    },
                    "next_action": f"Check file path: {provider_configs}",
                }
            try:
                configs_data = json.loads(c_path.read_text())
            except Exception as exc:
                return {
                    "status": "BLOCKED",
                    "stage": "PREFLIGHT_BLOCKED",
                    "error": {
                        "code": "CONFIGURATION_INVALID",
                        "message": f"Provider configs file {provider_configs} is malformed JSON: {exc}",
                        "retryable": False,
                        "required_action": "Fix JSON syntax in provider configs file",
                        "evidence_refs": [],
                    },
                    "next_action": "Fix JSON syntax in provider configs file",
                }
        elif isinstance(provider_configs, dict):
            configs_data = provider_configs

    if verification_file is not None and verification is None:
        v_path = Path(verification_file).resolve()
        if not v_path.is_file():
            return {
                "status": "BLOCKED",
                "stage": "PREFLIGHT_BLOCKED",
                "error": {
                    "code": "CONFIGURATION_MISSING",
                    "message": f"Verification file not found: {verification_file}",
                    "retryable": False,
                    "required_action": f"Provide a valid verification file at {verification_file}",
                    "evidence_refs": [],
                },
                "next_action": f"Check file path: {verification_file}",
            }
        try:
            verification = json.loads(v_path.read_text())
        except Exception as exc:
            return {
                "status": "BLOCKED",
                "stage": "PREFLIGHT_BLOCKED",
                "error": {
                    "code": "CONFIGURATION_INVALID",
                    "message": f"Verification file {verification_file} is malformed JSON: {exc}",
                    "retryable": False,
                    "required_action": "Fix JSON syntax in verification file",
                    "evidence_refs": [],
                },
                "next_action": "Fix JSON syntax in verification file",
            }

    # 1. Preflight execution readiness check (before Store instantiation to handle uninitialized projects)
    from .preflight import check_preflight
    pf = check_preflight(
        store_or_project,
        task_id=task_id,
        paths=paths,
        execution_mode=execution_mode,
        routes=routes,
        routes_file=routes_file,
        provider_configs=configs_data if configs_data is not None else provider_configs,
        provider_factory=provider_factory,
        verification=verification,
        verification_file=verification_file,
        budget_operations=max_operations,
        budget_seconds=max_seconds,
    )
    if not pf["execution_ready"]:
        return {
            "status": "BLOCKED",
            "stage": "PREFLIGHT_BLOCKED",
            "error": {
                "code": "PREFLIGHT_FAILED",
                "message": "Readiness preflight blocked execution: " + ", ".join(pf["blockers"]),
                "retryable": False,
                "required_action": pf["actions"][0] if pf["actions"] else "Resolve preflight blockers",
                "evidence_refs": [],
            },
            "preflight": pf,
            "blockers": pf["blockers"],
            "actions": pf["actions"],
            "task_id": task_id,
            "next_action": pf["actions"][0] if pf["actions"] else "Run 'mark2 doctor' for detailed readiness remediation",
        }

    store = store_or_project if isinstance(store_or_project, Store) else Store(store_or_project)

    if configs_data is not None and provider_factory is None and routes:
        from .dispatch import codex_provider
        def _built_factory(route):
            require(route["id"] in configs_data, "PROVIDER_CONFIG", "Selected route lacks explicit provider configuration")
            p_cfg = configs_data[route["id"]]
            require(p_cfg.get("model") == route["model"], "MODEL_MISMATCH", "Selected route and provider configuration differ")
            return codex_provider(p_cfg, root=store.root)
        provider_factory = _built_factory

    # 2. Automatic bounded repository and scope discovery (G09)
    discovered_proposal = None
    if not paths and not plan:
        from .discovery import discover_scope
        discovered_proposal = discover_scope(store, objective, norm_criteria)
        if discovered_proposal.get("files"):
            paths = list(discovered_proposal["files"])
        if discovered_proposal.get("risk_class") == "high":
            risk = "high"

    # Enforce risk floor: high-risk changes must never downgrade independent review requirement
    detected_risk = detect_risk(objective, norm_criteria, paths)
    effective_risk = "high" if (risk == "high" or detected_risk == "high") else risk

    # Validate verification bundle if supplied before task creation
    if verification is not None:
        validate(verification, "compact-verification/v1")

    runtime = Runtime(store)

    # Distinguish host proposal (unbound) vs existing bound plan
    is_bound_plan = plan is not None and bool(plan.get("task_id"))

    # Pre-validate host proposal before committing task state to prevent orphan tasks
    if plan is not None and not is_bound_plan:
        require(isinstance(plan, dict), "CONTRACT_INVALID", "Host proposal must be a dictionary")
        if "schema" in plan:
            require(
                plan["schema"] in {"change-plan/v2", "change-plan/v3"},
                "CONTRACT_INVALID",
                f"Unsupported proposal schema: {plan['schema']}; expected change-plan/v2 or change-plan/v3",
            )
        if "project_id" in plan and plan["project_id"] is not None:
            require(
                plan["project_id"] == store.project_id,
                "INPUT_CONFLICT",
                f"Proposal project_id '{plan['project_id']}' conflicts with active project '{store.project_id}'",
            )
        if "task_id" in plan and plan["task_id"]:
            require(False, "INPUT_CONFLICT", f"Unbound proposal must not specify a task_id ({plan['task_id']})")
        if "criteria" in plan and plan["criteria"]:
            require(isinstance(plan["criteria"], list), "CONTRACT_INVALID", "Proposal criteria must be a list")
            prop_criteria = [
                {"id": f"AC-{i+1:02d}", "statement": c} if isinstance(c, str) else c
                for i, c in enumerate(plan["criteria"])
            ]
            for pc in prop_criteria:
                require(isinstance(pc, dict) and "id" in pc and "statement" in pc, "CONTRACT_INVALID", "Malformed proposal criterion")
            if norm_criteria:
                p_map = {c["id"]: c["statement"] for c in prop_criteria}
                n_map = {c["id"]: c["statement"] for c in norm_criteria}
                for cid, stmt in n_map.items():
                    if cid in p_map:
                        require(p_map[cid] == stmt, "INPUT_CONFLICT", f"Proposal criterion {cid} statement conflicts with requested criterion")
                if len(prop_criteria) != len(norm_criteria) or set(p_map.keys()) != set(n_map.keys()):
                    require(False, "INPUT_CONFLICT", "Proposal criteria count/identities conflict with requested criteria")
        for list_field in ("scope", "tasks", "methods", "checks", "required_writes"):
            if list_field in plan:
                require(isinstance(plan[list_field], list), "CONTRACT_INVALID", f"Proposal {list_field} must be a list")

    created_new_task = False
    if is_bound_plan:
        bound_task_id = plan["task_id"]
        require(task_id is None or task_id == bound_task_id, "PLAN_TASK_MISMATCH",
                f"Supplied plan belongs to task '{bound_task_id}' but --task '{task_id}' was requested")
        require(task_id is not None, "PLAN_TASK_MISMATCH",
                f"Supplied plan is already bound to task '{bound_task_id}'; specify --task '{bound_task_id}' to continue existing task or supply an unbound proposal without task_id")
        existing_task = store.task(task_id)
        require(existing_task is not None, "TASK_NOT_FOUND", f"Task {task_id} not found")
        existing_body = json.loads(existing_task["body"])
        require(existing_task["status"] not in {"CANCELLED", "ACCEPTED", "SIMULATED", "ANSWERED", "FAILED"}
                and not existing_body.get("cancel_requested"), "TASK_TERMINAL", f"Cannot submit plan to terminal task ({existing_task['status']})")
        started = {
            "task_id": task_id,
            "base_snapshot": existing_body.get("base_snapshot"),
            "brief": existing_body.get("brief", {"original_request_hash": existing_body.get("original_request_hash"), "criteria": existing_body.get("criteria", norm_criteria)}),
        }
    else:
        require(task_id is None, "INPUT_CONFLICT", "Cannot pass --task when starting a new task without an existing bound plan")
        started = runtime.start(
            objective,
            norm_criteria,
            paths=paths,
            size=size,
            risk=effective_risk,
            request_type=request_type,
            chat_id=chat_id,
            activation_id=activation_id,
            input_selection=input_selection,
            input_selection_source=input_selection_source,
            execution_policy=exec_policy,
            max_operations=max_operations,
            max_seconds=max_seconds,
        )
        task_id = started["task_id"]
        created_new_task = True

    # Plan submission: reuse host-supplied plan or construct compact deterministic plan
    try:
        if is_bound_plan:
            validation = runtime.submit_plan(plan)
            plan_hash_val = validation["plan_hash"]
        elif plan is not None:
            bound_plan = _bind_host_proposal(store, started, plan, paths=paths, size=size, risk=effective_risk, decision=decision)
            validation = runtime.submit_plan(bound_plan)
            plan_hash_val = validation["plan_hash"]
        else:
            compact_plan = make_compact_plan(
                store,
                started,
                paths=paths,
                size=size,
                risk=effective_risk,
                verification=verification,
                checks=checks,
                methods=methods,
                check_command=check_command,
                expectations=expectations,
                decision=decision,
            )
            validation = runtime.submit_plan(compact_plan)
            plan_hash_val = validation["plan_hash"]
    except Mark2Error as exc:
        if exc.code == "VERIFICATION_REQUIRED":
            missing = exc.details.get("missing_verification") or exc.details.get("missing_criteria") or [exc.code]
            return _format_result(
                store,
                task_id,
                status="NEEDS_VERIFICATION",
                stage="NEEDS_VERIFICATION",
                missing_verification=missing,
                next_action=f"Provide verification bundle via mark2 plan --task {task_id} --file <plan.json> && mark2 authorize --task {task_id} (or rerun with --verification-file)",
            )
        if created_new_task:
            with store.transaction() as db:
                t_row = store.task(task_id)
                if t_row:
                    t_b = json.loads(t_row["body"])
                    t_b["error"] = str(exc)
                    db.execute("UPDATE tasks SET status='FAILED', body=? WHERE id=?", (canonical(t_b), task_id))
        raise
    except Exception as exc:
        if created_new_task:
            with store.transaction() as db:
                t_row = store.task(task_id)
                if t_row:
                    t_b = json.loads(t_row["body"])
                    t_b["error"] = str(exc)
                    db.execute("UPDATE tasks SET status='FAILED', body=? WHERE id=?", (canonical(t_b), task_id))
        raise

    # Persist versioned run descriptor and configuration in task body
    op_key = operation_key or f"serial-{task_id[:8]}"
    routes_ref = store.artifact(routes) if routes else None
    routes_path = str(Path(routes_file).resolve()) if routes_file and Path(routes_file).is_file() else None
    routes_sha256 = digest(Path(routes_path).read_bytes()) if routes_path else None

    configs_path = None
    configs_sha256 = None
    configs_ref = None
    if provider_configs is not None:
        if isinstance(provider_configs, (str, Path)) and Path(provider_configs).is_file():
            c_p = Path(provider_configs).resolve()
            configs_path = str(c_p)
            configs_sha256 = digest(c_p.read_bytes())
            raw_cfg = json.loads(c_p.read_text())
            sanitized_meta = _sanitize_provider_metadata(raw_cfg)
            configs_ref = store.artifact(sanitized_meta) if sanitized_meta else None
        elif isinstance(provider_configs, dict):
            sanitized_meta = _sanitize_provider_metadata(provider_configs)
            configs_ref = store.artifact(sanitized_meta) if sanitized_meta else None

    v_file_path = str(Path(verification_file).resolve()) if verification_file and Path(verification_file).is_file() else None
    v_file_sha256 = digest(Path(v_file_path).read_bytes()) if v_file_path else None

    run_desc = {
        "schema": "run-descriptor/v1",
        "operation_key": op_key,
        "execution_mode": execution_mode,
        "execution_policy": exec_policy,
        "closeout_policy": close_policy,
        "max_turns": max_turns,
        "max_attempts": max_attempts,
        "routes_ref": routes_ref,
        "routes_path": routes_path,
        "routes_sha256": routes_sha256,
        "provider_configs_path": configs_path,
        "provider_configs_sha256": configs_sha256,
        "provider_configs_ref": configs_ref,
        "verification_file": v_file_path,
        "verification_sha256": v_file_sha256,
    }

    with store.transaction() as db:
        t_row = store.task(task_id)
        t_body = json.loads(t_row["body"])
        t_body["closeout_policy"] = close_policy
        t_body["execution_policy"] = exec_policy
        t_body["execution_mode"] = execution_mode
        t_body["operation_key"] = op_key
        t_body["run_descriptor"] = run_desc
        if discovered_proposal:
            t_body["discovered_scope"] = discovered_proposal
        if verification_file:
            t_body["verification_file"] = str(verification_file)
        if verification:
            t_body["verification"] = verification
        db.execute("UPDATE tasks SET body=? WHERE id=?", (canonical(t_body), task_id))

    # If authority source is not supplied, halt at waiting authorization
    if authority_source is None:
        return _format_result(
            store,
            task_id,
            next_action=f"mark2 continue --task {task_id} --authority-source '<source>'",
        )

    # Authorize with durable active budget policy
    runtime.authorize(
        task_id,
        plan_hash_val,
        source=authority_source,
        execution_mode=execution_mode,
        schema="authorization/v2",
        closeout_policy=close_policy,
        execution_policy=exec_policy,
    )

    # Serial execution if routes and provider_factory are provided
    result = None
    if routes and provider_factory:
        result = run_serial(
            store,
            task_id,
            routes,
            provider_factory=provider_factory,
            operation_key=op_key,
            max_items=max_items,
            max_turns=max_turns,
            max_attempts=max_attempts,
            alignment=alignment,
        )
    align_packet_ref = None
    align_draft = None
    if auto_align:
        stage_now = result.get("stage") if result else None
        if stage_now is None:
            view = ready_work(store, task_id)
            stage_now = view.get("stage")
        if stage_now == "AWAITING_ALIGNMENT":
            from .alignment import alignment_packet, alignment_template as build_template
            info = alignment_packet(store, task_id)
            align_packet_ref = info["packet_ref"]
            align_draft = build_template(store, task_id)

    return _format_result(
        store,
        task_id,
        result=result,
        alignment_packet_ref=align_packet_ref,
        alignment_template=align_draft,
    )


def continue_task(
    store_or_project: Store | str | Path,
    task_id: str,
    *,
    authority_source: str | None = None,
    checkpoint_ref: str | None = None,
    execution_mode: str | None = None,
    execution_policy: str | None = None,
    closeout_policy: str | None = None,
    verification: dict | None = None,
    verification_file: str | Path | None = None,
    routes: list[dict] | None = None,
    routes_file: str | Path | None = None,
    provider_configs: str | Path | dict | None = None,
    provider_factory: Callable[[dict], Any] | None = None,
    alignment: dict | None = None,
    auto_align: bool = False,
    operation_key: str | None = None,
    max_items: int = 16,
    max_turns: int = 6,
    max_attempts: int = 2,
) -> dict:
    """Resume and continue a paused, checkpointed, or awaiting task without duplicate work."""
    store = store_or_project if isinstance(store_or_project, Store) else Store(store_or_project)
    task_rec = store.task(task_id)
    require(task_rec is not None, "TASK_NOT_FOUND", f"Task {task_id} not found")
    body = json.loads(task_rec["body"])

    owner = uuid.uuid4().hex
    lease_key = f"__continue__:{task_id}"
    continue_lease_seconds = int(os.environ.get("MARK2_CONTINUE_LEASE_SECONDS", os.environ.get("MARK2_LEASE_SECONDS", 120)))
    continue_fence = store.acquire(lease_key, owner, seconds=continue_lease_seconds)
    try:
        # 1. Require task installation identity
        from .installations import require_task_installation
        require_task_installation(store, body)

        # 2. Reject cancelled or terminal tasks
        require(
            task_rec["status"] not in {"ACCEPTED", "SIMULATED", "ANSWERED", "CANCELLED", "FAILED"}
            and not body.get("cancel_requested"),
            "TASK_TERMINAL",
            f"Cannot continue a terminal or cancelled task ({task_rec['status']})",
        )


        # 3. Check for unresolved operations or reservations
        with store.connect() as db:
            pending_inv = db.execute("SELECT key FROM invocations WHERE task_id=? AND state!='complete'", (task_id,)).fetchall()
            uncertain_res = db.execute("SELECT operation_key FROM budget_reservations WHERE task_id=? AND status='uncertain'", (task_id,)).fetchall()
        require(not pending_inv and not uncertain_res, "RECONCILIATION_REQUIRED", "Unresolved provider invocations require reconciliation before continuing")

        # 4. Extract run descriptor
        desc = body.get("run_descriptor")

        # Policy resolution
        if execution_policy is not None:
            exec_policy = normalize_execution_policy(execution_policy)
        elif desc and desc.get("execution_policy"):
            exec_policy = normalize_execution_policy(desc["execution_policy"])
        else:
            exec_policy = normalize_execution_policy(body.get("execution_policy", "durable_active_budget"))

        if closeout_policy is not None:
            close_policy = normalize_closeout_policy(closeout_policy)
        elif desc and desc.get("closeout_policy"):
            close_policy = normalize_closeout_policy(desc["closeout_policy"])
        else:
            close_policy = normalize_closeout_policy(body.get("closeout_policy", "preserve_delayed_closeout"))

        # Execution mode resolution
        if execution_mode is not None:
            effective_exec_mode = execution_mode
        elif desc and desc.get("execution_mode"):
            effective_exec_mode = desc["execution_mode"]
        else:
            effective_exec_mode = body.get("execution_mode", "docker")

        # Operation key resolution: keep original identity!
        if operation_key is not None:
            op_key = operation_key
        elif desc and desc.get("operation_key"):
            op_key = desc["operation_key"]
        elif body.get("operation_key"):
            op_key = body["operation_key"]
        else:
            op_key = f"serial-{task_id[:8]}"

        # Limits resolution: preserve original nondefault limits if omitted on continue
        effective_max_turns = max_turns if max_turns != 6 else (desc.get("max_turns", 6) if desc else max_turns)
        effective_max_attempts = max_attempts if max_attempts != 2 else (desc.get("max_attempts", 2) if desc else max_attempts)

        # Routes resolution and revalidation
        if routes is None:
            if routes_file:
                r_p = Path(routes_file).resolve()
                require(r_p.is_file(), "CONFIGURATION_MISSING", f"Specified routes file not found: {routes_file}")
                routes = json.loads(r_p.read_text())
            elif desc:
                if desc.get("routes_path"):
                    r_p = Path(desc["routes_path"])
                    require(r_p.is_file(), "CONFIGURATION_MISSING", f"Saved routes configuration file not found at {r_p}; restore file or supply explicit --routes-file")
                    curr_h = digest(r_p.read_bytes())
                    require(curr_h == desc["routes_sha256"], "CONFIGURATION_CHANGED", f"Saved routes configuration file changed at {r_p}; expected hash {desc['routes_sha256']}, got {curr_h}")
                    routes = json.loads(r_p.read_text())
                elif desc.get("routes_ref"):
                    routes = json.loads(store.read_artifact(desc["routes_ref"]))

        # Provider configs resolution and revalidation
        if provider_factory is None:
            configs_dict = None
            if provider_configs is not None:
                if isinstance(provider_configs, (str, Path)):
                    c_p = Path(provider_configs).resolve()
                    require(c_p.is_file(), "CONFIGURATION_MISSING", f"Specified provider configuration file not found: {provider_configs}")
                    configs_dict = json.loads(c_p.read_text())
                elif isinstance(provider_configs, dict):
                    configs_dict = provider_configs
            elif desc:
                if desc.get("provider_configs_path"):
                    c_p = Path(desc["provider_configs_path"])
                    require(c_p.is_file(), "CONFIGURATION_MISSING", f"Saved provider configuration file not found at {c_p}; restore file or supply explicit --provider-configs")
                    curr_h = digest(c_p.read_bytes())
                    require(curr_h == desc["provider_configs_sha256"], "CONFIGURATION_CHANGED", f"Saved provider configuration file changed at {c_p}; expected hash {desc['provider_configs_sha256']}, got {curr_h}")
                    configs_dict = json.loads(c_p.read_text())
                elif desc.get("provider_configs_ref"):
                    configs_dict = json.loads(store.read_artifact(desc["provider_configs_ref"]))

            if configs_dict and routes:
                from .dispatch import codex_provider
                def _built_factory(route):
                    require(route["id"] in configs_dict, "PROVIDER_CONFIG", "Selected route lacks explicit provider configuration")
                    p_cfg = configs_dict[route["id"]]
                    require(p_cfg.get("model") == route["model"], "MODEL_MISMATCH", "Selected route and provider configuration differ")
                    return codex_provider(p_cfg, root=store.root)
                provider_factory = _built_factory

        # Verification resolution & revalidation
        updated_body = False
        if verification_file is not None:
            v_p = Path(verification_file).resolve()
            require(v_p.is_file(), "CONFIGURATION_MISSING", f"Specified verification file not found: {verification_file}")
            body["verification_file"] = str(v_p)
            updated_body = True
            if verification is None:
                verification = json.loads(v_p.read_text())
        elif desc and desc.get("verification_file"):
            v_p = Path(desc["verification_file"])
            require(v_p.is_file(), "CONFIGURATION_MISSING", f"Saved verification file not found at {v_p}")
            if desc.get("verification_sha256"):
                curr_vh = digest(v_p.read_bytes())
                require(curr_vh == desc["verification_sha256"], "CONFIGURATION_CHANGED", f"Saved verification file changed at {v_p}")
            if verification is None:
                verification = json.loads(v_p.read_text())
        if verification is not None:
            body["verification"] = verification
            updated_body = True

        body["closeout_policy"] = close_policy
        body["execution_policy"] = exec_policy
        body["execution_mode"] = effective_exec_mode
        body["operation_key"] = op_key
        updated_body = True
        if updated_body:
            with store.transaction() as db:
                db.execute("UPDATE tasks SET body=? WHERE id=?", (canonical(body), task_id))

        # Check explicit checkpoint if supplied
        if checkpoint_ref is not None:
            with store.connect() as db:
                c_row = db.execute("SELECT body FROM continuations WHERE id=? AND task_id=?", (checkpoint_ref, task_id)).fetchone()
            if not c_row:
                raise Mark2Error("CHECKPOINT_NOT_FOUND", f"Checkpoint {checkpoint_ref} not found for task {task_id}")
            try:
                c_data = json.loads(c_row[0])
            except Exception as err:
                raise Mark2Error("CHECKPOINT_CORRUPT", f"Continuation record {checkpoint_ref} is corrupt: {err}")
            if c_data.get("consumed") or c_data.get("status") in {"consumed", "settled"}:
                is_terminal = task_rec["status"] in {"ACCEPTED", "SIMULATED", "ANSWERED", "CANCELLED", "FAILED"} or body.get("cancel_requested")
                from .orchestration import ready_work
                work = ready_work(store, task_id)
                work_done = not work.get("remaining_items")
                if not (not is_terminal and not work_done and body.get("resumed_from") == checkpoint_ref):
                    raise Mark2Error("CHECKPOINT_CONSUMED", f"Checkpoint {checkpoint_ref} has already been consumed")

        # Resume if paused or checkpointed
        if task_rec["status"] in {"PAUSED", "CHECKPOINTED"}:
            if checkpoint_ref:
                resolved_ckpt = checkpoint_ref
            else:
                resolved_ckpt = resolve_checkpoint(store, task_id)
                require(
                    resolved_ckpt is not None,
                    "CHECKPOINT_NOT_FOUND",
                    f"No checkpoint or continuation found for task {task_id}",
                )
            ckpt_data = json.loads(store.read_artifact(resolved_ckpt))
            ckpt_rev = ckpt_data.get("state_revision")
            require(ckpt_rev is not None, "CHECKPOINT_CORRUPT", f"Checkpoint {resolved_ckpt} lacks state_revision")
            if body.get("resumed_from") == resolved_ckpt:
                require(
                    task_rec["revision"] >= ckpt_rev,
                    "STALE_TASK_REVISION",
                    f"Task revision {task_rec['revision']} is older than checkpoint revision {ckpt_rev}",
                )
            else:
                require(
                    ckpt_rev == task_rec["revision"],
                    "STALE_TASK_REVISION",
                    f"Task revision {task_rec['revision']} does not match checkpoint revision {ckpt_rev}",
                )
            ckpt_steering = ckpt_data.get("steering_version")
            if ckpt_steering is not None and "steering_version" in body:
                require(
                    ckpt_steering == body["steering_version"],
                    "STALE_TASK_REVISION",
                    f"Task steering version {body['steering_version']} does not match checkpoint steering version {ckpt_steering}",
                )

            checkpoint_ref = resolved_ckpt
            resume(store, task_id, checkpoint_ref)
            task_rec = store.task(task_id)
            body = json.loads(task_rec["body"])

            sync_file = os.environ.get("MARK2_SYNC_POINT_FILE")
            if sync_file:
                Path(sync_file).write_text("RESUMED\n")
                if os.environ.get("MARK2_PAUSE_AFTER_SYNC") == "1":
                    import time
                    time.sleep(30)

        # Authorize if waiting approval
        if task_rec["status"] == "WAITING_APPROVAL":
            if authority_source is not None:
                runtime = Runtime(store)
                runtime.authorize(
                    task_id,
                    body["plan_hash"],
                    source=authority_source,
                    execution_mode=effective_exec_mode,
                    schema="authorization/v2",
                    closeout_policy=close_policy,
                    execution_policy=exec_policy,
                )
                task_rec = store.task(task_id)
                body = json.loads(task_rec["body"])
            else:
                return _format_result(
                    store,
                    task_id,
                    next_action=f"mark2 continue --task {task_id} --authority-source '<source>'",
                )

        # Inspect readiness of work
        from .orchestration import ready_work
        view = ready_work(store, task_id)
        remaining_items = view.get("remaining_items", [])
        needs_work = bool(remaining_items) or view.get("stage") in {"REVIEW", "AWAITING_REVIEW", "VERIFY", "DIAGNOSE"} or task_rec["status"] in {"REVIEWING", "VERIFYING", "REPAIR"}

        # Check budget exhaustion: required when new execution is needed or under strict execution window
        if needs_work or close_policy == "strict_execution_window":
            require(task_rec["remaining"] > 0, "BUDGET_EXHAUSTED", "Task operation budget exhausted; renew allowances before continuing")
            from .state import is_durable_execution, active_budget_remaining
            if body.get("authorization_ref"):
                with store.connect() as db:
                    grant_row = db.execute("SELECT body FROM authorizations WHERE id=?", (body["authorization_ref"],)).fetchone()
                if grant_row:
                    grant_rec = json.loads(grant_row[0])
                    if is_durable_execution(task_rec, body, grant_rec):
                        require(active_budget_remaining(task_rec, body) > 0, "BUDGET_EXHAUSTED", "Saved active time budget is exhausted")

        # Continue serial work if ready
        result = None
        next_action = None
        if task_rec["status"] in {"READY_TO_BUILD", "EXECUTING", "VERIFYING", "REVIEWING", "REPAIR"}:
            if (needs_work or (alignment is not None and routes and provider_factory)) and routes and provider_factory:
                result = run_serial(
                    store,
                    task_id,
                    routes,
                    provider_factory=provider_factory,
                    operation_key=op_key,
                    max_items=max_items,
                    max_turns=effective_max_turns,
                    max_attempts=effective_max_attempts,
                    alignment=alignment,
                )
            elif needs_work:
                next_action = f"mark2 continue --task {task_id} --routes-file <routes.json> --provider-configs <configs.json>"
            elif alignment is not None:
                from .acceptance import accept
                result = accept(store, task_id, alignment=alignment)

        align_packet_ref = None
        align_draft = None
        if auto_align:
            stage_now = result.get("stage") if result else None
            if stage_now is None:
                view = ready_work(store, task_id)
                stage_now = view.get("stage")
            if stage_now == "AWAITING_ALIGNMENT":
                from .alignment import alignment_packet, alignment_template as build_template
                info = alignment_packet(store, task_id)
                align_packet_ref = info["packet_ref"]
                align_draft = build_template(store, task_id)

        return _format_result(
            store,
            task_id,
            result=result,
            next_action=next_action,
            alignment_packet_ref=align_packet_ref,
            alignment_template=align_draft,
        )
    finally:
        store.release(lease_key, owner, continue_fence)
