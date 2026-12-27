import json
NAME, BINARY, CONVENTION = "codex", "codex", "codex-input-includes-cache"


def command(binary, model, prompt, cwd, schema_path=None, resume=None, readonly=False, effort="medium", last=None):
    base = [binary, "exec", "--json", "--ignore-user-config", "-c", 'forced_login_method="chatgpt"', "-c", 'approval_policy="never"',
            "-c", f"model_reasoning_effort={effort}", "-s", "read-only" if readonly else "workspace-write", "-C", str(cwd)]
    if model: base += ["-m", model]
    if schema_path: base += ["--output-schema", str(schema_path)]
    if last: base += ["-o", str(last)]
    return (base[:2] + ["resume", resume] + base[2:] if resume else base) + ["-"]


def parse(stdout):
    sid, usage, reply = None, None, None
    for line in stdout.splitlines():
        try: e = json.loads(line)
        except ValueError: continue
        if e.get("type") == "thread.started": sid = e.get("thread_id")
        elif e.get("type") == "turn.completed" and e.get("usage"):
            u = usage or {"input": 0, "cached": 0, "output": 0, "reasoning": 0}
            for k, f in (("input", "input_tokens"), ("cached", "cached_input_tokens"), ("output", "output_tokens"),
                         ("reasoning", "reasoning_output_tokens")):
                u[k] += e["usage"].get(f) or 0
            usage = u
        elif e.get("type") == "item.completed" and (e.get("item") or {}).get("type") == "agent_message":
            reply = e["item"].get("text")
    out = {} if usage is None else {"input_uncached": max(usage["input"] - usage["cached"], 0), "cache_read": usage["cached"],
                                    "cache_write": None, "output": usage["output"], "reasoning": usage["reasoning"]}
    return {"reply": reply, "session_id": sid, "model_observed": None, "model_source": None, "usage": out, "cost_usd": None}
