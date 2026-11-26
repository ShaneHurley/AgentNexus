"""Optional supervisor entry points; engines retain their own policy gates."""
from __future__ import annotations
import json
import sqlite3
import sys
from pathlib import Path
from ide_bridge.exit_codes import exit_code_from_dc_row


def execute(args, engine: str, *, resume: bool = False) -> int:
    limit_tokens = getattr(args, "limit_tokens", None)
    unlimited_budget = bool(getattr(args,"no_budget_limit",False))
    if unlimited_budget and (resume or limit_tokens is not None):
        raise ValueError("--no-budget-limit applies only to a new run and cannot be combined with --limit-tokens")
    if limit_tokens is not None:
        if resume:
            raise ValueError("Run limits are immutable; start a new run to change them")
        if type(limit_tokens) is not int or limit_tokens <= 0:
            raise ValueError("limit_tokens must be a positive integer")
    from agent_core.supervisor import Supervisor
    directory = Path(args.supervisor_dir).resolve()
    supervisor = Supervisor(directory)
    saved = supervisor.status(args.run_id) if resume else None
    if saved is not None and saved.get("engine") != engine:
        raise ValueError("Run belongs to another engine")
    effective_live = bool(saved.get("live", False)) if saved is not None else bool(args.live)
    if engine == "daily-coder" and effective_live:
        # Run the actual authentication and isolated-worker probes before any
        # new reservation or resumed inference. Yesterday's doctor output is
        # not evidence that today's Docker daemon is available.
        import argparse
        import contextlib
        import io
        from ide_bridge.cli import cmd_doctor
        preview = argparse.Namespace(run=args.run_id if resume else None,
            repo=None if resume else str(Path(args.repo).resolve()), profile=None,
            simulate=False, no_budget_limit=False if resume else unlimited_budget,
            limit_tokens=None if resume else limit_tokens, supervisor_dir=str(directory))
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            readiness_code = cmd_doctor(preview)
        if readiness_code:
            report = json.loads(output.getvalue())
            print(json.dumps({"status":"BLOCKED", "reason":"live_readiness_failed_before_dispatch",
                              "supervisor_dir":str(directory), "live":effective_live,
                              "readiness":report.get("live_readiness"), "error":report.get("error")}))
            return readiness_code
    if resume:
        answers = {}
        for answer in getattr(args, "answer", []):
            key, separator, value = answer.partition("=")
            if not separator or not key:
                raise ValueError("Answers must have CLQ-ID=value form")
            answers[key] = value
        row = supervisor.execute(args.run_id, answers=answers or None)
    else:
        request = args.request
        if engine == "research-forge":
            path = Path(request)
            request = json.loads(path.read_text() if path.is_file() else request)
        workspace = str(Path(getattr(args, "repo", args.cwd)).resolve())
        session_id = args.session_id or supervisor.new_session(project=workspace)["session_id"]
        limits = {} if limit_tokens is None else {"limit_tokens": limit_tokens}
        if getattr(args, "exact_create", False):
            limits["exact_create"] = True
        row = supervisor.create_run(session_id, engine, request, workspace, live=args.live,
                                    provider=getattr(args, "provider", None),unlimited_budget=unlimited_budget, **limits)
        row = supervisor.execute(row["run_id"])
    print(json.dumps(row))
    code = exit_code_from_dc_row(row)
    if code == 0 and not row.get("live",args.live) and getattr(args, "mark_simulated", True):
        return 1
    return code


def add_options(parser):
    parser.epilog = "Supervised mock runs retain SIMULATED status; --no-mark-simulated applies only to the legacy wrapper."
    parser.add_argument("--supervisor-dir", help="Use the shared durable supervisor at this directory")
    parser.add_argument("--session-id", help="Existing shared supervisor session")



def observe(args):
    """Read a known run without opening the supervisor's migration path."""
    from agent_core.supervisor import Supervisor

    try:
        supervisor = Supervisor(args.supervisor_dir, readonly=True)
        row = supervisor.status(args.run_id)
        workspace = str(Path(args.workspace).resolve())
        sessions = {session["session_id"]: session for session in supervisor.sessions()}
        session = sessions.get(args.session_id)
        if (row["run_id"] != args.run_id or row["engine"] != args.engine
                or row["session_id"] != args.session_id or row["workspace"] != workspace
                or not session or not session["project"]
                or not Path(workspace).is_relative_to(Path(session["project"]))
                or bool(row["live"]) != (args.mode == "live")):
            raise ValueError("run, workspace, engine, session or mode does not match")
    except (KeyError, ValueError, sqlite3.Error) as err:
        print(f"ide-bridge: cannot observe run: {err}", file=sys.stderr)
        return 2
    attributes = ("run_id", "engine", "session_id", "workspace", "live", "status", "updated",
                  "phase", "pending_approvals", "pending_clarification", "execution_started", "completeness", "artifacts",
                  "legacy_id")
    observation = {key: row[key] for key in attributes if key in row}
    observation["source"] = str(supervisor.store.path)
    observation["mode"] = args.mode
    observation["version"] = 1
    print(json.dumps(observation))
    return 0



def prepare(args):
    """Create or recover a queued run. Execution retains its normal readiness and approval gates."""
    import time

    from agent_core.contracts import ContractDenied
    from agent_core.lifecycle import RunBusy
    from agent_core.supervisor import Supervisor

    try:
        request = json.loads(args.request) if args.engine == "research-forge" else args.request
        for attempt in range(6):
            try:
                supervisor = Supervisor(args.supervisor_dir)
                break
            except RunBusy:
                if attempt == 5:
                    raise
                time.sleep(0.025 * 2**attempt)
        row = supervisor.create_run(
            args.session_id, args.engine, request, args.workspace, live=args.mode == "live",
            limit_tokens=args.limit_tokens, idempotency_key=args.operation_key, recoverable=True)
    except (ContractDenied, RunBusy, KeyError, ValueError, sqlite3.Error) as err:
        print(f"ide-bridge: cannot prepare run: {err}", file=sys.stderr)
        return 2
    print(json.dumps({key: row[key] for key in ("run_id", "engine", "session_id", "status", "live")}))
    return 0
