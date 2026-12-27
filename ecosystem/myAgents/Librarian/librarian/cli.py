"""Command line transport."""
import argparse
import json
import os
import sqlite3
import sys

from . import api, backup, config, onboard as onboard_mod, privacy, records, store
from .common import Error, packed, require, uid
from .context import RECIPES


class Parser(argparse.ArgumentParser):
    def error(self, message):
        raise Error("INVALID", "Invalid command or arguments. Use --help for usage.")


def parser():
    root = Parser(prog="librarian", description="Offline source catalog and project context")
    commands = root.add_subparsers(dest="command", required=True)
    parsers = {}
    for name in ("doctor", "init", "onboard", "scan", "refresh", "status", "search", "lookup",
                 "get", "handoff", "review", "relate", "context", "expand", "map", "audit",
                 "watch", "serve", "organize", "layout", "approve", "apply", "rollback", "recover",
                 "job-status", "run-job", "backup", "restore", "reindex", "related", "observe",
                 "project-alias", "project-root", "split-project", "merge-projects", "rebind-root",
                 "share-root", "undo-boundary-change", "grant-project", "revoke-project-grant",
                 "reactivate", "revoke-link", "waive", "invalidate", "obligations", "check-task",
                 "task-show", "migration-report", "export-since-upgrade", "history", "docs",
                 "forget", "compact", "scrub",
                 "enable-forget",
                 "family-register", "family-select", "family-list",
                 "method-add", "method-grant", "method-revoke", "method-lookup", "method-outcome",
                 "copy-plan", "copy-apply", "recovery-status", "recovery-acknowledge",
                 "claim-add", "claim-refresh", "claim-queue", "claim-resolve",
                 "voice-export", "voice-verify", "restriction-head"):
        parsers[name] = commands.add_parser(name)
    from . import briefs
    briefs.add_commands(parsers, commands)
    p = parsers["init"]
    p.add_argument("root")
    p.add_argument("--name", required=True)
    p.add_argument("--retain-mib", type=int, default=0)
    p.add_argument("--trusted-office", action="store_true")
    p.add_argument("--enable-watch", action="store_true")
    p.add_argument("--filing-rules")
    p.add_argument("--exclude-prefix", action="append")
    p.add_argument("--allow-forget", action="store_true")
    p = parsers["forget"]
    p.add_argument("target_type", choices=("document", "revision", "path", "project"))
    p.add_argument("target_id")
    p.add_argument("--project", dest="project_id", required=True)
    p.add_argument("--preview-id", help="apply the previewed forget; without it nothing changes")
    p.add_argument("--reason")
    p = parsers["compact"]
    p = parsers["scrub"]
    p = parsers["enable-forget"]
    p.add_argument("--reason", required=True)
    p = parsers["onboard"]
    p.add_argument("root")
    onboard_action = p.add_mutually_exclusive_group()
    onboard_action.add_argument("--preview", action="store_true")
    onboard_action.add_argument("--confirm", action="store_true")
    p.add_argument("--mode", choices=("auto", "single", "components", "multi"), default="auto")
    p.add_argument("--project-name")
    p.add_argument("--preview-id")
    p.add_argument("--expected-fingerprint")
    p.add_argument("--retain-mib", type=int, default=0)
    p.add_argument("--trusted-office", action="store_true")
    p.add_argument("--enable-watch", action="store_true")
    p.add_argument("--exclude-prefix", action="append")
    parsers["scan"].add_argument("--wait", action="store_true")
    parsers["scan"].add_argument("--full", action="store_true")
    parsers["refresh"].add_argument("--full", action="store_true")
    parsers["refresh"].add_argument("--path", dest="paths", action="append")
    p = parsers["search"]
    p.add_argument("query")
    p.add_argument("--limit", type=int, default=20)
    p.add_argument("--generation", type=int)
    p.add_argument("--project")
    p.add_argument("--authority")
    p.add_argument("--status", dest="status_filter")
    p = parsers["lookup"]
    p.add_argument("query")
    p.add_argument("--mode", choices=("auto", "exact", "reuse", "resume", "related", "compare", "history"),
                   default="auto")
    p.add_argument("--budget", type=int)
    p.add_argument("--meter", choices=("bytes", "tokens"), default="bytes")
    p.add_argument("--limit", type=int, default=20)
    p.add_argument("--generation", type=int)
    p.add_argument("--project")
    p.add_argument("--authority")
    p.add_argument("--allow-cross-project", action="store_true")
    p.add_argument("--grantee")
    p.add_argument("--cursor")
    p.add_argument("--direction", choices=("outbound", "inbound", "both"), default="both")
    p.add_argument("--max-hops", type=int, default=2)
    p.add_argument("--document-id")
    p.add_argument("--revision-id")
    p.add_argument("--compare-with")
    p = parsers["get"]
    p.add_argument("document_id")
    p.add_argument("revision_id")
    p.add_argument("--chunk", dest="chunk_id")
    p.add_argument("--generation", type=int)
    p.add_argument("--project")
    parsers["handoff"].add_argument("--file", required=True)
    parsers["handoff"].add_argument("--key", required=True)
    p = parsers["review"]
    p.add_argument("document_id")
    p.add_argument("revision_id")
    p.add_argument("--authority", required=True)
    p.add_argument("--reason", default="Local operator review")
    p = parsers["observe"]
    p.add_argument("document_id")
    p.add_argument("revision_id")
    p.add_argument("--command", required=True, dest="observed_command")
    p.add_argument("--environment", required=True)
    p.add_argument("--result", required=True)
    p.add_argument("--dependency", dest="dependencies", action="append")
    p.add_argument("--report", help="JSON run report. Without one the result is only your assertion.")
    p.add_argument("--log", help="Run log to hash. Keep it outside the source folder.")
    p = parsers["reactivate"]
    p.add_argument("document_id")
    p.add_argument("revision_id")
    p.add_argument("--reason", required=True)
    p = parsers["revoke-link"]
    p.add_argument("relationship_id")
    p.add_argument("--reason", required=True)
    for name in ("waive", "invalidate"):
        parsers[name].add_argument("obligation_id")
        parsers[name].add_argument("--reason", required=True)
        parsers[name].add_argument("--expected-state")
        parsers[name].add_argument("--expected-version", type=int)
    parsers["obligations"].add_argument("--project")
    p = parsers["check-task"]
    p.add_argument("project")
    p.add_argument("task_id")
    p.add_argument("event_id")
    p = parsers["task-show"]
    p.add_argument("project")
    p.add_argument("task_id")
    parsers["export-since-upgrade"].add_argument("--output", required=True)
    p = parsers["project-root"]
    p.add_argument("path")
    p.add_argument("project")
    p = parsers["project-alias"]
    p.add_argument("alias")
    p.add_argument("project", nargs="?")
    p.add_argument("--remove", action="store_true")
    p = parsers["relate"]
    p.add_argument("subject")
    p.add_argument("target")
    p.add_argument("--relation", required=True)
    p.add_argument("--basis", required=True)
    p = parsers["context"]
    p.add_argument("--task", required=True)
    p.add_argument("--recipe", choices=RECIPES, required=True)
    p.add_argument("--budget", type=int, required=True)
    p.add_argument("--meter", choices=("bytes", "tokens"), default="bytes")
    p.add_argument("--generation", type=int)
    p.add_argument("--project")
    p = parsers["expand"]
    p.add_argument("packet_id")
    p.add_argument("--focus", required=True)
    p.add_argument("--budget", type=int, required=True)
    p = parsers["serve"]
    p.add_argument("--transport", choices=["stdio"], default="stdio")
    p.add_argument("--allow-register", action="store_true")
    p.add_argument("--principal", default="default",
                   help="the grant name agents connect as; give each host its own")
    p = parsers["organize"]
    p.add_argument("--scope", required=True)
    p.add_argument("--dry-run", action="store_true", required=True)
    for name in ("approve", "apply", "rollback", "recover"):
        parsers[name].add_argument("plan_id")
    parsers["approve"].add_argument("--hash", required=True)
    parsers["job-status"].add_argument("job_id")
    parsers["run-job"].add_argument("job_id", nargs="?")
    p = parsers["layout"]
    p.add_argument("--project", required=True)
    p.add_argument("--profile", choices=("github",), default="github")
    p.add_argument("--dry-run", action="store_true", required=True)
    p.add_argument("--grantee")
    parsers["related"].add_argument("document_id")
    parsers["backup"].add_argument("--output", required=True)
    parsers["backup"].add_argument("--witness-output")
    p = parsers["restore"]
    p.add_argument("--from", dest="directory", required=True)
    p.add_argument("--witness")
    restore_kind = p.add_mutually_exclusive_group(required=True)
    restore_kind.add_argument("--check", action="store_true")
    restore_kind.add_argument("--rebind-root")
    p = parsers["split-project"]
    p.add_argument("source_project")
    p.add_argument("--partitions", required=True, help="JSON object mapping target project -> path prefixes")
    p.add_argument("--reason", default="Operator split")
    p.add_argument("--keep-source", action="store_true")
    p = parsers["merge-projects"]
    p.add_argument("target_project")
    p.add_argument("--source", dest="source_projects", action="append", required=True)
    p.add_argument("--reason", default="Operator merge")
    p.add_argument("--kind", default="component_group")
    p = parsers["rebind-root"]
    p.add_argument("path")
    p.add_argument("new_project")
    p.add_argument("--reason", default="Operator rebind")
    p.add_argument("--component-name")
    p = parsers["share-root"]
    p.add_argument("path")
    p.add_argument("--project", dest="project_ids", action="append", required=True)
    p.add_argument("--reason", default="Operator shared root")
    parsers["undo-boundary-change"].add_argument("--reason", default="Operator undo boundary change")
    p = parsers["grant-project"]
    p.add_argument("project_id")
    p.add_argument("grantee")
    p.add_argument("--scope", default="read")
    p.add_argument("--reason", default="Operator grant")
    p.add_argument("--actor")
    p = parsers["revoke-project-grant"]
    p.add_argument("grant_id")
    p.add_argument("--reason", default="Operator revoked grant")
    history_sub = parsers["history"].add_subparsers(dest="history_action", required=True)
    hp_import = history_sub.add_parser("import")
    hp_import.add_argument("project_id")
    import_mode = hp_import.add_mutually_exclusive_group(required=True)
    import_mode.add_argument("--preview", action="store_true")
    import_mode.add_argument("--preview-id")
    hp_list = history_sub.add_parser("list")
    hp_list.add_argument("project_id")
    hp_list.add_argument("--path", dest="rel_path")
    hp_search = history_sub.add_parser("search")
    hp_search.add_argument("project_id")
    hp_search.add_argument("query")
    hp_search.add_argument("--limit", type=int, default=20)
    hp_show = history_sub.add_parser("show")
    hp_show.add_argument("project_id")
    hp_show.add_argument("version_id")
    hp_diff = history_sub.add_parser("diff")
    hp_diff.add_argument("project_id")
    hp_diff.add_argument("from_version_id")
    hp_diff.add_argument("to_version_id")
    hp_export = history_sub.add_parser("export")
    hp_export.add_argument("project_id")
    hp_export.add_argument("version_id")
    hp_export.add_argument("--output", required=True)
    hp_export.add_argument("--redacted", action="store_true")
    hp_verify = history_sub.add_parser("verify")
    hp_verify.add_argument("--project", dest="project_id")
    hp_verify.add_argument("--strict", dest="raise_on_error", action="store_true")
    hp_restore = history_sub.add_parser("restore-head")
    hp_restore.add_argument("project_id")
    hp_restore.add_argument("version_id")
    hp_restore.add_argument("--reason", required=True)
    hp_restore.add_argument("--generation", type=int)
    hp_restore.add_argument("--expected-head", dest="expected_head_version")
    hp_forget = history_sub.add_parser("forget")
    hp_forget.add_argument("project_id")
    hp_forget.add_argument("version_id")
    hp_forget.add_argument("--reason", required=True)
    hp_forget.add_argument("--purge", action="store_true")
    docs_sub = parsers["docs"].add_subparsers(dest="docs_action", required=True)
    dp_build = docs_sub.add_parser("build")
    dp_build.add_argument("--project", dest="project_id")
    dp_preview = docs_sub.add_parser("preview")
    dp_preview.add_argument("--project", dest="project_id")
    dp_preview.add_argument("--generation", type=int)
    dp_preview.add_argument("--publish", action="store_true")
    dp_publish = docs_sub.add_parser("publish")
    dp_publish.add_argument("--project", dest="project_id")
    dp_publish.add_argument("--preview-id", required=True)
    dp_publish.add_argument("--resolve-conflicts", choices=("keep_human", "overwrite"))
    dp_publish.add_argument("--publish", action="store_true", required=True)
    dp_status = docs_sub.add_parser("status")
    dp_status.add_argument("--project", dest="project_id")
    # M2: Version families
    p = parsers["family-register"]
    p.add_argument("--family", dest="family_id", required=True)
    p.add_argument("--project", required=True)
    p.add_argument("--member", dest="member_id", required=True)
    p.add_argument("--root-ref", required=True)
    p.add_argument("--revision", required=True)
    p.add_argument("--state", choices=("candidate", "active", "superseded", "archived"), default="candidate")
    p = parsers["family-select"]
    p.add_argument("--family", dest="family_id", required=True)
    p.add_argument("--member", dest="member_id", required=True)
    p.add_argument("--actor", required=True)
    p.add_argument("--reason", required=True)
    parsers["family-list"].add_argument("--family", dest="family_id", required=True)
    # M2/M4: Owner methods registry
    p = parsers["method-add"]
    p.add_argument("--id", dest="method_id", required=True)
    p.add_argument("--version", type=int, required=True)
    p.add_argument("--body", required=True)
    p.add_argument("--counterexample", required=True)
    p.add_argument("--test-hint", required=True)
    p.add_argument("--collection", required=True)
    p.add_argument("--alias", dest="aliases", action="append", required=True)
    p.add_argument("--project", dest="project_id", required=True)
    p.add_argument("--span-id", required=True)
    p.add_argument("--approval-id", required=True)
    p.add_argument("--state", choices=("draft", "reviewed", "suspended", "withdrawn", "superseded"), default="reviewed")
    p = parsers["method-grant"]
    p.add_argument("--subject", required=True)
    p.add_argument("--destination", required=True)
    p.add_argument("--collection", required=True)
    p.add_argument("--purpose", required=True)
    p.add_argument("--expiry", default="2099-12-31T00:00:00Z")
    parsers["method-revoke"].add_argument("grant_id")
    p = parsers["method-lookup"]
    p.add_argument("--subject", required=True)
    p.add_argument("--destination", required=True)
    p.add_argument("--purpose", required=True)
    p.add_argument("--collection", required=True)
    p.add_argument("query")
    p = parsers["method-outcome"]
    p.add_argument("--project", required=True)
    p.add_argument("--id", dest="method_id", required=True)
    p.add_argument("--version", type=int, required=True)
    p.add_argument("--state", choices=("accepted", "adapted", "rejected", "failed"), required=True)
    p.add_argument("--test-ref", required=True)
    # M3: Organized working-copy creation
    for cp_name in ("copy-plan", "copy-apply"):
        p = parsers[cp_name]
        p.add_argument("--project", required=True)
        p.add_argument("--destination", required=True)
        p.add_argument("--mappings")
        p.add_argument("--profile", choices=("github-ready", "presentation-preview"), default="github-ready")
        p.add_argument("--exclude", action="append", default=[], help="Leave out this file, folder or quoted pattern such as '*.bak'")
        p.add_argument("--include", action="append", default=[],
                       help="Copy this file or folder although it is normally skipped, such as dist or vendor")
        p.add_argument("--accept", action="append", default=[],
                       help="You looked at this file: its possible secrets, home paths and outside links are fine")
        p.add_argument("--home-paths", choices=("block", "shorten"), default="block",
                       help="shorten replaces /Users/name with ~ in documents, never in code")
        p.add_argument("--organize", action="store_true", help="Move loose documents at the top into docs/")
    parsers["copy-apply"].add_argument("--approve")
    parsers["copy-apply"].add_argument("--verify", help="Command that must succeed in a throwaway duplicate first")
    parsers["recovery-acknowledge"].add_argument("--reason", required=True)
    # M4: Claim drift detection
    p = parsers["claim-add"]
    p.add_argument("--project", required=True)
    p.add_argument("--document", dest="document_path", required=True)
    p.add_argument("--start-byte", type=int, required=True)
    p.add_argument("--end-byte", type=int, required=True)
    p.add_argument("--predicate", required=True)
    p.add_argument("--expected", required=True)
    p.add_argument("--unit", default="")
    p.add_argument("--conditions", default="")
    p.add_argument("--date", default="")
    p.add_argument("--locked", action="store_true")
    p.add_argument("--support", dest="support_paths", action="append", default=[])
    parsers["claim-refresh"].add_argument("--project")
    p = parsers["claim-queue"]
    p.add_argument("--project")
    p.add_argument("--state", choices=("pending", "acknowledged", "dismissed"), default="pending")
    p = parsers["claim-resolve"]
    p.add_argument("claim_id")
    p.add_argument("--generation", dest="g", type=int, required=True)
    p.add_argument("--action", choices=("acknowledge", "dismiss"), default="acknowledge")
    p.add_argument("--reason", default="")
    # M4: Optional manual myVoice snapshot export and return check
    p = parsers["voice-export"]
    p.add_argument("--project", required=True)
    p.add_argument("--draft-id", required=True)
    p.add_argument("--audience", required=True)
    p.add_argument("--output", required=True)
    p.add_argument("--as-of")
    p = parsers["voice-verify"]
    p.add_argument("--snapshot", required=True)
    p.add_argument("--return-file", dest="draft_return", required=True)
    for leaf in (hp_import, hp_list, hp_search, hp_show, hp_diff, hp_export, hp_verify, hp_restore, hp_forget,
                 dp_build, dp_preview, dp_publish, dp_status):
        leaf.add_argument("--workspace", required=True)
        leaf.add_argument("--json", action="store_true")
    for name, cmd in parsers.items():
        if name not in {"doctor", "init", "history", "docs"}:
            cmd.add_argument("--workspace", required=True)
        if name not in {"serve", "watch", "history", "docs"}:
            cmd.add_argument("--json", action="store_true")
    return root


