"""ide-bridge CLI entrypoint."""

from __future__ import annotations

import argparse
import json
import sys

from ide_bridge import daily_coder, research_forge
from ide_bridge.exec_util import EXIT_BLOCKED, which


def cmd_doctor(_args: argparse.Namespace) -> int:
    from ide_bridge.daily_coder import _resolve_dc_argv
    from ide_bridge.dc_runner import run_daily_coder
    from ide_bridge.exec_util import EXIT_COMPLETE, EXIT_PARTIAL

    report: dict = {
        "ide_bridge_active_env": "IDE_BRIDGE_ACTIVE=1 set for child processes",
        "daily_coder": which("daily-coder"),
        "research_forge": which("research-forge"),
    }
    code, out, err = run_daily_coder(_resolve_dc_argv(["doctor"]))
    report["daily_coder_doctor_exit"] = code
    if err.strip():
        report["daily_coder_doctor_stderr"] = err.strip()
    try:
        report["daily_coder_doctor"] = json.loads(out) if out.strip() else None
    except json.JSONDecodeError:
        report["daily_coder_doctor_raw"] = out.strip() or None
    try:
        from ide_bridge.mark2 import selected_installation_info
        report["mark2"] = selected_installation_info()
    except Exception as exc:
        report["mark2"] = {"status": "UNAVAILABLE", "error": str(exc)}
    # Installation health and live orchestration readiness are separate facts.
    from pathlib import Path
    from tempfile import TemporaryDirectory
    from agent_core.runtime_authority import repository_root
    from agent_core.codex_settings import inspect_readiness
    from agent_core.supervisor import Supervisor
    from agent_core.isolation import DockerRunner
    from agent_core.providers.http import ProviderError
    repository=repository_root()
    codex=inspect_readiness(repository)
    from agent_core.workspace_paths import package_path
    root = package_path(repository, "agents/coding/daily-coder-ecosystem")
    from agent_core.readiness import budget_readiness,hook_inventory,check_execution_pins,approved_for_resume
    selected_directory=getattr(_args,"supervisor_dir",None)
    supervisor=Supervisor(Path(selected_directory).resolve()) if selected_directory else Supervisor(repository=repository)
    report["supervisor_dir"]=str(Path(selected_directory).resolve()) if selected_directory else "repository default"
    selected_run=getattr(_args,"run",None)
    blockers=[]
    row=None
    pins_match=True
    try:
        if selected_run:
            if any(getattr(_args,name,None) for name in ("repo","profile","simulate","no_budget_limit","limit_tokens")):
                raise ValueError("existing run inspection uses its pinned settings; do not supply preview overrides")
            row=supervisor.store.get_run(selected_run)
            if row["engine"]!="daily-coder": raise ValueError("doctor supports Daily Coder runs")
            if row["status"]=="RECONCILIATION_REQUIRED":blockers.append("selected_run_requires_reconciliation")
            elif row["status"] in {"COMPLETE","SIMULATED","FAILED","CANCELLED"}:blockers.append("selected_run_is_terminal")
            try:check_execution_pins(supervisor,row)
            except (PermissionError,ValueError):
                pins_match=False
                blockers.append("execution_pins_changed: create a replacement run; historical hashes remain immutable")
        else:
            token_limit=getattr(_args,"limit_tokens",None)
            if token_limit is not None and (type(token_limit) is not int or token_limit<=0):raise ValueError("token ceiling must be a positive integer")
            live=not getattr(_args,"simulate",False)
            provider="codex_cli" if live else "mock"
            workspace=Path(getattr(_args,"repo",None) or repository).resolve()
            snapshot=supervisor.adapters["daily-coder"].snapshot(workspace,live,provider)
            unlimited=getattr(_args,"no_budget_limit",False)
            if unlimited and (not live or getattr(_args,"limit_tokens",None) is not None):
                raise ValueError("no-budget-limit requires live Codex without a separate token ceiling")
            if unlimited:snapshot["budget_policy"]="unlimited_subscription_v1"
            row={"run_id":"readiness-only","workspace":str(workspace),"live":live,"snapshot":snapshot,
                 "limit_tokens":10**12 if unlimited else (getattr(_args,"limit_tokens",None) or 80000),
                 "limit_usd":5.0,"deadline":None}
        if not pins_match:
            budget={"status":"unavailable_execution_pins_changed","mode":row["snapshot"].get("budget_policy","bounded"),"supervisor_tokens":row["limit_tokens"]}
        else:
            engine=supervisor.adapters["daily-coder"]._engine(row)
            if selected_run and row["status"]=="WAITING_HUMAN" and not approved_for_resume(engine.state,row['run_id']):
                blockers.append("selected_run_requires_plan_approval")
            budget=budget_readiness(engine,row,getattr(_args,"profile",None),existing=bool(selected_run))
            if not budget["ready_for_reservation"]:blockers.append("budget_exhausted")
        effective={"provider":row["snapshot"]["provider"],"live":row["live"],
                   "requested_model":row["snapshot"].get("codex_configuration",{}).get("model"),
                   "requested_effort":row["snapshot"].get("codex_configuration",{}).get("reasoning_effort")}
    except (OSError,ValueError,KeyError,TypeError,PermissionError,ProviderError) as exc:
        budget={"error":str(exc)};effective={};blockers.append("configuration_or_run_unavailable")
        if isinstance(exc,KeyError):report["error"]="run_not_found"
    report["hooks"]=hook_inventory(repository)
    try:
        policy=json.loads((root/"config/policies.json").read_text())
        image=policy["execution_policy"]["image"]
        with TemporaryDirectory(prefix="nexus-doctor-worker-") as directory:
            worker=DockerRunner(image,Path(directory)).run(["python3","-c","import pytest,yaml,jsonschema; print('WORKER_OK')"],timeout=20)
        worker_report={"image":image,"ready":worker["returncode"]==0 and worker["stdout"]=="WORKER_OK\n",
                       "returncode":worker["returncode"]}
    except (OSError,ValueError,KeyError,TypeError,PermissionError,RuntimeError) as exc:
        worker_report={"ready":False,"error":type(exc).__name__}
    try:
        with supervisor.store.connect() as connection:
            unresolved=[row[0] for row in connection.execute("SELECT run_id FROM runs WHERE engine='daily-coder' AND status='RECONCILIATION_REQUIRED'")]
        report["unresolved_exposure"]=[{"run_id":run,"pending_calls":[
            {"call_id":call["call_id"],"state":call["state"],"reserved_tokens":call["estimated_tokens"],"reported_tokens":call["tokens"]}
            for call in supervisor.store.pending_calls(run)]} for run in unresolved]
    except (OSError,ValueError,KeyError,TypeError) as exc:
        unresolved={"error":type(exc).__name__}
    if effective.get("provider")=="codex_cli" and not codex["ready"]:blockers.append("codex_not_ready")
    if effective.get("live",True) and not worker_report["ready"]:blockers.append("worker_not_ready")
    report["live_readiness"]={"codex":codex,"worker":worker_report,"effective":effective,
                              "historical_warnings":unresolved,"budget":budget,
                              "blockers":blockers,"ready":not blockers}
    report["workflow_completion"]={"verified":False,"basis":"diagnostics do not certify workflow completion"}
    if selected_run and row is not None:
        report["workflow_completion"]={"run_id":selected_run,"status":row["status"],
                                       "verified":False,"basis":"historical status; consult immutable acceptance artifact"}
        accepted=[item for item in supervisor.store.artifacts(selected_run) if item.get("kind")=="acceptance"]
        if accepted:
            item=max(accepted,key=lambda entry:entry.get("created",0))
            try:
                from daily_coder.util import canonical_json,sha256_text
                body=json.loads(Path(item["path"]).read_text())
                if sha256_text(canonical_json(body))!=item["hash"]:raise ValueError("acceptance hash mismatch")
                payload=body["payload"]
                report["workflow_completion"].update(verified=row["status"]=="COMPLETE" and payload.get("verdict")=="pass",
                    gate_version=payload.get("gate_version",1),acceptance_artifact=item["path"],basis="hash-verified historical acceptance record")
            except (OSError,ValueError,KeyError):report["workflow_completion"]["basis"]="historical acceptance evidence unavailable or invalid"
    print(json.dumps(report, indent=2))
    if not report["daily_coder"] and not report["research_forge"]:
        return EXIT_BLOCKED
    tree_errors = (report.get("daily_coder_doctor") or {}).get("tree_errors") or []
    if code != 0 or tree_errors or not report["live_readiness"]["ready"]:
        return EXIT_PARTIAL
    return EXIT_COMPLETE


