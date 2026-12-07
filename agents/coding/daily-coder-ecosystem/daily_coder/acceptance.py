"""Deterministic acceptance gate.

Completion is never asserted from model prose. Every requirement below is checked
against recorded artifacts, approvals, and command evidence.
"""
from __future__ import annotations

import fnmatch
import hashlib
import json
from pathlib import Path

REQUIRED_ARTIFACTS = ("decide", "plan", "plan_review")


def criterion_entries(decide):
    """Map decide.acceptance_criteria in exact 1-based order C1..Cn."""
    if not isinstance(decide, dict):
        return [], "decision must be an object"
    raw = decide.get("acceptance_criteria")
    if not isinstance(raw, list) or len(raw) == 0:
        return [], "decision has no acceptance criteria"
    entries: list[dict[str, str]] = []
    for idx, item in enumerate(raw, 1):
        if not isinstance(item, str) or not item.strip():
            return [], f"decision acceptance_criteria[{idx - 1}] must be a non-empty string"
        entries.append({"id": f"C{idx}", "text": item})
    return entries, None


def validate_plan_bindings(plan, criteria_entries):
    """Validate plan.verification_commands item shapes and C1..Cn criterion bindings."""
    if not isinstance(plan, dict):
        return False, False, ["plan must be an object"]
    if "verification_commands" not in plan or plan.get("verification_commands") is None:
        approved: list = []
    else:
        raw_approved = plan.get("verification_commands")
        if not isinstance(raw_approved, list):
            return False, False, ["verification_commands must be a list"]
        approved = raw_approved

    valid_ids = {
        entry["id"]
        for entry in (criteria_entries or [])
        if isinstance(entry, dict) and isinstance(entry.get("id"), str) and entry["id"]
    }
    allowed_keys = {"argv", "stdout", "files", "criteria"}
    errors: list[str] = []
    bound_flags: list[bool] = []

    for index, entry in enumerate(approved):
        if isinstance(entry, list):
            bound_flags.append(False)
            if len(entry) < 1 or not all(isinstance(x, str) for x in entry):
                errors.append(f"verification_commands[{index}] must be a non-empty list of strings")
        elif isinstance(entry, dict):
            extra = sorted(set(entry.keys()) - allowed_keys)
            if extra:
                errors.append(f"verification_commands[{index}] has unexpected keys: {', '.join(extra)}")
            argv = entry.get("argv")
            if not isinstance(argv, list) or len(argv) < 1 or not all(isinstance(x, str) for x in argv):
                errors.append(f"verification_commands[{index}].argv must be a non-empty list of strings")
            if "stdout" in entry and not isinstance(entry["stdout"], str):
                errors.append(f"verification_commands[{index}].stdout must be a string")
            if "files" in entry:
                files = entry["files"]
                if not isinstance(files, list):
                    errors.append(f"verification_commands[{index}].files must be a list")
                else:
                    for file_idx, item in enumerate(files):
                        if (
                            not isinstance(item, dict)
                            or set(item.keys()) != {"path", "content"}
                            or not isinstance(item.get("path"), str)
                            or not isinstance(item.get("content"), str)
                        ):
                            errors.append(
                                f"verification_commands[{index}].files[{file_idx}] must have exact string keys path and content"
                            )
            has_crit = "criteria" in entry
            bound_flags.append(has_crit)
            if has_crit:
                crit = entry["criteria"]
                if not isinstance(crit, list) or len(crit) < 1:
                    errors.append(f"verification_commands[{index}].criteria must be a non-empty list")
                else:
                    seen: set[str] = set()
                    for crit_idx, cid in enumerate(crit):
                        if not isinstance(cid, str) or not cid or cid != cid.strip():
                            errors.append(
                                f"verification_commands[{index}].criteria[{crit_idx}] must be a non-empty criterion ID string"
                            )
                            continue
                        if cid in seen:
                            errors.append(
                                f"verification_commands[{index}].criteria contains duplicate criterion ID {cid!r}"
                            )
                        seen.add(cid)
                        if cid not in valid_ids:
                            errors.append(
                                f"verification_commands[{index}].criteria references unknown criterion ID {cid!r}"
                            )
        else:
            bound_flags.append(False)
            errors.append(f"verification_commands[{index}] must be an argv array or command object")

    has_criteria_bindings = any(bound_flags)
    return len(errors) == 0, has_criteria_bindings, errors


