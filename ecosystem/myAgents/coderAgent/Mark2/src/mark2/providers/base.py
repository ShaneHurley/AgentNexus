"""Provider base interfaces and models for the extracted Mark 2 transport."""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class PreparedWire:
    prompt_text: str
    schema_text: str
    max_output_tokens: int


@dataclass(frozen=True)
class Invocation:
    """Standardized invocation request sent to a provider."""
    run_id: str
    role: str
    prompt: str
    input_packet: dict[str, Any]
    model_tier: str
    max_output_tokens: int
    idempotency_key: str
    model: str = "unknown"
    tools: tuple = ()
    tool_results: tuple = ()
    turn: int = 0
    reasoning: bool = False
    output_schema: dict[str, Any] | None = None
    deadline: float | None = None
    credential_ref: str | None = None
    catalog_id: str | None = None
    policy_id: str | None = None
    provider_options: dict[str, Any] = field(default_factory=dict)
    max_transport_retries: int = 0
    evidence_journal: Any = field(default=None, repr=False, compare=False)
    prepared_wire: PreparedWire | None = field(default=None, repr=False, compare=False)

    def __post_init__(self):
        import math
        if self.max_transport_retries not in (0, 1, 2):
            raise ValueError("transport retries must be 0..2")
        if self.deadline is not None and not math.isfinite(self.deadline):
            raise ValueError("deadline must be finite")


@dataclass
class ToolCall:
    """Tool invocation requested by a model."""
    name: str
    arguments: dict[str, Any]
    call_id: str = ""


@dataclass
class TokenUsage:
    """Token usage and accounting details."""
    input_tokens: int | None = None
    output_tokens: int | None = None
    total_tokens: int | None = None
    cost_usd: float | None = None
    cached_tokens: int | None = None
    reasoning_tokens: int | None = None
    evidence_status: str = "unknown"
    cache_creation_tokens: int | None = None
    cached_input_is_subset: bool | None = None
    reasoning_output_is_subset: bool | None = None

    def __post_init__(self):
        import math
        if self.evidence_status not in {"unknown","estimated","reported","reconciled"}:
            raise ValueError("invalid usage evidence")
        for count in (self.input_tokens,self.output_tokens,self.total_tokens,self.cached_tokens,self.reasoning_tokens,self.cache_creation_tokens):
            if count is not None and (not isinstance(count,int) or isinstance(count,bool) or count<0):
                raise ValueError("invalid token count")
        if self.cost_usd is not None and (not math.isfinite(self.cost_usd) or self.cost_usd<0):
            raise ValueError("invalid reported cost")
        for flag,child,parent in ((self.cached_input_is_subset,self.cached_tokens,self.input_tokens),(self.reasoning_output_is_subset,self.reasoning_tokens,self.output_tokens)):
            if flag is not None and type(flag) is not bool:raise ValueError("invalid usage subset semantics")
            if flag is True and child is not None and parent is not None and child>parent:raise ValueError("usage subset exceeds parent")
        if self.total_tokens is None and self.input_tokens is not None and self.output_tokens is not None:
            self.total_tokens=self.input_tokens+self.output_tokens

    @classmethod
    def from_counts(
        cls,
        prompt_tokens: int = 0,
        completion_tokens: int = 0,
        cost_per_1k: float | None = None,
    ) -> TokenUsage:
        total = prompt_tokens + completion_tokens
        cost = (total / 1000.0) * cost_per_1k if cost_per_1k is not None else None
        return cls(
            input_tokens=prompt_tokens,
            output_tokens=completion_tokens,
            total_tokens=total,
            cost_usd=cost,
            evidence_status="estimated" if cost is not None else "reported",
        )


@dataclass
class InvocationResult:
    """Result returned by a provider invocation."""
    output: dict[str, Any] | None = None
    input_tokens: int | None = None
    output_tokens: int | None = None
    model: str = "unknown"
    raw_ref: str | None = None
    tool_calls: list[ToolCall] = field(default_factory=list)
    raw_text: str | None = None
    usage: TokenUsage | None = None

    provider_request_id: str | None = None
    finish_reason: str | None = None
    cancellation_status: str = "unsupported"

    def __post_init__(self) -> None:
        if self.usage is None and (self.input_tokens is not None or self.output_tokens is not None):
            self.usage=TokenUsage(input_tokens=self.input_tokens,output_tokens=self.output_tokens,evidence_status="reported")
        elif self.usage is not None:
            if self.input_tokens is None: self.input_tokens=self.usage.input_tokens
            if self.output_tokens is None: self.output_tokens=self.usage.output_tokens


