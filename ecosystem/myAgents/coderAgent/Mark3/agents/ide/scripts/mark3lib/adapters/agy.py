import json
NAME, BINARY, CONVENTION = "agy", "agy", "agy-unknown"


def command(binary, model, prompt, cwd, effort=None, resume=None, readonly=False, timeout_min=20):
    a = [binary, "--settings", json.dumps({"useG1Credits": False}), "--sandbox", "--output-format", "json",
         "--print-timeout", f"{timeout_min}m"]
    if model: a += ["--model", model]
    if effort: a += ["--effort", effort]
    if resume: a += ["--conversation", resume]
    if readonly: a += ["--mode=plan"]
    return a + ["-p", prompt]          # never --dangerously-skip-permissions


def parse(stdout):
    try: d = json.loads(stdout)
    except ValueError: d = {}
    reply = d.get("result", d.get("response", stdout)) if isinstance(d, dict) else stdout
    u = d.get("usage") if isinstance(d, dict) and isinstance(d.get("usage"), dict) else {}      # seen in a real reply on 2026-12-26: input leaves out the cache, output includes thinking
    usage = {"input_uncached": u.get("input_tokens"), "cache_read": u.get("cache_read_tokens"), "cache_write": None, "output": u.get("output_tokens"), "reasoning": u.get("thinking_tokens")} if u else {}
    return {"reply": reply, "session_id": d.get("conversation_id") if isinstance(d, dict) else None,
            "model_observed": None, "model_source": None, "usage": usage, "cost_usd": None}
