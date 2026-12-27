"""Pure, zero-dependency Python 3.12 contract records and strict JSON helpers."""

from __future__ import annotations

from dataclasses import FrozenInstanceError, asdict, dataclass, fields, is_dataclass, field
import json
from typing import Any, Mapping, Self


def validate_no_floats(obj: Any, context: str = "binding") -> None:
    """Raise ValueError if any float appears anywhere inside obj."""
    if isinstance(obj, float):
        raise ValueError(f"float value not allowed in {context}: {obj!r}")
    if isinstance(obj, Mapping):
        for k, v in obj.items():
            validate_no_floats(k, context=context)
            validate_no_floats(v, context=context)
    elif isinstance(obj, (list, tuple, set, frozenset)):
        for item in obj:
            validate_no_floats(item, context=context)
    elif is_dataclass(obj) and not isinstance(obj, type):
        for f in fields(obj):
            validate_no_floats(getattr(obj, f.name), context=context)


def _reject_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate JSON key: {key!r}")
        result[key] = value
    return result


def _reject_constant(constant: str) -> Any:
    raise ValueError(f"invalid JSON constant: {constant!r}")


def parse_json_strict(raw: bytes | str) -> Any:
    """Parse UTF-8 JSON strictly, rejecting duplicate keys and NaN/Infinity/-Infinity."""
    if isinstance(raw, bytes):
        text = raw.decode("utf-8", errors="strict")
    elif isinstance(raw, str):
        # Ensure lone surrogates are rejected as invalid UTF-8.
        raw.encode("utf-8", errors="strict")
        text = raw
    else:
        raise TypeError(f"expected bytes or str, got {type(raw).__name__}")

    return json.loads(
        text,
        object_pairs_hook=_reject_duplicate_keys,
        parse_constant=_reject_constant,
    )


def canonical_json(obj: Any) -> str:
    """Serialize obj to canonical JSON with sorted keys and compact separators."""
    data = asdict(obj) if (is_dataclass(obj) and not isinstance(obj, type)) else obj
    validate_no_floats(data, context="canonical_json")
    return json.dumps(
        data,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    )


class _ContractBase:
    """Shared strict serialization helpers for frozen contract dataclasses."""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)  # type: ignore[arg-type]

    def to_json(self) -> str:
        return canonical_json(self)

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> Self:
        if not isinstance(data, Mapping):
            raise ValueError(f"{cls.__name__} expects a mapping, got {type(data).__name__}")
        expected = {f.name for f in fields(cls)}  # type: ignore[arg-type]
        actual = set(data.keys())
        missing = sorted(expected - actual)
        extra = sorted(actual - expected)
        if missing or extra:
            parts: list[str] = []
            if missing:
                parts.append(f"missing={missing}")
            if extra:
                parts.append(f"extra={extra}")
            raise ValueError(f"{cls.__name__} field mismatch: {', '.join(parts)}")
        validate_no_floats(data, context=cls.__name__)
        return cls(**{k: data[k] for k in expected})  # type: ignore[call-arg]

    @classmethod
    def from_json(cls, raw: bytes | str) -> Self:
        parsed = parse_json_strict(raw)
        return cls.from_dict(parsed)


@dataclass(frozen=True)
class ScopeV1(_ContractBase):
    subject_id: str
    issuer: str
    installation: str
    project_key: str
    purpose: str
    actions: list[str] | tuple[str, ...]
    allowed_paths: list[str] | tuple[str, ...]
    collections: list[str] | tuple[str, ...]
    grant_ids: list[str] | tuple[str, ...]
    policy_epoch: int
    restriction_seq: int
    task_id: str
    head: str
    expires_at: str
    max_bytes: int
    max_calls: int


@dataclass(frozen=True)
class SpanV1(_ContractBase):
    project_key: str
    doc_id: str
    revision_id: str
    file_sha256: str
    start_byte: int
    end_byte: int
    span_sha256: str
    anchor: str
    evidence_type: str
    observed_at: str


@dataclass(frozen=True)
class BriefV1(_ContractBase):
    project_key: str
    member: str
    project_revision: str
    policy_epoch: int
    task_id: str
    head: str
    decision: str
    rationale: str
    changes: list[Any] | tuple[Any, ...]
    attempts: list[Any] | tuple[Any, ...]
    blockers: list[Any] | tuple[Any, ...]
    disputes: list[Any] | tuple[Any, ...]
    next_or_gap: str
    citations: list[Any] | tuple[Any, ...]
    coverage: Any
    omitted: list[Any] | tuple[Any, ...]
    next_text: str = ""


@dataclass(frozen=True)
class MethodV1(_ContractBase):
    id: str
    version: str
    problem: str
    approach: str
    requires: list[str] | tuple[str, ...]
    counterexample: str
    cost: Any
    test: str
    aliases: list[str] | tuple[str, ...]
    status: str


@dataclass(frozen=True)
class ClaimV1(_ContractBase):
    id: str
    document_span: dict[str, Any] | SpanV1
    support: Any
    predicate: str
    expected: Any
    unit: str
    conditions: Any
    measured_at: str
    historical_revision: str
    locked: bool
    state: str
    reason: str
    base_digest: str


@dataclass(frozen=True)
class CopyPlanV1(_ContractBase):
    id: str
    project_key: str
    revision: str
    inventory_digest: str
    profile: str
    destination: str
    rows: list[Any] | tuple[Any, ...]
    patches: list[Any] | tuple[Any, ...]
    checks: list[Any] | tuple[Any, ...]
    unresolved: list[Any] | tuple[Any, ...]
    output_manifest_digest: str
    left_out: list[Any] | tuple[Any, ...] = field(default_factory=list)
    warnings: list[Any] | tuple[Any, ...] = field(default_factory=list)
    options: Any = None


@dataclass(frozen=True)
class ApprovalV1(_ContractBase):
    id: str
    subject: str
    action: str
    purpose: str
    audience: str
    destination: str
    input_revisions: list[Any] | tuple[Any, ...]
    selection_digest: str
    output_digest: str
    policy_epoch: int
    grant_ids: list[str] | tuple[str, ...]
    head: str
    restriction_seq: int
    expires_at: str
    state: str


@dataclass(frozen=True)
class RestrictionHeadV1(_ContractBase):
    authority_id: str
    installation: str
    restriction_seq: int
    ledger_sha256: str
    updated_utc: str
    open_session: bool


@dataclass(frozen=True)
class VoiceSnapshotV1(_ContractBase):
    as_of: str
    audience: str
    draft_id: str
    project_id: str
    revision: str
    policy_epoch: int
    facts: list[Any] | tuple[Any, ...]
    gaps: list[Any] | tuple[Any, ...]
    claim_digests: list[str] | tuple[str, ...]
    status: str


__all__ = [
    "ApprovalV1",
    "BriefV1",
    "ClaimV1",
    "CopyPlanV1",
    "FrozenInstanceError",
    "MethodV1",
    "RestrictionHeadV1",
    "ScopeV1",
    "SpanV1",
    "VoiceSnapshotV1",
    "canonical_json",
    "parse_json_strict",
    "validate_no_floats",
]