def dispatch(args, json_envelope=None):
    data = vars(args).copy()
    command = data.pop("command")
    name = data.pop("workspace", None)
    data.pop("json", None)
    if command == "doctor":
        return api.doctor()
    if command == "init":
        rules = records.local_json(args.filing_rules) if args.filing_rules else None
        return store.init(args.root, args.name,
                          config.policy_for(args.retain_mib, args.trusted_office, rules, args.enable_watch,
                                            args.exclude_prefix,
                                            allow_forget=True if args.allow_forget else None))
    if command == "onboard":
        pol = None
        if args.retain_mib or args.trusted_office or args.enable_watch or args.exclude_prefix:
            pol = config.policy_for(args.retain_mib, args.trusted_office, None,
                                   args.enable_watch, args.exclude_prefix)
        if args.confirm:
            return onboard_mod.confirm_onboarding(
                args.root, name,
                preview_id=args.preview_id,
                expected_fingerprint=args.expected_fingerprint,
                mode=args.mode,
                policy=pol,
                project_name=args.project_name,
            )
        return onboard_mod.preview_onboarding(
            args.root, name, mode=args.mode, policy=pol, project_name=args.project_name,
        )
    if command == "restore":
        return backup.restore(args.directory, name, args.rebind_root, witness=args.witness)
    if command in ("approve", "apply", "rollback", "recover"):
        raise Error("DENIED", "Physical filing is disabled in this release. Use organize --dry-run.")
    librarian = api.Librarian(name)
    if data.pop("brief_action", None):
        if command == "task-pipe":
            from .worker import serve
            return serve(librarian.ws, **data)
        from . import briefs
        return briefs.run(librarian.ws, command, **data)
    if command == "lookup" and json_envelope is not None:
        return librarian.lookup(**data, _response=lambda value: {**json_envelope, "data": value})
    if command == "serve":
        from .server import serve
        serve(name, args.allow_register, args.principal)
        return None
    if command == "watch":
        librarian.watch()
        return None
    data.pop("dry_run", None)
    if command == "split-project":
        parts = json.loads(data.pop("partitions"))
        require(isinstance(parts, dict), "INVALID", "Partitions must be a JSON object")
        retire_source = not data.pop("keep_source")
        return librarian.split_project(data["source_project"], parts,
                                       reason=data["reason"], retire_source=retire_source)
    if command == "forget":
        if not args.preview_id:
            return librarian.forget_preview(args.project_id, args.target_type, args.target_id)
        require(args.reason, "INVALID", "Give --reason to apply a forget")
        return librarian.forget(args.project_id, args.target_type, args.target_id, args.reason,
                                preview_id=args.preview_id)
    if command == "enable-forget":
        return librarian.enable_forget(args.reason)
    if command == "scrub":
        return librarian.scrub()
    if command == "compact":
        return librarian.compact()
    if command == "history":
        action = data.pop("history_action")
        if action == "import":
            return librarian.history_import(data["project_id"], preview_id=data["preview_id"])
        if action == "list":
            return librarian.history_list(**data)
        if action == "search":
            return librarian.history_search(**data)
        if action == "show":
            return librarian.history_show(**data)
        if action == "diff":
            return librarian.history_diff(**data)
        if action == "export":
            return librarian.history_export(data["project_id"], data["version_id"], data["output"],
                                            redacted=data.get("redacted", False))
        if action == "verify":
            return librarian.history_verify(**data)
        if action == "restore-head":
            return librarian.history_restore_head(**data)
        if action == "forget":
            return librarian.history_forget(**data)
    if command == "docs":
        action = data.pop("docs_action")
        if action == "build":
            return librarian.docs_build(**data)
        if action == "preview":
            return librarian.docs_preview(**data)
        if action == "publish":
            return librarian.docs_publish(**data)
        if action == "status":
            return librarian.docs_status(**data)
    if command == "project-alias":
        if data.pop("remove"):
            require(data["project"] is None, "INVALID", "Do not pass a project with --remove")
            return librarian.project_unalias(data["alias"])
        require(data["project"] is not None, "INVALID", "Project name is required unless --remove is set")
        return librarian.project_alias(data["alias"], data["project"])
    if command in ("copy-plan", "copy-apply") and data.get("mappings"):
        from . import contracts
        try:
            data["mappings"] = contracts.parse_json_strict(data["mappings"])
        except (TypeError, ValueError) as exc:
            raise Error("INVALID", f"Invalid mappings JSON: {exc}") from exc
        require(isinstance(data["mappings"], dict), "INVALID", "Mappings must be a JSON object")
    if command == "observe":
        data["command"] = data.pop("observed_command")
        data["report"] = records.local_json(data["report"]) if data["report"] else None
    return getattr(librarian, command.replace("-", "_"))(**data)


