from __future__ import annotations
import json, logging, math, re, subprocess, threading, time, uuid
from types import MappingProxyType
from typing import Any
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from agent_core.contracts import ContractDenied
from agent_core.lifecycle import RunLock, ReconciliationRequired
from agent_core.registry_snapshot import compile_repository
from agent_core.runtime_authority import RuntimeAuthority, repository_root, runtime_snapshot
from . import acceptance as acceptance_gate
from . import context as ctx
from .execution_evidence import command_spec, repository_inventory, changed_paths, inventory_hash, GATE_VERSION
from .artifacts import ArtifactStore
from .budget import BudgetManager, BudgetExceeded, DailyCapExceeded
from .escalation import authorize_frontier, compress_decision_brief
from .evolution import EvolutionManager
from .jobs import JobManager
from .models import Invocation, Phase, RunStatus
from .policy import PolicyGateway, ApprovalRequired
from .router import size_request, phases_for, workflow_key
from .schemas import SchemaError, SchemaRegistry
from .secrets import SecretStore
from .skills import SkillLibrary
from .tool_broker import ToolBroker, ToolDenied, redact
from .tool_schemas import schemas_for
from .util import load_json, sha256_text, canonical_json
from .web import WebClient, NetworkDenied
from .workflow import CONTROL_PHASES, PHASE_ROLE, WORKFLOW_VERSION, role_for

RESEARCH_ANGLES = ["implementation sites", "callers and dependents", "existing tests",
                   "documentation and configuration", "failure modes and edge cases", "adjacent modules"]
BRAINSTORM_ANGLES = ["failure-first alternative", "constraint inversion", "simpler conventional substitute"]
REPAIR_TARGET = {"PLAN_REVIEW": "PLAN", "TEST_EXECUTE": "IMPLEMENT", "CODE_REVIEW": "IMPLEMENT", "ALIGNMENT": "PLAN"}
_REPO_MAP_MAX_ENTRIES = 80
logger = logging.getLogger("daily_coder")