@dataclass(frozen=True)
class ProviderCapabilities:
    tools: bool = False
    json_schema: bool = False
    streaming: bool = False
    cancellation: bool = False

@dataclass(frozen=True)
class StreamEvent:
    type: str
    text: str | None = None
    tool_call: ToolCall | None = None
    usage: TokenUsage | None = None
    provider_request_id: str | None = None
    finish_reason: str | None = None

@dataclass(frozen=True)
class WireMeasurement:
    """Exact serialized wire measurements and component counts."""
    prompt_bytes: int
    schema_bytes: int
    total_wire_bytes: int
    component_bytes: dict[str, int]
    estimated_input_tokens: int
    output_reserve_tokens: int
    total_estimated_context: int
    context_limit: int | None
    fits: bool
    diagnostic: str = ""


class Provider(ABC):
    """Abstract base provider for LLM and agent invocations."""
    name: str = "provider"
    capabilities = ProviderCapabilities()

    def cancel(self, request_id: str) -> str:
        return "unsupported"

    def prepare_wire(self, request: Invocation) -> PreparedWire:
        """Produce the prepared transport representation for this provider."""
        import json
        from ..prompt_rendering import serialize_codex_prompt
        prompt_text = serialize_codex_prompt(request)
        schema_text = json.dumps(request.output_schema or {})
        max_output_tokens = request.max_output_tokens or 8192
        return PreparedWire(prompt_text=prompt_text, schema_text=schema_text, max_output_tokens=max_output_tokens)

    def measure_envelope(self, request: Invocation, *, context_limit: int | None = None) -> WireMeasurement:
        """Produce exact serialized wire measurements and component counts without side effects or provider calls."""
        import json
        prepared = request.prepared_wire or self.prepare_wire(request)
        prompt_text = prepared.prompt_text
        schema_text = prepared.schema_text
        prompt_bytes = len(prompt_text.encode("utf-8"))
        schema_bytes = len(schema_text.encode("utf-8"))
        total_wire_bytes = prompt_bytes + schema_bytes
        parsed = json.loads(prompt_text)
        component_bytes = {
            "input_packet": len(json.dumps(parsed.get("input_packet")).encode("utf-8")),
            "instructions": len(json.dumps(parsed.get("instructions")).encode("utf-8")),
            "allowed_tool_requests": len(json.dumps(parsed.get("allowed_tool_requests")).encode("utf-8")),
            "instructions_for_tools": len(json.dumps(parsed.get("instructions_for_tools")).encode("utf-8")),
            "output_schema": schema_bytes,
            "tool_results": len(json.dumps(parsed.get("tool_results")).encode("utf-8")),
        }
        estimated_input_tokens = (total_wire_bytes + 3) // 4 + 128
        output_reserve_tokens = prepared.max_output_tokens or 8192
        total_estimated_context = estimated_input_tokens + output_reserve_tokens
        fits = (total_wire_bytes <= 1_000_000) and (context_limit is None or total_estimated_context <= context_limit)
        diagnostic = ""
        if not fits:
            diagnostic = f"Total wire bytes ({total_wire_bytes}) or estimated context ({total_estimated_context}) exceeds limit ({context_limit})"
        return WireMeasurement(
            prompt_bytes=prompt_bytes,
            schema_bytes=schema_bytes,
            total_wire_bytes=total_wire_bytes,
            component_bytes=component_bytes,
            estimated_input_tokens=estimated_input_tokens,
            output_reserve_tokens=output_reserve_tokens,
            total_estimated_context=total_estimated_context,
            context_limit=context_limit,
            fits=fits,
            diagnostic=diagnostic,
        )

    @abstractmethod
    def invoke(self, request: Invocation) -> InvocationResult:
        """Execute request and return InvocationResult."""
        ...


class ProviderError(RuntimeError):
    """Sanitized remote uncertainty; never retry unknown effects."""
    def __init__(self, message="provider request failed", *, category="transport", remote_acceptance="unknown", retryable=False, provider_request_id=None):
        super().__init__(message)
        self.category=category
        self.remote_acceptance=remote_acceptance
        self.retryable=retryable
        self.provider_request_id=provider_request_id
