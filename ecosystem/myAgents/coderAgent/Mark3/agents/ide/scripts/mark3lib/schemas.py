"""The five mark3 contracts as one spec table. validate() returns problems (empty = valid); no dependencies."""
import fnmatch, json, re

CAPS = {"SMALL": 25000, "MEDIUM": 120000, "LARGE": 250000}
ROLES, TIERS, SIZES = ("scout", "worker", "reviewer", "lead"), ("cheap", "mid", "smart"), tuple(CAPS)
RISKS = ("persistence", "security", "migration", "irreversible", "public-interface", "concurrency")
STR, INT, NUM, NUL = "str", "int", "num", "nullable-int"
S = lambda *k: ("strs", k)          # list of strings
E = lambda *v: ("enum", v)          # one of
L = lambda spec: ("list", spec)     # list of objects
O = lambda spec: ("obj", spec)      # nested object
OPT = lambda t: ("opt", t)          # may be absent
NS = lambda t: ("nullable", t)      # may be null

SPECS = {
    "brief": {"schema": E("mark3.brief/1"), "task_id": STR, "brief_id": STR, "role": E(*ROLES), "tier": E(*TIERS),
              "host": STR, "size": E(*SIZES), "goal_ref": STR, "FILES": O({"read": S(), "write": S()}), "DO": STR,
              "DO_NOT_TOUCH": S(), "DONE_WHEN": S(), "STOP_IF": S(), "needs": S(),
              "budget": O({"tokens": INT, "wall_minutes": INT, "repair_rounds": INT}),
              "return": O({"schema": E("mark3.result/1"), "max_words": INT}), "base_commit": STR,
              "map_ref": OPT(NS(O({"path": STR, "sha256": STR, "items": S()})))},
    "result": {"schema": E("mark3.result/1"), "brief_id": STR, "status": E("done", "blocked", "stopped"),
               "changed_files": S(), "claims": L({"claim": STR, "proof": STR}), "open_questions": S(),
               "stopped_because": NS(STR)},
    "scoutmap": {"schema": E("mark3.scoutmap/1"), "task_id": STR, "base_commit": STR,
                 "entry_points": L({"id": STR, "file": STR, "line": INT, "symbol": STR, "why": STR}),
                 "touch_candidates": L({"file": STR, "confidence": NUM, "evidence": STR}),
                 "callers": L({"symbol": STR, "command": STR, "count": INT}),
                 "tests": L({"file": STR, "command": STR}), "risk_flags": ("strs", RISKS),
                 "open_questions": S(), "not_checked": S(), "limits": O({"files_opened": INT, "searches": INT})},
    "plan": {"schema": E("mark3.plan/1"), "task_id": STR, "route": E("solo", "scouted", "team"), "question": STR,
             "checks": L({"id": STR, "command": STR, "files": L({"path": STR, "content": STR}),
                          "expect_fail": STR, "kind": E("new-behaviour", "refactor")}),
             "briefs": ("any", None)},
    "receipt": {"schema": E("mark3.receipt/1"), "host": STR, "host_version": STR, "binary_path": STR,
                "model_requested": STR, "model_observed": NS(STR), "model_source": NS(STR), "session_id": NS(STR),
                "convention": STR, "input_uncached": NUL, "cache_read": NUL, "cache_write": NUL, "output": NUL,
                "reasoning": NUL, "cost_usd": ("nullable", NUM), "prefix_sha256": STR, "exit_code": INT,
                "wall_seconds": NUM, "stdout_path": STR},
}


def _check(t, v, path, out):
    if isinstance(t, str):
        if t == STR and not isinstance(v, str): out.append(f"{path}: must be a string")
        elif t == INT and (not isinstance(v, int) or isinstance(v, bool)): out.append(f"{path}: must be an integer")
        elif t == NUM and (not isinstance(v, (int, float)) or isinstance(v, bool)): out.append(f"{path}: must be a number")
        elif t == NUL and v is not None and (not isinstance(v, int) or isinstance(v, bool)):
            out.append(f"{path}: must be an integer or null")
        return
    kind, arg = t
    if kind == "nullable":
        return None if v is None else _check(arg, v, path, out)
    if kind == "opt":
        return _check(arg, v, path, out)
    if kind == "enum":
        if v not in arg: out.append(f"{path}: must be one of {list(arg)}")
    elif kind == "strs":
        if not isinstance(v, list) or not all(isinstance(x, str) for x in v): out.append(f"{path}: must be a list of strings")
        elif arg and not set(v) <= set(arg): out.append(f"{path}: allowed values {list(arg)}")
    elif kind == "list":
        if not isinstance(v, list): out.append(f"{path}: must be a list")
        else:
            for i, item in enumerate(v): _check(("obj", arg), item, f"{path}[{i}]", out)
    elif kind == "obj":
        _obj(arg, v, path, out)


