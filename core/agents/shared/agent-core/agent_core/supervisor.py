"""Durable orchestration facade. Engines retain policy and workflow authority."""
from __future__ import annotations

from .workspace_paths import package_path
from pathlib import Path
import sqlite3
import uuid
from .contracts import ContractDenied
from .lifecycle import RunLock, RunBusy, ReconciliationRequired
from .runtime_authority import repository_root, runtime_snapshot
from .sessions import SessionStore, TERMINAL, digest
from .engine_adapters import DailyCoderAdapter, ResearchForgeAdapter
from .providers.http import ProviderError


class Supervisor:
    def __init__(self, directory=None, repository=None, *, adapters=None, readonly=False):
        self.repository=Path(repository).resolve() if repository else repository_root()
        self.directory=Path(directory or self.repository/".agentnexus").resolve()
        self.store=SessionStore(self.directory/"sessions.sqlite", readonly=readonly)
        self.adapters=adapters if adapters is not None else {
            "daily-coder":DailyCoderAdapter(package_path(self.repository, "agents/coding/daily-coder-ecosystem")),
            "research-forge":ResearchForgeAdapter(package_path(self.repository, "agents/research/research-forge"))}

    def new_session(self, identity="local", project=None, profile="default"):
        return self.store.new_session(identity,project,profile)
    def sessions(self): return self.store.sessions()
    def runs(self,engine=None,session_id=None,limit=50):
        return [self.status(r["run_id"]) for r in self.store.runs(engine,session_id,limit)]

    def create_run(self,session_id,engine,request,workspace,live=False, *, parent_id=None,idempotency_key=None,provider=None,limit_usd=5.0,limit_tokens=80000,unlimited_budget=False,deadline=None,_imported=False,memory_binding=None,context_variant="baseline",context_evaluation=False,reference_documents=(),recoverable=False,exact_create=False):
        if engine not in self.adapters: raise ContractDenied("unknown or unavailable execution engine")
        workspace=Path(workspace).resolve()
        session=next((s for s in self.sessions() if s["session_id"]==session_id),None)
        if not session: raise KeyError(session_id)
        if session["project"] and not workspace.is_relative_to(Path(session["project"])): raise ContractDenied("workspace outside session project")
        if engine == "research-forge" and isinstance(request,str): request={"topic":request,"objective":request}
        if engine == "daily-coder" and not isinstance(request,str): raise ValueError("coding request must be text")
        if engine == "research-forge" and not isinstance(request,dict): raise ValueError("research request must be an object")
        provider=provider or ("codex_cli" if live and engine=="daily-coder" else "mock")
        if live and provider == "mock" and engine == "daily-coder": raise ContractDenied("live coding cannot use the simulation provider")
        if exact_create and (not live or engine != "daily-coder"):
            raise ValueError("exact create requires a live Daily Coder run")
        request_digest = None
        if recoverable:
            if not idempotency_key or parent_id or _imported or memory_binding is not None or reference_documents:
                raise ValueError("recoverable creation requires a root request and an operation key")
            request_digest = digest({
                "engine": engine, "request": request, "workspace": str(workspace), "live": live,
                "provider": provider, "limit_usd": limit_usd, "limit_tokens": limit_tokens,
                "deadline": deadline, "unlimited_budget": unlimited_budget,
                "context_variant": context_variant, "context_evaluation": context_evaluation,
                **({"exact_create": True} if exact_create else {}),
            })
            saved = self.store.recover_run(session_id, idempotency_key, request_digest)
            if saved:
                return self.status(saved["run_id"])
        if not workspace.is_dir():
            raise ValueError("workspace must exist")
        if unlimited_budget:
            if engine!="daily-coder" or not live or provider!="codex_cli" or parent_id is not None or limit_tokens!=80000:
                raise ContractDenied("unlimited budget requires a new root live Codex subscription run without a separate token ceiling")
            # SQLite and reservation records require an integer. This is an
            # accounting representation, not an operational task budget.
            limit_tokens=10**12
        snapshot=self.adapters[engine].snapshot(workspace,live,provider)
        snapshot["provider"]=provider if engine == "daily-coder" else ("live" if live else "mock")
        if exact_create: snapshot["exact_create"] = True
        if unlimited_budget:snapshot["budget_policy"]="unlimited_subscription_v1"
        if memory_binding is not None:
            from .memory_runtime import pin_binding
            snapshot.update(pin_binding(memory_binding,session,workspace,engine))
        from .context_runtime import context_pin
        if context_variant != "baseline" and not context_evaluation:
            raise ContractDenied("bounded context is evaluation-only until its qualification gate passes")
        snapshot.update(context_pin(context_variant))
        snapshot["context_evaluation"] = bool(context_evaluation)
        if reference_documents:
            if engine!="daily-coder" or not context_evaluation or context_variant!="bounded-context-v1":
                raise ContractDenied("supplied references require an explicit coding-context evaluation")
            from .reference_context import pin_references
            snapshot["reference_documents"]=pin_references(reference_documents,workspace,self.repository)
            snapshot["document_strategy"]={"version":1,"strategy":"supplied-plan-v1","production_activated":False}
        registry=runtime_snapshot().snapshot_id
        row=self.store.create_run(session_id,engine,request,workspace,snapshot,registry,parent_id=parent_id,task_key=idempotency_key,limit_usd=limit_usd,limit_tokens=limit_tokens,deadline=deadline,live=live,imported=_imported,request_digest=request_digest)
        return self.status(row["run_id"])

    def _current(self,row):
        from .routing_runtime import PIN_FIELDS
        options={"pinned":row["snapshot"]} if PIN_FIELDS <= set(row["snapshot"]) else {}
        snapshot=self.adapters[row["engine"]].snapshot(row["workspace"],row["live"],row["snapshot"]["provider"],**options)
        snapshot["provider"]=row["snapshot"]["provider"]
        if row["snapshot"].get("exact_create"): snapshot["exact_create"] = True
        if row["snapshot"].get("budget_policy"):
            if row["snapshot"]["budget_policy"]!="unlimited_subscription_v1" or row["snapshot"]["provider"]!="codex_cli" or not row["live"]:
                raise ContractDenied("invalid unlimited budget policy pin")
            snapshot["budget_policy"]="unlimited_subscription_v1"
        from .routing_runtime import PIN_FIELDS,load_model_settings
        if PIN_FIELDS <= set(row["snapshot"]):
            snapshot.update(load_model_settings(self.repository,pinned=row["snapshot"]))
        from .memory_runtime import check_binding
        check_binding(row["snapshot"])
        for field in ("memory_binding","memory_binding_path","memory_binding_hash","memory_store_id"):
            if field in row["snapshot"]:snapshot[field]=row["snapshot"][field]
        if "context_policy" in row["snapshot"]:
            from .context_runtime import context_pin
            expected=context_pin(row["snapshot"]["context_policy"]["variant"])
            if any(row["snapshot"].get(k)!=v for k,v in expected.items()): raise ContractDenied("context policy pin changed")
            snapshot.update(expected)
            snapshot["context_evaluation"]=row["snapshot"].get("context_evaluation",False)
        if row["snapshot"].get("reference_documents"):
            from .reference_context import pin_references
            expected=pin_references([x["path"] for x in row["snapshot"]["reference_documents"]],row["workspace"],self.repository)
            if expected!=row["snapshot"]["reference_documents"]:
                raise ContractDenied("supplied reference changed; start a new run")
            snapshot["reference_documents"]=expected
            snapshot["document_strategy"]=row["snapshot"]["document_strategy"]
        return snapshot,runtime_snapshot().snapshot_id

    def status(self,key):
        row=self.store.get_run(key)
        events=self.store.events(row["run_id"])
        row["execution_started"]=any(e["kind"] == "status" and e["payload"].get("engine_dispatch") for e in events)
        row["accounting"]=self.store.accounting(row["run_id"])
        subscription=row["snapshot"].get("provider")=="codex_cli"
        # Existing USD buckets represent API cash exposure. Subscription value
        # remains unknown even when all reported tokens have been reconciled.
        row["accounting"]["known_api_cash_usd"]=sum(row["accounting"][k] for k in ("estimated_usd","reported_usd","reconciled_usd"))
        with self.store.connect() as connection:
            descendants=connection.execute("WITH RECURSIVE children(id) AS (SELECT ? UNION ALL SELECT runs.run_id FROM runs JOIN children ON runs.parent_id=children.id) SELECT snapshot FROM runs JOIN children ON runs.run_id=children.id",(row["run_id"],)).fetchall()
        import json
        subscription=subscription or any(json.loads(child["snapshot"]).get("provider")=="codex_cli" for child in descendants)
        row["accounting"]["total_cost_usd"]=None if subscription or row["accounting"]["usage_status"]=="unknown" else row["accounting"]["known_api_cash_usd"]
        row["accounting"]["billing_kind"]="chatgpt_subscription" if subscription else "api"
        row["artifacts"]=self.store.artifacts(row["run_id"])
        row["cancelled"]=row["status"] == "CANCELLED"
        row["acknowledged"]=row["cancelled"] if row["cancel_requested"] else row["execution_started"]
        checkpoint=self.store.latest_checkpoint(row["run_id"])
        if checkpoint:
            row["phase"]=checkpoint.get("phase")
            row["pending_approvals"]=checkpoint.get("pending_approvals",[])
            row["result"]=checkpoint.get("result")
            row["memory"]=checkpoint.get("memory")
            if row["engine"] == "research-forge" and row["status"] == "WAITING_HUMAN":
                state = checkpoint.get("state") or {}
                result = checkpoint.get("result") or {}
                clarification = state.get("clarification") or result.get("clarification")
                if clarification:
                    row["pending_clarification"] = clarification
        return row

    def inspect_provider_call_recovery(self,key):
        """Inspect unknown inference exposure without asserting rejection or zero usage."""
        import json
        row=self.store.get_run(key)
        if row['engine']!='daily-coder': raise ContractDenied('provider recovery requires Daily Coder')
        native_db=package_path(self.repository, "agents/coding/daily-coder-ecosystem/.daily-coder/state.sqlite")
        with sqlite3.connect(native_db.resolve().as_uri()+'?mode=ro',uri=True) as connection:
            connection.row_factory=sqlite3.Row
            native=connection.execute('SELECT status FROM runs WHERE run_id=?',(row['run_id'],)).fetchone()
            invocations=[dict(item) for item in connection.execute(
                'SELECT idem_key,status,input_tokens,output_tokens FROM invocations WHERE run_id=?',(row['run_id'],))]
            artifacts=[dict(item) for item in connection.execute(
                "SELECT hash,path FROM artifacts WHERE run_id=? AND kind='provider_failure'",(row['run_id'],))]
        failures=[]
        for artifact in artifacts:
            path=Path(artifact['path']).resolve()
            if not path.is_relative_to(native_db.parent/'artifacts'): continue
            try:
                body=json.loads(path.read_text())
                # Preserve the receipt reference; never accept model prose as remote-outcome proof.
                failures.append({'artifact_hash':artifact['hash'],'evidence':body.get('payload',{})})
            except (OSError,ValueError):
                failures.append({'artifact_hash':artifact['hash'],'error':'unreadable_provider_failure'})
        calls=self.store.pending_calls(row['run_id'])
        completed=[item for item in invocations if item['status']=='ok']
        return {'run_id':row['run_id'],'kind':'provider-call','supervisor_status':row['status'],
                'native_status':native['status'] if native else 'missing','eligible':False,'already_closed':False,
                'pending_calls':[{'call_id':call['call_id'],'state':call['state'],
                                  'estimated_tokens':call['estimated_tokens'],'reported_tokens':call['tokens']} for call in calls],
                'reported_tokens':sum((item['input_tokens'] or 0)+(item['output_tokens'] or 0) for item in completed) if completed else None,
                'provider_failures':failures,'disposition':'retain_unknown_exposure',
                'reason':'No verified remote-outcome settlement is available; reservation remains held.',
                'recovery_requirements':['Prove no active provider process or turn remains.',
                    'Obtain definite rejection evidence or provider completion and usage evidence tied to the exact invocation.',
                    'Settle through a reviewed idempotent recovery operation; never edit accounting rows manually.']}

    def inspect_historical_read_recovery(self,key):
        """Inspect legacy read recovery without loading current engine source or migrating its DB."""
        row=self.store.get_run(key)
        if row["engine"]!="daily-coder" or row["legacy_id"]!=row["run_id"]:
            raise ContractDenied("recovery requires a native Daily Coder run with matching identity")
        native_db=package_path(self.repository, "agents/coding/daily-coder-ecosystem/.daily-coder/state.sqlite")
        if not native_db.is_file(): raise ContractDenied("native run database missing")
        with sqlite3.connect(native_db.resolve().as_uri()+"?mode=ro",uri=True) as c:
            c.row_factory=sqlite3.Row
            native=c.execute("SELECT run_id,status,phase,plan_hash FROM runs WHERE run_id=?",(row["run_id"],)).fetchone()
            operations=[dict(r) for r in c.execute("SELECT operation_id,tool,state,result FROM tool_operations WHERE run_id=?",(row["run_id"],))]
            invocations=[dict(r) for r in c.execute("SELECT status,input_tokens,output_tokens FROM invocations WHERE run_id=?",(row["run_id"],))]
            reservations=[dict(r) for r in c.execute("SELECT state,actual_tokens FROM budget_reservations WHERE run_id=?",(row["run_id"],))]
            active_jobs=c.execute("SELECT COUNT(*) FROM jobs WHERE run_id=? AND state IN ('pending','running','cancel_requested')",(row["run_id"],)).fetchone()[0]
            pending_approvals=c.execute("SELECT COUNT(*) FROM approvals WHERE run_id=? AND state='pending'",(row["run_id"],)).fetchone()[0]
        calls=self.store.pending_calls(row["run_id"])
        with self.store.connect() as c:
            all_calls=[dict(r) for r in c.execute("SELECT * FROM calls WHERE run_id=?",(row["run_id"],))]
            descendants=c.execute("SELECT COUNT(*) FROM runs WHERE parent_id=?",(row["run_id"],)).fetchone()[0]
        pending=[o for o in operations if o["state"]=="pending"]
        abandoned=[o for o in operations if o["state"]=="abandoned"]
        candidate=pending[0] if len(pending)==1 else abandoned[0] if len(abandoned)==1 else None
        tokens=sum(i["input_tokens"]+i["output_tokens"] for i in invocations if i["status"]=="ok")
        settled=sum(r["actual_tokens"] or 0 for r in reservations if r["state"]=="settled")
        native_ready=bool(native and native["plan_hash"] is None and
                          ((native["status"]=="RECONCILIATION_REQUIRED" and len(pending)==1 and not abandoned) or
                           (native["status"]=="CANCELLED" and not pending and len(abandoned)==1)) and
                          candidate and candidate["tool"]=="filesystem.read" and candidate["result"] is None and
                          all(o["state"] in {"completed","failed","pending","abandoned"} for o in operations) and
                          len(invocations)==1 and invocations[0]["status"]=="ok" and
                          len(reservations)==1 and reservations[0]["state"]=="settled" and
                          settled==tokens and tokens>0 and not active_jobs and not pending_approvals)
        supervisor_ready=(row["status"]=="RECONCILIATION_REQUIRED" and len(all_calls)==1 and
                          len(calls)==1 and calls[0]["state"]=="unknown" and not descendants)
        already_closed=(row["status"]=="CANCELLED" and len(all_calls)==1 and
                        all_calls[0]["state"]=="settled" and all_calls[0]["tokens"]==tokens and
                        native and native["status"]=="CANCELLED" and len(abandoned)==1)
        return {"run_id":row["run_id"],"eligible":bool(native_ready and supervisor_ready),
                "already_closed":bool(already_closed),"native_status":native["status"] if native else "missing",
                "supervisor_status":row["status"],"operation_id":candidate["operation_id"] if candidate else None,
                "pending_operations":[o["operation_id"] for o in pending],"abandoned_operations":[o["operation_id"] for o in abandoned],
                "reported_tokens":tokens,"settled_native_tokens":settled,
                "supervisor_calls":[{"call_id":x["call_id"],"state":x["state"],"estimated_tokens":x["estimated_tokens"],"tokens":x["tokens"]} for x in all_calls],
                "active_jobs":active_jobs,"pending_approvals":pending_approvals,
                "reason":None if native_ready and supervisor_ready or already_closed else "historical recovery predicates did not all hold"}

    def recover_historical_read(self,key,*,commit=False):
        """Append an audited abandonment and cancellation after a locked reinspection."""
        if not commit: return self.inspect_historical_read_recovery(key)
        row=self.store.get_run(key)
        native_db=package_path(self.repository, "agents/coding/daily-coder-ecosystem/.daily-coder/state.sqlite")
        with RunLock(self.directory/"locks",row["root_id"]):
            with RunLock(native_db.parent/"run-locks",str(native_db.resolve())+":"+row["run_id"]):
                report=self.inspect_historical_read_recovery(key)
                if report["already_closed"]: return report
                if not report["eligible"]: raise ReconciliationRequired(report["reason"])
                from daily_coder.state_store import StateStore
                native=StateStore(native_db)
                native.abandon_historical_read_and_cancel(row["run_id"],report["operation_id"],report["reported_tokens"])
                self.store.close_recovered_read(row["run_id"],report["supervisor_calls"][0]["call_id"],
                                                report["operation_id"],report["reported_tokens"])
                return self.inspect_historical_read_recovery(key)

    def _record_memory(self,row,result):
        if not row["snapshot"].get("memory_binding"):return result
        from .memory_runtime import ingest_checkpoint
        try:return {**result,"memory":ingest_checkpoint(row,result)}
        except (ContractDenied,ValueError,KeyError,OSError,sqlite3.Error) as exc:
            # Settle known provider usage, but do not claim successful retention.
            return {**result,"status":"BLOCKED","memory":{"error":type(exc).__name__,"detail":"authorized draft ingestion failed; retry memory explicitly"}}

    def _settle(self,row,call_id,result):
        result=self._record_memory(row,result)
        usage=result.get("usage") or {}
        subscription=(row["snapshot"].get("provider")=="codex_cli" and bool(row["snapshot"].get("codex_configuration_hash"))
                      and usage.get("billing_kind")=="chatgpt_subscription" and usage.get("known_api_cash_usd")==0)
        usd_value=usage.get("known_api_cash_usd") if subscription else usage.get("usd")
        if usage.get("unknown") or usd_value is None or usage.get("tokens") is None or result.get("status") == "RECONCILIATION_REQUIRED":
            # A tool may need reconciliation after a completed provider call.
            # Keep its reported tokens visible while retaining the unproven
            # remainder of this supervisor reservation as unknown exposure.
            accounted=self.store.accounting(row["run_id"],descendants=False)
            known_delta=max(0,int(usage["tokens"])-accounted["tokens"]) if usage.get("tokens") is not None else 0
            self.store.finish_call(call_id,"unknown",tokens=known_delta,
                                   usd=0.0,usage_status="reported" if known_delta else "unknown")
            self.store.checkpoint(row["run_id"],result,result.get("artifacts",()))
            return self.status(row["run_id"])
        # Engine reports are cumulative; reserve/settle each supervisor segment
        # using its delta so approval/resume cannot double-count previous calls.
        accounting=self.store.accounting(row["run_id"],descendants=False)
        previous_tokens=accounting["tokens"]
        previous_usd=sum(accounting[k] for k in ("estimated_usd","reported_usd","reconciled_usd"))
        tokens=usage.get("tokens")
        if tokens is None: tokens=row["limit_tokens"]
        tokens=max(0,int(tokens)-previous_tokens)
        usd=max(0,float(usd_value)-previous_usd)
        pending=next(c for c in self.store.pending_calls(row["run_id"]) if c["call_id"]==call_id)
        overrun=tokens > pending["estimated_tokens"] or usd > pending["estimated_usd"] + 1e-9
        self.store.finish_call(call_id,"confirmed",tokens=tokens,usd=usd,usage_status=usage.get("usage_status","estimated"))
        if overrun:
            result={**result,"status":"BLOCKED","budget_overrun":True}
        self.store.checkpoint(row["run_id"],result,result.get("artifacts",()))
        if self.store.get_run(row["run_id"])["cancel_requested"]:
            if result.get("status") in TERMINAL:
                try: self.store.acknowledge_cancel(row["run_id"])
                except ValueError: self.store.update(row["run_id"],"CANCEL_REQUESTED")
            else: self.store.update(row["run_id"],"CANCEL_REQUESTED")
        else: self.store.update(row["run_id"],result.get("status","BLOCKED"))
        return self.status(row["run_id"])

    def execute(self,key,answers=None):
        row=self.store.get_run(key); key=row["run_id"]
        with RunLock(self.directory/"locks",row["root_id"]):
            row=self.store.get_run(key)
            if row["status"] in TERMINAL: return self.status(key)
            if (row.get("provenance") or {}).get("imported") and row["completeness"] != "complete":
                self.store.update(key,"RECONCILIATION_REQUIRED",payload={"reason":"incomplete imported execution cannot replay"})
                return self.status(key)
            adapter=self.adapters[row["engine"]]
            try:
                snapshot,registry=self._current(row)
                self.store.check_pin(key,snapshot,registry)
            except (ContractDenied,ValueError,ProviderError) as exc:
                self.store.update(key,"BLOCKED",payload={"reason":exc.category if isinstance(exc,ProviderError) else str(exc)})
                return self.status(key)
            if row["cancel_requested"]: return self._cancel_idle(row,adapter)
            pending=self.store.pending_calls(key)
            if pending:
                result=adapter.inspect(row)
                # Only an engine-accepted terminal/human checkpoint with known
                # usage can reconcile an interrupted supervisor segment.
                if result.get("status") in TERMINAL | {"WAITING_HUMAN"} and not (result.get("usage") or {}).get("unknown"):
                    self._settle(row,pending[0]["call_id"],result)
                    return self.status(key)
                self.store.finish_call(pending[0]["call_id"],"unknown")
                return self.status(key)
            if row["status"] == "RECONCILIATION_REQUIRED": return self.status(key)
            if row["status"] == "RUNNING" and row["legacy_id"]:
                result=adapter.inspect(row)
                if result.get("status") in TERMINAL | {"WAITING_HUMAN"} and not (result.get("usage") or {}).get("unknown"):
                    result=self._record_memory(row,result)
                    self.store.checkpoint(key,result,result.get("artifacts",()))
                    self.store.update(key,result["status"])
                    return self.status(key)
            subscription=row["snapshot"].get("provider")=="codex_cli" and bool(row["snapshot"].get("codex_configuration_hash"))
            if row["limit_tokens"] <= 0 or (row["limit_usd"] <= 0 and not subscription):
                self.store.update(key,"BLOCKED",payload={"reason":"resource ceiling exhausted before dispatch"})
                return self.status(key)
            spent=self.store.accounting(row["root_id"])
            own=self.store.accounting(key,descendants=False)
            root=self.store.get_run(row["root_id"])
            available_tokens=max(0,root["limit_tokens"]-spent["tokens"]-spent["reserved_tokens"])
            available_usd=max(0,root["limit_usd"]-sum(spent[k] for k in ("estimated_usd","reported_usd","reconciled_usd","reserved_usd")))
            tokens=max(0,row["limit_tokens"]-own["tokens"])
            usd=0.0 if subscription else max(0,row["limit_usd"]-sum(own[k] for k in ("estimated_usd","reported_usd","reconciled_usd")))
            if tokens <= 0 or (usd <= 0 and not subscription) or tokens > available_tokens or usd > available_usd + 1e-9:
                self.store.update(key,"BLOCKED",payload={"reason":"parent headroom cannot cover native remaining resource grant"})
                return self.status(key)
            if not row["legacy_id"]:
                alias=adapter.create(row)
                self.store.set_alias(key,alias,provenance={"engine":row["engine"],"created_by":"supervisor"})
                row=self.store.get_run(key)
                self.store.checkpoint(key,{"phase":"prepared","engine_id":alias,"configuration_hash":row["config_hash"]})
            call_id=str(uuid.uuid4())
            try:
                self.store.begin_call(key,call_id,tokens,usd)
            except ValueError as exc:
                self.store.update(key,"BLOCKED",payload={"reason":str(exc)})
                return self.status(key)
            self.store.update(key,"RUNNING",payload={"engine_dispatch":True,"call_id":call_id})
            try:
                result=adapter.execute(row,answers)
            except (ContractDenied,ReconciliationRequired):
                result=adapter.inspect(row)
                if result.get("status") not in TERMINAL | {"WAITING_HUMAN"}: result["status"]="RECONCILIATION_REQUIRED"; result.setdefault("usage",{})["unknown"]=True
            except Exception:
                # Do not log raw provider exceptions or assume a remote request
                # did not run. Reconciliation retains the original reservation.
                self.store.finish_call(call_id,"unknown")
                return self.status(key)
            return self._settle(row,call_id,result)

    def _cancel_idle(self,row,adapter):
        key=row["run_id"]
        if not row["legacy_id"]:
            self.store.acknowledge_cancel(key)
            return self.status(key)
        adapter.cancel(row)
        result=adapter.inspect(row)
        # Holding the execution lock proves no local supervisor is still
        # running. An idle, known native checkpoint may acknowledge STOP even
        # when the interrupted supervisor segment has not yet settled.
        if result.get("status") not in TERMINAL and not (result.get("usage") or {}).get("unknown") and hasattr(adapter,"acknowledge"):
            result=adapter.acknowledge(row)
        if not self.store.pending_calls(key):
            if result.get("status") in TERMINAL and not (result.get("usage") or {}).get("unknown"):
                self.store.acknowledge_cancel(key)
        else:
            for call in self.store.pending_calls(key):
                if result.get("status") in TERMINAL and not (result.get("usage") or {}).get("unknown"):
                    return self._settle(row,call["call_id"],result)
                self.store.finish_call(call["call_id"],"unknown")
        return self.status(key)

    def cancel(self,key):
        row=self.store.request_cancel(key)
        descendants=[r for r in self.store.runs(limit=1000) if r["root_id"]==row["root_id"] and r["cancel_requested"]]
        # Intent persists without taking the execution lock. Only idle lock
        # ownership plus engine acknowledgment may confirm local termination.
        for child in sorted(descendants,key=lambda r:r["depth"],reverse=True):
            if child["status"] in TERMINAL: continue
            adapter=self.adapters[child["engine"]]
            if child["legacy_id"]: adapter.cancel(child)
            try:
                with RunLock(self.directory/"locks",child["root_id"]): self._cancel_idle(child,adapter)
            except (RunBusy,ValueError): pass
        return self.status(row["run_id"])

    def import_legacy(self,session_id,engine,legacy_id,workspace, *, live=False,provider="mock"):
        with RunLock(self.directory/"locks","import:"+engine+":"+legacy_id):
            with self.store.connect() as connection:
                existing=connection.execute("SELECT run_id FROM runs WHERE engine=? AND legacy_id=?",(engine,legacy_id)).fetchone()
            if existing: return self.status(existing[0])
            return self._import_legacy(session_id,engine,legacy_id,workspace,live=live,provider=provider)

    def _import_legacy(self,session_id,engine,legacy_id,workspace, *, live=False,provider="mock"):
        # Import is an explicit local administrative operation; source histories
        # are retained and completeness determines whether replay is permitted.
        row=self.create_run(session_id,engine,"Imported legacy execution" if engine=="daily-coder" else {"topic":"Imported legacy execution"},workspace,live,provider=provider,_imported=True)
        self.store.set_alias(row["run_id"],legacy_id,completeness="partial",provenance={"engine":engine,"legacy_id":legacy_id,"imported":True})
        try:
            native=self.adapters[engine].inspect(self.store.get_run(row["run_id"]))
        except Exception:
            self.store.update(row["run_id"],"BLOCKED",payload={"reason":"legacy inspection failed; no replay authority"})
            raise
        imported=self.store.get_run(row["run_id"])
        usage=native.get("usage") or {}
        call_id=self.store.pending_calls(row["run_id"])[0]["call_id"]
        if usage.get("unknown") or "usd" not in usage:
            self.store.finish_call(call_id,"unknown")
            native={**native,"status":"RECONCILIATION_REQUIRED"}
        else:
            self.store.finish_call(call_id,"confirmed",tokens=usage.get("tokens") if usage.get("tokens") is not None else imported["limit_tokens"],usd=usage["usd"],usage_status=usage.get("usage_status","estimated"))
        self.store.checkpoint(row["run_id"],native,native.get("artifacts",()))
        # Incomplete legacy runs never acquire new execution authority merely
        # because current configuration can be compiled.
        self.store.update(row["run_id"],native["status"] if native["status"] in TERMINAL else "RECONCILIATION_REQUIRED")
        return self.status(row["run_id"])
