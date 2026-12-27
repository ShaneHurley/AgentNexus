"""Role context slicing.

Each role receives the smallest packet that lets it do its job, plus non-evictable
pinned fields. The full accumulating packet is never forwarded.
"""
from __future__ import annotations
import json

# Pinned slots are never compacted away: rules, permissions, acceptance criteria, anchor.
PINNED = ("ORIGINAL_REQUEST", "task_anchor", "constraints", "acceptance_criteria", "file_allowlist", "permissions", "profile", "repo", "plan_hash", "approval_hash", "budget", "pending_calls")

ROLE_INPUTS: dict[str, tuple[str, ...]] = {
    "sizer": ("request",),
    "researcher": ("request", "lane", "angle", "repo_map"),
    "brainstormer": ("request", "research_digest"),
    "master": ("request", "research_digest", "brainstorm", "diagnosis", "frontier_advice"),
    "test_designer": ("decide",),
    "planner": ("decide", "test_design", "research_digest", "skills", "plan_review", "diagnosis", "repair_reason"),
    "plan_reviewer": ("decide", "plan", "test_design"),
    "implementer": ("diagnosis", "repair_reason", "plan", "plan_slice", "plan_hash", "plan_review", "skills", "research_evidence"),
    "test_author": ("test_design", "decide", "implement_summary"),
    "test_executor": ("plan", "verification_commands", "test_author"),
    "code_reviewer": ("diff", "decide", "plan"),
    "documenter": ("decide", "implement_summary", "diff_summary"),
    "alignment_checker": ("plan", "decide", "plan_summary", "implement_summary", "boundary"),
    "failure_diagnostician": ("failure", "phase", "evidence"),
    "frontier_advisor": ("decision_brief",),
    "skill_curator": ("run_summary",),
}

MAX_FIELD_CHARS = 6000
MAX_REVIEW_PLAN_CHARS = 24000
DIGEST_CHARS = 2000
MAX_TOOL_CONTEXT_CHARS = 24000
RECENT_TOOL_RESULTS = 4

def _truncate(value, limit=MAX_FIELD_CHARS):
    text = value if isinstance(value, str) else json.dumps(value, sort_keys=True)
    if len(text) <= limit:
        return value
    return {"_truncated": True, "_chars": len(text), "preview": text[:limit]}

def research_card_body(entry) -> dict:
    """Return the schema-valid research_card from a stored lane entry.

    Supports legacy flat cards and wrappers {"lane", "angle", "card": {...}}.
    """
    if not isinstance(entry, dict):
        return {}
    inner = entry.get("card")
    if isinstance(inner, dict) and ("observations" in inner or "unknowns" in inner or "question" in inner):
        return inner
    return entry

def research_digest(cards):
    """Compress research lanes to evidence references, not prose."""
    out = []
    for entry in cards or []:
        body = research_card_body(entry)
        obs = body.get("observations", [])[:8]
        item = {
            "question": body.get("question"),
            "scope": body.get("scope"),
            "observations": [
                {
                    "label": o.get("label"),
                    "claim": o.get("claim"),
                    "locator": o.get("locator") or o.get("source"),
                }
                for o in obs if isinstance(o, dict)
            ],
            "unknowns": list(body.get("unknowns") or [])[:5],
            "limitations": list(body.get("limitations") or [])[:3],
        }
        if isinstance(entry, dict):
            if "lane" in entry:
                item["lane"] = entry["lane"]
            if "angle" in entry:
                item["angle"] = entry["angle"]
        out.append(item)
    return out

def plan_summary(plan: dict) -> dict:
    """Bound digest of a plan artifact for downstream roles."""
    plan = plan or {}
    units = plan.get("change_units") or []
    digest = {
        "file_allowlist": list(plan.get("file_allowlist") or [])[:40],
        "change_unit_count": len(units),
        "change_unit_ids": [u.get("id") or u.get("summary") for u in units[:20]],
        "unresolved_questions": list(plan.get("unresolved_questions") or [])[:10],
        "verification_command_count": len(plan.get("verification_commands") or []),
        "rollback_present": bool(plan.get("rollback")),
    }
    return _truncate(digest, DIGEST_CHARS)

def implement_summary(implement: dict) -> dict:
    """Bound digest of implement artifact — files/flags only, no observation prose."""
    implement = implement or {}
    digest = {
        "changed_files": list(implement.get("changed_files") or [])[:40],
        "command_count": len(implement.get("commands") or []),
        "blocked": bool(implement.get("blocked")),
        "observation_count": len(implement.get("observations") or []),
    }
    return _truncate(digest, DIGEST_CHARS)

def diff_summary(diff) -> dict | None:
    """Summarize a diff artifact if present; omit when absent."""
    if not diff:
        return None
    if isinstance(diff, dict) and diff.get("unavailable"):
        return {"unavailable": True}
    files = []
    if isinstance(diff, dict):
        raw = diff.get("files") or diff.get("changed_files") or []
        if isinstance(raw, list):
            for item in raw[:40]:
                if isinstance(item, str):
                    files.append({"path": item})
                elif isinstance(item, dict):
                    files.append({
                        "path": item.get("path") or item.get("file"),
                        "additions": item.get("additions"),
                        "deletions": item.get("deletions"),
                    })
    digest = {"files": files, "file_count": len(files)}
    return _truncate(digest, DIGEST_CHARS)

