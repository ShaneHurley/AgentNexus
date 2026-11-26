"""JSON CLI for metadata, exact plan execution, evidence, and manual continuation."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sqlite3
import sys
import uuid

from .errors import Mark2Error, require
from .providers.base import ProviderError


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def parser():
    root = argparse.ArgumentParser(prog="mark2", description="Portable coding gateway; emits JSON evidence, never prose completion")
    sub = root.add_subparsers(dest="command", required=True)
    for name in ("inspect", "init", "doctor", "status", "activate", "deactivate", "start", "expand-inputs", "plan", "authorize", "operation", "check", "complete-item", "accept", "checkpoint", "resume", "cancel", "steer", "history", "context", "uninstall", "dispatch", "reconcile", "answer", "worker", "renew", "rebind", "upgrade", "installation", "observe", "reassess-provider", "ready", "packet", "orchestrate", "artifact", "budget"):
        description = "Expand exact selected coverage with new authority; retain baselines and invalidate the current plan/authorization" if name == "expand-inputs" else None
        if name == "start":
            description = "Start with full inventory unless both selection options are supplied. Selected exact paths remain subject to policy and capture bounds; unselected paths are unobserved and gateway-inaccessible. Owner review does not prove semantic dependency closure."
        p = sub.add_parser(name, description=description, help=description)
        p.add_argument("--project", default=".")
        p.add_argument("--json", action="store_true", help="JSON output (also the default)")
        if name in {"init", "rebind", "upgrade"}:
            p.add_argument("--host", choices=["auto", "generic", "codex", "claude-code"], default=None)
            p.add_argument("--preview", action="store_true")
            p.add_argument("--apply-transaction")
            p.add_argument("--expected-hash")
        if name == "upgrade":
            p.add_argument("--installation", help="Existing versioned kit or installed package; no download")
        if name == "installation":
            p.add_argument("--task", help="Resolve the task original runtime rather than the new-task default")
        if name == "doctor":
            p.add_argument("--metadata-only", action="store_true")
            p.add_argument("--probe-worker", metavar="IMAGE_DIGEST")
        if name in {"activate", "deactivate"}:
            p.add_argument("--scope", choices=["task", "chat", "repository"], default="task")
            p.add_argument("--scope-id", default=None)
        if name in {"start", "steer"}:
            p.add_argument("--objective", "--request", required=True)
            p.add_argument("--criterion", action="append", required=True)
        if name == "start":
            p.add_argument("--chat-id", help="Explicit host chat identity for scope isolation")
            p.add_argument("--activation-id", help="Previously activated task-scope identity")
            p.add_argument("--path", action="append", default=[], help="Routing/blast-radius metadata only; must be within selected coverage when used")
            p.add_argument("--input-selection-file", metavar="PATH", help="Exact input-selection/v1 JSON; requires --input-selection-source. Omit both selection options for full inventory")
            p.add_argument("--input-selection-source", metavar="AUTHORITY_REFERENCE", help="Existing human authority for the exact owner-reviewed selection; requires --input-selection-file; does not authorize execution")
            p.add_argument("--size", choices=["XS", "S", "M", "L", "XL"])
            p.add_argument("--risk", choices=["low", "medium", "high"], default="low")
            p.add_argument("--request-type", choices=["question", "diagnosis", "change", "review"], default="change")
            p.add_argument("--max-operations", type=int, default=100)
            p.add_argument("--max-seconds", type=int, default=18000)
        if name in {"expand-inputs", "authorize", "operation", "check", "complete-item", "accept", "checkpoint", "resume", "cancel", "steer", "dispatch", "reconcile", "answer", "worker", "renew", "reassess-provider", "ready", "packet", "orchestrate", "budget"}:
            p.add_argument("--task", required=True)
        if name == "expand-inputs":
            p.add_argument("--file", required=True, help="Owner-reviewed input-selection/v1 strict superset of all prior exact paths; unselected paths remain unobserved and gateway-inaccessible")
            p.add_argument("--source", required=True, metavar="AUTHORITY_REFERENCE", help="Existing human authority for the exact expanded coverage; validation does not prove semantic dependency closure")
        if name == "plan":
            p.add_argument("--file", required=True)
        if name in {"answer", "artifact"}:
            p.add_argument("--file", required=True)
        if name == "authorize":
            p.add_argument("--plan-hash", required=True)
            p.add_argument("--source", required=True, help="Existing human task authorization or exact approval reference; model prose is insufficient")
            p.add_argument("--execution-mode", choices=["local", "docker", "simulated"], default="docker")
        if name == "renew":
            p.add_argument("--plan-hash", required=True)
            p.add_argument("--source", required=True, help="Explicit current human continuation authority; no implicit reset")
            p.add_argument("--additional-operations", type=int, required=True)
            p.add_argument("--max-seconds", type=int, required=True)
        if name == "operation":
            p.add_argument("--key", required=True)
            p.add_argument("--role", required=True)
            p.add_argument("--item", required=True)
            p.add_argument("--tool", choices=["patch.apply", "filesystem.read"], required=True)
            p.add_argument("--arguments-file", required=True)
        if name == "check":
            p.add_argument("--check-id", required=True)
            p.add_argument("--key", required=True)
        if name == "complete-item":
            p.add_argument("--item", required=True)
        if name == "accept":
            p.add_argument("--alignment-file", required=True)
            p.add_argument("--review-file")
        if name == "checkpoint":
            p.add_argument("--next-action", required=True)
        if name == "resume":
            p.add_argument("--checkpoint", required=True)
            p.add_argument("--refresh-auth", action="store_true", help="Use the supported managed account refresh; never change auth method or export tokens")
        if name == "reconcile":
            p.add_argument("--operation-key", required=True)
        if name in {"history", "context"}:
            p.add_argument("--task", help="Bind context/history to one task's exact input authority")
            p.add_argument("--query", default="")
            p.add_argument("--path", action="append", default=[])
            p.add_argument("--no-parser-cache", action="store_true")
        if name == "reassess-provider":
            p.add_argument("--binding-key", required=True)
            p.add_argument("--source", required=True)
        if name in {"observe", "reassess-provider"}:
            p.add_argument("--provider-config", required=True)
            p.add_argument("--route-file", required=True)
            p.add_argument("--refresh-auth", action="store_true")
        if name == "uninstall":
            p.add_argument("--transaction", required=True)
        if name in {"packet", "orchestrate"}:
            p.add_argument("--routes-file", required=True)
        if name == "packet":
            p.add_argument("--item", required=True)
        if name == "orchestrate":
            p.add_argument("--provider-configs", required=True, help="Object mapping each selected route ID to its explicit provider configuration")
            p.add_argument("--operation-key", required=True)
            p.add_argument("--max-items", type=int, default=16)
            p.add_argument("--max-turns", type=int, default=6)
            p.add_argument("--max-attempts", type=int, default=2)
            p.add_argument("--alignment-file")
        if name in {"dispatch", "worker"}:
            if name == "dispatch":
                p.add_argument("--role", choices=["implementer", "test_author", "documenter", "code_reviewer"], required=True)
            p.add_argument("--packet-file", required=True)
            p.add_argument("--routes-file", required=True)
            p.add_argument("--provider-config", required=True)
            p.add_argument("--route-id", required=True)
            p.add_argument("--operation-key", required=True)
            if name == "worker":
                p.add_argument("--max-turns", type=int, default=6)
    p = sub.add_parser("granularity")
    p.add_argument("--file", required=True)
    p.add_argument("--coalesce", nargs="+")
    p = sub.add_parser("role")
    p.add_argument("name")
    p = sub.add_parser("validate")
    p.add_argument("--file")
    p = sub.add_parser("probe")
    p.add_argument("--file", required=True)
    p.add_argument("--project", default=".")
    p.add_argument("--execute", action="store_true")
    p.add_argument("--task")
    p.add_argument("--source", help="Existing human authority for the exact approved measurement plan")
    p.add_argument("--repair-file", help="One approved probe-repair/v1 after an inconclusive result")
    p = sub.add_parser("evaluate")
    p.add_argument("--manifest", required=True)
    p.add_argument("--records", required=True)
    for name in ("candidate-init", "candidate-authorize", "candidate-report", "candidate-promote", "qualify-context"):
        p = sub.add_parser(name, help="Explicit qualification evidence; candidates do not inherit production eligibility")
        p.add_argument("--project", required=True)
        if name in {"candidate-authorize", "candidate-report", "candidate-promote"}:
            p.add_argument("--task", required=True)
        if name != "candidate-report":
            p.add_argument("--source", required=True, help="Existing explicit human qualification authority")
        if name == "candidate-authorize":
            p.add_argument("--file", required=True, help="Exact candidate-evaluation/v1 proposal; no production qualification fields")
        if name == "qualify-context":
            p.add_argument("--provider-config", required=True)
            p.add_argument("--route-file", required=True)
    for name in ("provider-evidence", "reconcile-provider"):
        p = sub.add_parser(name, help="Inspect private captured evidence or reconcile a validated terminal response offline; never replay inference or execute recovered tools")
        p.add_argument("--project", required=True)
        p.add_argument("--task", required=True)
        p.add_argument("--operation-key", required=True, help="Exact provider: operation key")
        if name == "reconcile-provider":
            p.add_argument("--source", required=True, help="Existing operator authority for this exact evidence-only reconciliation")
    return root


def execute(args):
    from . import bootstrap
    from .resources import validate_resources, read
    name = args.command
    if name == "start":
        require((args.input_selection_file is None) == (args.input_selection_source is None),
                "INPUT_SELECTION_OPTIONS", "Supply --input-selection-file and --input-selection-source together, or omit both for full inventory")
    if name == "granularity":
        from .planning import granularity_advice, coalesce_proposal
        value=read_json(args.file)
        return coalesce_proposal(value,args.coalesce) if args.coalesce else granularity_advice(value)
    if name == "role":
        return {"role": args.name, "instructions": read("roles/" + args.name + ".md")}
    if name == "validate":
        from .contracts import validate
        return {"status": "VALID", "schema": validate(read_json(args.file))["schema"]} if args.file else validate_resources()
    if name == "probe" and not args.execute:
        require(not args.repair_file, "PROBE_OPTIONS", "Measurement repair requires explicit execution")
        from .planning import validate_probe
        return validate_probe(read_json(args.file))
    if name == "evaluate":
        from .evaluation import compare
        return compare(read_json(args.records), read_json(args.manifest))
    if name == "candidate-init":
        from .candidates import initialize
        return initialize(args.project, source=args.source)
    if name in {"inspect", "doctor"}:
        report = bootstrap.inspect(args.project)
        if name == "doctor":
            require(not (args.metadata_only and args.probe_worker), "DOCTOR_MODE", "Choose metadata-only or explicit worker probe")
            report["execution_ready"] = False
            report["blockers"] = ["reference provider/host release certification is not inferred from metadata"]
            if args.probe_worker:
                from .workers.docker import probe
                report["worker"] = probe(args.probe_worker)
        return report
    if name == "init":
        if args.apply_transaction:
            require(args.expected_hash and not args.preview and args.host is None, "SETUP_OPTIONS", "Apply the saved transaction without changing preview options")
            return bootstrap.apply(args.project, args.apply_transaction, args.expected_hash)
        require(not args.expected_hash, "SETUP_OPTIONS", "Expected hash requires a saved transaction ID")
        return bootstrap.preview(args.project, args.host or "auto")
    if name == "rebind":
        from .rebinding import preview, apply
        require(args.host is None, "SETUP_OPTIONS", "Rebind preserves the host; its saved identity transaction cannot change it")
        if args.apply_transaction:
            require(args.expected_hash and not args.preview, "SETUP_OPTIONS", "Apply the exact saved rebind preview")
            return apply(args.project, args.apply_transaction, args.expected_hash)
        require(not args.expected_hash, "SETUP_OPTIONS", "Expected hash requires a transaction ID")
        return preview(args.project)
    if name == "uninstall":
        return bootstrap.uninstall(args.project, args.transaction)
    from .state import Store
    from .runtime import Runtime
    store = Store(args.project)
    runtime = Runtime(store)
    if name == "provider-evidence":
        from .provider_journal import evidence
        return evidence(store, args.task, args.operation_key)
    if name == "reconcile-provider":
        from .recovery import reconcile_provider
        return reconcile_provider(store, args.task, args.operation_key, source=args.source)
    if name == "candidate-authorize":
        from .candidates import authorize
        return authorize(store, args.task, read_json(args.file), source=args.source)
    if name in {"candidate-report", "candidate-promote"}:
        from .candidates import report
        return report(store, args.task, source=args.source if name == "candidate-promote" else None)
    if name == "qualify-context":
        from .candidates import qualify_context
        return qualify_context(store, read_json(args.provider_config), read_json(args.route_file), source=args.source)
    if name == "artifact":
        from .contracts import validate
        path = Path(args.file)
        require(path.is_file() and path.stat().st_size <= 512000, "CONTRACT_SIZE", "Import a bounded JSON proposal artifact")
        value = validate(read_json(path))
        return {"artifact": store.artifact(value), "schema": value["schema"], "authority": "Content-addressed proposal only; this does not submit, authorize, execute or accept a task"}
    if name == "probe":
        from .probes import run_probe
        require(args.task and args.source, "PROBE_AUTHORITY", "Execution requires task identity and its exact human authority source")
        repair_ref = store.artifact(read_json(args.repair_file)) if args.repair_file else None
        return run_probe(store, args.task, read_json(args.file), source=args.source, repair_ref=repair_ref)
    if name == "installation":
        from .installations import selected_installation
        return selected_installation(store, args.task)
    if name == "upgrade":
        from .upgrades import preview, apply
        require(args.host is None, "SETUP_OPTIONS", "Upgrade preserves host instructions")
        if args.apply_transaction:
            require(args.expected_hash and not args.preview and not args.installation, "SETUP_OPTIONS", "Apply the exact saved installation transaction")
            return apply(store, args.apply_transaction, args.expected_hash)
        require(args.installation and not args.expected_hash, "SETUP_OPTIONS", "Preview requires an existing candidate installation")
        return preview(store, args.installation)
    if name == "reassess-provider":
        from .provider_lifecycle import reassess
        from .providers.account_status import MetadataProvider
        return reassess(store, args.task, args.binding_key, read_json(args.route_file), MetadataProvider(read_json(args.provider_config)), source=args.source, refresh=args.refresh_auth)
    if name == "observe":
        from .providers.account_status import CodexMetadataClient
        value = CodexMetadataClient(read_json(args.provider_config)).observe(store.project_id, read_json(args.route_file), refresh=args.refresh_auth)
        return {"observation_ref": store.artifact(value), "observation": value, "provider_dispatch": False}
    if name == "status":
        with store.connect() as db:
            tasks = [dict(row) for row in db.execute("SELECT id,status,revision,epoch,remaining,deadline FROM tasks ORDER BY rowid DESC LIMIT 20")]
            active = [dict(row) for row in db.execute("SELECT key,value FROM metadata WHERE key LIKE 'activation:%'")]
        from .provider_lifecycle import status_summary
        for task in tasks:
            task["provider_bindings"] = status_summary(store, task["id"])
        return {"project_id": store.project_id, "state_store": str(store.path), "tasks": tasks, "activation": active,
                "billing": "subscription first; API allowance 0", "automatic_resume": "manual only"}
    if name in {"activate", "deactivate"}:
        require(args.scope == "repository" or args.scope_id, "ACTIVATION_SCOPE", "Task/chat activation needs its explicit scope ID")
        from .activation import activate, deactivate
        return (activate if name == "activate" else deactivate)(store, args.scope, args.scope_id or "repository")
    if name in {"start", "steer"}:
        criteria = [{"id": "AC-" + str(index + 1).zfill(2), "statement": text} for index, text in enumerate(args.criterion)]
        if name == "steer":
            return runtime.steering(args.task, args.objective, criteria)
        input_selection = None
        if args.input_selection_file is not None:
            from .contracts import validate
            input_selection = validate(read_json(args.input_selection_file), "input-selection/v1")
        return runtime.start(args.objective, criteria, max_operations=args.max_operations, max_seconds=args.max_seconds,
                             paths=args.path, size=args.size, risk=args.risk, request_type=args.request_type,
                             chat_id=args.chat_id, activation_id=args.activation_id,
                             input_selection=input_selection,
                             input_selection_source=args.input_selection_source)
    if name == "expand-inputs":
        return runtime.expand_inputs(args.task, read_json(args.file), source=args.source)
    if name == "plan":
        return runtime.submit_plan(read_json(args.file))
    if name == "authorize":
        return runtime.authorize(args.task, args.plan_hash, source=args.source, execution_mode=args.execution_mode)
    if name == "renew":
        from .allowances import renew
        return renew(store, args.task, args.plan_hash, source=args.source, additional_operations=args.additional_operations, max_seconds=args.max_seconds)
    if name in {"operation", "check"}:
        from .tools import Gateway
        if name == "check":
            return Gateway(store, args.task).perform(args.key, "test_executor", "verification", "tests.run", {"check_id": args.check_id})
        return Gateway(store, args.task).perform(args.key, args.role, args.item, args.tool, read_json(args.arguments_file))
    if name == "complete-item":
        return runtime.complete_item(args.task, args.item)
    if name == "accept":
        from .acceptance import accept
        return accept(store, args.task, review=read_json(args.review_file) if args.review_file else None, alignment=read_json(args.alignment_file))
    if name == "checkpoint":
        from .continuation import checkpoint
        return checkpoint(store, args.task, args.next_action)
    if name == "resume":
        from .continuation import resume
        return resume(store, args.task, args.checkpoint, refresh_auth=args.refresh_auth)
    if name == "cancel":
        return runtime.cancel(args.task)
    if name == "answer":
        return runtime.record_answer(args.task, read_json(args.file))
    if name == "reconcile":
        from .recovery import reconcile_patch
        return reconcile_patch(store, args.task, args.operation_key)
    if name in {"history", "context"}:
        from .context import fresh_context
        return fresh_context(store,task_id=args.task,query=args.query,relevant_paths=args.path,use_cache=not args.no_parser_cache)
    if name == "budget":
        from .budgeting import assess
        return assess(store,args.task)
    if name == "ready":
        from .orchestration import ready_work
        return ready_work(store, args.task)
    if name == "packet":
        from .orchestration import build_packet
        return build_packet(store, args.task, args.item, read_json(args.routes_file))
    if name == "orchestrate":
        from .orchestration import run_serial
        from .dispatch import codex_provider
        configs = read_json(args.provider_configs)
        def factory(route):
            require(route["id"] in configs, "PROVIDER_CONFIG", "Selected route lacks explicit provider configuration")
            provider = codex_provider(configs[route["id"]])
            require(provider.model == route["model"], "MODEL_MISMATCH", "Selected route and provider configuration differ")
            return provider
        return run_serial(store, args.task, read_json(args.routes_file), provider_factory=factory,
                          operation_key=args.operation_key, max_items=args.max_items, max_turns=args.max_turns,
                          max_attempts=args.max_attempts, alignment=read_json(args.alignment_file) if args.alignment_file else None)

    if name in {"dispatch", "worker"}:
        from .dispatch import codex_provider, invoke_role
        provider = codex_provider(read_json(args.provider_config))
        if name == "worker":
            from .execution import run_worker
            packet = read_json(args.packet_file)
            require(packet["task_id"] == args.task, "PACKET_STALE", "CLI task differs from worker packet")
            return run_worker(store, packet, read_json(args.routes_file), provider=provider, route_id=args.route_id, operation_key=args.operation_key, max_turns=args.max_turns)
        return invoke_role(store, args.task, args.role, read_json(args.packet_file), read_json(args.routes_file),
                           provider=provider, route_id=args.route_id, operation_key=args.operation_key)
    raise Mark2Error("COMMAND_UNKNOWN", "Unknown command")


def main(argv=None):
    args = parser().parse_args(argv)
    try:
        result = execute(args)
        print(json.dumps(result, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False))
        return 0
    except Mark2Error as error:
        payload = {"status": "BLOCKED", "error": error.as_dict()}
        if getattr(error,'rejected_result',False):
            payload['provider_outcome']={'status':'REJECTED_RESULT','operation_refunded':False,'automatic_retry':False}
        if getattr(error,'evidence_persistence_error',None):payload['error']['evidence_persistence_error']=error.evidence_persistence_error
        if getattr(error,'completion_proof_error',None):payload['error']['completion_proof_error']=error.completion_proof_error
        if hasattr(error, "continuation"):
            payload["continuation"] = error.continuation
        if hasattr(error, "checkpoint_error"):
            payload["checkpoint_error"] = error.checkpoint_error
        print(json.dumps(payload, ensure_ascii=False))
        return 3
    except ProviderError as error:
        payload = {"status": "BLOCKED", "error": {"code": "PROVIDER_UNAVAILABLE", "category": error.category, "remote_acceptance": error.remote_acceptance, "retryable": False,
                    "required_action": "Inspect provider-evidence; reconcile only sufficient exact terminal evidence, otherwise preserve unknown exposure", "evidence_refs": [error.journal_ref] if getattr(error, "journal_ref", None) else [],
                    "evidence_persistence_error": getattr(error, "evidence_persistence_error", None)}}
        if hasattr(error, "continuation"):
            payload["continuation"] = error.continuation
        if hasattr(error, "checkpoint_error"):
            payload["checkpoint_error"] = error.checkpoint_error
        print(json.dumps(payload, ensure_ascii=False))
        return 3
    except (OSError, ValueError, KeyError, TypeError, RecursionError, sqlite3.Error) as error:
        print(json.dumps({"status": "BLOCKED", "error": {"code": "INPUT_OR_STATE_ERROR", "message": type(error).__name__, "retryable": False,
                                                     "required_action": "Inspect input/state without replaying uncertain operations", "evidence_refs": []}}))
        return 3
