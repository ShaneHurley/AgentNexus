"""Deterministic simulation and offline test provider; never a live qualification source."""
from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys

from .base import InvocationResult, Provider, TokenUsage, ToolCall
from ..util import digest


class MockProvider(Provider):
    name = "mock"
    simulated = True

    def __init__(self, responses):
        self.responses = iter(responses)

    def invoke(self, request):
        return InvocationResult(output=next(self.responses), model="mock", usage=TokenUsage(evidence_status="unknown"))


class MockWorkerProvider(Provider):
    """Disposable offline test transport for CLI and controller verification."""
    name = "mock"

    def __init__(self, config: dict, root: Path | str | None = None):
        self.model = config.get("model", "mock-model")
        patches_cfg = config.get("patches", {})
        if isinstance(patches_cfg, list):
            self.patches = {}
            for item in patches_cfg:
                if isinstance(item, dict):
                    k = item.get("path") or item.get("file_path")
                    v = item.get("content") or item.get("patch")
                    if k and v:
                        self.patches[k] = v
        else:
            self.patches = dict(patches_cfg)
        self.simulated = bool(config.get("simulated", False))
        self.offline = True
        self.script = config.get("script")
        self.root = Path(root) if root else Path(".")
        self.calls = []

    def invoke(self, request):
        self.calls.append(request)
        if self.script:
            proc = subprocess.run(
                [sys.executable, self.script],
                input=json.dumps({
                    "task_id": request.task_id,
                    "role": request.role,
                    "input_packet": request.input_packet,
                    "tool_results": request.tool_results,
                }),
                text=True,
                capture_output=True,
                check=True,
            )
            raw = json.loads(proc.stdout)
            tool_calls = [ToolCall(c["name"], c.get("arguments", c.get("arguments_json")), c.get("call_id", f"call-{i}"))
                          for i, c in enumerate(raw.get("tool_calls", []))]
            return InvocationResult(
                output=raw.get("output"),
                tool_calls=tool_calls,
                model=self.model,
                usage=TokenUsage(input_tokens=15, output_tokens=25, evidence_status="reported"),
            )

        packet = request.input_packet.get("input", {}).get("packet", {})
        if not packet:
            packet = request.input_packet.get("packet", {})

        ownership = packet.get("ownership", [])
        path = ownership[0] if ownership else "value.txt"

        if not request.tool_results:
            content = self.patches.get(path, "new\n")
            target = self.root / path
            before_hash = digest(target.read_bytes()) if target.exists() else None
            return InvocationResult(
                tool_calls=[ToolCall("patch.apply", {"path": path, "before_hash": before_hash, "content": content}, f"call-{len(self.calls)}")],
                model=self.model,
                usage=TokenUsage(input_tokens=15, output_tokens=25, evidence_status="reported"),
            )

        if packet.get("return_schema") == "implementation-judgment/v1":
            output = {
                "schema": "implementation-judgment/v1",
                "status": "READY_FOR_VERIFICATION",
                "changed_paths": [path],
                "criterion_results": [{"id": c["id"], "status": "pending_verification"} for c in packet.get("acceptance_criteria", [])],
                "unresolved_issues": [],
                "next_action": "Coordinator verifies",
            }
        else:
            output = {
                "schema": "worker-result/v2",
                "status": "READY_FOR_VERIFICATION",
                "project_id": packet.get("project_id"),
                "run_id": packet.get("run_id"),
                "work_item_id": packet.get("work_item_id"),
                "plan_hash": packet.get("plan_hash"),
                "authorization_ref": packet.get("authorization_ref"),
                "criterion_results": [
                    {"id": c["id"], "status": "pending_verification", "evidence_refs": []}
                    for c in packet.get("acceptance_criteria", [])
                ],
            }
        return InvocationResult(
            output=output,
            model=self.model,
            usage=TokenUsage(input_tokens=20, output_tokens=30, evidence_status="reported"),
        )