def should_stop_research(cards: list, *, min_cards: int = 2) -> bool:
    """Stop further batches only when enough cards explicitly closed unknowns.

    Rules (all must hold):
    - at least `min_cards` cards (profile `early_stop_min_cards` in budgets.json; default 2)
    - every entry unwraps to a body with key "unknowns" present
    - every body.unknowns is empty
    - no observation has label == "UNKNOWN"
    """
    if len(cards) < max(1, int(min_cards)):
        return False
    for entry in cards:
        body = research_card_body(entry)
        if "unknowns" not in body:
            return False
        if body.get("unknowns"):
            return False
        for obs in body.get("observations") or []:
            if isinstance(obs, dict) and obs.get("label") == "UNKNOWN":
                return False
    return True

def build_packet(role, packet, extra=None):
    """Return the bounded slice for `role`."""
    sliced = {k: packet[k] for k in PINNED if k in packet}
    for key in ROLE_INPUTS.get(role, ()):
        if key in packet:
            if role in {"plan_reviewer","implementer","test_executor","code_reviewer","alignment_checker"} and key == "plan":
                serialized = json.dumps(packet[key], sort_keys=True, default=str)
                if len(serialized) > MAX_REVIEW_PLAN_CHARS:
                    raise ValueError("complete plan exceeds review bound; split the plan before inference")
                sliced[key] = packet[key]
            else:
                sliced[key] = _truncate(packet[key])
    for k, v in (extra or {}).items():
        if k == "job_evidence" and isinstance(v, dict):
            # Keep every command outcome complete; only the large snapshot file
            # map is represented by its durable identity and explicit omission.
            value = {**v, "commands": [execution_result_summary(result)
                                      for result in v.get("commands", [])]}
            if len(json.dumps(value, sort_keys=True, default=str)) > MAX_REVIEW_PLAN_CHARS:
                raise ValueError("complete command evidence exceeds bound; split the task before inference")
            sliced[k] = value
        elif role=="failure_diagnostician" and k=="evidence":
            if len(json.dumps(v,sort_keys=True,default=str))>MAX_REVIEW_PLAN_CHARS:
                raise ValueError("complete diagnostic evidence exceeds bound; split the task before inference")
            sliced[k]=v
        else:sliced[k] = _truncate(v)
    return sliced