class Orchestrator:
    def __init__(self, root, state, provider, *, live=False, secrets=None, approvals_required=None,resource_limits=None,context_variant="baseline",reference_documents=(), disabled_tools=None, model_override=None, strict_criteria=False):
        self.root = Path(root)
        self.registry_snapshot = runtime_snapshot()
        self.state = state
        self.provider = provider
        self.live = bool(live)
        self.strict_criteria = bool(strict_criteria)
        limits=dict(resource_limits or {})
        if limits.get("deadline","absent") is None: limits.pop("deadline")
        for key,value in limits.items():
            if key not in {"tokens","usd","deadline"} or isinstance(value,bool) or not isinstance(value,(int,float)) or not math.isfinite(value) or value<0:
                raise ValueError("invalid supervised resource limit")
            if key=="tokens" and int(value)!=value: raise ValueError("token limit must be an integer")
        self.resource_limits=MappingProxyType(limits)
        from agent_core.context_runtime import context_pin
        self.context_variant=context_variant
        self.reference_documents=tuple(reference_documents)
        if self.reference_documents and context_variant!="bounded-context-v1":
            raise ValueError("supplied documents require evaluation context")
        self._reference_cache={}
        self._reference_lock=threading.Lock()
        self.context_policy=context_pin(context_variant)
        self.config = load_json(self.root / 'config/default.json')
        self.config["context_policy"]=self.context_policy
        self.config["reference_documents"]=self.reference_documents
        self.budgets = load_json(self.root / 'config/budgets.json')
        self.models = load_json(self.root / 'config/models.json')
        self.tools_config = load_json(self.root / 'config/tools.json')
        if disabled_tools:
            allowlists = self.tools_config.get("role_allowlists", {})
            if isinstance(disabled_tools, dict):
                for r_name, blocked in disabled_tools.items():
                    blocked_set = set(blocked)
                    if r_name in allowlists:
                        allowlists[r_name] = [t for t in allowlists[r_name] if t not in blocked_set]
            else:
                blocked_set = set(disabled_tools)
                for r_name in list(allowlists):
                    allowlists[r_name] = [t for t in allowlists[r_name] if t not in blocked_set]
        self.model_override = model_override
        self.policies = load_json(self.root / 'config/policies.json')
        self.pricing = self._optional('config/pricing.json', {})
        self.schema = SchemaRegistry(self.root / 'schemas')
        self.runtime_dir = self.root / self.config["runtime_dir"]
        self.artifacts = ArtifactStore(self.runtime_dir / "artifacts", state)
        self.secrets = secrets or SecretStore(self.runtime_dir / "secrets.json")
        self.budget = BudgetManager(self.budgets, state, pricing=self.pricing,
                                    subscription_models=getattr(provider,"subscription_models",()),
                                    limits={**self.config.get("limits", {}),
                                            **({"deadline":self.resource_limits["deadline"]} if "deadline" in self.resource_limits else {}),
                                            **({"max_tokens_per_run":self.resource_limits["tokens"]} if "tokens" in self.resource_limits else {}),
                                            **({"max_spend_usd_per_run":self.resource_limits["usd"]} if "usd" in self.resource_limits else {})})
        self.jobs = JobManager(state, self.runtime_dir / "jobs")
        self.skills = SkillLibrary(self.root / "skills")
        self.evolution = EvolutionManager(self.root, state, self.runtime_dir / "evolution")
        self._role_cache: dict[str, tuple[dict, str, dict]] = {}
        self.approvals_required = self.config.get("human_approval", {}).get("plan_before_writes", True) \
            if approvals_required is None else approvals_required
        # Live writes always require a plan approval; callers cannot weaken this invariant.
        if self.live:
            self.approvals_required = True
        self._run_locks: dict[str, threading.RLock] = {}
        self._locks_guard = threading.Lock()

    def _optional(self, rel, default):
        path = self.root / rel
        return load_json(path) if path.exists() else default

    # --- lifecycle ----------------------------------------------------
    def create(self, request, repo, *, run_id=None, held_out_paths=()):
        run_id=str(uuid.UUID(run_id)) if run_id is not None else str(uuid.uuid4())
        with RunLock(self.state.path.parent/"run-locks",str(self.state.path.resolve())+":create:"+run_id):
            return self._create(request,repo,run_id,held_out_paths=held_out_paths)

    def _create(self,request,repo,run_id, *, held_out_paths=()):
        self.budget.check_daily()
        repo_path = Path(repo).resolve()
        config_hash = self._execution_hash()
        try:
            existing=self.state.get(run_id)
        except KeyError:
            existing=None
        if existing:
            if (existing["request"] != request or existing["repo"] != str(repo_path)
                or existing["config_hash"] != config_hash or existing["prompt_hash"] != self._prompt_hash()
                or existing.get("registry_hash") != self.registry_snapshot.snapshot_id):
                raise ContractDenied("native creation identity changed or incomplete; reconcile before reuse")
            return run_id
        revision, dirty = _git_state(repo_path)
        self.state.create(run_id, request, str(repo_path), config_hash, f"{run_id}:create",
                          revision=revision, tree_fingerprint=dirty, prompt_hash=self._prompt_hash(),
                          workflow_version=WORKFLOW_VERSION, live=self.live)
        authority = RuntimeAuthority("dc",repo_path,snapshot=self.registry_snapshot)
        pin = authority.pin(self.runtime_dir / "registry")
        self.state.set_field(run_id,"registry_hash",pin)
        if self.live:
            try:
                files = repository_inventory(repo_path)
                inventory = {"available": True, "files": files, "inventory_hash": inventory_hash(files)}
            except (OSError, subprocess.CalledProcessError):
                inventory = {"available": False, "reason": "cannot inventory repository; acceptance will remain blocked"}
            self.artifacts.put(run_id, "baseline_inventory", "runtime", inventory)
        self.artifacts.put(
            run_id,
            "acceptance_policy",
            "runtime",
            {"gate_version": GATE_VERSION, "strict_criterion_binding": bool(self.strict_criteria)},
        )
        resolved_held_out = list(held_out_paths) if held_out_paths else list(self.config.get("held_out_paths") or ())
        self.artifacts.put(run_id, "mission_contract", "runtime", {"held_out_paths": resolved_held_out})
        self.checkpoint(run_id,"created")
        return run_id

    def checkpoint(self,run_id,reason="boundary"):
        row=self.state.get(run_id)
        return self.artifacts.put(run_id,"checkpoint","orchestrator",{
            "phase":row["phase"],"status":row["status"],"config_hash":row["config_hash"],
            "registry_hash":row.get("registry_hash"),"plan_hash":row.get("plan_hash"),
            "reason":reason,"pending_tools":len(self.state.pending_tool_operations(run_id)),
            "reserved_calls":self.state.active_budget_reservations(run_id)["calls"],
            "settled_unreceipted_calls":self.state.unreceipted_settlements(run_id)["calls"]})

    def reconcile_tools(self,run_id):
        with RunLock(self.state.path.parent / "run-locks",str(self.state.path.resolve())+":"+run_id):
            row=self.state.get(run_id)
            if (row["config_hash"]!=self._execution_hash() or row.get("prompt_hash")!=self._prompt_hash()
                    or row.get("registry_hash")!=runtime_snapshot().snapshot_id or row.get("workflow_version")!=WORKFLOW_VERSION):
                raise ContractDenied("execution configuration changed")
            authority=RuntimeAuthority("dc",row["repo"],snapshot=self.registry_snapshot)
            broker=ToolBroker(row["repo"],self.tools_config,self.policies,authority=authority)
            gateway=PolicyGateway(broker,self.state,self.policies,True,deadline=self.resource_limits.get("deadline"))
            resolved=gateway.reconcile(run_id)
            if resolved and not self.state.active_budget_reservations(run_id)["calls"] and row["status"]=="RECONCILIATION_REQUIRED":
                self.state.set_status(run_id,"ACTIVE")
            self.checkpoint(run_id,"tool_reconciliation")
            return self.state.get(run_id)

    def request_cancel(self,run_id):
        row=self.state.request_cancel(run_id)
        self.checkpoint(run_id,"cancel_requested")
        return row

    def _cancel_boundary(self,run_id):
        if self.state.get(run_id)["status"] != RunStatus.CANCEL_REQUESTED.value: return False
        for job in self.state.jobs(run_id,active_only=True): self.jobs.cancel(job["job_id"])
        self.state.acknowledge_cancel(run_id)
        self.checkpoint(run_id,"cancel_acknowledgment")
        return True

    def _deadline_cancel(self,run_id):
        deadline=self.resource_limits.get("deadline")
        if deadline is not None and time.time()>=deadline: self.state.request_cancel(run_id)

    def _dispatch_boundary(self,run_id):
        self._deadline_cancel(run_id)
        if self._cancel_boundary(run_id):
            raise ReconciliationRequired("cancellation requested; dispatch stopped")
        if self.state.get(run_id)["status"] in {RunStatus.RECONCILIATION_REQUIRED.value,RunStatus.CANCELLED.value}:
            raise ReconciliationRequired("run dispatch blocked pending reconciliation")

    def start(self, request, repo):
        run_id = self.create(request, repo)
        return self.run(run_id)

    def _execution_hash(self):
        # Record execution conditions, including pricing and permission mode.
        # Provider consolidation will add reviewed provider-specific snapshots;
        # class identity already prevents changing provider families on resume.
        return sha256_text(canonical_json({
            "role_and_schema_hashes": {str(path.relative_to(self.root)):sha256_text(path.read_text(encoding="utf-8")) for directory in ("agents","schemas") for path in sorted((self.root/directory).rglob("*.json"))},
            "default": self.config, "budgets": self.budgets, "models": self.models,
            "tools": self.tools_config, "policies": self.policies, "pricing": self.pricing,
            "live": self.live, "approvals_required": self.approvals_required,"resource_limits":dict(self.resource_limits),"effective_budget_limits":dict(self.budget.limits),
            "provider": type(self.provider).__module__ + "." + type(self.provider).__qualname__,
            "provider_options": {key:getattr(self.provider,key) for key in
                                 ("name","base_url","default_model","timeout","command","endpoint",
                                  "supports_json_response_format","version") if hasattr(self.provider,key)},
        }))

    def _prompt_hash(self):
        parts = []
        for path in sorted((self.root / "agents").glob("*/prompt.md")):
            parts.append(path.name + sha256_text(path.read_text(encoding="utf-8")))
        return sha256_text("".join(parts))

    def run(self, run_id, _depth=0):
        with self._locks_guard:
            lock = self._run_locks.setdefault(run_id, threading.RLock())
        with lock, RunLock(self.state.path.parent / "run-locks", str(self.state.path.resolve()) + ":" + run_id):
            try:
                return self._run_locked(run_id, _depth)
            finally:
                self._cancel_boundary(run_id)
                self.checkpoint(run_id,"execution_boundary")

    def _run_locked(self, run_id, _depth=0):
        row = self.state.get(run_id)
        if row["status"] in (RunStatus.COMPLETE.value, RunStatus.FAILED.value,
                             RunStatus.CANCELLED.value, RunStatus.SIMULATED.value):
            return row
        if (row.get("config_hash") != self._execution_hash()
                or row.get("prompt_hash") != self._prompt_hash()
                or row.get("workflow_version") != WORKFLOW_VERSION):
            raise ContractDenied("execution configuration changed or legacy run is unpinned; start a new run")
        self._deadline_cancel(run_id)
        if self._cancel_boundary(run_id): return self.state.get(run_id)
        if self.state.unreceipted_settlements(run_id)["calls"]:
            self.state.set_status(run_id,RunStatus.RECONCILIATION_REQUIRED)
            return self.state.get(run_id)
        stored=self.artifacts.load_all(run_id)
        for receipt in self.state.invocations(run_id,limit=100000):
            if receipt["status"]!="ok": continue
            cycle_key=f":c{row.get('repair_cycles',0)}"
            if not (receipt["idem_key"].endswith(cycle_key) or cycle_key+":" in receipt["idem_key"]): continue
            phase=receipt["phase"]; role=receipt["role"]
            if phase not in PHASE_ROLE and phase!="SIZE" and role not in {"frontier_advisor","skill_curator"}: continue
            kind="sizing" if role=="sizer" else phase.lower()
            if role=="alignment_checker" and phase!="ALIGNMENT": kind="alignment_"+phase.lower()
            if role=="researcher": kind="research"
            if role=="failure_diagnostician": kind="diagnosis"
            if role=="frontier_advisor": kind="frontier_advice"
            if role=="skill_curator": kind="skill_candidate"
            if kind not in stored and self.state.provider_turn(receipt["idem_key"]) is None:
                self.state.set_status(run_id,RunStatus.RECONCILIATION_REQUIRED)
                return self.state.get(run_id)
        if self.state.pending_tool_operations(run_id):
            self.state.set_status(run_id,RunStatus.RECONCILIATION_REQUIRED)
            return self.state.get(run_id)
        if self.state.active_budget_reservations(run_id)["calls"]:
            self.state.set_status(run_id, RunStatus.RECONCILIATION_REQUIRED)
            return self.state.get(run_id)
        if row["status"] == RunStatus.RECONCILIATION_REQUIRED.value:
            return row
        current = runtime_snapshot()
        if row.get("registry_hash") != self.registry_snapshot.snapshot_id or current.snapshot_id != self.registry_snapshot.snapshot_id:
            raise ContractDenied("registry changed or legacy run is unpinned; start a new run")
        repo = Path(row["repo"])
        authority = RuntimeAuthority("dc",repo,snapshot=self.registry_snapshot,task_layers=self.config.get("task_grants"))
        contract = self.artifacts.load(run_id, "mission_contract") or {}
        held_out = tuple(contract.get("held_out_paths") or self.config.get("held_out_paths") or ())
        broker = ToolBroker(repo, self.tools_config, self.policies, authority=authority, held_out_paths=held_out)
        self._register_network(broker)
        gateway = PolicyGateway(broker, self.state, self.policies, self.approvals_required and self.live, deadline=self.resource_limits.get("deadline"), held_out_paths=held_out)

        if row["phase"] == Phase.NEW.value:
            self.state.transition(run_id, Phase.INTAKE.value, {"request_hash": sha256_text(row["request"])}, f"{run_id}:INTAKE")
            row = self.state.get(run_id)
        if row["phase"] == Phase.INTAKE.value:
            try:
                sizing = self._size(run_id, row["request"])
            except ReconciliationRequired:
                return self.state.get(run_id)
            self.artifacts.put(run_id, "sizing", "sizer", sizing)
            self.state.set_profile(run_id, sizing["profile"])
            self.state.transition(run_id, Phase.SIZE.value, sizing, f"{run_id}:SIZE")
            row = self.state.get(run_id)

        profile = row["profile"] or "M"
        self.budget.activate_rate_limiter(profile)
        sizing = self.artifacts.load_all(run_id).get("sizing") or {}
        phases = phases_for(sizing.get("workflow") or profile)
        packet = self._rebuild_packet(run_id, row, profile)

        if self.live and profile in {"S", "XS"}:
            observation = self.artifacts.load_verified(run_id, "planning_observation")
            if observation:
                gateway.before_first_write = lambda: self._check_observation(run_id, broker, observation)

        if self._exact_unit(run_id, packet):
            phases = phases_for("S_TRIVIAL")

        # A run waiting on a human or a job resumes only when the wait is satisfied.
        if row["status"] == RunStatus.WAITING_HUMAN.value:
            if not row.get("plan_hash"):
                return self._halt(run_id, "approval_state", {"detail": "waiting run has no pinned plan hash"})
            if self.state.approval_state(run_id, "plan", row["plan_hash"]) != "approved":
                return self.state.get(run_id)
            if getattr(gateway, "before_first_write", None):
                try:
                    gateway.before_first_write()
                except ToolDenied as exc:
                    return self._halt(run_id, "repository_changed", {"detail": str(exc)})
            cycles = row.get("repair_cycles", 0)
            self.state.transition_status(run_id, Phase.READY_TO_BUILD.value, RunStatus.ACTIVE,
                                         {"plan_hash": row["plan_hash"], "approval": "approved"},
                                         f"{run_id}:APPROVED:{row['plan_hash']}:c{cycles}")
            row = self.state.get(run_id)
        if row["status"] == RunStatus.WAITING_JOB.value:
            evidence = self._collect_job(run_id)
            if evidence is None:
                return self.state.get(run_id)
            packet["job_evidence"] = evidence
            self.artifacts.put(run_id, "job_evidence", "orchestrator", evidence)
            self.state.set_status(run_id, RunStatus.ACTIVE)

        current = self.state.get(run_id)["phase"]
        start = phases.index(current) + 1 if current in phases else 0

        for phase in phases[start:]:
            if phase in {"INTAKE", "SIZE"}:
                continue
            try:
                self._dispatch_boundary(run_id)
                self.checkpoint(run_id,"before_"+phase)
                outcome = self._run_phase(run_id, phase, profile, packet, gateway, broker)
            except ReconciliationRequired:
                self.state.set_status(run_id, RunStatus.RECONCILIATION_REQUIRED)
                return self.state.get(run_id)
            except (BudgetExceeded, DailyCapExceeded) as exc:
                return self._halt(run_id, "budget", {"detail": str(exc)})
            except ApprovalRequired as exc:
                self._await_human(run_id, exc.subject_hash)
                return self.state.get(run_id)
            except ToolDenied as exc:
                return self._halt(run_id, "permission", {"phase": phase, "detail": str(exc)})
            except Exception as exc:
                return self._repair(run_id, phase, f"{type(exc).__name__}: {exc}", packet, _depth)
            if outcome == "wait_human":
                return self.state.get(run_id)
            if outcome == "wait_job":
                return self.state.get(run_id)
            if isinstance(outcome, tuple) and outcome[0] == "invalid_plan_command":
                return self._repair(run_id, phase, outcome[1], packet, _depth, command_preflight=True)
            if isinstance(outcome, tuple) and outcome[0] == "repair":
                return self._repair(run_id, phase, outcome[1], packet, _depth)
            if outcome == "stop":
                return self.state.get(run_id)
        return self.state.get(run_id)

    # --- phases -------------------------------------------------------
    def _run_phase(self, run_id, phase, profile, packet, gateway, broker):
        if phase == "READY_TO_BUILD":
            return self._ready_to_build(run_id, packet)
        if phase == "ACCEPTANCE":
            return self._acceptance(run_id, packet)
        if phase == "COMPLETE":
            self._post_run_evolution(run_id, profile, packet, gateway)
            self.state.transition(run_id, phase, {"completed": True}, f"{run_id}:{phase}")
            self.state.set_status(run_id, RunStatus.COMPLETE if self.live else RunStatus.SIMULATED)
            return "done"

        role = role_for(phase)
        if phase == "TEST_EXECUTE":
            pending = self._maybe_start_job(run_id, packet, broker)
            if pending == "wait_job":
                return "wait_job"

        exact = self._exact_unit(run_id, packet) if phase in {"IMPLEMENT", "TEST_EXECUTE"} else None
        if exact:
            broker.authority.dispatch(role, "ide:daily-coder")
            if phase == "IMPLEMENT":
                from .handoff import preflight_receipts
                plan = packet["plan"]
                preflight_receipts(plan, self.state, gateway, run_id, role)
                receipt = gateway.execute(run_id, role, phase, "filesystem.write",
                    {"path":exact["file"], "content":exact["content"]}, plan["file_allowlist"],
                    packet["plan_hash"], operation_id=f"{run_id}:exact-create:{packet['plan_hash']}")
                value = {"changed_files":[receipt["path"]], "commands":[], "blocked":False,
                         "observations":["Created approved content, SHA-256 " + receipt["sha256"]]}
            else:
                observed = packet["job_evidence"]["commands"]
                passed = bool(observed) and all(
                    r.get("returncode") == 0 and not r.get("timeout") and not r.get("cancelled") for r in observed)
                value = {"commands":[{"argv": r["argv"], "returncode": r.get("returncode")} for r in observed],
                         "evidence":["Isolated execution of approved commands after write"],
                         "limitations":[], "verdict":"pass" if passed else "fail"}
            self.artifacts.put(run_id, phase.lower(), "runtime", value)
            packet[phase.lower()] = value
            if phase == "TEST_EXECUTE":
                self._update_packet_metrics_test_outcome(run_id, value)
            gate = self._gate(run_id, phase, role, value, packet)
            if gate is not None:
                return gate
        elif role == "researcher":
            value = self._research(run_id, profile, packet, gateway)
            self.artifacts.put(run_id, "research", "researcher", value)
            packet["research"] = value
            packet["research_digest"] = ctx.research_digest(value["cards"])
        elif role == "brainstormer":
            value = self._brainstorm(run_id, profile, packet, gateway)
            producer="runtime" if self.reference_documents and not value.get("options") else role
            self.artifacts.put(run_id, phase.lower(), producer, value)
            packet[phase.lower()] = value
        elif role == "implementer":
            value = self._implement_chunks(run_id, profile, packet, gateway, broker)
            self.artifacts.put(run_id, phase.lower(), role, value)
            packet[phase.lower()] = value
            gate = self._gate(run_id, phase, role, value, packet, broker)
            if gate is not None:
                return gate
        else:
            extra = self._role_extra(run_id, role, packet, broker)
            value = self._invoke(run_id, role, phase, packet, 0, profile, gateway, extra)
            self.artifacts.put(run_id, phase.lower(), role, value)
            packet[phase.lower()] = value
            if phase == "TEST_EXECUTE":
                self._update_packet_metrics_test_outcome(run_id, value)
            gate = self._gate(run_id, phase, role, value, packet, broker)
            if gate is not None:
                return gate

        cycles = self.state.get(run_id).get("repair_cycles", 0)
        self.state.transition(run_id, phase, {"artifact_kind": phase.lower()}, f"{run_id}:{phase}:c{cycles}")
        boundary = self._boundary_alignment(run_id, phase, profile, packet, gateway)
        if boundary is not None:
            return boundary
        return "ok"

    def _post_run_evolution(self, run_id, profile, packet, gateway):
        """Periodically propose one bounded candidate; never promote it."""
        cfg = self.config.get("evolution", {})
        if not self.live or not cfg.get("enabled", False):
            return
        every = max(1, int(cfg.get("curate_every_verified_runs", 5)))
        completed = sum(1 for r in self.state.list_runs(10000) if r.get("status") == RunStatus.COMPLETE.value)
        if (completed + 1) % every:
            return
        if any(c["state"] in ("proposed", "eligible", "promoting") for c in self.state.candidates()):
            return
        summary = {"run_id": run_id, "request": packet.get("ORIGINAL_REQUEST"),
                   "acceptance": packet.get("acceptance"), "diagnosis": packet.get("diagnosis"),
                   "repairs": self.state.get(run_id).get("repair_cycles", 0)}
        candidate = self._invoke(run_id, "skill_curator", "COMPLETE", {"run_summary": summary}, 0, profile, gateway)
        self.artifacts.put(run_id, "skill_candidate", "skill_curator", candidate)
        if candidate.get("verdict") != "candidate":
            return
        required = ("kind", "target", "proposed_text")
        if not all(candidate.get(k) for k in required):
            return
        self.evolution.propose(candidate["kind"], candidate["target"], candidate["proposed_text"],
                               candidate["reason"], candidate.get("provenance") or [run_id])

    def _is_strict_criteria(self, run_id):
        policy = self.artifacts.load(run_id, "acceptance_policy") or {}
        if "strict_criterion_binding" in policy:
            return bool(policy["strict_criterion_binding"])
        return bool(self.strict_criteria)

    def _gate(self, run_id, phase, role, value, packet, broker=None):
        if role == "planner":
            mode = str(packet.get("task_mode") or self.config.get("task_mode", "coding")).strip().lower()
            gate_unresolved = self.config.get("acceptance", {}).get("gate_unresolved_questions", True)
            if gate_unresolved and mode != "research" and value.get("unresolved_questions"):
                return ("repair", "plan contains unresolved design decisions")
            if self.live:
                issue=self._worker_plan_issue(value,self.state.get(run_id)["repo"], broker.isolated_runner if broker else None)
                if issue:return ("invalid_plan_command",issue)
            if self._is_strict_criteria(run_id) and mode != "research":
                decide = packet.get("decide") or self.artifacts.load(run_id, "decide") or {}
                criteria_items, c_errors = acceptance_gate.criterion_entries(decide)
                if c_errors:
                    return ("repair", c_errors)
                ok_b, _has_b, b_errors = acceptance_gate.validate_plan_bindings(value, criteria_items)
                if not ok_b:
                    return ("repair", "; ".join(b_errors))
                bound_ids = {
                    cid
                    for entry in (value.get("verification_commands") or [])
                    if isinstance(entry, dict) and isinstance(entry.get("criteria"), list)
                    for cid in entry["criteria"]
                }
                missing_ids = [c["id"] for c in criteria_items if c["id"] not in bound_ids]
                if missing_ids:
                    return ("repair", f"strict criterion binding requires linked checks for: {', '.join(missing_ids)}")
            packet["file_allowlist"] = value.get("file_allowlist", [])
        if role == "plan_reviewer" and value.get("verdict") != "pass":
            return ("repair", f"plan review verdict: {value.get('verdict')}")
        if role == "plan_reviewer" and broker and self.live and self.artifacts.load_verified(run_id, "planning_observation"):
            from .repository_observation import plan_targets
            plan = packet["plan"]
            self.artifacts.put(run_id, "planning_targets", "runtime", {
                "plan_hash": sha256_text(canonical_json(plan)), "targets": plan_targets(broker, plan)})
        if role == "test_executor" and value.get("verdict") != "pass":
            return ("repair", "tests did not pass")
        if role == "code_reviewer" and value.get("verdict") != "pass":
            return ("repair", "code review blocked acceptance")
        if role == "alignment_checker" and value.get("verdict") != "pass":
            return ("repair", "alignment check failed")
        return None

    @staticmethod
    def _worker_plan_issue(plan,repo,runner=None):
        """Reject commands the isolated snapshot cannot execute before review."""
        for index, entry in enumerate(plan.get("verification_commands") or [], 1):
            command=command_spec(entry).get("argv")
            if not isinstance(command,list) or not command or any(not isinstance(arg,str) for arg in command):
                return "verification commands must be nonempty argv arrays"
            for expected in command_spec(entry).get("files",[]):
                path=Path(expected["path"])
                if ".." in path.parts or (path.is_absolute() and not path.is_relative_to(Path(repo))):
                    return "verification file expectation escapes repository; use repository-relative paths"
            if command[0]=="git":
                return "isolated worker omits .git; use repository.status or repository.diff tools, not git verification commands"
            if any(str(repo) in arg for arg in command):
                return "verification command uses the host repository path; use relative paths under the isolated /workspace mount"
            from .verification_preflight import python_syntax_issue
            issue = python_syntax_issue(command, runner)
            if issue:
                return f"verification command {index} ({command[0]}): {issue}"
        return None

    def _ready_to_build(self, run_id, packet):
        """Writes begin only after a human approves the reviewed plan."""
        plan = packet.get("plan") or {}
        plan_hash = sha256_text(canonical_json(plan))
        packet["plan_hash"] = plan_hash
        decide = packet.get("decide") or self.artifacts.load(run_id, "decide") or {}
        if decide:
            criteria, _ = acceptance_gate.criterion_entries(decide)
            self.artifacts.put(
                run_id,
                "approved_decision",
                "runtime",
                {
                    "plan_hash": plan_hash,
                    "decide_hash": sha256_text(canonical_json(decide)),
                    "criteria": criteria,
                },
            )
        approval = self.state.prepare_plan_approval(run_id, plan_hash, note="approve plan before repository writes")
        state = approval["state"]
        if state != "approved":
            if not self.live or not self.approvals_required:
                self.state.decide_approval(run_id, "plan", plan_hash, "approved",
                                           "auto:simulated" if not self.live else "auto:policy")
            else:
                self._await_human(run_id, plan_hash)
                return "wait_human"
        cycles = self.state.get(run_id).get("repair_cycles", 0)
        self.state.transition(run_id, "READY_TO_BUILD", {"plan_hash": plan_hash}, f"{run_id}:READY_TO_BUILD:c{cycles}")
        return "ok"

    def _acceptance(self, run_id, packet):
        row = self.state.get(run_id)
        if not row.get("plan_hash"):
            self._halt(run_id, "acceptance", {"failures": ["no pinned plan hash"]})
            return "stop"
        approvals_ok = self.state.approval_state(run_id, "plan", row["plan_hash"]) == "approved"
        operations = self.state.completed_tool_operations(run_id)
        writes = [operation for operation in operations if operation["tool"] in {"filesystem.write", "patch.apply"}]
        write_epoch = sha256_text(canonical_json([op["operation_id"] for op in writes]))
        raw_commands = (packet.get("plan") or {}).get("verification_commands")
        plan_commands = raw_commands if isinstance(raw_commands, list) else []
        expected_operation_ids = [
            f"{run_id}:verify:{row['plan_hash']}:{write_epoch}:{idx}"
            for idx in range(len(plan_commands))
        ]
        op_prefix = f"{run_id}:verify:{row['plan_hash']}:{write_epoch}:"
        verification_results = []
        for operation in operations:
            if operation["role"] == "test_executor" and operation["phase"] == "TEST_EXECUTE" and operation["tool"] == "tests.run":
                value = json.loads(operation["result"])
                entry = {
                    **value,
                    "decision": "allow",
                    "run_id": operation["run_id"],
                    "plan_hash": operation["plan_hash"],
                    "operation_id": operation["operation_id"],
                    "created": operation["created"],
                    "arguments": json.loads(operation["arguments"]),
                }
                op_id = operation.get("operation_id") or ""
                if op_id.startswith(op_prefix):
                    suffix = op_id[len(op_prefix):]
                    if suffix.isascii() and suffix.isdigit():
                        entry["command_index"] = int(suffix)
                verification_results.append(entry)
        baseline = self.artifacts.load(run_id, "baseline_inventory") or {}
        acceptance_policy = self.artifacts.load(run_id, "acceptance_policy") or {}
        approved_decision = self.artifacts.load(run_id, "approved_decision") or {}
        baseline_files = baseline.get("files") if isinstance(baseline.get("files"), dict) else None
        evidence = {
            "baseline_available": baseline.get("available", False),
            "baseline_inventory_hash": baseline.get("inventory_hash")
            or (inventory_hash(baseline_files) if baseline.get("available") and baseline_files is not None else None),
            "writes": writes,
            "approval_decided": (self.state.approval_record(run_id, "plan", row["plan_hash"]) or {}).get("decided", 0),
            "strict_criterion_binding": bool(acceptance_policy.get("strict_criterion_binding", False)),
            "expected_operation_ids": expected_operation_ids,
        }
        if approved_decision:
            evidence["approved_decision_plan_hash"] = approved_decision.get("plan_hash")
            if approved_decision.get("plan_hash") == row["plan_hash"]:
                evidence["pinned_decide_hash"] = approved_decision.get("decide_hash")
                evidence["pinned_criteria"] = approved_decision.get("criteria")
            else:
                evidence["approved_decision_plan_mismatch"] = True
        if self.live:
            authority = RuntimeAuthority("dc", row["repo"], snapshot=self.registry_snapshot)
            broker = ToolBroker(row["repo"], self.tools_config, self.policies, authority=authority)
            current_inv = repository_inventory(row["repo"])
            evidence["current_inventory"] = current_inv
            evidence["inventory_hash"] = inventory_hash(current_inv)
            evidence["changed_paths"] = changed_paths(baseline_files or {}, current_inv)
            evidence["workspace_snapshot"] = broker.isolated_runner.snapshot_identity() if broker.isolated_runner else None
            evidence["worker_image"] = broker.isolated_runner.image if broker.isolated_runner else None
        resolution=(packet.get("code_review") or {}).get("implementation_resolution")
        if resolution:
            refs={operation["operation_id"] for operation in operations}
            if (resolution.get("status")=="resolved" and resolution.get("reason") and resolution.get("operation_refs")
                and all(ref in refs for ref in resolution["operation_refs"])):
                evidence["implementation_resolution"]=resolution
                self.artifacts.put(run_id,"implementation_resolution","code_reviewer",resolution)
        result = acceptance_gate.evaluate(run=row, packet=packet, artifacts=self.state.artifacts(run_id),
                                          approvals_ok=approvals_ok, live=self.live, config=self.config,
                                          verification_results=verification_results,
                                          job_results=self.state.jobs(run_id),execution_evidence=evidence)
        packet["acceptance"] = result
        self.artifacts.put(run_id, "acceptance", "orchestrator", result)
        if result["verdict"] == "fail":
            self._halt(run_id, "acceptance", result)
            return "stop"
        self.state.transition(run_id, "ACCEPTANCE", result, f"{run_id}:ACCEPTANCE")
        return "ok"

    # --- research -----------------------------------------------------
    def _build_repo_map(self, run_id, gateway):
        """Shallow directory listing for researcher packets. Live + gateway only."""
        if not self.live or gateway is None:
            return None
        outcome = gateway.safe_execute(
            run_id, "researcher", "RESEARCH", "filesystem.list", {"path": "."},
            plan_allowlist=None, plan_hash=None,
        )
        if not outcome.get("ok"):
            return None
        result = outcome.get("result") or {}
        raw_entries = list(result.get("entries") or [])
        entries = raw_entries[:_REPO_MAP_MAX_ENTRIES]
        return {
            "root": result.get("path", "."),
            "entries": entries,
            "truncated": len(raw_entries) > _REPO_MAP_MAX_ENTRIES,
            "source": "filesystem.list",
        }

    def _research(self, run_id, profile, packet, gateway):
        repo_map = self._build_repo_map(run_id, gateway)
        if repo_map is not None:
            packet["repo_map"] = repo_map
        profile_budget = self.budgets["profiles"][profile]
        lanes = 1 if self.reference_documents else profile_budget["research_lanes"]
        if self.reference_documents:
            self.artifacts.put(run_id,"research_selection","runtime",{"strategy":"supplied-plan-v1","lanes":1,"production_activated":False})
        early_stop_min = int(profile_budget.get("early_stop_min_cards", 2))
        workers = min(lanes, self.config.get("max_parallel_agents", 4), 2, getattr(self.provider,"max_parallelism",2))
        def lane(i):
            angle = RESEARCH_ANGLES[i % len(RESEARCH_ANGLES)]
            card = self._invoke(
                run_id, "researcher", "RESEARCH", packet, i, profile, gateway,
                {"lane": i, "angle": angle},
            )
            # card is schema-validated research_card; do not merge metadata into it.
            return {"lane": i, "angle": angle, "card": card}
        cards = []
        index = 0
        while index < lanes:
            batch_idx = list(range(index, min(index + workers, lanes)))
            with ThreadPoolExecutor(max_workers=len(batch_idx)) as pool:
                batch = list(pool.map(lane, batch_idx))
            cards.extend(batch)
            index += len(batch_idx)
            if ctx.should_stop_research(cards, min_cards=early_stop_min):
                break
        return {"cards": cards, "early_stop": index < lanes}

    def _brainstorm(self, run_id, profile, packet, gateway):
        maximum = min(int(self.budgets["profiles"][profile].get("brainstorm_lanes", 1)), 3)
        request = (packet.get("ORIGINAL_REQUEST") or packet.get("request") or "").lower()
        divergent = any(term in request for term in
                        ("brainstorm", "compare options", "alternatives", "unclear", "not sure", "architecture choice"))
        lanes = maximum if divergent else min(maximum, 1)
        if self.reference_documents and not divergent:
            self.artifacts.put(run_id,"brainstorm_selection","runtime",{"strategy":"supplied-plan-v1","invoked":False,"reason":"No alternative comparison requested; supplied plan","production_activated":False})
            return {"options":[],"no_better_angle_found":True}
        if lanes <= 1:
            return self._invoke(run_id, "brainstormer", "BRAINSTORM", packet, 0, profile, gateway,
                                {"angle": BRAINSTORM_ANGLES[0]})
        with ThreadPoolExecutor(max_workers=min(lanes,2,getattr(self.provider,"max_parallelism",2))) as pool:
            results = list(pool.map(
                lambda i: self._invoke(run_id, "brainstormer", "BRAINSTORM", packet, i, profile, gateway,
                                       {"angle": BRAINSTORM_ANGLES[i]}), range(lanes)))
        options = []
        for result in results:
            options.extend(result.get("options", []))
        return {"options": options, "no_better_angle_found": all(r.get("no_better_angle_found", False) for r in results)}

    def _exact_unit(self, run_id, packet):
        """Eligible only for an explicitly selected, approved literal single-file create."""
        if not self.live or not self.config.get("exact_create") or packet.get("profile") != "S":
            return None
        plan = packet.get("plan") or {}
        plan_hash = packet.get("plan_hash")
        units = plan.get("change_units", [])
        if (len(units) != 1 or not plan.get("verification_commands") or plan.get("unresolved_questions")
                or not plan_hash or sha256_text(canonical_json(plan)) != plan_hash):
            return None
        unit = units[0]
        if (unit.get("operation") != "create" or not isinstance(unit.get("content"), str)
                or plan.get("file_allowlist") != [unit["file"]]
                or self.state.approval_state(run_id, "plan", plan_hash) != "approved"):
            return None
        return unit

    def _implement_chunks(self, run_id, profile, packet, gateway, broker):
        units = list((packet.get("plan") or {}).get("change_units") or [])
        config = self.config.get("decomposition", {})
        chunk_size = max(1, int(config.get("max_change_units_per_chunk", 2)))
        enabled = profile in config.get("profiles", ["L", "XL"])
        chunks = [units[i:i+chunk_size] for i in range(0, len(units), chunk_size)] if enabled else [units]
        chunks = chunks or [[]]
        max_chunks = max(1, int(config.get("max_chunks", 6)))
        if len(chunks) > max_chunks:
            raise RuntimeError(f"implementation requires {len(chunks)} chunks; maximum is {max_chunks}")
        results = []
        for index, chunk in enumerate(chunks):
            extra = self._role_extra(run_id, "implementer", packet, broker)
            extra.update({"plan_slice": chunk, "chunk": {
                "index": index + 1, "total": len(chunks),
                "purpose": "; ".join(unit.get("summary", unit.get("id", "change")) for unit in chunk),
                "instruction": "Complete only this chunk, validate it, then stop.",
            }})
            result = self._invoke(run_id, "implementer", "IMPLEMENT", packet, index, profile, gateway, extra)
            results.append(result)
            if result.get("blocked"):
                break
        return {
            "changed_files": list(dict.fromkeys(f for r in results for f in r.get("changed_files", []))),
            "commands": [c for r in results for c in r.get("commands", [])],
            "observations": [o for r in results for o in r.get("observations", [])],
            "blocked": any(r.get("blocked", False) for r in results),
            **({"blocked_reason": next((r.get("blocked_reason") for r in results if r.get("blocked_reason")), "chunk blocked")}
               if any(r.get("blocked", False) for r in results) else {}),
        }

    # --- invocation ---------------------------------------------------
    def _reserve_turn(self, run_id, profile, key, role, model, prompt, packet, output_limit, results, tools, schema):
        parts = ctx.input_character_counts(prompt, packet, results, tools=tools, output_schema=schema)
        overhead = getattr(self.provider, "input_overhead_tokens", 0)
        local_input = (sum(parts.values()) + 3) // 4
        estimate = local_input + overhead + output_limit
        detail = {"idempotency_key": key, "input_characters": parts, "estimated_local_input": local_input,
                  "adapter_overhead_estimate": overhead, "output_allowance": output_limit,
                  "requested_tokens": estimate, "usable_tokens": self.budget.usable_tokens(profile)}
        try:
            admission = self.budget.reserve(run_id, profile, estimate, model=model, reservation_id=key)
        except BudgetExceeded as exc:
            detail.update(status="denied", reason=str(exc),
                          remaining_before=getattr(exc.__cause__, "remaining_tokens", None))
            self.artifacts.put(run_id, "provider_admission", role, detail)
            raise
        try:
            detail.update(status="reserved", remaining_before=admission.get("remaining_tokens_before"))
            self.artifacts.put(run_id, "provider_admission", role, detail)
        except BaseException:
            if not admission.get("reused"):
                self.budget.release(run_id, estimate, key)
            raise
        return estimate

    def _require_new_invocation(self,run_id,key):
        if self.state.invocation_receipt(key):
            self.state.set_status(run_id,RunStatus.RECONCILIATION_REQUIRED)
            raise ReconciliationRequired("accepted response lacks committed phase output; explicit reconciliation required")

    @staticmethod
    def _response_record(result):
        return {"output":result.output,"model":result.model,
                "input_tokens":result.input_tokens,"output_tokens":result.output_tokens,
                "finish_reason":result.finish_reason,
                "tool_calls":[{"name":call.name,"arguments":call.arguments,"call_id":call.call_id}
                              for call in result.tool_calls]}

    @staticmethod
    def _response_from_record(record):
        from agent_core.providers.base import InvocationResult,ToolCall
        return InvocationResult(output=record["output"],model=record["model"],
            input_tokens=record["input_tokens"],output_tokens=record["output_tokens"],
            finish_reason=record["finish_reason"],
            tool_calls=[ToolCall(call["name"],call["arguments"],call["call_id"])
                        for call in record["tool_calls"]])

    def _invoke_provider(self,request):
        from agent_core.providers.http import ProviderError
        from agent_core.providers.base import InvocationResult
        try:return self.provider.invoke(request)
        except ProviderError as error:
            receipt=getattr(error,"response",None)
            if (getattr(self.provider,"name",None)=="codex_cli" and error.category=="response"
                and error.remote_acceptance=="accepted" and getattr(error,"reason_code",None)=="role_schema"
                and isinstance(receipt,InvocationResult) and receipt.model==request.model
                and receipt.output is None and not receipt.tool_calls and receipt.finish_reason=="invalid_output_schema"
                and receipt.input_tokens is not None and receipt.output_tokens is not None):
                self._record_provider_failure(request.run_id,request.idempotency_key,error)
                # Settle this completed call before the normal bounded schema
                # repair path. Invalid output never reaches a phase artifact.
                return receipt
            raise

    def _record_provider_failure(self,run_id,key,error):
        categories={"transport","response","configuration","authorization","account_limit","budget","deadline","cancelled","security"}
        category=getattr(error,"category","unknown")
        reason=getattr(error,"reason_code","unknown")
        reasons={"role_schema","envelope_version","tool_contract","tool_schema","native_tool","missing_completion","contract_failure","preceding_structured","usage_contract","turn_failed","event_version","contradictory_outcomes"}
        diagnostic={}
        for field,value in (getattr(error,"diagnostics",{}) or {}).items():
            if field in {"exit_code","output_bytes"} and isinstance(value,int) and not isinstance(value,bool):diagnostic[field]=value
            if field=="output_sha256" and isinstance(value,str) and len(value)==64 and all(c in "0123456789abcdef" for c in value):diagnostic[field]=value
        acceptance=getattr(error,"remote_acceptance","unknown")
        self.artifacts.put(run_id,"provider_failure","runtime",{"idempotency_key":key,"error_type":type(error).__name__,
            "category":category if category in categories else "unknown","reason_code":reason if reason in reasons else "unknown",
            "remote_acceptance":acceptance if acceptance in {"unknown","rejected","accepted"} else "unknown","diagnostics":diagnostic})

    def _settle_response(self, run_id, estimate, result, key):
        try:
            usage=getattr(result,"usage",None)
            evidence={"idempotency_key":key,"model":result.model,"provider_request_id":getattr(result,"provider_request_id",None),
                      "finish_reason":getattr(result,"finish_reason",None),"input_tokens":result.input_tokens,"output_tokens":result.output_tokens,
                      "cost_usd":getattr(usage,"cost_usd",None),"cached_tokens":getattr(usage,"cached_tokens",None),
                      "reasoning_tokens":getattr(usage,"reasoning_tokens",None),"cache_creation_tokens":getattr(usage,"cache_creation_tokens",None),
                      "selection":getattr(self.provider,"call_decisions",{}).get(key),"evidence_status":getattr(usage,"evidence_status","unknown"),
                      "billing_kind":getattr(self.provider,"billing_kind","api")}
            if getattr(self.provider,"name",None)=="codex_cli":
                evidence.update(requested_model=result.model,requested_effort=getattr(getattr(self.provider,"provider",None),"reasoning_effort",None),
                                reported_model=None,reported_effort=None,model_identity_status="requested_pin_only")
            self.artifacts.put(run_id,"provider_usage","runtime",evidence)
            if result.input_tokens is None or result.output_tokens is None:
                raise ValueError("missing usage retains reservation")
            settled=self.budget.settle(run_id, estimate, result.model, result.input_tokens,
                                      result.output_tokens, key,reported_usd=getattr(usage,"cost_usd",None))
            if isinstance(settled,dict):
                self.artifacts.put(run_id,"subscription_accounting","runtime",settled)
                return settled["known_api_cash_usd"]
            return settled
        except Exception as exc:
            if self.live:
                self.state.set_status(run_id, RunStatus.RECONCILIATION_REQUIRED)
                raise ReconciliationRequired("response received but accounting incomplete; reservation retained") from exc
            raise

    def _check_observation(self, run_id, broker, expected):
        from .repository_observation import observe, plan_targets
        pin = self.artifacts.load_verified(run_id, "planning_targets")
        row = self.state.get(run_id)
        if row.get("plan_hash"):
            plan = self.artifacts.load_verified(run_id, "plan")
            if not pin or pin["plan_hash"] != row["plan_hash"] or plan_targets(broker, plan) != pin["targets"]:
                raise ToolDenied("approved target changed since plan review; preserve edits and review a fresh plan")
        if observe(broker) != expected:
            raise ToolDenied("repository changed since planning observation; preserve edits and review a fresh plan")

    def _record_implementer_packet_metrics(
        self,
        run_id,
        sliced,
        prompt,
        tool_specs,
        schema,
        tool_results,
        turn_usages,
        *,
        attempt_status="ok",
        chunk_index=0,
        repair_cycle=0,
        denied_follow_ups=0,
    ):
        ev = sliced.get("research_evidence") or {}
        refs = ev.get("references") or []
        supplied_op_refs = {r.get("operation_ref") for r in refs if r.get("operation_ref")}
        supplied_paths = {r.get("path") for r in refs if r.get("path")}
        current_expandable_paths = {
            r["path"] for r in refs if r.get("path") and not r.get("stale") and r.get("expand_receipt")
        }

        references_opened = 0
        duplicate_reads = 0
        follow_up_lookups = 0
        seen_reads: set[tuple[str, str]] = set()
        for item in tool_results:
            if item.get("ok") is False and item.get("error") == "denied" and "follow-up" in str(item.get("message", "")).lower():
                continue
            tool = item.get("tool")
            args = item.get("arguments") or {}
            if tool in {"filesystem.read", "filesystem.search", "context.open", "context.find"}:
                key = (str(tool), canonical_json(args))
                if key in seen_reads:
                    duplicate_reads += 1
                seen_reads.add(key)
            if tool == "filesystem.read":
                op_ref = args.get("operation_ref")
                path = args.get("path")
                if not op_ref and path and path in current_expandable_paths:
                    duplicate_reads += 1
                if (op_ref and op_ref in supplied_op_refs) or (path and path in supplied_paths):
                    references_opened += 1
                else:
                    follow_up_lookups += 1
            elif tool in {"filesystem.search", "context.find"}:
                follow_up_lookups += 1

        def _sum_known(field: str):
            vals = [getattr(u, field, None) for u in turn_usages if u is not None]
            known = [v for v in vals if v is not None]
            if not known or len(known) != len(turn_usages):
                return None
            return sum(known)

        statuses = [getattr(u, "evidence_status", "unknown") for u in turn_usages if u is not None]
        if not turn_usages or len(statuses) != len(turn_usages) or all(s == "unknown" for s in statuses):
            ev_status = "unknown"
        elif any(s == "unknown" for s in statuses):
            ev_status = "partial"
        else:
            ev_status = statuses[-1]

        observed_usage = {
            "input_tokens": _sum_known("input_tokens"),
            "output_tokens": _sum_known("output_tokens"),
            "total_tokens": _sum_known("total_tokens"),
            "cached_tokens": _sum_known("cached_tokens"),
            "reasoning_tokens": _sum_known("reasoning_tokens"),
            "cost_usd": _sum_known("cost_usd"),
            "evidence_status": ev_status,
        }
        existing = self.artifacts.load(run_id, "packet_metrics")
        attempts = list(existing.get("attempts") or []) if isinstance(existing, dict) else []
        entry = {
            "attempt": len(attempts) + 1,
            "chunk_index": chunk_index,
            "repair_cycle": repair_cycle,
            "status": attempt_status,
            "packet_bytes": len(json.dumps(sliced, ensure_ascii=False, sort_keys=True).encode("utf-8")),
            "estimated_packet_tokens": ctx.estimate_tokens(prompt, sliced, 0, [], tools=tool_specs, output_schema=schema),
            "references_supplied": len(refs),
            "references_opened": references_opened,
            "duplicate_reads": duplicate_reads,
            "follow_up_lookups": follow_up_lookups,
            "denied_follow_ups": denied_follow_ups,
            "test_outcome": None,
            "observed_usage": observed_usage,
        }
        attempts.append(entry)
        self.artifacts.put(
            run_id,
            "packet_metrics",
            "runtime",
            {**entry, "attempts": attempts},
        )

    def _update_packet_metrics_test_outcome(self, run_id, test_result):
        existing = self.artifacts.load(run_id, "packet_metrics")
        if not isinstance(existing, dict):
            return
        outcome = {
            "verdict": test_result.get("verdict"),
            "commands": test_result.get("commands", []),
        }
        attempts = list(existing.get("attempts") or [])
        if attempts:
            attempts[-1] = {**attempts[-1], "test_outcome": outcome}
        updated = {**existing, "test_outcome": outcome, "attempts": attempts}
        self.artifacts.put(run_id, "packet_metrics", "runtime", updated)

    def _role_extra(self, run_id, role, packet, broker):
        self._dispatch_boundary(run_id)
        extra = {}
        if role in {"master", "planner", "plan_reviewer", "failure_diagnostician"}:
            writable = broker.authority.effective("implementer").capabilities("tools")
            extra["EXECUTION_CONTRACT"] = {
                "version": 1,
                "implementer_write_tool_configured": bool({"filesystem.write", "patch.apply"} & set(writable)),
                "current_role_write_authorization": False,
                "plan_review_precedes_human_approval": True,
                "writes_require_approved_plan": True,
                "write_executor": "implementer through PolicyGateway within approved scope",
                "isolated_worker": "Verification argv runs from /workspace, a read-only snapshot without .git. Use repository-relative file paths and python3 hello_world.py; use repository.status/diff tools for Git evidence. Host absolute repository paths cannot be used in worker commands.",
                "approval_gate": "Future human approval is an execution gate, not an unresolved design choice. Do not claim approval has already occurred.",
                "authority": "These facts describe the pipeline; they do not grant tools or permissions. Current role tools do not describe other roles' tools.",
            }
        if self.live and role in {"planner", "plan_reviewer", "implementer"} and self.state.get(run_id).get("profile") in {"S", "XS"}:
            from .repository_observation import observe
            observation = self.artifacts.load_verified(run_id, "planning_observation")
            if observation is None and role == "planner":
                baseline = self.artifacts.load_verified(run_id, "baseline_inventory") or {}
                if baseline.get("available"):
                    observation = observe(broker)
                    self.artifacts.put(run_id, "planning_observation", "runtime", observation)
                else:
                    extra["repository_observation"] = {"available":False, "reason":"Git inventory unavailable"}
            if observation:
                if role == "implementer":
                    extra["approval_time_targets"] = self.artifacts.load_verified(run_id, "planning_targets")
                extra["repository_observation"] = {**observation, "observation_sha256": inventory_hash(observation),
                    "use": "Reuse these measured facts directly. Zero status entries means no staged, unstaged or nonignored untracked changes. Zero files means no tracked or nonignored untracked files. Request more evidence only for a missing fact."}
        if role == "planner" and self._is_strict_criteria(run_id):
            decide = packet.get("decide") or self.artifacts.load(run_id, "decide") or {}
            criteria_items, _ = acceptance_gate.criterion_entries(decide)
            if criteria_items:
                packet = dict(packet)
                packet["CRITERIA_BINDINGS"] = {
                    "criteria": [f"{c['id']}: {c['text']}" for c in criteria_items],
                    "instruction": 'Return {"argv": [...], "criteria": ["C1"]} for each criterion-linked verification_commands entry.',
                }
        if role in ("planner", "implementer"):
            names = ((packet.get("plan") or {}).get("skills")) or self.config.get("default_skills", [])
            loaded = self.skills.load(names,authority=broker.authority,role=role)
            if loaded:
                extra["skills"] = loaded
        if role == "code_reviewer" and self.live:
            try:
                extra["diff"] = PolicyGateway(broker,self.state,self.policies,self.live,deadline=self.resource_limits.get("deadline")).execute(run_id,"code_reviewer","CODE_REVIEW","repository.diff",{})
            except (ToolDenied, Exception):
                extra["diff"] = {"unavailable": True}
            exact = self._exact_unit(run_id, packet)
            if exact:
                reader = PolicyGateway(broker, self.state, self.policies, self.live, deadline=self.resource_limits.get("deadline"))
                extra["reviewed_file"] = reader.execute(run_id, role, "CODE_REVIEW", "filesystem.read",
                    {"path":exact["file"], "start":1, "end":80}, plan_hash=packet["plan_hash"])
            implementation=packet.get("implement") or {}
            extra["implementation_state"]={"blocked":bool(implementation.get("blocked")),
                "blocked_reason":implementation.get("blocked_reason"),
                "note":"Inspect diff and runtime receipts first. A blocked finding requires an explicit evidenced implementation_resolution before acceptance."}
        if role == "test_executor" and packet.get("job_evidence"):
            extra["job_evidence"] = packet["job_evidence"]
        if role == "implementer":
            extra["plan_slice"] = (packet.get("plan") or {}).get("change_units", [])
            if self.live:
                from .context_lookup import build_implementer_research_evidence
                held_out = packet.get("held_out_paths") or self.config.get("held_out_paths") or ()
                ev = build_implementer_research_evidence(broker, self.state, run_id, held_out_paths=held_out)
                if ev is not None:
                    extra["research_evidence"] = ev
        return extra

    def _supplied_documents(self,run_id,role,phase,gateway):
        if not self.reference_documents or gateway is None: return None
        from agent_core.reference_context import document_context
        from .util import sha256_file
        broker=gateway.broker
        try:
            broker.authorize(role,"filesystem.read")
        except ToolDenied:
            return None
        for reference in self.reference_documents:
            path=broker.safe_path(reference["path"])
            broker.authority.tool(role,"filesystem.read",target=path)
            if sha256_file(path)!=reference["sha256"]:
                raise ContractDenied("reference document changed")
        with self._reference_lock:
            documents=self._reference_cache.get(run_id)
            if documents is None:
                documents=[]
                for reference in self.reference_documents:
                    start=1
                    text=[]
                    while True:
                        read=gateway.execute(run_id,role,phase,"filesystem.read",{"path":reference["path"],"start":start,"end":start+79},
                            operation_id=f"{run_id}:reference:{role}:{phase}:{reference['sha256']}:{start}")
                        if read.get("sha256")!=reference["sha256"] or read.get("truncated"):
                            raise ContractDenied("reference read changed or cannot fit")
                        text.extend(line.split("\t",1)[1] if "\t" in line else line for line in read["content"].splitlines())
                        if read["end"]>=read["total_lines"]: break
                        start=read["end"]+1
                    documents.append({**reference,"text":"\n".join(text)})
                self._reference_cache[run_id]=documents
        return document_context(documents)

    def _implementer_approval_evidence(self,run_id,plan_hash,packet):
        """Present verified review and human decision records to later roles."""
        approval=self.state.approval_record(run_id,"plan",plan_hash) if plan_hash else None
        reviews=[item for item in self.state.artifacts(run_id) if item["kind"]=="plan_review"]
        review=reviews[-1] if reviews else None
        if (not approval or approval["state"]!="approved" or not approval["actor"]
            or not approval["decided"] or not review or
            (packet.get("plan_review") or {}).get("verdict")!="pass" or
            approval["decided"] < review["created"]):
            raise ContractDenied("implementer requires a durable passed plan review followed by human approval")
        return {"source":"runtime durable records","run_id":run_id,
            "plan_hash":plan_hash,"plan_review":{"artifact_hash":review["hash"],"verdict":"pass","created":review["created"]},
            "approval":{"subject_hash":approval["subject_hash"],"state":approval["state"],
                        "actor":approval["actor"],"decided":approval["decided"]}}

    def _audited_execution_evidence(self,run_id,reader=None):
        """Bounded facts from completed tool receipts; no operation is replayed."""
        plan=self.artifacts.load(run_id,"plan") or {}
        from .handoff import essential_receipts
        required_refs=essential_receipts(plan)
        approved_plan=canonical_json(plan)
        rows=[]
        readable={"repository.status","repository.diff","filesystem.read","filesystem.list","filesystem.search","repository.history"}
        for row in self.state.completed_tool_operations(run_id):
            referenced=bool(re.search(r"(?<![A-Za-z0-9:_-])"+re.escape(row["operation_id"])+r"(?![A-Za-z0-9:_-])",approved_plan))
            if (row["operation_id"] in required_refs or row["role"] in {"implementer","test_executor"} and row["tool"] in readable|{"filesystem.write","patch.apply","tests.run"}
                or referenced and row["tool"] in readable):rows.append(row)
        present={row["operation_id"] for row in rows}
        if set(required_refs)-present:
            raise ContractDenied("essential receipt unavailable before inference: "+", ".join(sorted(set(required_refs)-present)))
        truncated=len(rows)>24
        if truncated:
            # Preserve first baseline per tool, latest write per path, and current verification/final state.
            selected={}
            for row in rows:
                if row["operation_id"] in required_refs:
                    selected[row["operation_id"]]=row
                if row["tool"] in {"repository.status","repository.diff","filesystem.list"}:
                    selected.setdefault("baseline:"+row["tool"],row)
                if row["tool"] in {"filesystem.write","patch.apply"}:
                    selected["write:"+str(row["path"])]=row
            for row in rows[-16:]: selected[row["operation_id"]]=row
            rows=sorted({row["operation_id"]:row for row in selected.values()}.values(),key=lambda row:row["created"])
            if len(rows)>40: raise ValueError("required evidence exceeds bound; split the task before inference")
        evidence=[]
        for row in rows:
            result=json.loads(row["result"])
            entry={"operation_id":row["operation_id"],"role":row["role"],"tool":row["tool"],
                   "created":row["created"],"completed":row["updated"],
                   "result_sha256":sha256_text(row["result"])}
            if reader:
                self.state.grant_receipt(run_id,reader,row["operation_id"],sha256_text(row["result"]))
            entry["expand_receipt"]={"tool":"filesystem.read","arguments":{"operation_ref":row["operation_id"],"offset":0,"limit":6000}}
            if row["tool"] in {"repository.status","repository.diff"}:
                entry.update(returncode=result.get("returncode"),stdout=redact(result.get("stdout",""))[:2000],
                             stdout_truncated=len(result.get("stdout", ""))>2000)
            elif row["tool"]=="filesystem.list":
                entry.update(path=result.get("path"),entries=[item.get("name") for item in result.get("entries",[])[:100]],
                             entries_truncated=len(result.get("entries",[]))>100)
            elif row["tool"] in {"filesystem.write","patch.apply"}:
                entry.update(path=result.get("path"),sha256=result.get("sha256"))
            elif row["tool"] in {"filesystem.read","filesystem.search","repository.history"}:
                entry.update(path=json.loads(row["arguments"]).get("path"),
                             saved_result_preview=redact(row["result"])[:1000],result_truncated=len(row["result"])>1000)
            else:
                summary=ctx.execution_result_summary(result)
                for key in ("stdout","stderr"):
                    if key in summary:summary[key]=redact(summary[key])
                entry.update(summary)
                file_checks=[]
                for command in plan.get("verification_commands",[]):
                    spec=command_spec(command)
                    if spec.get("argv")!=result.get("argv"):continue
                    for expected in spec.get("files",[]):
                        import hashlib
                        expected_hash=hashlib.sha256(expected["content"].encode()).hexdigest()
                        actual=(result.get("workspace_snapshot") or {}).get("files",{}).get(expected["path"],{}).get("sha256")
                        file_checks.append({"path":expected["path"],"expected_sha256":expected_hash,
                                            "observed_sha256":actual,"matches":actual==expected_hash})
                if file_checks:entry["approved_file_expectations"]=file_checks
            evidence.append(entry)
        baseline=self.artifacts.load(run_id,"baseline_inventory") or {}
        scope=None
        if baseline.get("available"):
            # Compare the actual full baseline, including untracked files. An
            # empty git diff cannot establish that these files were preserved.
            baseline_rows=[item for item in self.state.artifacts(run_id) if item["kind"]=="baseline_inventory"]
            baseline_record=baseline_rows[-1]
            body=json.loads(Path(baseline_record["path"]).read_text())
            if sha256_text(canonical_json(body))!=baseline_record["hash"]:
                raise ContractDenied("baseline inventory artifact hash mismatch")
            before=baseline["files"]
            after=repository_inventory(self.state.get(run_id)["repo"])
            changes=changed_paths(before,after)
            if len(changes)>80:raise ValueError("complete scope evidence exceeds bound; split the task before inference")
            import fnmatch
            allowlist=plan.get("file_allowlist",[])
            root=Path(self.state.get(run_id)["repo"]).resolve()
            normalized=[str(Path(path).relative_to(root)) if Path(path).is_absolute() else path for path in allowlist]
            comparison={"source":"runtime full inventory comparison", "baseline_artifact_hash":baseline_record["hash"],
                "coverage":"Git tracked and nonignored untracked files; ignored files are outside inventory coverage",
                "baseline_inventory_sha256":inventory_hash(before),"current_inventory_sha256":inventory_hash(after),
                "baseline_file_count":len(before),"current_file_count":len(after),
                "all_baseline_files_unchanged":all(after.get(path)==metadata for path,metadata in before.items()),
                "changed_paths":changes,
                "changes":[{"path":path,"before":before.get(path),"after":after.get(path)} for path in changes],
                "out_of_scope_changes":[path for path in changes if not any(fnmatch.fnmatch(path,pattern) for pattern in normalized)]}
            previous=self.artifacts.load(run_id,"repository_scope_evidence")
            if previous!=comparison:
                scope_artifact=self.artifacts.put(run_id,"repository_scope_evidence","runtime",comparison)
            else:
                scope_artifact=[item for item in self.state.artifacts(run_id) if item["kind"]=="repository_scope_evidence"][-1]
            scope={**comparison,"artifact_hash":scope_artifact["hash"]}
        return {"source":"completed durable tool receipts; no replay","records":evidence,
                "records_truncated":truncated,"baseline_inventory_available":baseline.get("available",False),
                "repository_scope":scope}

    def _invoke(self, run_id, role, phase, packet, lane, profile, gateway, extra=None):
        self._dispatch_boundary(run_id)
        if self.state.get(run_id)["status"] == RunStatus.RECONCILIATION_REQUIRED.value:
            raise ReconciliationRequired("run dispatch blocked pending reconciliation")
        row = self.state.get(run_id)
        authority = RuntimeAuthority("dc",row["repo"],snapshot=self.registry_snapshot,task_layers=self.config.get("task_grants"))
        authority.dispatch(role,"ide:daily-coder")
        if role not in self._role_cache:
            cfg = load_json(self.root / f'agents/{role}/agent.json')
            prompt = (self.root / f'agents/{role}/prompt.md').read_text(encoding="utf-8")
            schema_name = cfg["output_schema"]
            schema = json.loads((self.root / f"schemas/{schema_name}.schema.json").read_text(encoding="utf-8"))
            self._role_cache[role] = (cfg, prompt, schema)
        cfg, prompt, schema = self._role_cache[role]
        schema_name = cfg["output_schema"]
        sliced = ctx.build_packet(role, packet, extra)
        references=self._supplied_documents(run_id,role,phase,gateway) if self.reference_documents else None
        if references is not None: sliced["SUPPLIED_DOCUMENT_CONTEXT"]=references
        sliced["plan_hash"]=self.state.get(run_id).get("plan_hash")
        sliced["budget"]={"limits":dict(self.resource_limits),"profile":profile}
        sliced["pending_calls"]={"reserved_calls":self.state.active_budget_reservations(run_id)["calls"],"pending_tools":len(self.state.pending_tool_operations(run_id))}
        sliced["approval_hash"]=self.state.get(run_id).get("plan_hash") if self.state.get(run_id).get("plan_hash") and self.state.approval_state(run_id,"plan",self.state.get(run_id)["plan_hash"])=="approved" else None
        if role in {"implementer","test_executor","code_reviewer","alignment_checker","failure_diagnostician"} and self.live and sliced["approval_hash"]:
            from .handoff import preflight_receipts
            preflight_receipts(self.artifacts.load(run_id,"plan") or {},self.state,gateway,run_id,role)
            sliced["approval_evidence"]=self._implementer_approval_evidence(run_id,sliced.get("plan_hash"),packet)
            sliced["audited_execution_evidence"]=self._audited_execution_evidence(run_id,role)
        sliced["EVIDENCE_USAGE"]="Use complete supplied results directly. Expand only omitted evidence needed for a decision; result_retained_in_full means the saved result is already present. Durable approval evidence supersedes historical statements that approval was pending."
        if self.context_variant=="bounded-context-v1":
            from agent_core.context_runtime import bound_role_evidence
            sliced=bound_role_evidence(sliced)
        allowed_tools = [t for t in self.tools_config["role_allowlists"].get(role, []) if t in authority.effective(role).capabilities("tools")]
        # Tools are advertised only when a gateway can actually authorize and record them.
        tool_specs = schemas_for(allowed_tools) if (self.live and gateway is not None) else []
        sliced["permissions"]={"effective_role":role,"allowed_tools":[tool["name"] for tool in tool_specs],
                               "writes_require_approved_plan":bool(self.approvals_required),
                               "source":"runtime effective grant; narrative cannot broaden authority"}
        if hasattr(self.provider,"resolve_for_role"):
            model=self.provider.resolve_for_role(role,cfg["model_tier"],cfg["max_output_tokens"],
                max(0,ctx.estimate_tokens(prompt,sliced,0,[],tools=tool_specs,output_schema=schema))+getattr(self.provider,"input_overhead_tokens",0),self.resource_limits.get("deadline"),
                features=("tools",) if tool_specs else ())
        else: model=self._model_for(cfg["model_tier"])
        self.budget.validate_model_accounting(model)
        tool_results: list = []
        role_turns = self.config.get("role_tool_turns", {})
        max_turns = int(cfg.get("max_tool_turns", role_turns.get(role, self.config.get("max_tool_turns", 6))))
        plan_allowlist = packet.get("file_allowlist") or (packet.get("plan") or {}).get("file_allowlist") or []
        plan_hash = packet.get("plan_hash") or self.state.get(run_id).get("plan_hash")
        if self.live and role in {"implementer", "test_author", "documenter"} and not plan_hash:
            raise ValueError(f"{role} requires a pinned plan hash")

        grant = authority.effective(role)
        max_turns = min(max_turns,int(grant.ceiling("tool_turns")))
        wall_time = grant.ceiling("wall_time")
        if wall_time <= 0: raise ContractDenied("invocation has no wall-time grant")
        invocation_started = time.monotonic()
        seen_tool_calls: dict[str, int] = {}
        turn_usages: list[Any] = []
        watchdog = self.config.get("drift_watchdog", {})
        cycles = self.state.get(run_id).get("repair_cycles", 0)
        has_research_evidence = bool(sliced.get("research_evidence"))
        ev_refs = (sliced.get("research_evidence") or {}).get("references") or []
        plan_slice_files = {
            u.get("file") for u in (sliced.get("plan_slice") or []) if isinstance(u, dict) and u.get("file")
        } | set(plan_allowlist or ())
        supplied_paths = {r.get("path") for r in ev_refs if r.get("path")} | plan_slice_files
        max_follow_ups = int(((sliced.get("research_evidence") or {}).get("follow_up_budget") or {}).get("max_follow_ups", 1))
        follow_ups_used = 0
        denied_follow_ups = 0
        final_attempt_recorded = False
        try:
            for turn in range(max_turns + 1):
                self._dispatch_boundary(run_id)
                if self.live and sliced.get("approval_evidence"):
                    sliced["audited_execution_evidence"]=self._audited_execution_evidence(run_id,role)
                if self.state.get(run_id)["status"] == RunStatus.RECONCILIATION_REQUIRED.value:
                    raise ReconciliationRequired("run dispatch blocked pending reconciliation")
                if time.monotonic()-invocation_started >= wall_time:
                    raise ContractDenied("invocation wall-time grant exhausted")
                if time.monotonic() - invocation_started >= int(watchdog.get("reanchor_after_s", 600)):
                    sliced["DRIFT_REMINDER"] = {
                        "task_anchor": packet.get("ORIGINAL_REQUEST") or packet.get("task_anchor"),
                        "current_subgoal": phase,
                        "instruction": "Reconfirm scope and the next acceptance gate before continuing.",
                    }
                turn_specs=tool_specs if turn<max_turns else []
                sliced["TOOL_TURN_BUDGET"]={"turn":turn,"max_tool_rounds":max_turns,"remaining_tool_rounds":max(0,max_turns-turn),
                                           "instruction":"Batch independent authorized reads. When remaining_tool_rounds is zero, return the role output schema with explicit unknowns; no further tool requests are available."}
                sliced["permissions"]["allowed_tools"]=[tool["name"] for tool in turn_specs]
                tool_context = ctx.project_tool_results(tool_results,max_chars=12000 if self.context_variant=="bounded-context-v1" else ctx.MAX_TOOL_CONTEXT_CHARS)
                idem_key = f"{run_id}:{role}:{phase}:{lane}:{turn}:c{cycles}"
                saved = self.state.provider_turn(idem_key)
                if saved is not None:
                    receipt=self.state.invocation_receipt(idem_key)
                    if not receipt or receipt["status"]!="ok":
                        raise ReconciliationRequired("saved provider turn has no successful invocation receipt")
                    result=self._response_from_record(saved)
                else:
                    self._require_new_invocation(run_id,idem_key)
                    estimate = self._reserve_turn(run_id, profile, idem_key, role, model, prompt, sliced, cfg["max_output_tokens"], tool_context, turn_specs, schema)
                    request = Invocation(run_id, role, prompt, sliced, cfg["model_tier"], cfg["max_output_tokens"],
                                         idem_key, model=model,
                                         tools=tuple(turn_specs), tool_results=tuple(tool_context), turn=turn,
                                         reasoning=bool(cfg.get("reasoning", False)), output_schema=schema,
                                         deadline=min(self.resource_limits.get("deadline") or float("inf"),time.time()+max(0,wall_time-(time.monotonic()-invocation_started))),max_transport_retries=getattr(self.provider,"max_transport_retries",2))
                    started = time.time()
                    try:
                        result = self._invoke_provider(request)
                    except Exception as exc:
                        self._record_provider_failure(run_id,idem_key,exc)
                        uncertain=self.live and getattr(exc,"remote_acceptance","unknown") != "rejected"
                        if not uncertain:
                            self.budget.release(run_id, estimate, idem_key)
                        self.state.record_invocation(run_id, role, phase, lane, turn, cfg["model_tier"], model,
                                                     0, 0, 0.0, int((time.time() - started) * 1000),
                                                     "remote_outcome_unknown" if uncertain else "error",
                                                     type(exc).__name__, f"{idem_key}:err")
                        if uncertain:
                            self.state.set_status(run_id, RunStatus.RECONCILIATION_REQUIRED)
                            raise ReconciliationRequired("provider outcome unknown; reservation retained") from exc
                        raise
                    usd = self._settle_response(run_id, estimate, result, idem_key)
                    turn_usages.append(getattr(result, "usage", None))
                    self.state.record_invocation(run_id, role, phase, lane, turn, cfg["model_tier"], result.model,
                                                 result.input_tokens, result.output_tokens, usd,
                                                 int((time.time() - started) * 1000), "ok", None,
                                                 idem_key,response=self._response_record(result))
                self._dispatch_boundary(run_id)
                if time.monotonic()-invocation_started >= wall_time:
                    raise ContractDenied("invocation exceeded wall-time grant; usage recorded")
                if result.tool_calls:
                    if turn >= max_turns:
                        raise RuntimeError(f"{role} exceeded the tool turn limit")
                    for call_index,call in enumerate(result.tool_calls):
                        fingerprint = sha256_text(canonical_json({"tool": call.name, "arguments": call.arguments}))
                        seen_tool_calls[fingerprint] = seen_tool_calls.get(fingerprint, 0) + 1
                        if seen_tool_calls[fingerprint] > int(watchdog.get("max_identical_tool_calls", 2)):
                            raise RuntimeError(f"{role} repeated the same tool call without progress")
                        if role == "implementer" and has_research_evidence:
                            c_args = call.arguments or {}
                            is_followup = (call.name in {"filesystem.search", "context.find"}) or (
                                call.name in {"filesystem.read", "context.open"}
                                and "operation_ref" not in c_args
                                and c_args.get("path") not in supplied_paths
                            )
                            if is_followup:
                                if follow_ups_used >= max_follow_ups:
                                    denied_follow_ups += 1
                                    deny_msg = f"follow-up lookup budget exhausted (max {max_follow_ups})"
                                    self.state.record_tool_call(
                                        run_id, role, phase, call.name, c_args, "deny", deny_msg, None, 0,
                                    )
                                    tool_results.append({
                                        "call_id": call.call_id,
                                        "tool": call.name,
                                        "arguments": call.arguments,
                                        "turn": turn,
                                        "ok": False,
                                        "error": "denied",
                                        "message": deny_msg,
                                    })
                                    continue
                                follow_ups_used += 1
                        outcome = gateway.safe_execute(run_id, role, phase, call.name, call.arguments,
                                                       plan_allowlist=plan_allowlist, plan_hash=plan_hash,operation_id=f"{idem_key}:tool:{call_index}")
                        tool_results.append({"call_id": call.call_id, "tool": call.name,
                                             "arguments": call.arguments, "turn": turn,
                                             "operation_ref": f"{idem_key}:tool:{call_index}", **outcome})
                    continue
                max_retries = min(1,int(cfg.get("max_retries", 0)))
                schema_attempts = 0
                while True:
                    if time.monotonic()-invocation_started >= wall_time:
                        raise ContractDenied("invocation exceeded wall-time grant; usage recorded")
                    try:
                        if result.output is None:
                            raise SchemaError(f"{role} returned empty output")
                        self.schema.validate(schema_name, result.output)
                        if role == "implementer":
                            self._record_implementer_packet_metrics(
                                run_id, sliced, prompt, tool_specs, schema, tool_results, turn_usages,
                                attempt_status="ok", chunk_index=lane, repair_cycle=cycles,
                                denied_follow_ups=denied_follow_ups,
                            )
                            final_attempt_recorded = True
                        return result.output
                    except SchemaError:
                        if role == "implementer":
                            self._record_implementer_packet_metrics(
                                run_id, sliced, prompt, tool_specs, schema, tool_results, turn_usages,
                                attempt_status="schema_error", chunk_index=lane, repair_cycle=cycles,
                                denied_follow_ups=denied_follow_ups,
                            )
                        schema_attempts += 1
                        if schema_attempts > max_retries:
                            final_attempt_recorded = True
                            raise
                        repair_packet={**sliced,"OUTPUT_CORRECTION":"Previous completed response did not match the supplied role output schema. Return a valid role object; preserve observed facts and scope."}
                        retry_key = f"{idem_key}:retry{schema_attempts}"
                        self._dispatch_boundary(run_id)
                        saved_retry=self.state.provider_turn(retry_key)
                        if saved_retry is not None:
                            receipt=self.state.invocation_receipt(retry_key)
                            if not receipt or receipt["status"]!="ok":
                                raise ReconciliationRequired("saved schema retry has no successful invocation receipt")
                            result=self._response_from_record(saved_retry)
                        else:
                            self._require_new_invocation(run_id,retry_key)
                            estimate = self._reserve_turn(run_id, profile, retry_key, role, model, prompt, repair_packet, cfg["max_output_tokens"], tool_context, turn_specs, schema)
                            request = Invocation(
                                run_id, role, prompt, repair_packet, cfg["model_tier"], cfg["max_output_tokens"],
                                retry_key, model=model,
                                tools=tuple(turn_specs), tool_results=tuple(tool_context), turn=turn,
                                reasoning=bool(cfg.get("reasoning", False)), output_schema=schema,
                                         deadline=min(self.resource_limits.get("deadline") or float("inf"),time.time()+max(0,wall_time-(time.monotonic()-invocation_started))),max_transport_retries=getattr(self.provider,"max_transport_retries",2))
                            started = time.time()
                            try:
                                result = self._invoke_provider(request)
                            except Exception as exc:
                                self._record_provider_failure(run_id,retry_key,exc)
                                uncertain=self.live and getattr(exc,"remote_acceptance","unknown") != "rejected"
                                if not uncertain:
                                    self.budget.release(run_id, estimate, retry_key)
                                self.state.record_invocation(
                                    run_id, role, phase, lane, turn, cfg["model_tier"], model,
                                    0, 0, 0.0, int((time.time() - started) * 1000),
                                    "remote_outcome_unknown" if uncertain else "error",
                                    type(exc).__name__, f"{retry_key}:err")
                                if uncertain:
                                    self.state.set_status(run_id, RunStatus.RECONCILIATION_REQUIRED)
                                    raise ReconciliationRequired("provider retry outcome unknown; reservation retained") from exc
                                raise
                            usd = self._settle_response(run_id, estimate, result, retry_key)
                            turn_usages.append(getattr(result, "usage", None))
                            self.state.record_invocation(
                                run_id, role, phase, lane, turn, cfg["model_tier"], result.model,
                                result.input_tokens, result.output_tokens, usd,
                                int((time.time() - started) * 1000), "ok", None,
                                retry_key,response=self._response_record(result))
                        self._dispatch_boundary(run_id)
                        if result.tool_calls:
                            raise SchemaError(f"{role} returned tool calls during schema retry")
            raise RuntimeError(f"{role} produced no final output")
        finally:
            if role == "implementer" and not final_attempt_recorded:
                self._record_implementer_packet_metrics(
                    run_id, sliced, prompt, tool_specs, schema, tool_results, turn_usages,
                    attempt_status="error", chunk_index=lane, repair_cycle=cycles,
                    denied_follow_ups=denied_follow_ups,
                )

    def _model_for(self, tier):
        if self.model_override:
            return self.model_override
        if tier not in self.models.get("tiers", {}):
            raise ValueError(f"unknown model tier: {tier}")
        provider_name = getattr(self.provider, "name", "")
        provider_config = self.config.get("providers", {}).get(provider_name, {})
        if provider_config.get("tier_models", {}).get(tier):
            return provider_config["tier_models"][tier]
        entry = self.models["tiers"].get(tier) or {}
        models = entry.get("models") or []
        return models[0] if models else tier

    # --- sizing -------------------------------------------------------
    def _sizing_result(self, profile, score, reasons, trivial_signal):
        return {
            "profile": profile,
            "score": score,
            "reasons": reasons,
            "trivial_signal": bool(trivial_signal),
            "workflow": workflow_key(profile, trivial_signal),
        }

    def _size(self, run_id, request):
        heuristic = size_request(request)
        trivial = bool(heuristic.get("trivial_signal"))
        if not heuristic.get("ambiguous") or not self.live:
            return self._sizing_result(heuristic["profile"], heuristic["score"],
                                       heuristic["reasons"], trivial)
        try:
            refined = self._invoke(run_id, "sizer", "SIZE", {"request": request, "ORIGINAL_REQUEST": request},
                                   0, heuristic["profile"], None)
            profile = refined.get("profile", heuristic["profile"])
            return self._sizing_result(
                profile,
                int(refined.get("score", heuristic["score"])),
                list(refined.get("reasons", [])) + ["llm-sizer"],
                trivial if profile == "S" else False,
            )
        except ReconciliationRequired:
            raise
        except Exception:
            return self._sizing_result(heuristic["profile"], heuristic["score"],
                                       heuristic["reasons"], trivial)

    # --- boundaries, jobs, repair, halts -------------------------------
    def _boundary_alignment(self, run_id, phase, profile, packet, gateway):
        configured = self.config.get("boundary_alignment", {})
        phases = configured.get(profile, []) if isinstance(configured, dict) else (
            ["RESEARCH", "PLAN", "IMPLEMENT"] if configured else [])
        if phase not in phases:
            return None
        value = self._invoke(run_id, "alignment_checker", phase, packet, 0, profile, gateway,
                             {"boundary": phase})
        self.artifacts.put(run_id, f"alignment_{phase.lower()}", "alignment_checker", value)
        if value.get("verdict") != "pass":
            return ("repair", f"boundary alignment failed after {phase}")
        return None

    def _maybe_start_job(self, run_id, packet, broker):
        """Long suites run detached. The run waits without spending tokens."""
        if not self.live:
            return None
        raw_commands = (packet.get("plan") or {}).get("verification_commands")
        if not raw_commands:
            return None
        if broker is None:
            raise ToolDenied("detached test jobs require the policy tool broker")
        if broker.isolated_runner is None:
            raise ToolDenied("test verification requires an isolated execution backend (Docker)")
        if not isinstance(raw_commands, list):
            raise ToolDenied("verification commands must be nonempty argv arrays")
        commands = raw_commands
        if len(commands) > 6:
            raise ToolDenied("verification command count exceeds ceiling")
        validated_argvs: list[list[str]] = []
        for command in commands:
            if not isinstance(command, (list, dict)):
                raise ToolDenied("verification commands must be nonempty argv arrays")
            spec = command_spec(command)
            argv = spec.get("argv")
            if not isinstance(argv, list) or not argv or any(not isinstance(arg, str) for arg in argv):
                raise ToolDenied("verification commands must be nonempty argv arrays")
            validated_argvs.append(argv)
        plan_hash = self.state.get(run_id).get("plan_hash")
        write_epoch = sha256_text(
            canonical_json(
                [
                    op["operation_id"]
                    for op in self.state.completed_tool_operations(run_id)
                    if op["tool"] in {"filesystem.write", "patch.apply"}
                ]
            )
        )
        existing = packet.get("job_evidence") or {}
        if existing.get("plan_hash") == plan_hash and existing.get("write_epoch") == write_epoch:
            return None
        gateway = PolicyGateway(broker, self.state, self.policies, True, deadline=self.resource_limits.get("deadline"))
        results = []
        for idx, argv in enumerate(validated_argvs):
            results.append(
                gateway.execute(
                    run_id,
                    "test_executor",
                    "TEST_EXECUTE",
                    "tests.run",
                    {"argv": argv, "timeout": 900},
                    plan_hash=plan_hash,
                    operation_id=f"{run_id}:verify:{plan_hash}:{write_epoch}:{idx}",
                )
            )
        packet["job_evidence"] = {"isolated": True, "plan_hash": plan_hash, "write_epoch": write_epoch, "commands": results}
        return None

    def _collect_job(self, run_id):
        active = [j for j in self.state.jobs(run_id) if j["state"] in ("pending", "running")]
        if not active:
            finished = [j for j in self.state.jobs(run_id) if j["state"] not in ("pending", "running")]
            return self.jobs.evidence(finished[0]["job_id"]) if finished else {}
        job = self.jobs.poll(active[0]["job_id"])
        if job["state"] in ("pending", "running"):
            return None
        return self.jobs.evidence(job["job_id"])

    def _await_human(self, run_id, subject_hash):
        if not subject_hash:
            raise ValueError("cannot wait for approval without a subject hash")
        self.state.transition_status(run_id, Phase.WAITING_HUMAN.value, RunStatus.WAITING_HUMAN,
                                     {"approval": subject_hash}, f"{run_id}:WAIT:{subject_hash}")
        return self.state.get(run_id)

    def _halt(self, run_id, reason, detail):
        self.state.transition(run_id, Phase.FAILED.value, {"reason": reason, "detail": detail},
                              f"{run_id}:FAILED:{reason}:{int(time.time())}")
        self.state.set_status(run_id, RunStatus.FAILED)
        return self.state.get(run_id)

    def _repair(self, run_id, phase, reason, packet, depth, *, command_preflight=False):
        """Bounded repair: diagnose, last-chance frontier, then retry or stop."""
        if self.state.get(run_id)["status"] == RunStatus.RECONCILIATION_REQUIRED.value:
            return self.state.get(run_id)
        plan_obj = packet.get("plan") or self.artifacts.load(run_id, "plan")
        if self.live and phase == "TEST_EXECUTE" and isinstance(plan_obj, dict) and "change_units" in plan_obj and not plan_obj.get("change_units"):
            test_exec = packet.get("test_execute") or self.artifacts.load(run_id, "test_execute") or {}
            return self._halt(
                run_id,
                "noop_check_failed",
                {
                    "phase": phase,
                    "reason": reason,
                    "detail": "The plan said nothing needs changing, but its check failed. The problem is still there. Start a new run.",
                    "failed_commands": test_exec.get("commands") or [],
                },
            )
        fingerprint=sha256_text(canonical_json({"phase":phase,"reason":reason,"plan":packet.get("plan"),
            "failed_artifact":packet.get(phase.lower()),
            "evidence":[op["operation_id"] for op in self.state.completed_tool_operations(run_id)]}))
        feedback_kind="repair_input_"+phase.lower()
        previous_input=self.artifacts.load(run_id,feedback_kind) or {}
        if previous_input.get("fingerprint")==fingerprint:
            return self._halt(run_id,"missing_repair_input",{"phase":phase,"reason":reason,
                "detail":"Unchanged failed artifact and evidence; supply the missing input instead of repeating inference."})
        self.artifacts.put(run_id,feedback_kind,"runtime",{"fingerprint":fingerprint,"reason":reason})
        if phase == "PLAN_REVIEW":
            previous = self.artifacts.load(run_id, "repair_feedback") or {}
            current_plan = packet.get("plan") or {}
            plan_fingerprint = sha256_text(canonical_json(current_plan))
            feedback = {"phase": phase, "reason": reason, "plan_fingerprint": plan_fingerprint,
                        "review": packet.get("plan_review")}
            self.artifacts.put(run_id, "repair_feedback", "orchestrator", feedback)
            packet["repair_reason"] = feedback
        else:
            feedback={"phase":phase,"reason":reason,"failed_artifact":packet.get(phase.lower())}
            self.artifacts.put(run_id,"repair_feedback","orchestrator",feedback)
            packet["repair_reason"]=feedback
        max_cycles = int(self.config.get("acceptance", {}).get("max_repair_cycles", 2))
        cycles = self.state.bump_repair(run_id)
        profile = self.state.get(run_id)["profile"] or "M"
        sizing = self.artifacts.load_all(run_id).get("sizing") or {}
        workflow = phases_for(sizing.get("workflow") or profile)
        self.state.transition(run_id, Phase.DIAGNOSE.value, {"phase": phase, "reason": reason, "cycle": cycles},
                      f"{run_id}:DIAGNOSE:{phase}:{cycles}")
        diagnosis = None
        if command_preflight:
            diagnosis = {"failure_class":"plan", "first_failing_signal": reason,
                         "evidence":[{"label":"VERIFIED", "claim":reason, "locator":"runtime verifier preflight"}],
                         "recommended_action":"repair", "target_phase":"PLAN",
                         "rationale":"Correct the rejected argv and preserve the other frozen requirements.",
                         "unknowns":[]}
            self.artifacts.put(run_id, "diagnosis", "runtime", diagnosis)
            packet["diagnosis"] = diagnosis
        else:
            try:
                diagnosis = self._invoke(run_id, "failure_diagnostician", "DIAGNOSE", packet, 0, profile, None,
                                         {"failure": reason, "phase": phase,
                                          "evidence": {"failed_artifact":packet.get(phase.lower()),
                                            "recent_tool_calls":[{key:redact(call.get(key)) for key in ("role","phase","tool","arguments","decision","reason")}
                                                for call in self.state.tool_calls(run_id,limit=1000)[-12:]],
                                            "saved_execution":self._audited_execution_evidence(run_id,"failure_diagnostician")}})
                self.artifacts.put(run_id, "diagnosis", "failure_diagnostician", diagnosis)
                packet["diagnosis"] = diagnosis
            except ReconciliationRequired:
                return self.state.get(run_id)
            except Exception as exc:
                logger.warning("failure_diagnostician failed for run %s (phase %s): %s: %s",
                               run_id, phase, type(exc).__name__, exc, exc_info=True)
                failure_class = "plan" if phase in ("PLAN", "PLAN_REVIEW", "DECIDE") else "implementation"
                diagnosis = {
                    "failure_class": failure_class,
                    "first_failing_signal": str(reason)[:300],
                    "evidence": [{"claim": f"Phase {phase} failed: {reason}", "locator": f"phase:{phase}", "label": "VERIFIED"}],
                    "recommended_action": "repair",
                    "target_phase": phase,
                    "rationale": f"Fallback diagnosis generated after diagnostician error: {type(exc).__name__}: {exc}",
                    "unknowns": [f"Diagnostician invocation error: {exc}"],
                }
                self.artifacts.put(run_id, "diagnosis", "failure_diagnostician_fallback", diagnosis)
                packet["diagnosis"] = diagnosis

        if cycles > max_cycles or depth >= max_cycles:
            # Exhausted: do not spend frontier — advice cannot change this run.
            return self._halt(run_id, "repair_budget", {"phase": phase, "reason": reason, "cycles": cycles})
        if diagnosis and diagnosis.get("recommended_action") == "stop":
            return self._halt(run_id, "diagnostic_stop", {"phase": phase, "reason": reason})

        # Last chance: one frontier call (if authorized) so advice is in packet for the retry.
        if cycles == max_cycles and not command_preflight:
            try:
                self._maybe_frontier(run_id, phase, reason, packet, profile, cycles)
            except ReconciliationRequired:
                return self.state.get(run_id)

        target = REPAIR_TARGET.get(phase, phase)
        if target not in workflow:
            target = phase if phase in workflow else workflow[0]
        index = workflow.index(target) if target in workflow else 0
        predecessor = workflow[max(0, index - 1)]
        self.state.transition(run_id, predecessor, {"repair_target": target, "repair": reason, "cycle": cycles},
                      f"{run_id}:REPAIR:{phase}:{cycles}")
        # Store the last completed predecessor so the target artifact is regenerated, not patched.
        return self.run(run_id, _depth=depth + 1)

    def _maybe_frontier(self, run_id, phase, reason, packet, profile, cycles):
        if not self.live:
            return None
        row = self.state.get(run_id)
        trigger = "two_failed_repair_cycles" if cycles >= 2 else "unresolved_architecture_choice"
        ok, why = authorize_frontier(trigger, lower_tier_attempts=cycles,
                                     calls_used=int(row.get("frontier_calls") or 0),
                                     max_calls=int(self.budgets["profiles"][profile].get("frontier_calls", 0)))
        if not ok:
            self.artifacts.put(run_id, "frontier_denied", "orchestrator", {"trigger": trigger, "reason": why})
            return None
        brief = compress_decision_brief(
            question=f"How should {phase} be resolved after {cycles} failed repair cycles?",
            options=[u.get("summary", "") for u in ((packet.get("plan") or {}).get("change_units") or [])][:5],
            evidence={"reason": reason, "diagnosis": packet.get("diagnosis")},
            constraints=(packet.get("decide") or {}).get("invariants", []),
            criterion=(packet.get("decide") or {}).get("acceptance_criteria", []))
        try:
            advice = self._invoke(run_id, "frontier_advisor", "ESCALATED", {"decision_brief": brief}, 0, profile, None)
        except ReconciliationRequired:
            raise
        except Exception:
            return None
        self.state.bump_frontier(run_id)
        self.artifacts.put(run_id, "frontier_advice", "frontier_advisor", advice)
        packet["frontier_advice"] = advice
        return advice

    # --- support ------------------------------------------------------
    def _register_network(self, broker):
        policy = self.policies.get("network_policy", {})
        if not policy.get("read_only_web_enabled"):
            return
        client = WebClient(policy, self.secrets)
        def guard(fn):
            def call(args):
                try:
                    return fn(args)
                except NetworkDenied as exc:
                    return {"error": "network_denied", "message": str(exc)}
            return call
        broker.register("web.fetch", guard(client.fetch))
        broker.register("web.search", guard(client.search))
        self._register_github(broker)

    def _register_github(self, broker):
        from .github_remote import (
            GitHubRemoteError,
            list_pulls,
            parse_github_https_url,
            repo_metadata,
            resolve_github_token,
        )

        # Registering a capability is not authorization to acquire a secret.
        def meta(args):
            try:
                owner = args.get("owner")
                repo = args.get("repo")
                if args.get("url"):
                    owner, repo, _ = parse_github_https_url(args["url"])
                if not owner or not repo:
                    return {"error": "missing_owner_or_repo"}
                return repo_metadata(owner, repo, token=resolve_github_token(self.secrets))
            except GitHubRemoteError as exc:
                return {"error": "github_denied", "message": str(exc)}

        def pulls(args):
            try:
                owner = args.get("owner")
                repo = args.get("repo")
                if args.get("url"):
                    owner, repo, _ = parse_github_https_url(args["url"])
                if not owner or not repo:
                    return {"error": "missing_owner_or_repo"}
                return list_pulls(
                    owner,
                    repo,
                    state=args.get("state") or "open",
                    token=resolve_github_token(self.secrets),
                    per_page=int(args.get("per_page") or 20),
                )
            except GitHubRemoteError as exc:
                return {"error": "github_denied", "message": str(exc)}

        broker.register("github.repo.metadata", meta)
        broker.register("github.pull.list", pulls)

    def _rebuild_packet(self, run_id, row, profile):
        """Working context is projected from durable evidence, never from memory."""
        stored = self.artifacts.load_all(run_id)
        packet = {"ORIGINAL_REQUEST": row["request"], "task_anchor": row["request"], "request": row["request"],
                  "repo": row["repo"], "profile": profile,
                  "permissions": {"live": self.live, "writes_require_approval": bool(self.approvals_required)}}
        for kind, payload in stored.items():
            packet[kind] = payload
        if "research" in stored:
            packet["research_digest"] = ctx.research_digest(stored["research"].get("cards", []))
        if "repair_feedback" in stored:
            packet["repair_reason"] = stored["repair_feedback"]
        plan = stored.get("plan") or {}
        if plan.get("file_allowlist"):
            packet["file_allowlist"] = plan["file_allowlist"]
        if plan:
            packet["plan_summary"] = ctx.plan_summary(plan)
            packet["verification_commands"] = list(plan.get("verification_commands") or [])
            packet["plan_slice"] = list(plan.get("change_units") or [])
        implement = stored.get("implement")
        if implement:
            packet["implement_summary"] = ctx.implement_summary(implement)
        if "diff" in stored:
            summary = ctx.diff_summary(stored["diff"])
            if summary is not None:
                packet["diff_summary"] = summary
        if row.get("plan_hash"):
            packet["plan_hash"] = row["plan_hash"]
        decide = stored.get("decide") or {}
        if decide.get("acceptance_criteria"):
            packet["acceptance_criteria"] = decide["acceptance_criteria"]
        if decide.get("invariants"):
            packet["constraints"] = decide["invariants"]
        contract = stored.get("mission_contract") or {}
        held_out = list(contract.get("held_out_paths") or self.config.get("held_out_paths") or ())
        if held_out:
            packet["held_out_paths"] = held_out
        return packet


def _git_state(repo: Path):
    try:
        rev = subprocess.run(["git", "rev-parse", "HEAD"], cwd=repo, capture_output=True, text=True, timeout=20)
        status = subprocess.run(["git", "status", "--porcelain"], cwd=repo, capture_output=True, text=True, timeout=20)
    except (OSError, subprocess.SubprocessError):
        return None, None
    if rev.returncode:
        return None, None
    return rev.stdout.strip(), sha256_text(status.stdout or "")
