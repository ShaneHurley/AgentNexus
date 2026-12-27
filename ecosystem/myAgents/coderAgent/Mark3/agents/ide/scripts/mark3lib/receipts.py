"""Turn a parsed host result plus process facts into a mark3.receipt/1. Unknown numbers stay None, never 0."""
from . import schemas

FIELDS = ("input_uncached", "cache_read", "cache_write", "output", "reasoning")


def make(adapter, parsed, *, host_version, binary_path, model_requested, prefix_sha256, exit_code, wall_seconds, stdout_path):
    r = {"schema": "mark3.receipt/1", "host": adapter.NAME, "host_version": host_version, "binary_path": binary_path,
         "model_requested": model_requested, "model_observed": parsed.get("model_observed"),
         "model_source": parsed.get("model_source"), "session_id": parsed.get("session_id"), "convention": adapter.CONVENTION,
         "cost_usd": parsed.get("cost_usd"), "prefix_sha256": prefix_sha256, "exit_code": exit_code,
         "wall_seconds": wall_seconds, "stdout_path": str(stdout_path)}
    for f in FIELDS:
        r[f] = (parsed.get("usage") or {}).get(f)
    problems = schemas.validate("receipt", r)
    if problems: raise ValueError("bad receipt: " + "; ".join(problems))
    return r


def total(receipts):
    """Sum per convention; report coverage so a missing number is never shown as 0."""
    out = {}
    for r in receipts:
        t = out.setdefault(r["convention"], {"calls": 0, "reported": 0, "tokens": 0})
        t["calls"] += 1
        vals = [r[f] for f in FIELDS if r[f] is not None]
        if vals: t["reported"] += 1; t["tokens"] += sum(vals)
    return out


def describe(t):
    return f"{t['tokens']} tokens, {t['reported']} of {t['calls']} calls reported" if t["reported"] else f"unknown, 0 of {t['calls']} calls reported"
