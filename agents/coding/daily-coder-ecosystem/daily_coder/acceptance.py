"""Deterministic acceptance gate.

Completion is never asserted from model prose. Every requirement below is checked
against recorded artifacts, approvals, and command evidence.
"""
from __future__ import annotations

REQUIRED_ARTIFACTS = ("decide", "plan", "plan_review")

def evaluate(*, run, packet, artifacts, approvals_ok, live, config,
             verification_results=(), job_results=(), execution_evidence=None):
    """Return a verdict dict. `pass` only when every required condition holds."""
    from .execution_evidence import command_spec, GATE_VERSION
    from .util import canonical_json,sha256_text
    import hashlib
    from pathlib import Path
    acc = config.get("acceptance", {})
    failures: list[str] = []
    checks: dict[str, bool] = {}

    def record(name, ok, reason):
        checks[name] = bool(ok)
        if not ok:
            failures.append(reason)

    kinds = {a["kind"] for a in artifacts}
    for kind in REQUIRED_ARTIFACTS:
        record(f"artifact:{kind}", kind in kinds, f"missing {kind} artifact")

    decide = packet.get("decide") or {}
    plan = packet.get("plan") or {}
    plan_review = packet.get("plan_review") or {}
    implement = packet.get("implement") or {}
    test_exec = packet.get("test_execute") or {}
    code_review = packet.get("code_review") or {}
    alignment = packet.get("alignment") or {}
    test_design = packet.get("test_design") or {}

    record("decision_has_criteria", bool(decide.get("acceptance_criteria")), "decision has no acceptance criteria")
    mode = str(packet.get("task_mode") or config.get("task_mode", "coding")).strip().lower()
    gate_unresolved = acc.get("gate_unresolved_questions", True)
    if gate_unresolved and mode != "research":
        record("plan_resolved", not plan.get("unresolved_questions"), "plan still contains unresolved questions")
    else:
        checks["plan_resolved"] = True
    record("plan_review_pass", plan_review.get("verdict") == "pass", "plan review did not pass")
    record("plan_approved", approvals_ok, "plan approval was not granted")

    allowlist = plan.get("file_allowlist") or []
    evidence=execution_evidence or {}
    writes=evidence.get("writes",[])
    root=Path(run.get("repo") or ".").resolve()
    def relative(path):
        value=Path(path)
        if ".." in value.parts: return "../INVALID"
        if value.is_absolute():
            try:return value.relative_to(root).as_posix()
            except ValueError:return "../INVALID"
        return value.as_posix()
    allowlist=[relative(path) for path in allowlist]
    write_paths=[relative(op.get("path") or __import__("json").loads(op["arguments"]).get("path","../INVALID")) for op in writes]
    changed=sorted(set(implement.get("changed_files") or []) | set(write_paths) | set(evidence.get("changed_paths",[])))
    if live:
        record("approved_plan_hash",run.get("plan_hash")==sha256_text(canonical_json(plan)),"plan contents do not match the approved hash")
        record("planned_mutations_audited",all(relative(unit.get("file","../INVALID")) in write_paths for unit in plan.get("change_units",[])),"planned mutations have no durable write receipts")
        record("baseline_inventory",evidence.get("baseline_available") is True,"repository baseline inventory unavailable")
        record("all_changes_audited",set(evidence.get("changed_paths",[]))<=set(write_paths),"repository changes have no durable write receipts")
        record("write_plan_binding",all(op.get("run_id")==run.get("run_id") and op.get("plan_hash")==run.get("plan_hash") for op in writes),"write receipt belongs to another run or plan")
        if implement.get("blocked"):
            resolution=evidence.get("implementation_resolution") or {}
            record("implementation_resolved",resolution.get("status")=="resolved" and bool(resolution.get("operation_refs")) and bool(resolution.get("reason")),"implementation is blocked without an explicit evidenced resolution")
        else:checks["implementation_resolved"]=True
    if acc.get("require_clean_scope", True):
        import fnmatch
        out_of_scope = [f for f in changed if not any(fnmatch.fnmatch(f, g) for g in allowlist)]
        record("scope_clean", not out_of_scope, f"changed files outside allowlist: {out_of_scope[:5]}")

    if live:
        approved=plan.get("verification_commands") or []
        required=bool(changed or approved)
        record("approved_verification_present",bool(approved) or not required,"approved plan has no verification commands for changed files")
        last_write=max([op.get("updated",0) for op in writes]+[evidence.get("approval_decided",0)])
        current_snapshot=evidence.get("workspace_snapshot") or {}
        valid=[]
        for receipt in verification_results:
            snapshot=receipt.get("workspace_snapshot") or {}
            if (receipt.get("run_id")==run.get("run_id") and receipt.get("plan_hash")==run.get("plan_hash")
                and receipt.get("created",0)>=last_write and receipt.get("operation_id")
                and snapshot.get("sha256") and snapshot.get("sha256")==current_snapshot.get("sha256")
                and snapshot.get("files")==current_snapshot.get("files")
                and receipt.get("argv")==receipt.get("arguments",{}).get("argv")
                and receipt.get("worker_image")==evidence.get("worker_image")):
                valid.append(receipt)
        matched=[]
        selected_receipts=[]
        for entry in approved:
            spec=command_spec(entry)
            candidates=[receipt for receipt in valid if receipt.get("argv")==spec.get("argv")]
            latest=max(candidates,key=lambda receipt:receipt["created"]) if candidates else None
            if latest:selected_receipts.append(latest)
            def expectations(receipt):
                if (receipt.get("returncode")!=0 or type(receipt.get("returncode")) is not int or receipt.get("timeout") or receipt.get("cancelled")):return False
                if "stdout" in spec and (receipt.get("stdout")!=spec["stdout"] or receipt.get("output_truncated")):return False
                for file in spec.get("files",[]):
                    path=relative(file["path"])
                    if current_snapshot.get("files",{}).get(path,{}).get("sha256")!=hashlib.sha256(file["content"].encode()).hexdigest():return False
                return True
            matched.append(latest is not None and expectations(latest))
        record("approved_commands_verified",all(matched) and (bool(matched) or not required),"approved verification is missing, stale, unrelated, or has failed expectations")
        record("writes_match_snapshot",all(current_snapshot.get("files",{}).get(path,{}).get("sha256")==op.get("expected_output_hash") for path,op in dict(zip(write_paths,writes)).items()),"written contents are absent from or differ from the verified worker snapshot")

    tests_required = bool(test_design.get("test_required", True)) and bool(changed)
    if acc.get("require_test_evidence_for_nontrivial", True) and tests_required:
        record("tests_pass", test_exec.get("verdict") == "pass", "test evidence is missing or not passing")
        reported_commands = test_exec.get("commands") or []
        record("tests_have_commands", bool(reported_commands), "test evidence has no executed commands")
        reported_pass = bool(reported_commands) and all(
            isinstance(command, dict) and type(command.get("returncode")) is int
            and command["returncode"] == 0 for command in reported_commands)
        record("tests_reported_commands_pass", reported_pass, "test evidence reports a failed or invalid command result")

        recorded_jobs = [job for job in job_results if job.get("kind") == "tests"]
        current_results=selected_receipts if live else verification_results
        has_recorded_results = bool(current_results or recorded_jobs)
        record("tests_have_recorded_results", has_recorded_results,
               "test results are not backed by recorded command or job evidence")
        recorded_pass = all(
            result.get("decision") == "allow"
            and type(result.get("returncode")) is int
            and result["returncode"] == 0
            and not result.get("timeout", False)
            for result in current_results
        ) and all(
            job.get("state") == "succeeded" and job.get("exit_code") == 0
            for job in recorded_jobs
        )
        record("tests_recorded_results_pass", has_recorded_results and recorded_pass,
               "recorded test command or detached job did not succeed")
    else:
        checks["tests_pass"] = True

    if changed:
        record("code_review_pass", code_review.get("verdict") == "pass", "code review did not pass")
    else:
        checks["code_review_pass"] = True

    if acc.get("require_alignment_pass", True):
        record("alignment_pass", alignment.get("verdict") == "pass", "alignment check did not pass")

    record("revision_pinned", bool(run.get("revision") or not live), "repository revision was not pinned")

    if not live:
        return {"verdict": "simulated", "basis": "mock provider run; contracts exercised, repository correctness not certified",
                "gate_version": GATE_VERSION, "checks": checks, "failures": failures}
    if failures:
        return {"verdict": "fail", "basis": "acceptance gate blocked completion", "gate_version": GATE_VERSION, "checks": checks, "failures": failures}
    return {"verdict": "pass", "basis": "all acceptance conditions verified against recorded evidence",
            "gate_version": GATE_VERSION, "checks": checks, "failures": []}
