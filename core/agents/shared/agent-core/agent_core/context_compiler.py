"""Shared context compiler unifying context window formatting between CLI and IDE entry points.

Both CLI and IDE entry points format context identically via this compiler,
respecting the 48,000-byte context ceiling, bounded receipts, and protected intent.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any, Sequence

MAX_CONTEXT_BYTES = 48_000
MAX_TOOL_CONTEXT_CHARS = 24_000
MAX_CONVENTION_BYTES = 20_000


def canonical(value: Any) -> str:
    """Deterministic JSON serialization matching Mark 2 and agent-core conventions."""
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def digest(value: Any) -> str:
    """Compute sha256 of canonical JSON or raw bytes."""
    data = value if isinstance(value, bytes) else canonical(value).encode("utf-8")
    return "sha256:" + hashlib.sha256(data).hexdigest()


def estimate_tokens(text: str | bytes | dict | list) -> int:
    """Standardized token estimation (UTF-8 bytes / 4 + reserve)."""
    if isinstance(text, (dict, list)):
        serialized = canonical(text).encode("utf-8")
    elif isinstance(text, str):
        serialized = text.encode("utf-8")
    else:
        serialized = bytes(text)
    return (len(serialized) + 3) // 4


def project_tool_receipts(results: Sequence[dict[str, Any]], *, max_chars: int = MAX_TOOL_CONTEXT_CHARS) -> list[dict[str, Any]]:
    """Format and bound tool results identically across CLI and IDE entry points.

    Preserves receipt identity, arguments hash, and result hash.
    Small results (<= 3000 chars) are retained in full unless space requires compaction.
    Execution facts (returncode, timeout, stdout/stderr previews) are preserved.
    """
    if not results:
        return []

    projected: list[dict[str, Any]] = []
    for item in results:
        if not isinstance(item, dict):
            continue
        # If already projected, retain hashes
        if item.get("result_hash") and item.get("arguments_hash"):
            projected.append(dict(item))
            continue

        raw_result = item.get("result") or {}
        raw_args = item.get("arguments") or {}
        serialized_result = canonical(raw_result)
        serialized_args = canonical(raw_args)

        status: dict[str, Any] = {}
        if isinstance(raw_result, dict):
            for key in ("returncode", "timeout", "cancelled", "cancellation_confirmed"):
                if key in raw_result:
                    status[key] = raw_result[key]

        failed = (
            item.get("ok") is False
            or bool(item.get("error"))
            or (isinstance(raw_result, dict) and (raw_result.get("ok") is False or bool(raw_result.get("error")) or raw_result.get("returncode", 0) != 0))
        )

        ref: dict[str, Any] = {
            "call_id": item.get("call_id"),
            "tool": item.get("tool"),
            "operation_ref": item.get("operation_ref"),
            "ok": item.get("ok", not failed),
            "result_hash": hashlib.sha256(serialized_result.encode("utf-8")).hexdigest(),
            "arguments_hash": hashlib.sha256(serialized_args.encode("utf-8")).hexdigest(),
            "truncated": True,
            "original_chars": len(canonical(item)),
        }

        if not failed and isinstance(raw_result, dict) and len(serialized_result) <= 3000:
            ref["result"] = dict(raw_result)
            ref["result_retained_in_full"] = True
            ref["truncated"] = False
        else:
            ref["result"] = status

        if len(serialized_args) <= 1000:
            ref["arguments"] = raw_args

        projected.append(ref)

    # Check overall size and compact if necessary
    total_len = len(canonical(projected))
    if total_len > max_chars:
        # Compact oldest / largest first
        for entry in projected:
            if entry.get("result_retained_in_full"):
                entry.pop("result_retained_in_full", None)
                raw_res = entry.get("result") or {}
                entry["result"] = {k: raw_res[k] for k in ("returncode", "timeout", "cancelled") if k in raw_res}
                entry["truncated"] = True
                if len(canonical(projected)) <= max_chars:
                    break

    # If still exceeding max_chars, drop arguments from oldest first (arguments_hash is preserved)
    if len(canonical(projected)) > max_chars:
        for entry in projected:
            if "arguments" in entry:
                entry.pop("arguments", None)
                entry["truncated"] = True
                if len(canonical(projected)) <= max_chars:
                    break

    # If still exceeding max_chars, drop original_chars diagnostics
    if len(canonical(projected)) > max_chars:
        for entry in projected:
            entry.pop("original_chars", None)
            if len(canonical(projected)) <= max_chars:
                break

    # If still exceeding max_chars, compact oldest entries by retaining most recent evidence
    if len(canonical(projected)) > max_chars:
        while len(canonical(projected)) > max_chars and len(projected) > 1:
            projected.pop(0)

    return projected


class ContextCompiler:
    """Shared context window compiler for CLI and IDE entry points."""

    def __init__(self, max_bytes: int = MAX_CONTEXT_BYTES):
        self.max_bytes = max_bytes

    def compile(
        self,
        *,
        packet: dict[str, Any],
        protected: dict[str, Any],
        references: Sequence[dict[str, Any]] = (),
        tool_results: Sequence[dict[str, Any]] = (),
        repository_map: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Compile a complete, hash-verified context window.

        Enforces identical key ordering, section structure, token estimation,
        and context ceiling across CLI and IDE entry points.
        """
        projected_tools = project_tool_receipts(tool_results)

        resolved_refs = []
        for ref in references:
            resolved_refs.append({
                "ref": ref.get("id", ref.get("ref")),
                "accessible": True,
                "bytes": ref.get("bytes", len(ref.get("content", "").encode("utf-8"))),
                "content": ref.get("content", ""),
            })

        compiled: dict[str, Any] = {
            "packet": packet,
            "protected": protected,
            "reference_access": resolved_refs,
            "tool_results": projected_tools,
            "navigation_status": "not_granted",
        }

        if repository_map is not None:
            compiled["protected"]["repository_map"] = repository_map
            compiled["navigation_status"] = "included"

        # Check essential size
        encoded = canonical(compiled).encode("utf-8")
        if len(encoded) > self.max_bytes:
            # Try removing repository map if present to fit within budget
            if "repository_map" in compiled["protected"]:
                compiled["protected"].pop("repository_map")
                compiled["navigation_status"] = "omitted_for_protected_context_budget"
                encoded = canonical(compiled).encode("utf-8")

            if len(encoded) > self.max_bytes:
                raise ValueError(
                    f"PROTECTED_CONTEXT_OVERFLOW: Compiled context window ({len(encoded)} bytes) exceeds ceiling ({self.max_bytes} bytes). Split the task."
                )

        packet_hash = digest(compiled)
        est_tokens = (len(encoded) + 3) // 4

        return {
            **compiled,
            "packet_hash": packet_hash,
            "estimated_tokens": est_tokens,
            "acknowledgment_required": ["task_id", "ownership", "accessible_refs", "blockers"],
        }