def cmd_plan_prep_scaffold(_args: argparse.Namespace) -> int:
    template = {
        "planning_context_version": "1.0",
        "status": "LIMITED_RESEARCH_AVAILABLE",
        "stakeholders": [],
        "constraints": [],
        "open_questions": [],
    }
    print(json.dumps(template, indent=2))
    return 0


def cmd_context(args: argparse.Namespace) -> int:
    from agent_core.context_compiler import ContextCompiler
    from agent_core.project_state import find_project_root, resolve_project_db, SHARED_ROLES
    root = find_project_root(args.project)
    db_path = resolve_project_db(root)
    compiler = ContextCompiler()
    packet = {
        "project_id": root.name,
        "caller_location": str(root),
        "db_path": str(db_path),
        "roles": list(SHARED_ROLES),
    }
    protected = {
        "project_root": str(root),
        "sqlite_db": str(db_path),
        "shared_compiler_version": "1.0",
    }
    compiled = compiler.compile(packet=packet, protected=protected)
    print(json.dumps(compiled, indent=2))
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="ide-bridge", description="IDE → Daily Coder / Research Forge (mock default)")
    sub = ap.add_subparsers(dest="cmd", required=True)

    doctor=sub.add_parser("doctor")
    doctor.add_argument("--run")
    doctor.add_argument("--supervisor-dir", help="Inspect the same explicit supervisor store used by execution")
    doctor.add_argument("--repo")
    doctor.add_argument("--simulate",action="store_true")
    doctor.add_argument("--no-budget-limit",action="store_true")
    doctor.add_argument("--limit-tokens",type=int)
    doctor.add_argument("--profile",choices=["XS","S","M","L","XL"])
    doctor.set_defaults(handler=cmd_doctor)
    pp = sub.add_parser("plan-prep")
    pp_sub = pp.add_subparsers(dest="pp_cmd", required=True)
    pp_sub.add_parser("scaffold").set_defaults(handler=cmd_plan_prep_scaffold)
    ctx = sub.add_parser("context", help="Inspect unified context window using the shared compiler")
    ctx.add_argument("--project", default=".")
    ctx.set_defaults(handler=cmd_context)

    from ide_bridge.supervised import observe, prepare

    run = sub.add_parser("observe-run", help="Read a known supervised run")
    run.add_argument("run_id")
    run.add_argument("--supervisor-dir", required=True)
    run.add_argument("--session-id", required=True)
    run.add_argument("--workspace", required=True)
    run.add_argument("--engine", choices=("daily-coder", "research-forge"), required=True)
    run.add_argument("--mode", choices=("live", "simulated"), required=True)
    run.set_defaults(handler=observe)

    prepared = sub.add_parser("prepare-run", help="Queue or recover a supervised run by operation key")
    prepared.add_argument("--operation-key", required=True)
    prepared.add_argument("--supervisor-dir", required=True)
    prepared.add_argument("--session-id", required=True)
    prepared.add_argument("--workspace", required=True)
    prepared.add_argument("--engine", choices=("daily-coder", "research-forge"), required=True)
    prepared.add_argument("--mode", choices=("live", "simulated"), required=True)
    prepared.add_argument("--request", required=True)
    prepared.add_argument("--limit-tokens", type=int, default=80000)
    prepared.set_defaults(handler=prepare)

    daily_coder.register(sub)
    research_forge.register(sub)

    args = ap.parse_args(argv)
    handler = getattr(args, "handler", None)
    if handler is None:
        ap.print_help()
        return EXIT_BLOCKED
    return int(handler(args))


if __name__ == "__main__":
    raise SystemExit(main())