def warnings_for(command, result):
    if command in ("context", "expand", "search") and result.get("gaps"):
        return result["gaps"]
    if command == "scan" and any(result.get("counts", {}).get(key) for key in ("failed", "unstable")):
        return ["inventory-incomplete"]
    if command == "audit":
        return result["findings"]
    return []


def human(command, data, warnings, workspace=None):
    if command in ("context", "expand"):
        for item in data["evidence"][:4]:
            origin = item.get("path") or f"handoff {item['handoff_id']} field {item['field']}"
            label = item.get("authority") if item.get("authority") == "superseded" else item.get("assurance")
            print(f"{item['slot']} · {origin}{' · ' + label if label else ''}\n  {item['quote']}")
        if data.get("tasks"):
            print("Open tasks · " + "; ".join(f"{t['task_id']} {t.get('goal', '')}".strip() for t in data["tasks"]))
        if data.get("task"):
            step = data["task"]
            line = f"Task {step['task_id']} · {step['eligibility']} · event {step['event_id']}"
            if step.get("blocker"):
                line += f" · blocker {step['blocker']}"
            print(line)
        for item in data.get("risks", []):
            print(f"Test failure · {item['suite']} · {item['environment']} · {item['state']} · {item['obligation_id']}")
        for entry in data.get("superseded_duplicates", []):
            print(f"Copy of an obsolete file · {entry['path']} matches {entry['matches']}")
        for entry in data.get("supersession", []):
            print(f"Obsolete · {entry['path']} · {entry['status']}")
        if data.get("inventory"):
            print(f"Inventory · {data['inventory']['level']}")
        if data.get("projects"):
            print("Projects · " + ", ".join(data["projects"]))
        if data.get("handoff_freshness"):
            freshness = data["handoff_freshness"]
            line = f"Handoff freshness · {freshness['status']}"
            if freshness.get("paths"):
                line += " · " + ", ".join(freshness["paths"])
            print(line)
        for outcome in data.get("historical_outcomes", []):
            print(f"Historical outcome · {outcome['path']} · {outcome['observed_at']} · {outcome['result']}")
        for event in data.get("timeline", []):
            print(f"{event['time']} · {event['project']} · handoff {event['handoff_id']}")
        print(f"Catalog generation {data['generation']}")
        print(f'Open more evidence with librarian expand {data["packet_id"]} --focus "topic" '
              f'--budget 8192 --workspace {workspace}')
    elif command == "search":
        for hit in data["hits"]:
            print(f"{hit['path']} · {hit['authority']}\n  {hit['quote']}\n"
                  f"  librarian get {hit['document_id']} {hit['revision_id']} --chunk {hit['chunk_id']} "
                  f"--workspace {workspace} --generation {hit['generation']}")
        if not data["hits"]:
            print("No matching evidence.")
        print(f"Catalog generation {data['generation']} · Snapshot {data['snapshot_time']} · Last scan {data['last_success']}")
    elif command in ("copy-plan", "copy-apply"):
        human_copy(command, data)
    elif command == "resume":
        human_resume(data)
    else:
        print(json.dumps(data, ensure_ascii=False, indent=2))
    if warnings:
        print("Open items · " + ", ".join(warnings))


