"""Integrated readiness preflight and guided setup checks for Mark 2."""
from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import sys
import time
from typing import Any

from .errors import Mark2Error, require
from .resources import resource_hash, validate_resources
from .util import confined, digest


def _is_live_route(route: dict, cfg: dict | None = None) -> bool:
    """Determine whether a route targets a live remote provider requiring credentials."""
    provider_name = str(route.get("provider") or (cfg.get("provider") if cfg else "") or "").lower()
    if provider_name in {"mock", "fake", "local"}:
        return False
    if cfg and (cfg.get("offline") or cfg.get("simulated")):
        return False
    return True


def check_preflight(
    project_or_root: str | Path | Any,
    *,
    task_id: str | None = None,
    paths: list[str] | None = None,
    execution_mode: str = "local",
    provider_configs: Any = None,
    provider_factory: Any = None,
    routes: list[dict] | None = None,
    routes_file: str | Path | None = None,
    budget_operations: int = 100,
    budget_seconds: float = 18000.0,
    metadata_only: bool = True,
    host: str | None = None,
    verification: dict | None = None,
    verification_file: str | Path | None = None,
) -> dict[str, Any]:
    """Inspect complete execution readiness across seven critical dimensions.

    Returns a structured preflight report where each condition is one of:
    READY, MISSING, INVALID, UNSUPPORTED, UNVERIFIED, accompanied by a
    specific, actionable corrective step.
    """
    if isinstance(project_or_root, (str, Path)):
        root = Path(project_or_root).resolve()
    elif hasattr(project_or_root, "root") and not isinstance(project_or_root, Path):
        root = Path(project_or_root.root).resolve()
    else:
        root = Path(project_or_root).resolve()
    if root.is_file():
        root = root.parent

    conditions: dict[str, dict[str, Any]] = {}
    blockers: list[str] = []
    actions: list[str] = []

    # 1. Installation Identity
    try:
        res = validate_resources()
        inst_path = res.get("installation_path")
        launcher = sys.executable
        if inst_path and Path(inst_path).is_dir():
            cand_bin = Path(inst_path) / "venv/bin/mark2"
            cand_bin2 = Path(inst_path) / "bin/mark2"
            if cand_bin.is_file():
                launcher = str(cand_bin)
            elif cand_bin2.is_file():
                launcher = str(cand_bin2)
        conditions["installation"] = {
            "status": "READY",
            "detail": f"Valid installation at {inst_path or 'current package'}",
            "runtime_hash": res.get("runtime_hash"),
            "resource_hash": res.get("resource_hash"),
            "assets": res.get("assets"),
            "launcher": launcher,
            "corrective_action": None,
        }
    except Exception as exc:
        conditions["installation"] = {
            "status": "INVALID",
            "detail": f"Installation inspection failed: {exc}",
            "corrective_action": "Ensure mark2 is cleanly installed in a valid virtual environment or set MARK2_INSTALLATION_DIR",
        }
        blockers.append("installation inspection failed")
        actions.append(conditions["installation"]["corrective_action"])

    # 2. Project Initialization and Config
    mark2_dir = root / ".mark2"
    local_json = mark2_dir / "local.json"
    project_json = mark2_dir / "project.json"
    policies_json = mark2_dir / "policies.json"

    pol_data = None
    if not mark2_dir.is_dir() or not local_json.is_file():
        conditions["project"] = {
            "status": "MISSING",
            "detail": f"Project at '{root}' is not initialized (.mark2/local.json not found)",
            "corrective_action": f"Initialize the project via 'mark2 init --project {root}' or 'mark2 setup --project {root}'",
        }
        blockers.append("project is not initialized")
        actions.append(conditions["project"]["corrective_action"])
    else:
        try:
            local_data = json.loads(local_json.read_text())
            require(isinstance(local_data, dict) and local_data.get("schema") == "local-binding/v1", "INVALID_LOCAL", "Invalid local binding")
            require("project_id" in local_data, "INVALID_LOCAL", "Missing project_id in local binding")

            from types import SimpleNamespace
            from .policy import restrictions
            pol_obj = project_or_root if hasattr(project_or_root, "root") and not isinstance(project_or_root, Path) else SimpleNamespace(root=root)
            if policies_json.is_file():
                pol_data = restrictions(pol_obj)
            else:
                pol_data = {"schema": "project-policy/v1", "deny_paths": [".git", ".mark2"], "allow_local_checks": False}

            conditions["project"] = {
                "status": "READY",
                "detail": f"Initialized project {local_data.get('project_id')} (host: {local_data.get('host', 'generic')})",
                "project_id": local_data.get("project_id"),
                "host": local_data.get("host", "generic"),
                "deny_paths": pol_data.get("deny_paths", []),
                "corrective_action": None,
            }
        except Exception as exc:
            conditions["project"] = {
                "status": "INVALID",
                "detail": f"Corrupt project configuration: {exc}",
                "corrective_action": f"Repair or reinitialize project via 'mark2 rebind --project {root}'",
            }
            blockers.append("corrupt project configuration")
            actions.append(conditions["project"]["corrective_action"])

    # 3. Provider and Model Config Compatibility
    if routes_file is not None and routes is None:
        r_path = Path(routes_file).resolve()
        if not r_path.is_file():
            conditions["provider"] = {
                "status": "MISSING",
                "detail": f"Routes file not found: {routes_file}",
                "corrective_action": f"Provide valid routes file at {routes_file}",
            }
            blockers.append("routes file missing")
            actions.append(conditions["provider"]["corrective_action"])
        else:
            try:
                routes = json.loads(r_path.read_text())
            except Exception as exc:
                conditions["provider"] = {
                    "status": "INVALID",
                    "detail": f"Routes file is malformed JSON: {exc}",
                    "corrective_action": f"Fix JSON syntax in {routes_file}",
                }
                blockers.append("malformed routes file")
                actions.append(conditions["provider"]["corrective_action"])

    cfg_dict = None
    if provider_configs is not None:
        if isinstance(provider_configs, (str, Path)):
            p_path = Path(provider_configs).resolve()
            if not p_path.is_file():
                conditions["provider"] = {
                    "status": "MISSING",
                    "detail": f"Provider configs file not found: {provider_configs}",
                    "corrective_action": f"Create valid provider configuration file at {provider_configs}",
                }
                blockers.append("provider configs file missing")
                actions.append(conditions["provider"]["corrective_action"])
            else:
                try:
                    cfg_dict = json.loads(p_path.read_text())
                except Exception as exc:
                    conditions["provider"] = {
                        "status": "INVALID",
                        "detail": f"Provider configs file is malformed JSON: {exc}",
                        "corrective_action": f"Fix JSON syntax in {provider_configs}",
                    }
                    blockers.append("malformed provider configs file")
                    actions.append(conditions["provider"]["corrective_action"])
        elif isinstance(provider_configs, dict):
            cfg_dict = provider_configs

    if provider_factory is not None:
        conditions["provider"] = {
            "status": "READY",
            "detail": "Direct provider factory supplied for offline execution",
            "corrective_action": None,
        }
    elif routes and cfg_dict is not None:
        mismatches = []
        for r in routes:
            r_id = r.get("id")
            if r_id not in cfg_dict:
                mismatches.append(f"Route '{r_id}' missing in provider configs")
            elif cfg_dict[r_id].get("model") != r.get("model"):
                mismatches.append(f"Model mismatch for route '{r_id}': {cfg_dict[r_id].get('model')} != {r.get('model')}")
        if mismatches:
            conditions["provider"] = {
                "status": "INVALID",
                "detail": "; ".join(mismatches),
                "corrective_action": "Ensure provider config model matches route specification exactly",
            }
            blockers.append("provider/model configuration mismatch")
            actions.append(conditions["provider"]["corrective_action"])
        else:
            conditions["provider"] = {
                "status": "READY",
                "detail": f"Configured {len(routes)} valid provider route(s)",
                "corrective_action": None,
            }
    elif routes or cfg_dict is not None or provider_configs is not None:
        if "provider" not in conditions:
            conditions["provider"] = {
                "status": "MISSING",
                "detail": "Both routes and provider configs are required when either is supplied",
                "corrective_action": "Supply both --routes-file and --provider-configs",
            }
            blockers.append("incomplete provider route configuration")
            actions.append(conditions["provider"]["corrective_action"])
    else:
        # Default / offline route readiness: local preparation and offline dispatch
        conditions["provider"] = {
            "status": "READY",
            "detail": f"Offline execution mode '{execution_mode}' active; local preparation and offline dispatch enabled",
            "corrective_action": None,
        }

    # 4. Auth State (Never print or persist credentials)
    has_live_auth = bool(
        os.environ.get("OPENAI_API_KEY")
        or os.environ.get("ANTHROPIC_API_KEY")
        or os.environ.get("CODEX_API_KEY")
    )
    live_routes_present = bool(routes and any(_is_live_route(r, cfg_dict.get(r.get("id")) if cfg_dict else None) for r in routes))
    if live_routes_present:
        if not has_live_auth:
            conditions["auth_state"] = {
                "status": "MISSING",
                "detail": "Live provider API key not detected in environment",
                "corrective_action": "Export appropriate provider API key (e.g. ANTHROPIC_API_KEY or OPENAI_API_KEY) without writing secrets into project files",
            }
            blockers.append("missing provider credentials")
            actions.append(conditions["auth_state"]["corrective_action"])
        else:
            conditions["auth_state"] = {
                "status": "READY",
                "detail": "Live provider authorization token present in environment (not stored in state)",
                "corrective_action": None,
            }
    else:
        conditions["auth_state"] = {
            "status": "READY",
            "detail": "Offline/local authorization active (no remote credentials required)",
            "corrective_action": None,
        }

    # 5. Path Existence and Authorized Scope Boundaries
    if paths:
        denied_paths = []
        escaping_paths = []
        from .policy import denied
        active_policy = pol_data if pol_data is not None else {"schema": "project-policy/v1", "deny_paths": [".git", ".mark2"], "allow_local_checks": False}
        for p_str in paths:
            # Canonical path containment check
            try:
                target = (root / p_str).resolve()
                if not target.is_relative_to(root):
                    escaping_paths.append(p_str)
                    continue
            except Exception:
                escaping_paths.append(p_str)
                continue

            # Project policy denial check using canonical denied()
            if denied(p_str, active_policy):
                denied_paths.append(p_str)

        if escaping_paths:
            conditions["scope"] = {
                "status": "INVALID",
                "detail": f"Path containment violation: {escaping_paths} escape project root",
                "corrective_action": f"Remove paths {escaping_paths} or ensure they are within {root}",
            }
            blockers.append("scope path containment violation")
            actions.append(conditions["scope"]["corrective_action"])
        elif denied_paths:
            conditions["scope"] = {
                "status": "INVALID",
                "detail": f"Project policy denies access to: {denied_paths}",
                "corrective_action": f"Remove denied paths {denied_paths} from task scope or update .mark2/policies.json",
            }
            blockers.append("scope path denied by policy")
            actions.append(conditions["scope"]["corrective_action"])
        else:
            conditions["scope"] = {
                "status": "READY",
                "detail": f"All {len(paths)} target path(s) within authorized boundaries",
                "corrective_action": None,
            }
    else:
        conditions["scope"] = {
            "status": "READY",
            "detail": "No explicit paths supplied; bounded scope discovery or plan input selection will be applied",
            "corrective_action": None,
        }

    # 6. Verification Tools
    missing_tools = []
    py3 = shutil.which("python3") or sys.executable
    if not py3:
        missing_tools.append("python3")

    if execution_mode == "docker":
        docker_bin = shutil.which("docker")
        if not docker_bin:
            missing_tools.append("docker")

    if missing_tools:
        conditions["verification"] = {
            "status": "MISSING",
            "detail": f"Required execution tool(s) not found on PATH: {missing_tools}",
            "corrective_action": f"Install required tool(s) ({', '.join(missing_tools)}) or select execution mode 'local'",
        }
        blockers.append(f"verification tools missing: {', '.join(missing_tools)}")
        actions.append(conditions["verification"]["corrective_action"])
    else:
        conditions["verification"] = {
            "status": "READY",
            "detail": f"Verification tools available (python3: {py3}{', docker available' if execution_mode == 'docker' else ''})",
            "corrective_action": None,
        }

    # 7. Budgets, Deadlines, and Authorization
    if budget_operations <= 0 or budget_seconds <= 0:
        conditions["budget"] = {
            "status": "INVALID",
            "detail": f"Non-positive execution bounds: operations={budget_operations}, seconds={budget_seconds}",
            "corrective_action": "Specify positive values for max_operations and max_seconds",
        }
        blockers.append("invalid execution budget")
        actions.append(conditions["budget"]["corrective_action"])
    elif task_id and hasattr(project_or_root, "task"):
        try:
            t_row = project_or_root.task(task_id)
            if t_row:
                t_body = json.loads(t_row["body"])
                t_status = t_row["status"]
                t_rem = t_row["remaining"]
                t_dl = t_row["deadline"]
                if t_status in {"ACCEPTED", "SIMULATED", "ANSWERED", "CANCELLED", "FAILED"}:
                    conditions["budget"] = {
                        "status": "INVALID",
                        "detail": f"Task {task_id} is in terminal status '{t_status}'",
                        "corrective_action": "Start a new task instead of continuing a terminal task",
                    }
                    blockers.append("task is terminal")
                    actions.append(conditions["budget"]["corrective_action"])
                elif t_rem <= 0:
                    # Under G02, delayed local evidence-only acceptance requires zero remaining operations
                    from .orchestration import ready_work
                    try:
                        view = ready_work(project_or_root, task_id)
                        stage = view.get("stage")
                    except Exception:
                        stage = None
                    if stage == "AWAITING_ALIGNMENT" or t_body.get("stage") == "AWAITING_ALIGNMENT":
                        conditions["budget"] = {
                            "status": "READY",
                            "detail": f"Task {task_id} operation budget is 0, but task is awaiting alignment closeout (requires 0 operations)",
                            "corrective_action": None,
                        }
                    else:
                        conditions["budget"] = {
                            "status": "INVALID",
                            "detail": f"Task {task_id} operation budget is exhausted ({t_rem} remaining)",
                            "corrective_action": f"Renew budget via 'mark2 renew --task {task_id}'",
                        }
                        blockers.append("task operation budget exhausted")
                        actions.append(conditions["budget"]["corrective_action"])
                elif t_dl <= time.time():
                    conditions["budget"] = {
                        "status": "INVALID",
                        "detail": f"Task {task_id} deadline expired",
                        "corrective_action": f"Renew deadline via 'mark2 renew --task {task_id}'",
                    }
                    blockers.append("task deadline expired")
                    actions.append(conditions["budget"]["corrective_action"])
                elif t_body.get("plan_hash") and not t_body.get("authorization_ref"):
                    conditions["budget"] = {
                        "status": "MISSING",
                        "detail": f"Task {task_id} plan is waiting for authorization",
                        "corrective_action": f"Authorize task plan via 'mark2 authorize --task {task_id} --source <source>'",
                    }
                    blockers.append("task plan authorization missing")
                    actions.append(conditions["budget"]["corrective_action"])
                else:
                    conditions["budget"] = {
                        "status": "READY",
                        "detail": f"Active budget: {t_rem} operations remaining",
                        "corrective_action": None,
                    }
            else:
                conditions["budget"] = {
                    "status": "READY",
                    "detail": f"New task allowance: {budget_operations} operations, {budget_seconds}s limit",
                    "corrective_action": None,
                }
        except Exception as exc:
            conditions["budget"] = {
                "status": "INVALID",
                "detail": f"Failed inspecting task budget: {exc}",
                "corrective_action": "Verify task state integrity",
            }
            blockers.append("failed inspecting task budget")
            actions.append(conditions["budget"]["corrective_action"])
    else:
        conditions["budget"] = {
            "status": "READY",
            "detail": f"Configured budget: {budget_operations} operations, {budget_seconds}s limit",
            "corrective_action": None,
        }

    # Readiness Computations
    has_blockers = bool(blockers)
    has_invalid = any(c.get("status") in {"INVALID", "MISSING"} for c in conditions.values())

    offline_ready = (
        not has_blockers
        and not has_invalid
        and conditions["installation"]["status"] == "READY"
        and conditions["project"]["status"] == "READY"
        and conditions["verification"]["status"] == "READY"
        and conditions["scope"]["status"] == "READY"
        and conditions["budget"]["status"] == "READY"
        and conditions["provider"]["status"] == "READY"
    )

    has_live_routes = bool(routes and any(_is_live_route(r, cfg_dict.get(r.get("id")) if cfg_dict else None) for r in routes))
    live_ready = (
        offline_ready
        and has_live_routes
        and conditions["auth_state"]["status"] == "READY"
    )

    if has_live_routes or (routes and any(r.get("billing") == "api" for r in routes)):
        execution_ready = live_ready
    else:
        execution_ready = offline_ready

    if has_blockers or has_invalid:
        execution_ready = False
        status = "BLOCKED"
    elif execution_ready:
        status = "READY"
    else:
        status = "UNVERIFIED"

    return {
        "schema": "preflight-report/v1",
        "status": status,
        "execution_ready": execution_ready,
        "offline_ready": offline_ready,
        "live_ready": live_ready,
        "conditions": conditions,
        "blockers": blockers,
        "actions": actions,
        "root": str(root),
    }
