"""Daily Coder bridge commands — thin subprocess wrappers."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from ide_bridge.dc_runner import daily_coder_cmd_prefix, parse_last_json, run_daily_coder
from ide_bridge.exec_util import EXIT_BLOCKED, EXIT_COMPLETE, which
from ide_bridge.exit_codes import exit_code_from_cli_failure, exit_code_from_dc_row


def _resolve_dc_argv(base: list[str]) -> list[str]:
    exe = which("daily-coder")
    if exe:
        return [exe, *base]
    return daily_coder_cmd_prefix() + base


def _run_dc(
    base_argv: list[str],
    *,
    cwd: str,
    mark_simulated: bool,
) -> int:
    argv = _resolve_dc_argv(base_argv)
    work = Path(cwd).resolve() if cwd and cwd != "." else None
    code, out, err = run_daily_coder(argv, cwd=work)
    if out:
        print(out, end="" if out.endswith("\n") else "\n")
    if err:
        print(err, file=sys.stderr, end="" if err.endswith("\n") else "\n")
    if code != 0:
        return exit_code_from_cli_failure(err + out, code)
    row = parse_last_json(out)
    if not row:
        return 1 if mark_simulated else EXIT_COMPLETE
    mapped = exit_code_from_dc_row(row)
    if mapped == EXIT_COMPLETE and mark_simulated and not any(a == "--live" for a in base_argv):
        return 1
    return mapped


def cmd_run(args: argparse.Namespace) -> int:
    if getattr(args, "supervisor_dir", None):
        from ide_bridge.supervised import execute
        if args.provider in ("command", "http") or args.provider_command or args.provider_endpoint:
            raise ValueError("Command/HTTP provider arguments require native Daily Coder execution")
        return execute(args, "daily-coder")
    if getattr(args, "exact_create", False):
        raise ValueError("--exact-create requires --live and --supervisor-dir")
    if getattr(args, "limit_tokens", None) is not None:
        raise ValueError("--limit-tokens requires --supervisor-dir")
    if getattr(args,"no_budget_limit",False):
        raise ValueError("--no-budget-limit requires --supervisor-dir")
    provider=args.provider or ("codex_cli" if args.live else "mock")
    argv = ["run", "--request", args.request, "--repo", args.repo, "--provider", provider]
    if args.live:
        argv.append("--live")
    if args.provider_command:
        argv.extend(["--provider-command", args.provider_command])
    if args.provider_endpoint:
        argv.extend(["--provider-endpoint", args.provider_endpoint])
    return _run_dc(argv, cwd=args.cwd, mark_simulated=args.mark_simulated)


def cmd_approve(args: argparse.Namespace) -> int:
    argv = ["approve", args.run_id, "--kind", args.kind, "--actor", args.actor]
    if args.plan_hash:
        argv.extend(["--plan-hash",args.plan_hash])
    if args.reject:
        argv.append("--reject")
    if args.note:
        argv.extend(["--note", args.note])
    return _run_dc(argv, cwd=args.cwd, mark_simulated=False)


def cmd_resume(args: argparse.Namespace) -> int:
    if getattr(args, "supervisor_dir", None):
        from ide_bridge.supervised import execute
        return execute(args, "daily-coder", resume=True)
    provider=args.provider or ("codex_cli" if args.live else "mock")
    argv = ["resume", args.run_id, "--provider", provider]
    if getattr(args,"provider_command",None):
        argv.extend(["--provider-command",args.provider_command])
    if args.live:
        argv.append("--live")
    return _run_dc(argv, cwd=args.cwd, mark_simulated=False)


def cmd_recover(args: argparse.Namespace) -> int:
    if not args.supervisor_dir:
        raise ValueError("historical recovery requires --supervisor-dir")
    from agent_core.supervisor import Supervisor
    supervisor=Supervisor(Path(args.supervisor_dir).resolve())
    if getattr(args,"kind","historical-read")=="isolated-verification":
        if args.replacement_run:
            raise ValueError("isolated verification recovery resumes the same approved run")
        from ide_bridge.verification_recovery import recover
        report=recover(supervisor,args.run_id,commit=args.commit)
    elif getattr(args,"kind","historical-read")=="provider-call":
        report=supervisor.inspect_provider_call_recovery(args.run_id)
        if args.commit or args.replacement_run:
            raise ValueError("provider-call recovery cannot commit without verified remote-outcome evidence; inspect without --commit")
    else:
        report=supervisor.recover_historical_read(args.run_id,commit=args.commit)
    if args.replacement_run:
        if not args.commit or not report["already_closed"]:
            raise ValueError("replacement link requires --commit and a closed historical run")
        supervisor.store.link_replacement(args.run_id,args.replacement_run)
        report["replacement_run_id"]=args.replacement_run
    print(json.dumps(report,indent=2))
    return EXIT_COMPLETE if report["already_closed"] or report["eligible"] else EXIT_BLOCKED


def register(sub: argparse._SubParsersAction) -> None:
    dc = sub.add_parser("daily-coder", help="Daily Coder wrappers (mock default)")
    dc_sub = dc.add_subparsers(dest="dc_cmd", required=True)

    mark2_p = dc_sub.add_parser("mark2", help="Select standalone Mark 2; pass its exact CLI command after --")
    mark2_p.add_argument("--cwd", default=".")
    mark2_p.add_argument("arguments", nargs=argparse.REMAINDER)
    from ide_bridge.mark2 import execute as execute_mark2
    mark2_p.set_defaults(handler=execute_mark2)

    run_p = dc_sub.add_parser("run")
    run_p.add_argument("--request", required=True)
    run_p.add_argument("--repo", default=".")
    run_p.add_argument("--exact-create", action="store_true",
                       help="Use the approved literal content for one small create; retain verification and review.")
    run_p.add_argument("--provider")
    run_p.add_argument("--live", action="store_true")
    run_p.add_argument("--limit-tokens", type=int,
                       help="Explicit token ceiling for a new supervised run; default 80000")
    run_p.add_argument("--no-budget-limit",action="store_true",
                       help="Disable Nexus task token, call, and daily gates for one new Codex subscription run")
    run_p.add_argument("--provider-command")
    run_p.add_argument("--provider-endpoint")
    run_p.add_argument("--cwd", default=".")
    run_p.add_argument("--mark-simulated", action="store_true", default=True)
    run_p.add_argument("--no-mark-simulated", dest="mark_simulated", action="store_false")
    from ide_bridge.supervised import add_options
    add_options(run_p)
    run_p.set_defaults(handler=cmd_run)

    approve_p = dc_sub.add_parser("approve")
    approve_p.add_argument("run_id")
    approve_p.add_argument("--kind", default="plan")
    approve_p.add_argument("--plan-hash")
    approve_p.add_argument("--actor", default="ide-bridge")
    approve_p.add_argument("--reject", action="store_true")
    approve_p.add_argument("--note")
    approve_p.add_argument("--cwd", default=".")
    approve_p.set_defaults(handler=cmd_approve)

    resume_p = dc_sub.add_parser("resume")
    resume_p.add_argument("run_id")
    resume_p.add_argument("--provider")
    resume_p.add_argument("--provider-command")
    resume_p.add_argument("--live", action="store_true")
    resume_p.add_argument("--cwd", default=".")
    add_options(resume_p)
    resume_p.set_defaults(handler=cmd_resume)

    recover_p=dc_sub.add_parser("recover",help="Inspect or close a proven idle historical read")
    recover_p.add_argument("run_id")
    recover_p.add_argument("--kind",choices=["historical-read","provider-call","isolated-verification"],default="historical-read")
    recover_p.add_argument("--supervisor-dir",required=True)
    recover_p.add_argument("--commit",action="store_true",help="Append audited abandonment, settlement, and cancellation")
    recover_p.add_argument("--replacement-run",help="Link a newly created run after audited cancellation")
    recover_p.set_defaults(handler=cmd_recover)
