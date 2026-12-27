import json
NAME, BINARY, CONVENTION = "cursor", "agent", "cursor-unknown"


def command(binary, model, prompt, cwd, resume=None, readonly=False):
    a = [binary, "-p", "--output-format", "json", "--workspace", str(cwd)]
    if model: a += ["--model", model]
    if not readonly: a += ["--force"]          # without --force the CLI only proposes edits
    if resume: a += ["--resume", resume]
    return a + [prompt]


def parse(stdout):
    try: d = json.loads(stdout)
    except ValueError: d = {}
    d = d if isinstance(d, dict) else {}
    return {"reply": d.get("result", stdout), "session_id": d.get("session_id"), "model_observed": None,
            "model_source": None, "usage": {}, "cost_usd": None}      # every token field stays null until qualified