def execution_result_summary(result):
    """Preserve execution facts without copying the durable snapshot file map."""
    if not isinstance(result, dict):
        return result
    summary = {key: result[key] for key in (
        "argv", "returncode", "timeout", "cancelled", "cancellation_confirmed",
        "worker_image", "duration_s", "output_truncated") if key in result}
    for key in ("stdout", "stderr"):
        if isinstance(result.get(key), str):
            preview = result[key][:4000]
            while len(json.dumps(preview)) > 4000:
                preview = preview[:len(preview) // 2]
            summary[key] = preview
            summary[key + "_truncated"] = preview != result[key]
    snapshot = result.get("workspace_snapshot")
    if isinstance(snapshot, dict):
        summary["workspace_snapshot"] = {
            "sha256": snapshot.get("sha256"),
            "file_count": len(snapshot.get("files", {})),
            "manifest_omitted": True,
        }
    return summary

def project_tool_results(results, max_chars=MAX_TOOL_CONTEXT_CHARS, recent=RECENT_TOOL_RESULTS):
    """Bound the serialized packet, retaining status and durable receipt references.

    Full results remain in the gateway's tool-operation receipts. If even their
    essential references will not fit, stop instead of silently dropping evidence.
    """
    import hashlib
    if type(max_chars) is not int or max_chars < 256 or type(recent) is not int or recent < 1:
        raise ValueError("invalid tool-context bounds")
    results = list(results or [])
    if not results:
        return []

    def encoded(value):
        return json.dumps(value, sort_keys=True, default=str)

    def reference(item,retain_small=True):
        if item.get("result_hash") and item.get("arguments_hash"):
            return dict(item)  # Already projected; keep hashes of the original receipt.
        result = item.get("result") or {}
        serialized = encoded(result)
        status = {key: result[key] for key in
                  ("returncode", "timeout", "cancelled", "cancellation_confirmed")
                  if isinstance(result, dict) and key in result}
        failed = item.get("ok") is False or bool(item.get("error")) or (
            isinstance(result, dict) and (
                result.get("ok") is False or bool(result.get("error")) or bool(result.get("errors"))
                or bool(result.get("timeout")) or bool(result.get("cancelled"))
                or isinstance(result.get("returncode"), int) and result["returncode"] != 0
            )
        )
        if failed and isinstance(result, dict):
            for key in ("ok", "error", "errors", "message", "stderr"):
                if key in result:
                    status[key] = _truncate(result[key], 1000)
        ref = {
            "call_id": item.get("call_id"), "tool": item.get("tool"),
            "operation_ref": item.get("operation_ref"), "ok": item.get("ok"),
            "result_hash": hashlib.sha256(serialized.encode()).hexdigest(),
            "arguments_hash": hashlib.sha256(encoded(item.get("arguments")).encode()).hexdigest(),
            "truncated": True, "original_chars": len(encoded(item)),
        }
        if retain_small and not failed and isinstance(result,dict) and len(serialized)<=3000:
            ref["result"]=dict(result)
            ref["result_retained_in_full"]=True
            ref["truncated"]=False
        if item.get("error") is not None:
            ref["error"] = item["error"]
        if status:
            if ref.get("result_retained_in_full"):
                ref["result"].update(status)
            else:
                ref["result"] = status
        if isinstance(result, dict) and not ref.get("result_retained_in_full") and item.get("tool") in {"tests.run", "shell.readonly", "repository.status", "repository.diff"}:
            # The full worker manifest stays in the durable receipt. Present the
            # actual command outcome before spending context on thousands of
            # unrelated snapshot entries.
            summary = {**status, **execution_result_summary(result)}
            ref["result"] = summary
            ref.pop("result_retained_in_full", None)
            ref["truncated"] = True
        if isinstance(result, dict) and item.get("tool") in {"filesystem.write", "patch.apply"}:
            ref["result"] = {key:result[key] for key in ("path", "sha256", "reconciled") if key in result}
            ref.pop("result_retained_in_full", None)
            ref["truncated"] = True
        if item.get("message"):
            ref["message"] = _truncate(item["message"], 1000)
        if not failed and item.get("operation_ref") and item.get("tool") in {
                "filesystem.read", "filesystem.list", "filesystem.search",
                "repository.status", "repository.diff", "repository.history",
                "tests.run", "shell.readonly", "filesystem.write", "patch.apply",
                "context.find", "context.open"}:
            ref["expand_receipt"] = {
                "tool": "filesystem.read",
                "arguments": {"operation_ref": item["operation_ref"], "offset": 0, "limit": 2000},
                "note": "Historical saved result. Expansion is optional when result_retained_in_full is true; it does not refresh the file.",
            }
        if len(encoded(item.get("arguments"))) <= 1000:
            ref["arguments"] = item.get("arguments")
        return ref

    older, latest = results[:-recent], results[-recent:]
    projected = ([{"compacted": True, "count": len(older),
                   "evidence": [reference(item) for item in older]}] if older else [])
    projected.extend(latest)
    if len(encoded(projected)) <= max_chars:
        return projected
    # First compact oversized recent results. A single worker manifest must not
    # evict complete, small baseline/approval/read results from the same packet.
    offset = 1 if older else 0
    for index in range(offset, len(projected)):
        if len(encoded(projected[index])) > 6000:
            projected[index] = reference(projected[index])
    if len(encoded(projected)) <= max_chars:
        return projected
    # Small older receipts normally remain complete. Drop inline copies only when
    # the actual packet ceiling requires it, preserving outcome and identity.
    candidates = [ref for item in projected
                  for ref in (item.get("evidence", []) if item.get("compacted") else [])
                  if ref.get("result_retained_in_full")]
    for ref in sorted(candidates, key=lambda value: len(encoded(value.get("result"))), reverse=True):
        ref.pop("result_retained_in_full")
        result=ref.get("result") or {}
        ref["result"]={key:result[key] for key in ("returncode","timeout","cancelled") if key in result}
        ref["truncated"]=True
        if len(encoded(projected))<=max_chars:return projected
    # Reduce observations, never their receipt identity or execution outcome.
    for index in range(offset, len(projected)):
        projected[index] = reference(projected[index],retain_small=False)
        if len(encoded(projected)) <= max_chars:
            return projected
    # Arguments are convenient context, not essential receipt metadata.
    for item in projected:
        for ref in item.get("evidence", []) if item.get("compacted") else [item]:
            ref.pop("arguments", None)
    if len(encoded(projected)) > max_chars:
        # Both hashes are mandatory; only size diagnostics and repeatable hints can go.
        for item in projected:
            for ref in item.get("evidence", []) if item.get("compacted") else [item]:
                ref.pop("original_chars", None)
    if len(encoded(projected)) > max_chars:
        for item in projected:
            for ref in item.get("evidence", []) if item.get("compacted") else [item]:
                ref.pop("expand_receipt", None)
    if len(encoded(projected)) > max_chars:
        raise ValueError("tool receipt context cannot fit; stop or split task")
    return projected

def input_character_counts(prompt, packet, tool_results=None, *, tools=None, output_schema=None):
    """Lengths only, using the serialization employed by the reservation estimator."""
    def size(value):
        return len(json.dumps(value, sort_keys=True, default=str))
    return {"role_prompt": len(prompt), "input_packet": size(packet),
            "tool_results": size(tool_results or []), "tools": size(tools) if tools is not None else 0,
            "output_schema": size(output_schema) if output_schema is not None else 0}


def estimate_tokens(prompt, packet, max_output_tokens, tool_results=None, *, tools=None, output_schema=None):
    parts = input_character_counts(prompt, packet, tool_results, tools=tools, output_schema=output_schema)
    return (sum(parts.values()) + 3) // 4 + int(max_output_tokens)
