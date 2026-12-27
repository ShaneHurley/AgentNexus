"""Local Nexus client and explicitly budgeted host worker."""
import argparse
import http.client
import json
import os
from pathlib import Path
import re
import secrets
import subprocess
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
HOME = Path(os.environ.get("NEXUS_HOME", Path.home()/".nexus")).resolve()/"workshop"
TOKEN = HOME/"token"
HOST = ("researcher", "plan-prep")
LOCAL = ("doctor", "lookup", "ai", "human", "document",
           "mark2-inspect", "mark3-size", "sx-pilot", "daily-route", "forge-plan")


def compose(action):
    if action == "up":
        (HOME/"state").mkdir(mode=0o700, parents=True, exist_ok=True)
        HOME.chmod(0o700)
        if not TOKEN.exists():
            with TOKEN.open("x") as f:
                TOKEN.chmod(0o600)
                f.write(secrets.token_hex(32))
        for line in (ROOT.parent/"workshop/compose.yaml").read_text().splitlines():
            if line.strip().startswith("- ") and ":/" in line and line.endswith(":ro"):
                path = line.strip()[2:].split(":/")[0].replace("${WORKSHOP_HOME:?}", str(HOME)).replace("${HOME}", str(Path.home()))
                if not (ROOT.parent/"workshop"/path).exists():
                    raise SystemExit(f"Missing workshop input {path}")
    args = ["up", "-d", "--build", "--wait"] if action == "up" else ["down"]
    return subprocess.call(["docker", "compose", "--env-file", "/dev/null", "-f", str(ROOT.parent/"workshop/compose.yaml"), *args],
                           env=dict(os.environ, WORKSHOP_HOME=str(HOME), WORKSHOP_UID=str(os.getuid()), WORKSHOP_GID=str(os.getgid())))


def request(path, data=None):
    conn = http.client.HTTPConnection("127.0.0.1", 8765, timeout=10)
    try:
        headers = {"Authorization": "Bearer " + TOKEN.read_text().strip(), "Content-Type": "application/json"}
        conn.request("GET" if data is None else "POST", path, json.dumps(data, ensure_ascii=False).encode() if data is not None else None, headers)
        r = conn.getresponse()
        result = json.loads(r.read())
        if r.status != 200:
            raise ValueError(result["error"])
        return result
    finally:
        conn.close()


def status(job):
    if not re.fullmatch("[0-9a-f]{32}", job):
        raise ValueError("Invalid job ID")
    return request("/jobs/" + job)


def host_prompt(spec):
    name = spec["agent"]
    if name not in HOST or not isinstance(spec["query"], str) or len(spec["query"]) > 4000:
        raise ValueError("Invalid host job")
    role = ROOT / "core/agents/ide/canonical" / (name + ".md")
    instructions = role.read_text()
    skill = spec.get("skill")
    if skill:
        base = ROOT/"core/agents/shared/skills/shared"
        file = base/skill/"SKILL.md"
        if not re.fullmatch(r"[a-zA-Z0-9_-]+", skill) or file.resolve() != file:
            raise ValueError("Unknown skill")
        instructions += "\nSHARED SKILL\n" + file.read_text()
    return ("You are a read-only workshop analyst. Only use the supplied working directory. "
            "Do not launch tools outside it, write files, or delegate. Report missing capabilities.\n"
            + instructions + "\nUSER QUESTION\n" + spec["query"])


def worker(model, limit, watch):
    from nexus import BOOK, Callers, LIMITS
    # No remote choice of provider, paths, execution flags, or spending limits.
    for _ in range(limit):
        item = request("/claim", {})
        while watch and not item:
            time.sleep(5)
            item = request("/claim", {})
        if not item:
            return
        try:
            with tempfile.TemporaryDirectory(prefix="nexus-host-") as temp:
                folder = Path(temp)
                workspace = folder/"source"
                workspace.mkdir()
                sources = [(path, path.relative_to(ROOT)) for path in sorted((ROOT/"core").glob("*.py"))]
                sources += [(ROOT.parent/"Orchstrations/README.md", Path("orchestrations/README.md")),
                            (ROOT/"AGENTS.md", Path("AGENTS.md"))]
                for path, relative in sources:
                    if not path.is_symlink():
                        dest = workspace/relative
                        dest.parent.mkdir(exist_ok=True)
                        dest.write_bytes(path.read_bytes())
                calls = Callers(BOOK/"models.toml", folder, dict(LIMITS, calls=1, lookups=0, deadline=0),
                                lambda *a, **k: None, lambda: False)
                calls.models[model]["minutes"] = 8
                reply, used = calls.ask([model], host_prompt(item["job"]), workspace, "workshop")
                result = {"model": used, "answer": reply.encode()[:6000].decode(errors="ignore")}
                ok = True
        except Exception as e:
            result, ok = {"error": type(e).__name__, "model": model}, False
        try:
            request("/finish", {"id": item["id"], "lease": item["lease"], "result": result, "ok": ok})
        except (ValueError, OSError, http.client.HTTPException):
            # Never charge again for a lost acknowledgement.
            print(item["id"], "completion unconfirmed", flush=True)
            continue
        print(item["id"], "done" if ok else "failed", flush=True)


def main(argv):
    p = argparse.ArgumentParser(prog="nexus workshop")
    subs = p.add_subparsers(dest="action", required=True)
    for name in ("up", "down", "agents", "jobs", "schedules"):
        subs.add_parser(name)
    subs.add_parser("status").add_argument("id")
    subs.add_parser("unschedule").add_argument("name")
    for name in ("run", "daily"):
        sub = subs.add_parser(name)
        if name == "daily":
            sub.add_argument("name")
            sub.add_argument("at", help="HH:MM")
            sub.add_argument("--zone", default="UTC", help="IANA timezone")
        sub.add_argument("agent", choices=LOCAL+HOST)
        sub.add_argument("query", nargs="?", default="")
        sub.add_argument("--skill", default="")
    w = subs.add_parser("worker", help="process queued host jobs using local CLI logins")
    w.add_argument("--model", default="sonnet", choices=["sonnet","haiku","luna","helium","composer"])
    w.add_argument("--limit", type=int, default=1, choices=range(1,11))
    w.add_argument("--watch", action="store_true")
    a = p.parse_args(argv)
    try:
        if a.action in ("up", "down"):
            return compose(a.action)
        if a.action == "worker":
            if os.getenv("NEXUS_INSIDE"):
                p.error("Recursive model calls disabled")
            worker(a.model, a.limit, a.watch)
            return 0
        if a.action == "status":
            result = status(a.id)
        elif a.action == "unschedule":
            result = request("/unschedule", {"name": a.name})
        elif a.action in ("run", "daily"):
            job = dict(agent=a.agent, query=a.query, skill=a.skill)
            if a.action == "daily":
                result = request("/schedules", dict(job=job, name=a.name, at=a.at, zone=a.zone))
            else:
                result = request("/jobs", job)
                if result["kind"] == "local":
                    for _ in range(120):
                        time.sleep(.3)
                        result = status(result["id"])
                        if result["state"] not in ("queued","running"):
                            break
        else:
            result = request("/" + a.action)
        print(json.dumps(result, indent=2, ensure_ascii=False))
        return int(isinstance(result, dict) and result.get("state") in ("failed", "interrupted"))
    except (ValueError, OSError, http.client.HTTPException) as e:
        p.error(f"{e}. Start the service with ./nexus workshop up if needed.")
