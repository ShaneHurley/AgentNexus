import json


def render_readiness(report):
    """Return a deterministic compact JSON representation of *report*."""
    return json.dumps(report, sort_keys=True, separators=(",", ":")) + "\n"