def _write_raw_path(op):
    if not isinstance(op, dict):
        return "../INVALID"
    raw_path = op.get("path")
    if isinstance(raw_path, str) and raw_path:
        return raw_path
    args = op.get("arguments")
    if isinstance(args, dict):
        arg_path = args.get("path")
        return arg_path if isinstance(arg_path, str) and arg_path else "../INVALID"
    if isinstance(args, str):
        try:
            parsed = json.loads(args)
        except (ValueError, TypeError):
            return "../INVALID"
        if isinstance(parsed, dict):
            arg_path = parsed.get("path")
            return arg_path if isinstance(arg_path, str) and arg_path else "../INVALID"
    return "../INVALID"


def evaluate(*, run, packet, artifacts, approvals_ok, live, config,
             verification_results=(), job_results=(), execution_evidence=None):
    """Return a verdict dict. `pass` only when every required condition holds."""
    from .execution_evidence import GATE_VERSION, command_spec, inventory_hash
    from .util import canonical_json, sha256_text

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

    evidence = execution_evidence or {}
    criteria_list, criteria_err = criterion_entries(decide)
    criteria_ok = criteria_err is None
    record("decision_has_criteria", criteria_ok, "decision has no acceptance criteria")

    if live:
        if evidence.get("approved_decision_plan_mismatch"):
            record("approved_decision_pinned", False, "approved decision pin does not match active plan")
        elif "pinned_decide_hash" in evidence and evidence.get("pinned_decide_hash") is not None:
            pinned_hash_ok = (
                bool(evidence["pinned_decide_hash"])
                and sha256_text(canonical_json(decide)) == evidence["pinned_decide_hash"]
            )
            pinned_criteria_ok = (
                "pinned_criteria" not in evidence
                or evidence.get("pinned_criteria") is None
                or evidence.get("pinned_criteria") == criteria_list
            )
            record(
                "approved_decision_pinned",
                pinned_hash_ok and pinned_criteria_ok,
                "decision contents or criteria do not match the approved decision pin",
            )

    bindings_valid, _, binding_errors = validate_plan_bindings(plan, criteria_list)
    binding_reason = (
        f"invalid verification bindings: {'; '.join(binding_errors[:3])}"
        if binding_errors
        else "invalid verification bindings"
    )
    record("verification_bindings_valid", bindings_valid, binding_reason)

    mode = str(packet.get("task_mode") or config.get("task_mode", "coding")).strip().lower()
    gate_unresolved = acc.get("gate_unresolved_questions", True)
    if gate_unresolved and mode != "research":
        record("plan_resolved", not plan.get("unresolved_questions"), "plan still contains unresolved questions")
    else:
        checks["plan_resolved"] = True
    record("plan_review_pass", plan_review.get("verdict") == "pass", "plan review did not pass")
    record("plan_approved", approvals_ok, "plan approval was not granted")

    allowlist = plan.get("file_allowlist") or []
    writes = evidence.get("writes", [])
    root = Path(run.get("repo") or ".").resolve()

    def relative(path):
        if not isinstance(path, str) or not path:
            return "../INVALID"
        value = Path(path)
        if ".." in value.parts:
            return "../INVALID"
        if value.is_absolute():
            try:
                return value.relative_to(root).as_posix()
            except ValueError:
                return "../INVALID"
        return value.as_posix()

    allowlist = [relative(path) for path in allowlist]
    write_paths = [relative(_write_raw_path(op)) for op in writes]
    changed = sorted(
        set(implement.get("changed_files") or [])
        | set(write_paths)
        | set(evidence.get("changed_paths", []))
    )

    if live:
        record(
            "approved_plan_hash",
            run.get("plan_hash") == sha256_text(canonical_json(plan)),
            "plan contents do not match the approved hash",
        )
        record(
            "planned_mutations_audited",
            all(relative(unit.get("file", "../INVALID")) in write_paths for unit in plan.get("change_units", [])),
            "planned mutations have no durable write receipts",
        )
        record(
            "baseline_inventory",
            evidence.get("baseline_available") is True,
            "repository baseline inventory unavailable",
        )
        record(
            "all_changes_audited",
            set(evidence.get("changed_paths", [])) <= set(write_paths),
            "repository changes have no durable write receipts",
        )
        record(
            "write_plan_binding",
            all(op.get("run_id") == run.get("run_id") and op.get("plan_hash") == run.get("plan_hash") for op in writes),
            "write receipt belongs to another run or plan",
        )
        if implement.get("blocked"):
            resolution = evidence.get("implementation_resolution") or {}
            record(
                "implementation_resolved",
                resolution.get("status") == "resolved"
                and bool(resolution.get("operation_refs"))
                and bool(resolution.get("reason")),
                "implementation is blocked without an explicit evidenced resolution",
            )
        else:
            checks["implementation_resolved"] = True

    if acc.get("require_clean_scope", True):
        out_of_scope = [f for f in changed if not any(fnmatch.fnmatch(f, g) for g in allowlist)]
        record("scope_clean", not out_of_scope, f"changed files outside allowlist: {out_of_scope[:5]}")

    raw_approved = plan.get("verification_commands")
    approved = raw_approved if isinstance(raw_approved, list) else []
    has_criteria_bindings = any(isinstance(e, dict) and "criteria" in e for e in approved)
    strict_binding = bool(evidence.get("strict_criterion_binding") or acc.get("strict_criterion_binding"))
    current_snapshot = evidence.get("workspace_snapshot") or {}
    snapshot_files = current_snapshot.get("files") if isinstance(current_snapshot.get("files"), dict) else {}
    current_inventory = (
        evidence.get("current_inventory") if isinstance(evidence.get("current_inventory"), dict) else {}
    )
    expected_op_ids = (
        evidence.get("expected_operation_ids") if isinstance(evidence.get("expected_operation_ids"), list) else []
    )

    selected_receipts: list[dict] = []
    command_results: list[dict] = []
    criteria_results: list[dict] = []
    observation_records: list[dict] = []

    if live:
        last_write = max([op.get("updated") or 0 for op in writes] + [evidence.get("approval_decided") or 0])
        valid: list[dict] = []
        for receipt in verification_results:
            snapshot = receipt.get("workspace_snapshot") or {}
            args = receipt.get("arguments") if isinstance(receipt.get("arguments"), dict) else {}
            run_match = bool(receipt.get("run_id")) and receipt.get("run_id") == run.get("run_id")
            plan_match = bool(receipt.get("plan_hash")) and receipt.get("plan_hash") == run.get("plan_hash")
            time_match = (receipt.get("created") or 0) >= last_write
            op_id_ok = bool(receipt.get("operation_id"))
            snap_hash_ok = bool(snapshot.get("sha256")) and snapshot.get("sha256") == current_snapshot.get("sha256")
            snap_files_ok = snapshot.get("files") == current_snapshot.get("files")
            argv_ok = (
                isinstance(receipt.get("argv"), list)
                and len(receipt["argv"]) >= 1
                and receipt.get("argv") == args.get("argv")
            )
            image_ok = receipt.get("worker_image") == evidence.get("worker_image")
            decision_ok = receipt.get("decision") == "allow"

            invalid_reasons: list[str] = []
            if not run_match:
                invalid_reasons.append("wrong_run")
            if not plan_match:
                invalid_reasons.append("wrong_plan")
            if not time_match:
                invalid_reasons.append("before_last_write")
            if not op_id_ok:
                invalid_reasons.append("missing_operation_id")
            if not snap_hash_ok or not snap_files_ok:
                invalid_reasons.append("snapshot_mismatch")
            if not argv_ok:
                invalid_reasons.append("argv_mismatch")
            if not image_ok:
                invalid_reasons.append("worker_image_mismatch")
            if not decision_ok:
                invalid_reasons.append("decision_not_allow")

            is_valid = not invalid_reasons
            if is_valid:
                valid.append(receipt)
                if receipt.get("cancelled", False):
                    obs_status = "cancelled"
                elif receipt.get("timeout", False) or receipt.get("returncode") is None:
                    obs_status = "timed_out"
                elif type(receipt.get("returncode")) is not int or receipt.get("returncode") != 0:
                    obs_status = "failed"
                else:
                    obs_status = "valid"
            else:
                if not decision_ok:
                    obs_status = "denied"
                elif not time_match or not snap_hash_ok or not snap_files_ok or not image_ok or not plan_match:
                    obs_status = "stale"
                else:
                    obs_status = "invalid"

            observation_records.append(
                {
                    "operation_id": receipt.get("operation_id"),
                    "command_index": receipt.get("command_index"),
                    "argv": receipt.get("argv"),
                    "created": receipt.get("created"),
                    "returncode": receipt.get("returncode"),
                    "timeout": bool(receipt.get("timeout", False)),
                    "cancelled": bool(receipt.get("cancelled", False)),
                    "decision": receipt.get("decision"),
                    "valid": is_valid,
                    "status": obs_status,
                    "reasons": invalid_reasons,
                }
            )

        used_operation_ids: set[str] = set()
        any_has_cmd_idx = any(r.get("command_index") is not None for r in valid)
        matched: list[bool] = []

        for index, entry in enumerate(approved):
            spec = command_spec(entry) if isinstance(entry, (list, dict)) else {}
            cmd_argv = spec.get("argv") if isinstance(spec.get("argv"), list) else None
            cmd_criteria = (
                list(entry["criteria"])
                if isinstance(entry, dict) and isinstance(entry.get("criteria"), list)
                else []
            )
            expected_op_id = expected_op_ids[index] if index < len(expected_op_ids) else None

            candidates = [
                r
                for r in valid
                if r["operation_id"] not in used_operation_ids and r.get("argv") == cmd_argv
            ]
            if expected_op_id is not None:
                candidates = [
                    r
                    for r in candidates
                    if r["operation_id"] == expected_op_id
                    and (r.get("command_index") is None or r.get("command_index") == index)
                ]
            elif any_has_cmd_idx:
                candidates = [r for r in candidates if r.get("command_index") == index]

            latest = max(candidates, key=lambda r: r.get("created") or 0) if candidates else None
            if latest is not None:
                used_operation_ids.add(latest["operation_id"])
                selected_receipts.append(latest)

            cmd_reason: str | None = None
            denied_receipt: dict | None = None
            if latest is None:
                denied_candidates: list[dict] = []
                for r in verification_results:
                    if r in valid:
                        continue
                    r_op_id = r.get("operation_id")
                    if not r_op_id or r_op_id in used_operation_ids:
                        continue
                    r_args = r.get("arguments") if isinstance(r.get("arguments"), dict) else {}
                    r_snap = r.get("workspace_snapshot") or {}
                    if (
                        bool(r.get("run_id"))
                        and r.get("run_id") == run.get("run_id")
                        and bool(r.get("plan_hash"))
                        and r.get("plan_hash") == run.get("plan_hash")
                        and (r.get("created") or 0) >= last_write
                        and bool(r_snap.get("sha256"))
                        and r_snap.get("sha256") == current_snapshot.get("sha256")
                        and r_snap.get("files") == current_snapshot.get("files")
                        and isinstance(r.get("argv"), list)
                        and len(r["argv"]) >= 1
                        and r.get("argv") == r_args.get("argv")
                        and r.get("argv") == cmd_argv
                        and r.get("worker_image") == evidence.get("worker_image")
                        and r.get("decision") != "allow"
                    ):
                        if expected_op_id is not None:
                            if r_op_id != expected_op_id or (
                                r.get("command_index") is not None and r.get("command_index") != index
                            ):
                                continue
                        elif r.get("command_index") is not None and r.get("command_index") != index:
                            continue
                        denied_candidates.append(r)

                if denied_candidates:
                    denied_receipt = max(denied_candidates, key=lambda r: r.get("created") or 0)
                    used_operation_ids.add(denied_receipt["operation_id"])
                    cmd_status = "failed"
                    cmd_reason = f"verification command decision was {denied_receipt.get('decision')!r}"
                else:
                    has_stale = False
                    for r in verification_results:
                        if r in valid:
                            continue
                        r_op_id = r.get("operation_id")
                        if r_op_id and r_op_id in used_operation_ids:
                            continue
                        if expected_op_id is not None and r_op_id in expected_op_ids and r_op_id != expected_op_id:
                            continue
                        if r.get("command_index") is not None and r.get("command_index") != index:
                            continue
                        r_args = r.get("arguments") if isinstance(r.get("arguments"), dict) else {}
                        r_argv = r.get("argv") if isinstance(r.get("argv"), list) else r_args.get("argv")
                        matches_cmd = (
                            (expected_op_id is not None and r_op_id == expected_op_id)
                            or (r.get("command_index") == index)
                            or (cmd_argv is not None and r_argv == cmd_argv)
                        )
                        same_run_or_expected = (
                            bool(r.get("run_id")) and r.get("run_id") == run.get("run_id")
                        ) or (not r.get("run_id") and expected_op_id is not None and r_op_id == expected_op_id)
                        r_snap = r.get("workspace_snapshot") or {}
                        stale_cause = (
                            r.get("plan_hash") != run.get("plan_hash")
                            or (r.get("created") or 0) < last_write
                            or r_snap.get("sha256") != current_snapshot.get("sha256")
                            or r_snap.get("files") != current_snapshot.get("files")
                            or r.get("worker_image") != evidence.get("worker_image")
                        )
                        if matches_cmd and same_run_or_expected and stale_cause:
                            has_stale = True
                            break
                    if has_stale:
                        cmd_status = "stale"
                        cmd_reason = "only stale or mismatched-context receipt found"
                    else:
                        cmd_status = "missing"
                        cmd_reason = "no matching verification receipt found"
            elif latest.get("cancelled", False):
                cmd_status = "cancelled"
                cmd_reason = "verification command was cancelled"
            elif latest.get("timeout", False) or latest.get("returncode") is None:
                cmd_status = "timed_out"
                cmd_reason = "verification command timed out"
            elif (
                latest.get("decision") != "allow"
                or type(latest.get("returncode")) is not int
                or latest.get("returncode") != 0
            ):
                cmd_status = "failed"
                cmd_reason = f"verification command returned {latest.get('returncode')}"
            elif "stdout" in spec and (
                latest.get("stdout") != spec["stdout"] or latest.get("output_truncated", False)
            ):
                cmd_status = "failed"
                cmd_reason = "stdout expectation did not match or output was truncated"
            else:
                file_failed = False
                file_unverified = False
                unverified_paths: list[str] = []
                for file in spec.get("files", []):
                    if (
                        not isinstance(file, dict)
                        or not isinstance(file.get("path"), str)
                        or not isinstance(file.get("content"), str)
                    ):
                        file_failed = True
                        continue
                    path = relative(file["path"])
                    expected_hash = hashlib.sha256(file["content"].encode()).hexdigest()
                    is_dotfile = path != "../INVALID" and any(part.startswith(".") for part in Path(path).parts)
                    if path != "../INVALID" and path not in snapshot_files and (is_dotfile or path in current_inventory):
                        file_unverified = True
                        unverified_paths.append(path)
                    elif (snapshot_files.get(path) or {}).get("sha256") != expected_hash:
                        file_failed = True
                if file_failed:
                    cmd_status = "failed"
                    cmd_reason = "file expectation did not match workspace snapshot"
                elif file_unverified:
                    cmd_status = "unverified"
                    cmd_reason = f"excluded from worker snapshot: {', '.join(unverified_paths)}"
                else:
                    cmd_status = "passed"

            matched.append(cmd_status == "passed")
            receipt_for_record = latest if latest is not None else denied_receipt
            cmd_record = {
                "index": index,
                "argv": cmd_argv,
                "criteria": cmd_criteria,
                "expected_operation_id": expected_op_id,
                "operation_id": receipt_for_record.get("operation_id") if receipt_for_record is not None else None,
                "status": cmd_status,
                "returncode": receipt_for_record.get("returncode") if receipt_for_record is not None else None,
                "timeout": bool(receipt_for_record.get("timeout", False)) if receipt_for_record is not None else False,
                "cancelled": bool(receipt_for_record.get("cancelled", False)) if receipt_for_record is not None else False,
            }
            if cmd_reason is not None:
                cmd_record["reason"] = cmd_reason
            command_results.append(cmd_record)

        latest_writes: dict[str, dict] = {}
        for path, op in sorted(
            [(relative(_write_raw_path(op)), op) for op in writes],
            key=lambda item: (item[1].get("updated") or 0, item[1].get("created") or 0),
        ):
            latest_writes[path] = op
        writes_match = all(
            bool(op.get("expected_output_hash"))
            and (snapshot_files.get(path) or {}).get("sha256") == op.get("expected_output_hash")
            for path, op in latest_writes.items()
        )

        if mode == "research" and len(approved) == 0 and not changed:
            checks["approved_verification_present"] = True
            checks["approved_commands_verified"] = True
            record(
                "writes_match_snapshot",
                writes_match,
                "written contents are absent from or differ from the verified worker snapshot",
            )
            checks["criteria_verified"] = True
            criteria_results = [
                {
                    "id": c["id"],
                    "text": c["text"],
                    "status": "not_applicable",
                    "command_indices": [],
                    "operation_ids": [],
                }
                for c in criteria_list
            ]
        else:
            required = bool(changed or approved or mode != "research")
            record(
                "approved_verification_present",
                bool(approved) or not required,
                "approved plan has no verification commands for changed files",
            )
            record(
                "approved_commands_verified",
                all(matched) and (bool(matched) or not required),
                "approved verification is missing, stale, unrelated, or has failed expectations",
            )
            record(
                "writes_match_snapshot",
                writes_match,
                "written contents are absent from or differ from the verified worker snapshot",
            )

            if has_criteria_bindings or (strict_binding and mode != "research"):
                priority = ("failed", "cancelled", "timed_out", "unverified", "stale", "missing")
                for c in criteria_list:
                    bound_cmds = [cmd for cmd in command_results if c["id"] in cmd["criteria"]]
                    cmd_indices = [cmd["index"] for cmd in bound_cmds]
                    op_ids = [cmd["operation_id"] for cmd in bound_cmds if cmd["operation_id"]]
                    if not bound_cmds:
                        c_status = "unbound"
                        c_reason = f"{c['id']} has no bound verification command"
                    elif all(cmd["status"] == "passed" for cmd in bound_cmds):
                        c_status = "passed"
                        c_reason = None
                    else:
                        non_passing = [cmd for cmd in bound_cmds if cmd["status"] != "passed"]
                        c_status = next(
                            (s for s in priority if any(cmd["status"] == s for cmd in non_passing)),
                            non_passing[0]["status"],
                        )
                        c_reason = (
                            "; ".join(cmd["reason"] for cmd in non_passing if cmd.get("reason"))
                            or f"{c['id']} verification {c_status}"
                        )
                    c_entry = {
                        "id": c["id"],
                        "text": c["text"],
                        "status": c_status,
                        "command_indices": cmd_indices,
                        "operation_ids": op_ids,
                    }
                    if c_reason is not None:
                        c_entry["reason"] = c_reason
                    criteria_results.append(c_entry)

                all_criteria_passed = (
                    criteria_ok
                    and len(criteria_results) > 0
                    and all(c["status"] == "passed" for c in criteria_results)
                )
                non_pass_desc = [
                    f"{c['id']} ({c['status']})" for c in criteria_results if c["status"] != "passed"
                ]
                record(
                    "criteria_verified",
                    all_criteria_passed,
                    f"acceptance criteria not verified: {', '.join(non_pass_desc)}"
                    if non_pass_desc
                    else "acceptance criteria not verified",
                )
            elif len(approved) == 0:
                if strict_binding or bool(changed) or mode != "research":
                    criteria_results = [
                        {
                            "id": c["id"],
                            "text": c["text"],
                            "status": "missing",
                            "command_indices": [],
                            "operation_ids": [],
                            "reason": "no verification commands in plan",
                        }
                        for c in criteria_list
                    ]
                    non_pass_desc = [f"{c['id']} (missing)" for c in criteria_results]
                    record(
                        "criteria_verified",
                        False,
                        f"acceptance criteria not verified: {', '.join(non_pass_desc)}"
                        if non_pass_desc
                        else "acceptance criteria not verified",
                    )
                else:
                    checks["criteria_verified"] = True
                    criteria_results = [
                        {
                            "id": c["id"],
                            "text": c["text"],
                            "status": "unbound",
                            "command_indices": [],
                            "operation_ids": [],
                        }
                        for c in criteria_list
                    ]
            else:
                checks["criteria_verified"] = checks["approved_commands_verified"]
                legacy_status = "legacy_unbound" if checks["approved_commands_verified"] else "failed"
                criteria_results = [
                    {
                        "id": c["id"],
                        "text": c["text"],
                        "status": legacy_status,
                        "command_indices": [],
                        "operation_ids": [],
                    }
                    for c in criteria_list
                ]
    else:
        for receipt in verification_results:
            observation_records.append(
                {
                    "operation_id": receipt.get("operation_id"),
                    "command_index": receipt.get("command_index"),
                    "argv": receipt.get("argv"),
                    "created": receipt.get("created"),
                    "returncode": receipt.get("returncode"),
                    "timeout": bool(receipt.get("timeout", False)),
                    "cancelled": bool(receipt.get("cancelled", False)),
                    "decision": receipt.get("decision"),
                    "valid": False,
                    "status": "simulated",
                    "reasons": [],
                }
            )
        for index, entry in enumerate(approved):
            spec = command_spec(entry) if isinstance(entry, (list, dict)) else {}
            cmd_criteria = (
                list(entry["criteria"])
                if isinstance(entry, dict) and isinstance(entry.get("criteria"), list)
                else []
            )
            expected_op_id = expected_op_ids[index] if index < len(expected_op_ids) else None
            command_results.append(
                {
                    "index": index,
                    "argv": spec.get("argv") if isinstance(spec.get("argv"), list) else None,
                    "criteria": cmd_criteria,
                    "expected_operation_id": expected_op_id,
                    "operation_id": None,
                    "status": "simulated",
                    "returncode": None,
                    "timeout": False,
                    "cancelled": False,
                }
            )
        checks["criteria_verified"] = True
        for c in criteria_list:
            cmd_indices = (
                [cmd["index"] for cmd in command_results if c["id"] in cmd["criteria"]]
                if has_criteria_bindings
                else []
            )
            criteria_results.append(
                {
                    "id": c["id"],
                    "text": c["text"],
                    "status": "simulated",
                    "command_indices": cmd_indices,
                    "operation_ids": [],
                }
            )

    recorded_jobs = [job for job in job_results if job.get("kind") == "tests"]
    jobs_pass = all(
        job.get("state") == "succeeded"
        and type(job.get("exit_code")) is int
        and job.get("exit_code") == 0
        for job in recorded_jobs
    )
    tests_required = bool(test_design.get("test_required", True)) and bool(changed)
    if acc.get("require_test_evidence_for_nontrivial", True) and tests_required:
        record("tests_pass", test_exec.get("verdict") == "pass", "test evidence is missing or not passing")
        reported_commands = test_exec.get("commands") or []
        record("tests_have_commands", bool(reported_commands), "test evidence has no executed commands")
        reported_pass = bool(reported_commands) and all(
            isinstance(command, dict)
            and type(command.get("returncode")) is int
            and command["returncode"] == 0
            for command in reported_commands
        )
        record(
            "tests_reported_commands_pass",
            reported_pass,
            "test evidence reports a failed or invalid command result",
        )

        current_results = selected_receipts if live else verification_results
        has_recorded_results = bool(current_results or recorded_jobs)
        record(
            "tests_have_recorded_results",
            has_recorded_results,
            "test results are not backed by recorded command or job evidence",
        )
        recorded_pass = (
            all(
                result.get("decision") == "allow"
                and type(result.get("returncode")) is int
                and result["returncode"] == 0
                and not result.get("timeout", False)
                and not result.get("cancelled", False)
                for result in current_results
            )
            and jobs_pass
        )
        record(
            "tests_recorded_results_pass",
            has_recorded_results and recorded_pass,
            "recorded test command or detached job did not succeed",
        )
    else:
        checks["tests_pass"] = True
        if recorded_jobs:
            record(
                "tests_recorded_results_pass",
                jobs_pass,
                "recorded test command or detached job did not succeed",
            )

    if changed:
        record("code_review_pass", code_review.get("verdict") == "pass", "code review did not pass")
    else:
        checks["code_review_pass"] = True

    if acc.get("require_alignment_pass", True):
        record("alignment_pass", alignment.get("verdict") == "pass", "alignment check did not pass")

    record("revision_pinned", bool(run.get("revision") or not live), "repository revision was not pinned")

    baseline_available = evidence.get("baseline_available") is True
    inv_hash = evidence.get("inventory_hash") or (
        inventory_hash(evidence["current_inventory"])
        if isinstance(evidence.get("current_inventory"), dict)
        else None
    )
    snap_hash = current_snapshot.get("sha256")
    candidate_digest = inv_hash or snap_hash
    baseline_inv_hash = evidence.get("baseline_inventory_hash")
    hashes_equal = (
        (baseline_inv_hash == inv_hash)
        if (baseline_inv_hash is not None or inv_hash is not None)
        else True
    )
    unchanged_candidate = bool(baseline_available and not changed and hashes_equal)
    already_satisfied = bool(
        live
        and not failures
        and baseline_available
        and unchanged_candidate
        and mode != "research"
        and len(criteria_list) > 0
        and has_criteria_bindings
        and all(c.get("status") == "passed" for c in criteria_results)
    )

    if not live:
        verdict = "simulated"
        basis = "mock provider run; contracts exercised, repository correctness not certified"
        out_failures = failures
    elif failures:
        verdict = "fail"
        basis = "acceptance gate blocked completion"
        out_failures = failures
    else:
        verdict = "pass"
        basis = "all acceptance conditions verified against recorded evidence"
        out_failures = []

    return {
        "verdict": verdict,
        "basis": basis,
        "gate_version": GATE_VERSION,
        "checks": checks,
        "failures": out_failures,
        "already_satisfied": already_satisfied,
        "unchanged_candidate": unchanged_candidate,
        "candidate_digest": candidate_digest,
        "inventory_hash": inv_hash,
        "workspace_snapshot_sha256": snap_hash,
        "criteria": criteria_results,
        "commands": command_results,
        "observations": observation_records,
    }
