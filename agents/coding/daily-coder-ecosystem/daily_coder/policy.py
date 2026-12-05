"""Durable tool receipts and policy enforcement before every side effect."""
from __future__ import annotations
import hashlib,json,shlex,time,uuid
from pathlib import Path
from agent_core.lifecycle import ReconciliationRequired
from .tool_broker import ToolDenied,ToolExecutionError,file_sha
from .util import canonical_json,sha256_text

class ApprovalRequired(RuntimeError):
    def __init__(self,kind,subject_hash,detail=None):
        super().__init__(f"approval required: {kind}")
        self.kind=kind; self.subject_hash=subject_hash; self.detail=detail or {}

WRITE_TOOLS={"filesystem.write","patch.apply"}

class PolicyGateway:
    def __init__(self,broker,state,policies,approvals_required=True,deadline=None, *, held_out_paths=()):
        self.broker=broker; self.state=state; self.policies=policies; self.approvals_required=approvals_required; self.deadline=deadline
        self.held_out_paths=tuple(held_out_paths)

    def _guard_implementer_tests_run(self, arguments, strip_dot_slash, is_held_out):
        raw_argv = arguments.get("argv")
        argv = list(raw_argv) if isinstance(raw_argv, list) else shlex.split(str(arguments.get("command", "")))
        if not argv or any(not isinstance(x, str) for x in argv):
            raise ToolDenied("invalid test command")
        norm_pats = [strip_dot_slash(str(p)) for p in self.held_out_paths]

        def _hits_held_out(candidate: str) -> bool:
            norm_tok = strip_dot_slash(candidate).rstrip("/")
            if not norm_tok:
                return False
            if norm_tok == "." or is_held_out(norm_tok, self.held_out_paths) or any(
                p.startswith(norm_tok + "/") for p in norm_pats
            ):
                return True
            if "." in norm_tok and "/" not in norm_tok:
                mod_path = norm_tok.replace(".", "/")
                if (
                    is_held_out(mod_path, self.held_out_paths)
                    or is_held_out(mod_path + ".py", self.held_out_paths)
                    or any(p.startswith(mod_path + "/") for p in norm_pats)
                ):
                    return True
            return False

        for tok in argv[1:]:
            if tok.startswith("-"):
                if "=" in tok:
                    _, val = tok.split("=", 1)
                    if _hits_held_out(val):
                        raise ToolDenied("held-out path is isolated from implementer")
                continue
            if _hits_held_out(tok):
                raise ToolDenied("held-out path is isolated from implementer")
        exe = Path(argv[0]).name.lower()
        if exe.endswith(".exe"):
            exe = exe[:-4]
        is_pytest = exe in {"pytest", "py.test"} or (
            exe.startswith("python") and len(argv) >= 3 and argv[1:3] == ["-m", "pytest"]
        )
        if not is_pytest:
            raise ToolDenied("cannot guarantee held-out isolation for this test command")
        guarded = list(argv)
        for pat in norm_pats:
            flag = f"--ignore-glob={pat}"
            if flag not in guarded:
                guarded.append(flag)
        updated = dict(arguments)
        updated.pop("command", None)
        updated["argv"] = guarded
        return updated

    def _cancel_requested(self,run_id):
        if self.deadline is not None and time.time()>=self.deadline: self.state.request_cancel(run_id)
        return self.state.get(run_id)["status"] in {"CANCEL_REQUESTED","CANCELLED"}

    def _approved(self,run_id,tool,plan_hash):
        if tool in WRITE_TOOLS and self.approvals_required:
            if self.state.approval_state(run_id,"plan",plan_hash)!="approved":
                raise ApprovalRequired("plan",plan_hash,{"tool":tool})

    def reconcile(self,run_id):
        """Prove completed CAS writes by content; never repeat an uncertain operation."""
        for op in self.state.pending_tool_operations(run_id):
            if op["tool"] not in WRITE_TOOLS or not op["expected_output_hash"]: continue
            args=json.loads(op["arguments"])
            row=self.state.get(run_id)
            if op["plan_hash"] != row.get("plan_hash"): continue
            # Recovery requires durable human approval even for an earlier mock gateway.
            if not op["plan_hash"] or self.state.approval_state(run_id,"plan",op["plan_hash"])!="approved": continue
            self.broker.authorize(op["role"],op["tool"])
            plan=next((a for a in reversed(self.state.artifacts(run_id)) if a["kind"]=="plan"),None)
            if not plan: continue
            payload=json.loads(__import__('pathlib').Path(plan["path"]).read_text())["payload"]
            path=self.broker.safe_path(args["path"],True,payload.get("file_allowlist"))
            if path.is_file() and file_sha(path)==op["expected_output_hash"]:
                result={"path":args["path"],"sha256":op["expected_output_hash"],"reconciled":True}
                self.state.finish_tool_operation(op["operation_id"],result)
        return not self.state.pending_tool_operations(run_id)

    def _reauthorize_context_receipt(self, role, auth_tool, operation, source):
        from .context_lookup import (
            _open_ro_project_db,
            authorized_git_revision_paths,
            parse_context_ref,
            repo_identity,
        )

        try:
            saved = json.loads(operation["result"])
        except (TypeError, ValueError) as exc:
            raise ToolDenied("receipt source set cannot be verified") from exc
        if not isinstance(saved, dict):
            raise ToolDenied("receipt source set cannot be verified")

        def _auth_path(rel_path):
            if role == "implementer" and self.held_out_paths:
                from .context_lookup import is_held_out_path
                if is_held_out_path(rel_path, self.held_out_paths):
                    raise ToolDenied("held-out path is isolated from implementer")
            target = self.broker.safe_path(rel_path)
            try:
                self.broker.authority.tool(role, auth_tool, target=target)
            except PermissionError as exc:
                raise ToolDenied("receipt permission revoked") from exc

        if saved.get("error") == "budget_too_small":
            _auth_path(".")
            return

        if operation["tool"] == "context.open":
            wt_id = repo_identity(self.broker.repo)["worktree_id"]
            kind, spec = parse_context_ref(
                source.get("ref", ""),
                wt_id,
                expected_worktree_id=source.get("expected_worktree_id"),
            )
            if kind == "file":
                _auth_path(spec)
                return
            if kind == "git":
                recorded = saved.get("authorized_paths")
                if not isinstance(recorded, list) or not recorded or any(not isinstance(p, str) for p in recorded):
                    raise ToolDenied("receipt source set cannot be verified")
                current = set(authorized_git_revision_paths(self.broker, role, auth_tool, spec))
                if not set(recorded).issubset(current):
                    raise ToolDenied("receipt permission revoked")
                for rel in recorded:
                    _auth_path(rel)
                return
            if kind == "record":
                _auth_path(".")
                _, con, store_info = _open_ro_project_db(self.broker.repo)
                if con is None:
                    raise ToolDenied("receipt source set cannot be verified")
                con.close()
                if saved.get("store_id") != store_info:
                    raise ToolDenied("receipt store identity mismatch")
                return
            raise ToolDenied("receipt source set cannot be verified")

        # operation["tool"] == "context.find"
        hits = saved.get("hits")
        if not isinstance(hits, list):
            raise ToolDenied("receipt source set cannot be verified")
        _auth_path(".")
        for hit in hits:
            if not isinstance(hit, dict):
                raise ToolDenied("receipt source set cannot be verified")
            stype = hit.get("source_type")
            if stype == "code":
                rel = hit.get("path")
                if not isinstance(rel, str) or not rel:
                    raise ToolDenied("receipt source set cannot be verified")
                _auth_path(rel)
            elif stype == "git":
                if isinstance(hit.get("path"), str) and hit["path"]:
                    _auth_path(hit["path"])
                elif isinstance(hit.get("revision"), str) and hit["revision"]:
                    if not authorized_git_revision_paths(self.broker, role, auth_tool, hit["revision"]):
                        raise ToolDenied("receipt permission revoked")
                else:
                    raise ToolDenied("receipt source set cannot be verified")
            elif stype == "record":
                _, con, store_info = _open_ro_project_db(self.broker.repo)
                if con is None:
                    raise ToolDenied("receipt source set cannot be verified")
                con.close()
                if hit.get("store_id") != store_info:
                    raise ToolDenied("receipt store identity mismatch")
            else:
                raise ToolDenied("receipt source set cannot be verified")

    def _expand_receipt(self,run_id,role,arguments):
        from .tool_broker import redact
        if set(arguments)-{"operation_ref","offset","limit"}: raise ToolDenied("receipt expansion cannot mix file arguments")
        operation=self.state.tool_operation(arguments["operation_ref"])
        if not operation or operation["run_id"]!=run_id or operation["state"]!="completed":
            raise ToolDenied("receipt outside current run/role or incomplete")
        cross_role=operation["role"]!=role
        if cross_role and self.state.receipt_grant(run_id,role,operation["operation_id"])!=sha256_text(operation["result"]):
            raise ToolDenied("receipt has no valid runtime evidence grant")
        if operation["tool"] not in {"filesystem.read","filesystem.list","filesystem.search","repository.status","repository.diff","repository.history","tests.run","shell.readonly","filesystem.write","patch.apply","context.find","context.open"}:
            raise ToolDenied("receipt type is not eligible for saved-result expansion")
        auth_tool = "filesystem.read" if cross_role else operation["tool"]
        self.broker.authorize(role, auth_tool)
        source=json.loads(operation["arguments"])
        if operation["tool"] in {"context.open", "context.find"}:
            self._reauthorize_context_receipt(role, auth_tool, operation, source)
        else:
            target=self.broker.safe_path(source.get("path","."))
            try:
                self.broker.authority.tool(role, auth_tool, target=target)
            except PermissionError as exc:
                raise ToolDenied("receipt permission revoked") from exc
        offset=arguments.get("offset",0); limit=arguments.get("limit",6000)
        if type(offset) is not int or offset<0 or type(limit) is not int or not 1<=limit<=6000:
            raise ToolDenied("invalid receipt expansion bounds")
        body=redact(operation["result"])
        return {"operation_ref":operation["operation_id"],"result_hash":sha256_text(operation["result"]),
                "offset":offset,"content":body[offset:offset+limit],"truncated":offset+limit<len(body),
                "next_offset":offset+limit if offset+limit<len(body) else None,"historical_receipt":True}

    def execute(self,run_id,role,phase,tool,arguments,plan_allowlist=None,plan_hash=None,operation_id=None):
        started=time.time(); operation=None; dispatched=False
        try:
            if self._cancel_requested(run_id) or self.state.get(run_id)["status"]=="RECONCILIATION_REQUIRED":
                raise ReconciliationRequired("tool dispatch blocked by run status")
            self.broker.authorize(role,tool)
            if role=="implementer" and self.held_out_paths and isinstance(arguments,dict):
                from .context_lookup import _strip_dot_slash, is_held_out_path
                if arguments.get("path"):
                    rel_candidate = str(arguments["path"])
                    try:
                        resolved = self.broker.safe_path(rel_candidate)
                        rel_norm = resolved.relative_to(self.broker.repo).as_posix() if resolved != self.broker.repo else "."
                    except ToolDenied:
                        rel_norm = rel_candidate
                    if is_held_out_path(rel_norm, self.held_out_paths) or is_held_out_path(rel_candidate, self.held_out_paths):
                        raise ToolDenied("held-out path is isolated from implementer")
                if tool=="tests.run":
                    arguments = self._guard_implementer_tests_run(arguments, _strip_dot_slash, is_held_out_path)
            if tool=="tests.run" and plan_hash is None:
                plan_hash=self.state.get(run_id).get("plan_hash")
            self._approved(run_id,tool,plan_hash)
            identity={"run":run_id,"role":role,"phase":phase,"tool":tool,"arguments":arguments,"plan":plan_hash}
            operation=operation_id or (sha256_text(canonical_json(identity)) if tool in WRITE_TOOLS else str(uuid.uuid4()))
            old=self.state.tool_operation(operation)
            if old:
                if (old["run_id"],old["role"],old["phase"],old["tool"],json.loads(old["arguments"]),old["plan_hash"]) != (run_id,role,phase,tool,arguments,plan_hash):
                    raise ReconciliationRequired("tool operation identity changed")
                if old["state"]=="failed" and tool in {"filesystem.read","context.open"}:
                    failure=json.loads(old["result"])
                    raise ToolExecutionError(failure["error"],failure["message"],
                                             operation_id=operation,replayed=True)
                if old["state"]=="completed":
                    if tool in WRITE_TOOLS:
                        observed=self.broker.safe_path(arguments["path"],True,plan_allowlist)
                        if not observed.is_file() or file_sha(observed)!=old["expected_output_hash"]:
                            raise ReconciliationRequired("completed write contents changed; explicit reconciliation required")
                    return json.loads(old["result"])
                raise ReconciliationRequired("tool outcome requires explicit reconciliation")
            path=None; expected=None
            if tool in WRITE_TOOLS:
                check = getattr(self, "before_first_write", None)
                if check and not any(op["tool"] in WRITE_TOOLS for op in self.state.completed_tool_operations(run_id)):
                    check()
                path=self.broker.safe_path(arguments["path"],True,plan_allowlist)
                if tool=="filesystem.write":
                    if path.exists() and (not arguments.get("expected_sha256") or file_sha(path)!=arguments["expected_sha256"]):
                        raise ToolDenied("file changed or overwrite hash missing; re-read before writing")
                    content=arguments["content"]
                else:
                    original=path.read_text(encoding="utf-8")
                    if not arguments.get("expected_sha256") or file_sha(path)!=arguments["expected_sha256"]:
                        raise ToolDenied("file changed since it was read; re-read before patching")
                    if original.count(arguments["find"])!=1: raise ToolDenied("patch find must match exactly once")
                    content=original.replace(arguments["find"],arguments["replace"],1)
                expected=hashlib.sha256(content.encode("utf-8")).hexdigest()
            old=self.state.begin_tool_operation(operation,run_id,role,phase,tool,arguments,plan_hash,str(path) if path else None,expected)
            if old:
                if old["state"]=="completed": return json.loads(old["result"])
                raise ReconciliationRequired("tool outcome unknown; explicit reconciliation required")
            expansion=self._expand_receipt(run_id,role,arguments) if tool=="filesystem.read" and "operation_ref" in arguments else None
            dispatched=True
            if expansion is not None:
                result=expansion
            elif tool in {"tests.run","shell.readonly"}:
                result=self.broker.execute(role,tool,arguments,plan_allowlist=plan_allowlist,
                    cancel_check=lambda:self._cancel_requested(run_id))
            else:
                result=self.broker.execute(role,tool,arguments,plan_allowlist=plan_allowlist)
            if isinstance(result,dict) and result.get("cancelled") and not result.get("cancellation_confirmed"):
                raise ReconciliationRequired("isolated process cancellation unconfirmed")
            self.state.finish_tool_operation(operation,result)
            summary={"returncode":result.get("returncode"),"timeout":bool(result.get("timeout",False))} if tool=="tests.run" and isinstance(result,dict) else None
            self.state.record_tool_call(run_id,role,phase,tool,arguments,"allow",None,sha256_text(canonical_json(result)),int((time.time()-started)*1000),result_summary=summary)
            if self.state.get(run_id)["status"] in {"CANCEL_REQUESTED","CANCELLED"}:
                raise ReconciliationRequired("cancellation requested; tool receipt recorded")
            return result
        except ToolExecutionError as exc:
            if tool not in {"filesystem.read","context.open"} or operation is None:
                self.state.set_status(run_id,"RECONCILIATION_REQUIRED")
                raise ReconciliationRequired("unexpected typed tool failure; receipt retained") from exc
            exc.operation_id=operation
            if not exc.replayed:
                failure={"error":exc.code,"message":str(exc),"operation_id":operation}
                try:
                    self.state.finish_tool_operation(operation,failure,"failed")
                    self.state.record_tool_call(run_id,role,phase,tool,arguments,"error",exc.code,
                                                sha256_text(canonical_json(failure)),int((time.time()-started)*1000))
                except BaseException as receipt_error:
                    self.state.set_status(run_id,"RECONCILIATION_REQUIRED")
                    if isinstance(receipt_error,Exception):
                        raise ReconciliationRequired("failed-read receipt persistence unconfirmed") from receipt_error
                    raise
            raise
        except ReconciliationRequired:
            self.state.set_status(run_id,"RECONCILIATION_REQUIRED")
            raise
        except (ApprovalRequired,ToolDenied) as exc:
            if dispatched:
                self.state.set_status(run_id,"RECONCILIATION_REQUIRED")
                raise ReconciliationRequired("dispatched tool outcome unconfirmed; receipt retained") from exc
            if operation: self.state.finish_tool_operation(operation,{"error":str(exc)},"denied")
            self.state.record_tool_call(run_id,role,phase,tool,arguments,"blocked" if isinstance(exc,ApprovalRequired) else "deny",str(exc),None,int((time.time()-started)*1000))
            raise
        except BaseException as exc:
            # The broker may have executed before raising, including process interruption.
            if operation:
                self.state.set_status(run_id,"RECONCILIATION_REQUIRED")
                if isinstance(exc,Exception): raise ReconciliationRequired("tool outcome unknown; receipt retained") from exc
            raise

    def safe_execute(self,run_id,role,phase,tool,arguments,plan_allowlist=None,plan_hash=None,operation_id=None):
        try:
            return {"ok":True,"result":self.execute(run_id,role,phase,tool,arguments,plan_allowlist,plan_hash,operation_id)}
        except ReconciliationRequired: raise
        except ToolExecutionError as exc:
            return {"ok":False,"error":exc.code,"message":str(exc),"operation_id":exc.operation_id}
        except ApprovalRequired as exc:
            return {"ok":False,"error":"approval_required","message":str(exc),"kind":exc.kind}
        except ToolDenied as exc: return {"ok":False,"error":"denied","message":str(exc)}
        except Exception as exc: return {"ok":False,"error":type(exc).__name__,"message":str(exc)[:2000]}
