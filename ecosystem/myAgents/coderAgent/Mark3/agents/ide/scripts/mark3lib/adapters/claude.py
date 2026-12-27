import json
NAME, BINARY, CONVENTION = "claude", "claude", "claude-input-excludes-cache"


def command(binary, model, prompt, cwd, schema=None, resume=None, readonly=False, max_turns=30):
    a = [binary, "-p", "--strict-mcp-config", "--disable-slash-commands", "--disallowedTools", "WebSearch",
         "--permission-mode", "plan" if readonly else "acceptEdits", "--output-format", "json", "--model", model,
         "--max-turns", str(max_turns)]
    if resume: a += ["--resume", resume]
    else: a += ["--no-session-persistence"] if not schema else []
    if schema: a += ["--json-schema", json.dumps(schema)]
    return a + [prompt]


def parse(stdout):
    """Return dict of reply, session_id, model_observed, usage (None when unreported), cost."""
    try: d = json.loads(stdout)
    except ValueError: return {"reply": stdout, "session_id": None, "model_observed": None, "model_source": None,
                               "usage": {}, "cost_usd": None}
    u, mu = d.get("usage") or {}, d.get("modelUsage") or {}
    return {"reply": d.get("result") if d.get("result") is not None else d.get("structured_output"),
            "session_id": d.get("session_id"), "model_observed": next(iter(mu), None), "model_source": "modelUsage" if mu else None,
            "usage": {"input_uncached": u.get("input_tokens"), "cache_read": u.get("cache_read_input_tokens"),
                      "cache_write": u.get("cache_creation_input_tokens"), "output": u.get("output_tokens"), "reasoning": None},
            "cost_usd": d.get("total_cost_usd")}
