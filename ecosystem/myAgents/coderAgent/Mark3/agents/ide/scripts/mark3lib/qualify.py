"""mark3 qualify <host>: three tiny probes record what the host really reports. Unobserved stays UNOBSERVED, never guessed."""
import json, shutil, subprocess, time
from pathlib import Path
from .adapters import HOSTS

PROMPT = 'Reply with exactly this JSON and nothing else: {"ok": true}'


def probe(host, manifest, runner=None, binary=None, cwd=".", out_dir=None):
    a, run = HOSTS[host], runner or subprocess.run
    binary = binary or shutil.which(a.BINARY)
    if not binary: return {"host": host, "error": f"{a.BINARY} not installed"}, 127
    ver = run([binary, "--version"], capture_output=True, text=True, timeout=30)
    tier = manifest["tiers"][host]["cheap"]
    model = tier.get("model", "") if isinstance(tier, dict) else tier
    kw = {"resume": None, "readonly": True}
    first = _call(a, host, binary, model, PROMPT, cwd, kw, run)
    p1 = a.parse(first.stdout)
    second = None
    if p1["session_id"]:
        second = a.parse(_call(a, host, binary, model, PROMPT, cwd, {"resume": p1["session_id"], "readonly": True}, run).stdout)
    seen = lambda v: "OBSERVED" if v not in (None, {}, "") else "UNOBSERVED"
    rep = {"host": host, "at": int(time.time()), "version": (ver.stdout or ver.stderr).strip(), "binary": binary, "model_requested": model or "default",
           "model_observed": seen(p1["model_observed"]), "session_id": seen(p1["session_id"]), "resume_works": seen(second and second["reply"]),
           "usage_fields": {k: seen(v) for k, v in (p1["usage"] or {}).items()} or "UNOBSERVED", "cost_usd": seen(p1["cost_usd"]), "exit_code": first.returncode}
    if out_dir:
        Path(out_dir).mkdir(parents=True, exist_ok=True); (Path(out_dir) / f"{host}-{rep['at']}.json").write_text(json.dumps(rep, indent=2))
    allseen = all(rep[k] == "OBSERVED" for k in ("model_observed", "session_id", "resume_works")) and rep["usage_fields"] != "UNOBSERVED"
    return rep, 0 if allseen else 1


def _call(a, host, binary, model, prompt, cwd, kw, run):
    if host == "codex": argv = a.command(binary, model, "-", cwd, resume=kw.get("resume"), readonly=True)
    elif host == "claude": argv = a.command(binary, model or "haiku", prompt, cwd, resume=kw.get("resume"), readonly=True, max_turns=3)
    else: argv = a.command(binary, model, prompt, cwd, resume=kw.get("resume"), readonly=True)
    return run(argv, cwd=cwd, input=prompt if host == "codex" else None, capture_output=True, text=True, timeout=180)
