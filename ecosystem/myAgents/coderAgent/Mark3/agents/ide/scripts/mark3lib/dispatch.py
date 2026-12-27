"""mark3 dispatch: validate, choose host by tier and quota, build prompt, launch in a Git copy, write the receipt."""
import json, os, shutil, subprocess, time
from pathlib import Path
from . import gitcopy, prompt, receipts, schemas
from .adapters import HOSTS

ORDER = ("claude", "codex", "agy", "cursor")      # preference when host is "auto"; agy and cursor only when asked unless healthy


def tier_model(manifest, host, tier):
    v = manifest["tiers"][host][tier]
    return (v.get("model", ""), v.get("effort")) if isinstance(v, dict) else (v, None)


def choose(brief, manifest, quota, installed, avoid=()):
    """Pick a host: the brief's own when set, else the first healthy installed one with a qualified model for the tier."""
    if brief["host"] != "auto":
        return brief["host"] if installed(brief["host"]) and quota(brief["host"]) != "out" else None
    for h in ORDER:
        if h in avoid or h in ("agy", "cursor") or not installed(h) or quota(h) == "out": continue   # agy/cursor only when asked, until qualified
        return h
    return None


def build(host, brief, manifest, cwd, feedback=None, round_no=0, resume=None, schema_dir=None):
    a = HOSTS[host]
    model, effort = tier_model(manifest, host, brief["tier"])
    text = prompt.assemble(brief, feedback, round_no)
    ro = brief["role"] in ("scout", "reviewer")
    if host == "claude": return a.command(a.BINARY, model, text, cwd, resume=resume, readonly=ro, max_turns=40 if ro else 60), model, text
    if host == "codex": return a.command(a.BINARY, model, "-", cwd, resume=resume, readonly=ro, effort=effort or "medium"), model, text
    if host == "agy": return a.command(a.BINARY, model, text, cwd, effort=effort, resume=resume, readonly=ro, timeout_min=brief["budget"]["wall_minutes"]), model, text
    return a.command(a.BINARY, model, text, cwd, resume=resume, readonly=ro), model, text


def launch(brief, manifest, repo, *, host, out_dir, feedback=None, round_no=0, resume=None, runner=None, binary_path=None, version="unknown"):
    """Run one node. Returns (receipt, parsed, worktree). Refuses an invalid brief or a missing binary."""
    problems = schemas.validate("brief", brief)
    if problems: raise ValueError("brief refused: " + "; ".join(problems))
    out_dir = Path(out_dir); out_dir.mkdir(parents=True, exist_ok=True)
    work = gitcopy.copy_at(repo, brief["base_commit"])
    argv, model, text = build(host, brief, manifest, work, feedback, round_no, resume)
    binary = binary_path or shutil.which(argv[0])
    if not binary: raise FileNotFoundError(f"{argv[0]} is not installed")
    argv[0] = binary
    env = {k: v for k, v in os.environ.items() if not k.endswith(("_API_KEY", "_AUTH_TOKEN"))}
    started = time.time()
    stdin = text if host == "codex" else None
    p = (runner or subprocess.run)(argv, cwd=work, env=env, input=stdin, capture_output=True, text=True,
                                  timeout=brief["budget"]["wall_minutes"] * 60)
    stdout_path = out_dir / f"{brief['brief_id']}.r{round_no}.stdout"
    stdout_path.write_text(p.stdout)
    parsed = HOSTS[host].parse(p.stdout)
    rec = receipts.make(HOSTS[host], parsed, host_version=version, binary_path=binary, model_requested=model or "default",
                        prefix_sha256=prompt.prefix_sha256(brief["role"]), exit_code=p.returncode,
                        wall_seconds=round(time.time() - started, 2), stdout_path=stdout_path)
    return rec, parsed, work


def collect(work, brief_id):
    """One commit on the worker's side branch, or none. Returns the commit sha or None when nothing changed."""
    if not gitcopy.git(work, "status", "--porcelain"): return None
    gitcopy.git(work, "add", "-A", "--", ".")
    gitcopy.git(work, "-c", "user.name=mark3", "-c", "user.email=mark3@local", "commit", "-q", "-m", f"mark3 {brief_id}")
    return gitcopy.git(work, "rev-parse", "HEAD")
