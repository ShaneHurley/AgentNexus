"""Subcommands for the lean orchestrator: start, scout, map, plan check, dispatch, witness, hosts gen, metrics."""
import hashlib, json, os, re, shutil, sys, time
from pathlib import Path
from . import dispatch, gitcopy, hostgen, mapcheck, metrics, plan_check, schemas, sizer, store as storemod, witness

WORDS = {("start",), ("scout",), ("map", "verify"), ("map", "save"), ("plan", "check"), ("dispatch",), ("witness",), ("hosts", "gen"), ("metrics",), ("qualify",)}


def wants(words):
    return any(tuple(words[:len(w)]) == w for w in WORDS)


def repo_root():
    return Path(gitcopy.git(".", "rev-parse", "--show-toplevel"))


def db():
    home = Path(os.environ.get("MARK3_HOME") or Path.home() / ".mark3")
    return storemod.Store(home / "state.sqlite")


def task_dir(root, id):
    return root / ".mark3" / "tasks" / id


def manifest_path(root):
    mine = root / "hosts" / "manifest.toml"
    package = Path(__file__).resolve().parents[4]
    repo = package.parents[2] / "AgentNexus" if package.name == "Mark3" else package
    return mine if mine.exists() else repo / "core/hosts/manifest.toml"


def say(*a): print(*a); return 0


def start(root, goal, flag=None, host="auto"):
    size, needs_scout = sizer.pre_size(goal, flag)
    slug = re.sub(r"[^a-z0-9]+", "-", goal.lower()).strip("-")[:24] or "task"
    tid = f"t-{time.strftime('%Y%m%d')}-{slug}"
    parts = [p.strip() for p in re.split(r"[;\n]", goal) if p.strip()] or [goal]
    d = task_dir(root, tid); (d / "briefs").mkdir(parents=True, exist_ok=True)
    base = gitcopy.git(root, "rev-parse", "--short", "HEAD")
    (d / "goal.json").write_text(json.dumps({"goal": goal, "criteria": {f"C{i + 1}": p for i, p in enumerate(parts)}, "size": size}, indent=2))
    scout = {"schema": "mark3.brief/1", "task_id": tid, "brief_id": f"{tid}.scout", "role": "scout", "tier": "cheap", "host": host, "size": "SMALL",
             "goal_ref": "C1", "FILES": {"read": ["**"], "write": []}, "DO": f"Map the code this request touches: {' '.join(goal.split()[:60])}",
             "DO_NOT_TOUCH": ["acceptance/**", ".mark3/**"], "DONE_WHEN": ["check:scoutmap-valid"],
             "STOP_IF": ["budget.tokens reached", "40 tool calls used"], "needs": [], "budget": {"tokens": 25000, "wall_minutes": 5, "repair_rounds": 0},
             "return": {"schema": "mark3.result/1", "max_words": 150}, "base_commit": base, "map_ref": None}
    problems = schemas.validate("brief", scout)
    if problems: return say("mark3: refused:", "; ".join(problems)) or 2
    (d / "scout-brief.json").write_text(json.dumps(scout, indent=2))
    db().add_task(tid, str(root), goal, size, "solo" if size == "SMALL" else "scouted", base)
    print(f"task {tid}\nsize {size} ({'no scout needed' if not needs_scout else 'scout first'})")
    for k, v in json.loads((d / "goal.json").read_text())["criteria"].items(): print(f"  {k}: {v}")
    return 0


def parse_json_reply(reply):
    if isinstance(reply, dict): return reply
    m = re.search(r"\{.*\}", reply or "", re.S)
    return json.loads(m.group(0)) if m else None


def map_save(root, tid, text):
    try: m = parse_json_reply(text)
    except ValueError: m = None
    problems = ["reply is not JSON"] if m is None else schemas.validate("scoutmap", m)
    if problems: return say("mark3: bad map:", *problems) or 1
    (task_dir(root, tid) / "scoutmap.json").write_text(json.dumps(m, indent=2)); return say("saved scoutmap.json")


def map_verify(root, tid):
    d = task_dir(root, tid)
    try: m = json.loads((d / "scoutmap.json").read_text())
    except (OSError, ValueError): return say("mark3: no readable scoutmap.json") or 2
    head = gitcopy.git(root, "rev-parse", "--short", "HEAD")
    changed = gitcopy.git(root, "diff", "--name-only", f"{m['base_commit']}..{head}", check=False).splitlines() if head != m["base_commit"] else []
    rep = mapcheck.verify(m, root, head, changed)
    rep["size"] = sizer.final_size(m, rep)
    (d / "map-verify.json").write_text(json.dumps(rep, indent=2))
    code = mapcheck.exit_code(rep)
    print(f"{'OK' if code == 0 else 'DRIFT' if code == 1 else 'BROKEN'} size={rep['size']} drift={len(rep['drift'])} missed={len(rep['missed'])} stale={rep['stale']}")
    return code


def plan_check_cmd(root, tid):
    d = task_dir(root, tid)
    try: plan = json.loads((d / "plan.json").read_text())
    except (OSError, ValueError) as e: return say("mark3: cannot read plan.json:", e) or 2
    base = plan["briefs"][0]["base_commit"] if plan.get("briefs") else gitcopy.git(root, "rev-parse", "--short", "HEAD")
    code, msgs, frozen = plan_check.run(root, plan, tid, base)
    for m in msgs: print(m)
    if code: return code
    s = db()
    for c in plan["checks"]:
        s.add_check(tid, c, gitcopy.tree_sha256(root, f"acceptance/{tid}"), frozen)
    for b in plan["briefs"]:
        b["base_commit"] = frozen
        (d / "briefs" / f"{b['brief_id'].split('.')[-1]}.json").write_text(json.dumps(b, indent=2))
        s.add_brief(b, hashlib.sha256(json.dumps(b, sort_keys=True).encode()).hexdigest())
    return say(f"frozen {frozen[:9]}; {len(plan['briefs'])} brief(s) queued")