_COPY_HELP = {
    "secret_content": "Possible password or key. Remove it, --exclude the file, or --accept it after looking.",
    "absolute_home_path": "Contains your home folder path. Fix it, use --home-paths shorten for documents, or --accept.",
    "secret_path": "The file name marks it as private.",
    "link_escaped": "Links outside the project. Fix the link, or --accept the file.",
    "link_unresolved": "Link already broken in the original, or its target is left out. Does not block the copy.",
}


def human_copy(command, data):
    plan = data.get("plan") or (data if command == "copy-plan" else None)
    if plan is None:
        checked = data["verification"]
        print(f"Copy created · {data['destination']}\n{data['files_written']} files · {data['left_out']} left out · "
              f"{checked['links_checked']} links checked, {len(checked['broken_links'])} broken · "
              f"{len(checked['unparsable_files'])} files do not parse")
        for item in checked["broken_links"][:20]:
            print(f"  broken link · {item['path']}:{item['line']} · {item['target']}")
        for item in checked["unparsable_files"][:20]:
            print(f"  does not parse · {item}")
        print("Your check passed · " + checked["command"]["run"] if checked["command"]
              else "No build or test was run. Use --verify to require one.")
        return
    moved = [r for r in plan["rows"] if r["src"].rsplit("/", 1)[-1] != r["dst"].rsplit("/", 1)[-1]
             or (plan["options"]["organize"] and r["src"] != r["dst"])]
    blocking = [u for u in plan["unresolved"] if u["code"] != "link_unresolved"]
    print(f"{len(plan['rows'])} files to copy · {len(plan['left_out'])} left out · "
          f"{len(plan['patches'])} documents adjusted · {len(blocking)} blocking\nDestination · {plan['destination']}")
    groups = {}
    for item in plan["unresolved"]:
        groups.setdefault(item["code"], []).append(item)
    for code, items in sorted(groups.items(), key=lambda pair: (pair[0] == "link_unresolved", pair[0])):
        print(f"\n{code} · {len(items)} · {_COPY_HELP.get(code, items[0].get('detail', ''))}")
        for item in items[:25]:
            where = item.get("path") or ", ".join(item.get("paths", ())) or item.get("file", "")
            lines = item.get("lines") or sorted({f["line"] for f in item.get("found", ())}) or (
                [item["line"]] if item.get("line") else [])
            print(f"  {where}" + (":" + ",".join(map(str, lines[:8])) if lines else "")
                  + (f" · {item['target']}" if item.get("target") else ""))
        if len(items) > 25:
            print(f"  and {len(items) - 25} more, use --json for all")
    if moved:
        print(f"\nMoved · {len(moved)}")
        for row in moved[:40]:
            print(f"  {row['src']} -> {row['dst']}")
    if plan["left_out"]:
        reasons = {}
        for item in plan["left_out"]:
            reasons.setdefault(item["reason"], []).append(item["path"])
        print("\nLeft out")
        for reason, paths in sorted(reasons.items()):
            print(f"  {reason} · {len(paths)} · {', '.join(paths[:8])}{' ...' if len(paths) > 8 else ''}")
    if plan["warnings"]:
        print("\nLook at these")
        for item in plan["warnings"][:40]:
            print(f"  {item['code']} · {item.get('path') or ''} {item.get('detail', '')}".rstrip()
                  + (f" · {item['count']}" if item.get("count") else ""))
    if data.get("approval"):
        print(f"\nNothing written yet. To create it, repeat the same command with --approve {data['approval']}")
    elif blocking:
        print("\nFix, exclude or accept the blocking items, then run copy-plan again.")
    else:
        print("\nReady. Run copy-apply with the same options.")