def _obj(spec, v, path, out):
    if not isinstance(v, dict): return out.append(f"{path or 'root'}: must be an object")
    for k in v:
        if k not in spec: out.append(f"{path}{k}: unknown field")
    for k, t in spec.items():
        if k in v: _check(t, v[k], f"{path}{k}", out)
        elif not (isinstance(t, tuple) and t[0] == "opt"): out.append(f"{path}{k}: missing")


def glob_match(path, pattern):
    """fnmatch where ** spans folders; a trailing /** also matches the folder itself."""
    rx = re.escape(pattern).replace(r"\*\*", "\0").replace(r"\*", "[^/]*").replace("\0", ".*").replace(r"\?", "[^/]")
    return re.fullmatch(rx, path) is not None or fnmatch.fnmatchcase(path, pattern)


def brief_rules(b):
    out, files, role = [], b.get("FILES", {}), b.get("role")
    read, write = files.get("read", []), files.get("write", [])
    for w in write:
        if w not in read: out.append(f"rule 1: write path {w} is not in FILES.read")
        for g in b.get("DO_NOT_TOUCH", []):
            if glob_match(w, g): out.append(f"rule 1: write path {w} matches DO_NOT_TOUCH {g}")
    done = b.get("DONE_WHEN", [])
    if not done or not all(isinstance(d, str) and re.fullmatch(r"check:[\w.-]+", d) for d in done):
        out.append("rule 2: DONE_WHEN must hold only check:<id> entries and at least one")
    do = b.get("DO", "")
    if "\n\n" in do.strip() or len(do.split()) > 120: out.append("rule 3: DO must be one paragraph of at most 120 words")
    cap = CAPS.get(b.get("size"))
    if cap and b.get("budget", {}).get("tokens", 0) > cap: out.append(f"rule 4: budget.tokens exceeds the {b['size']} cap {cap}")
    if role in ("scout", "reviewer") and write: out.append(f"rule 7: role {role} requires FILES.write to be empty")
    return out


def validate(kind, obj):
    out = []
    _obj(SPECS[kind], obj, "", out)
    if out: return out
    if kind == "brief": return brief_rules(obj)
    if kind == "result":
        out += [f"claims[{i}]: proof command must not be empty" for i, c in enumerate(obj["claims"]) if not c["proof"].strip()]
    if kind == "plan":
        for i, b in enumerate(obj["briefs"]): out += [f"briefs[{i}]: {x}" for x in validate("brief", b)]
        out += validate_plan(obj["briefs"]) if not out else []
    return out


def validate_plan(briefs):
    out, ids = [], {b["brief_id"]: b for b in briefs}
    for b in briefs:
        for n in b.get("needs", []):
            if n not in ids: out.append(f"rule 6: {b['brief_id']} needs unknown brief {n}")
    for i, a in enumerate(briefs):
        for b in briefs[i + 1:]:
            if set(a["FILES"]["write"]) & set(b["FILES"]["write"]) and a["brief_id"] not in b["needs"] and b["brief_id"] not in a["needs"]:
                out.append(f"rule 5: {a['brief_id']} and {b['brief_id']} write the same file and must name each other in needs")
    state = {}
    def visit(n, trail):
        if state.get(n) == 2 or n not in ids: return
        if state.get(n) == 1: return out.append("rule 6: needs cycle " + " -> ".join(trail + [n]))
        state[n] = 1
        for m in ids[n].get("needs", []): visit(m, trail + [n])
        state[n] = 2
    for n in ids: visit(n, [])
    return out


def normalize_receipt(r):
    """Missing token fields become None, never 0."""
    r = dict(r)
    for k in ("input_uncached", "cache_read", "cache_write", "output", "reasoning", "cost_usd"):
        r.setdefault(k, None)
    return r


def _json_type(t):
    if isinstance(t, str):
        return {STR: {"type": "string"}, INT: {"type": "integer"}, NUM: {"type": "number"}, NUL: {"type": ["integer", "null"]}}[t]
    kind, arg = t
    if kind == "enum": return {"enum": list(arg)}
    if kind == "strs": return {"type": "array", "items": {"type": "string", **({"enum": list(arg)} if arg else {})}}
    if kind == "list": return {"type": "array", "items": _json_type(("obj", arg))}
    if kind == "obj": return json_schema(arg)
    if kind in ("nullable", "opt"):
        inner = _json_type(arg)
        return {"anyOf": [inner, {"type": "null"}]} if kind == "nullable" else inner
    return {}


def json_schema(spec):
    req = [k for k, t in spec.items() if not (isinstance(t, tuple) and t[0] == "opt")]
    return {"type": "object", "additionalProperties": False, "required": req,
            "properties": {k: _json_type(t) for k, t in spec.items()}}


def write_schema_files(folder):
    for kind, spec in SPECS.items():
        doc = {"$schema": "https://json-schema.org/draft/2020-12/schema", "$id": f"mark3.{kind}/1", **json_schema(spec)}
        (folder / f"mark3.{kind}.v1.json").write_text(json.dumps(doc, indent=2) + "\n")