def dispatch_cmd(root, brief_file, host_flag=None):
    brief = json.loads(Path(brief_file).read_text())
    manifest, _ = hostgen.load(manifest_path(root))
    installed = lambda h: shutil.which(__import__("mark3lib.adapters", fromlist=["HOSTS"]).HOSTS[h].BINARY) is not None
    host = host_flag or dispatch.choose(brief, manifest, lambda h: "ok", installed)
    if not host: return say("mark3: no healthy host for this brief") or 3
    try: rec, parsed, work = dispatch.launch(brief, manifest, root, host=host, out_dir=task_dir(root, brief["task_id"]) / "receipts")
    except (ValueError, FileNotFoundError) as e: return say("mark3: refused:", e) or 1
    commit = dispatch.collect(work, brief["brief_id"]) if brief["role"] not in ("scout", "reviewer") else None
    s = db()
    if s.node(brief["brief_id"]):
        s.receipt(brief["brief_id"], rec)
        if commit and rec["exit_code"] == 0:
            # The commit lives in an independent clone. Keep it reachable without
            # modifying HEAD, the current branch or the user's index.
            gitcopy.git(root, "fetch", "--no-tags", "--no-write-fetch-head", str(work),
                        commit + ":refs/mark3/candidates/" + commit)
            with s.tx() as db_conn:
                db_conn.execute("UPDATE nodes SET commit_sha=?,worktree=? WHERE id=?",
                                (commit, str(work), brief["brief_id"]))
                s.event(brief["task_id"], brief["brief_id"], "candidate-recorded", commit)
    (task_dir(root, brief["task_id"]) / "results").mkdir(exist_ok=True)
    (task_dir(root, brief["task_id"]) / "results" / f"{brief['brief_id']}.json").write_text(json.dumps({"receipt": rec, "reply": parsed["reply"], "commit": commit, "worktree": str(work)}, indent=2, default=str))
    print(f"{host} exit={rec['exit_code']} commit={commit or 'none'} session={rec['session_id'] or 'unknown'}")
    return 0 if rec["exit_code"] == 0 else 1


def witness_cmd(root, tid, node=None):
    s, worst = db(), 0
    candidates = s.db.execute("SELECT * FROM nodes WHERE task_id=? AND commit_sha IS NOT NULL" +
                              (" AND id=?" if node else ""), (tid, node) if node else (tid,)).fetchall()
    if not candidates:
        return say("BROKEN: no candidate available") or 2
    for n in candidates:
        b = json.loads(n["brief_json"])
        rows = {r["id"]: r for r in s.db.execute("SELECT * FROM checks WHERE task_id=?", (tid,)).fetchall()}
        cmds = [rows[d.split(":", 1)[1]]["command"] for d in b["DONE_WHEN"] if d.split(":", 1)[1] in rows]
        if not cmds or len(cmds) != len(b["DONE_WHEN"]):
            return say("BROKEN: incomplete frozen checks") or 2
        frozen = next(iter(rows.values()))["frozen_commit"]
        v, why = witness.verdict(root, tid, frozen, n["commit_sha"], cmds)
        print(f"{v} {n['id']}: {why}")
        worst = max(worst, witness.exit_code(v))
    return worst


def main(words):
    root = repo_root()
    flags, rest, i = [], [], 0
    while i < len(words):                                  # flags may sit anywhere; --host/--node take a value
        if words[i] in ("--host", "--node") and i + 1 < len(words): flags += words[i:i + 2]; i += 2
        elif words[i].startswith("--"): flags.append(words[i]); i += 1
        else: rest.append(words[i]); i += 1
    words = rest
    if words[:1] == ["start"]:
        flag = next((f[2:].upper() for f in flags if f in ("--small", "--medium", "--large")), None)
        host = flags[flags.index("--host") + 1] if "--host" in flags else "auto"
        return start(root, " ".join(words[1:]), flag, host) if len(words) > 1 else say("usage: mark3 start \"<goal>\"") or 2
    if words[:2] == ["map", "verify"] and len(words) == 3: return map_verify(root, words[2])
    if words[:2] == ["map", "save"] and len(words) == 3: return map_save(root, words[2], sys.stdin.read())
    if words[:2] == ["plan", "check"] and len(words) == 3: return plan_check_cmd(root, words[2])
    if words[:1] == ["dispatch"] and len(words) >= 2: return dispatch_cmd(root, words[1], flags[flags.index("--host") + 1] if "--host" in flags else None)
    if words[:1] == ["witness"] and len(words) >= 2: return witness_cmd(root, words[1], flags[flags.index("--node") + 1] if "--node" in flags else None)
    if words[:2] == ["hosts", "gen"]:
        changed = hostgen.gen(root, check="--check" in flags)
        for c in changed: print(("drift: " if "--check" in flags else "wrote: ") + c)
        return 1 if changed and "--check" in flags else 0
    if words[:1] == ["qualify"] and len(words) == 2:
        from . import qualify
        manifest, _ = hostgen.load(manifest_path(root))
        rep, code = qualify.probe(words[1], manifest, cwd=root, out_dir=root / ".mark3" / "qualify")
        print(json.dumps(rep, indent=2)); return code
    if words[:1] == ["metrics"]:
        print(json.dumps(metrics.report(db().receipts(), 0, 0), indent=2)); return 0
    if words[:1] == ["scout"] and len(words) == 2:
        return dispatch_cmd(root, task_dir(root, words[1]) / "scout-brief.json")
    return say("mark3: bad usage; see docs/plans/lean-orchestrator-plan.md") or 2