def human_resume(data):
    if data.get("task_id"):
        print(f"Task · {data['task_id']}")
    if data.get("next_text"):
        print(f"Next · {data['next_text']}")
    print(f"State · {data['next_or_gap']} · {data['rationale']}")
    for item in data["blockers"]:
        print(f"Blocker · {item.get('text') or item['id']}")
    if data["decision"]:
        print(f"Decision · {data['decision']}")
    for item in data["attempts"]:
        print(f"Attempt · {item['text']}")
    for item in data["changes"]:
        if item.get("source"):
            print(f"Check again · {item['kind']} from {item['source']} changed since you reviewed it")
        elif item.get("task_ids"):
            print("Choose a task with --task · " + ", ".join(item["task_ids"]))
        elif item.get("count"):
            print(f"{item['kind'].replace('_', ' ')} · {item['count']}")
    if data["disputes"]:
        print(f"Contradictions · {len(data['disputes'])}")


FOLDER_FLAGS = ("--plan", "--apply", "--stale", "--search", "--preview", "--where", "--from", "--out", "--ai",
                "--check", "--no-move", "--include", "--exclude")


def for_the_organizer(argv):
    """True for `librarian <folder>` and its options; catalog subcommands keep their names."""
    if not argv:
        return False
    first = argv[0]
    if first.startswith("-"):
        return first.split("=", 1)[0] in FOLDER_FLAGS
    if first == "upkeep":
        return True
    commands = next(a.choices for a in parser()._actions if isinstance(a, argparse._SubParsersAction))
    return first not in commands and os.path.isdir(os.path.expanduser(first))


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if for_the_organizer(argv):
        from . import tidy
        return tidy.main(list(argv))
    # Arguments after a bare "--" are literal values, never flags.
    if "--" in argv:
        cut = argv.index("--")
        head, tail = list(argv[:cut]), list(argv[cut:])
    else:
        head, tail = list(argv), []
    json_mode = "--json" in head
    if json_mode:
        head = [argument for argument in head if argument != "--json"] + ["--json"]
    argv = head + tail
    response = {"schema_version": 1, "request_id": uid(), "status": "ok",
                "data": None, "warnings": [], "error": None}
    command = None
    exit_code = 0
    try:
        args = parser().parse_args(argv)
        command = args.command
        require(not (json_mode and command in ("serve", "watch", "task-pipe")), "INVALID",
                "Streaming commands do not return JSON envelopes")
        data = dispatch(args, response if json_mode else None)
        if command in ("serve", "watch", "task-pipe"):
            return 0
        response["data"] = data or {}
        response["warnings"] = warnings_for(command, response["data"])
        if response["warnings"]:
            response["status"], exit_code = "partial", 7
    except KeyboardInterrupt:
        if command in ("serve", "watch", "task-pipe"):
            return 130
        error = Error("UNAVAILABLE", "Operation interrupted")
    except Error as exc:
        error = exc
    except FileNotFoundError:
        error = Error("NOT_FOUND", "A required path is unavailable")
    except (PermissionError, IsADirectoryError):
        error = Error("DENIED", "A required path cannot be accessed")
    except (OSError, sqlite3.OperationalError):
        error = Error("UNAVAILABLE", "Filesystem or catalog operation failed")
    except json.JSONDecodeError:
        error = Error("INVALID", "Input data could not be validated")
    except (TypeError, ValueError, KeyError):
        error = Error("INTERNAL", "Unexpected application failure")
    except Exception:
        error = Error("INTERNAL", "Unexpected application failure")
    else:
        error = None
    if error:
        exit_code = error.exit
        err_dict = error.to_dict()
        err_dict["message"] = privacy.sanitize_log(str(err_dict.get("message", "")))
        for k, v in list(err_dict.items()):
            if isinstance(v, str) and k not in ("code",):
                err_dict[k] = privacy.sanitize_log(v)
        response.update(status="error", error=err_dict)
    if json_mode:
        print(packed(response) if command == "lookup" else json.dumps(response, ensure_ascii=False))
    elif command == "lookup" and not error:
        print(packed(response["data"]))
    elif error:
        print(f"{error.code} · {privacy.sanitize_log(str(error))}", file=sys.stderr)
    else:
        human(command, response["data"], response["warnings"], getattr(args, "workspace", None))
    return exit_code
