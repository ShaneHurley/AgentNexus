"""Single-process local workshop. Only named jobs, no user-defined commands or mounts."""
import hmac
import json
import os
import re
import sqlite3
import subprocess
import sys
import threading
import time
import uuid
from contextlib import closing
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from zoneinfo import ZoneInfo

DB = Path("/state/workshop.sqlite")
SOURCE = Path("/sources")
ROOT = Path("/myAgents/Librarian")
OFFLINE = ("doctor", "lookup", "ai", "human", "document",
           "mark2-inspect", "mark3-size", "sx-pilot", "daily-route", "forge-plan")
HOST = ("researcher", "plan-prep")
TOKEN = ""
MAX_BODY = 16384


def connect():
    db = sqlite3.connect(DB, timeout=8, isolation_level=None)
    db.row_factory = sqlite3.Row
    return db


def setup():
    with closing(connect()) as db:
        db.executescript("""
            CREATE TABLE IF NOT EXISTS jobs(
                id TEXT PRIMARY KEY, spec TEXT, kind TEXT, state TEXT,
                created INTEGER, started INTEGER, result TEXT, occurrence TEXT UNIQUE);
            CREATE TABLE IF NOT EXISTS leases(job TEXT PRIMARY KEY, token TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS schedules(
                name TEXT PRIMARY KEY, spec TEXT, hour TEXT, zone TEXT);
            UPDATE jobs SET state='interrupted' WHERE state='running' AND kind='local';
        """)


def skills():
    return sorted(p.parent.name for p in (SOURCE / 'skills').glob('*/SKILL.md')
                  if not p.is_symlink() and not p.parent.is_symlink())


def validate(data):
    if not isinstance(data, dict) or data.keys() - {'agent', 'query', 'skill'}:
        raise ValueError("Use agent, query and optional skill")
    agent, q, skill = data.get("agent"), data.get("query", ""), data.get("skill", "")
    if agent not in OFFLINE + HOST or not isinstance(q, str) or len(q) > 4000 or '\0' in q:
        raise ValueError("Unknown agent or invalid query")
    if agent not in ("doctor", "mark2-inspect", "sx-pilot", "forge-plan") and not q.strip():
        raise ValueError("A query is required")
    if not isinstance(skill, str) or (skill and (agent not in HOST or skill not in skills())):
        raise ValueError("Choose a registered shared skill for a host agent")
    return dict(agent=agent, query=q.strip(), skill=skill)


def enqueue(db, data, occurrence=None):
    spec = validate(data)
    kind = "host" if spec["agent"] in HOST else "local"
    job = uuid.uuid4().hex
    db.execute("INSERT OR IGNORE INTO jobs VALUES(?,?,?,'queued',?,NULL,NULL,?)",
               (job, json.dumps(spec), kind, int(time.time()), occurrence))
    return {"id": job, "kind": kind}


def schedule(db, data):
    name, hour, zone = data["name"], data["at"], data["zone"]
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", name) or not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", hour):
        raise ValueError("Use a simple name and HH:MM")
    ZoneInfo(zone)
    spec = validate(data["job"])
    db.execute("INSERT INTO schedules VALUES(?,?,?,?) ON CONFLICT(name) DO UPDATE SET "
               "spec=excluded.spec,hour=excluded.hour,zone=excluded.zone",
               (name, json.dumps(spec), hour, zone))
    return {"scheduled": name, "at": hour, "zone": zone}


def tick(db, now):
    # One run per local calendar day. Catch up after sleep, never replay yesterday.
    for s in db.execute("SELECT * FROM schedules").fetchall():
        local = now.astimezone(ZoneInfo(s["zone"]))
        if local.strftime("%H:%M") >= s["hour"]:
            key = s["name"] + "/" + local.date().isoformat()
            if not db.execute("SELECT 1 FROM jobs WHERE occurrence=?", (key,)).fetchone():
                try:
                    enqueue(db, json.loads(s["spec"]), key)
                except ValueError:
                    print("Invalid scheduled job", s["name"], file=sys.stderr)
    db.execute("UPDATE jobs SET state='interrupted' WHERE state='running' AND started<?",
               (int(time.time()) - 900,))


def claim(db, kind):
    if kind == "host":
        db.execute("UPDATE jobs SET state='expired' WHERE kind='host' AND state='queued' AND created<?",
                   (int(time.time()) - 86400,))
    row = db.execute("""UPDATE jobs SET state='running', started=? WHERE id=(
        SELECT id FROM jobs WHERE state='queued' AND kind=? ORDER BY rowid LIMIT 1)
        RETURNING id, spec""", (int(time.time()), kind)).fetchone()
    if not row:
        return {}
    lease = uuid.uuid4().hex
    db.execute("INSERT INTO leases VALUES(?,?)", (row["id"], lease))
    return {"id": row["id"], "lease": lease, "job": json.loads(row["spec"])}


def finish(db, job, lease, kind, ok, result):
    if not isinstance(ok, bool):
        raise ValueError("Expected boolean")
    payload = json.dumps(result, ensure_ascii=False)
    if len(payload.encode()) > 128 * 1024:
        ok, payload = False, '{"error":"result too large"}'
    cursor = db.execute("UPDATE jobs SET state=?,result=? WHERE id=? AND state='running' AND kind=? "
                        "AND id IN (SELECT job FROM leases WHERE token=?)",
                        ("done" if ok else "failed", payload, job, kind, lease))
    if not cursor.rowcount:
        raise ValueError("No matching active job")
    db.execute("DELETE FROM leases WHERE job=?", (job,))
    return {"saved": job}


def execute(spec):
    agent = spec["agent"]
    if agent not in OFFLINE:
        raise ValueError("Use a host worker")
    args = [agent]
    if agent != "doctor":
        if agent == "lookup":
            args.extend(["--budget", "1200"])
        args.extend(["--", str(SOURCE), spec["query"]])
    cmd = [sys.executable, "-IB", "-c",
           "import sys;sys.path.insert(0,'.');from engine.cli import main;main()", *args]
    if agent == "mark2-inspect":
        cmd = [sys.executable, "-B", "/runtimes/mark2/bootstrap.py", "inspect", "--project", str(SOURCE), "--json"]
    elif agent == "sx-pilot":
        cmd = [sys.executable, "-B", "/runtimes/sxMark2/demo.py"]
    elif agent in ("daily-route", "mark3-size", "forge-plan"):
        cmd = [sys.executable, "-IB", "/service/probes.py", agent, spec["query"]]
    p = subprocess.run(cmd, cwd=ROOT, capture_output=True, timeout=120)
    if p.returncode:
        # Do not save raw stderr, environment or stack traces in the queue.
        return False, {"exit": p.returncode, "error": "No match or ambiguous query" if p.returncode == 2 else "Agent failed"}
    if len(p.stdout) > 256 * 1024:
        return False, {"error": "Output too large"}
    data = json.loads(p.stdout)
    if agent == "doctor":
        data = {"status": data["status"], "meter": data["meter"]}
    return True, data


def work():
    with closing(connect()) as db:
        while True:
            try:
                tick(db, datetime.now(timezone.utc))
                job = claim(db, "local")
                if job:
                    try:
                        ok, result = execute(job["job"])
                    except Exception as e:
                        ok, result = False, {"error": type(e).__name__}
                    finish(db, job["id"], job["lease"], "local", ok, result)
                    continue
            except Exception as e:
                print("Worker error", type(e).__name__, file=sys.stderr)
            time.sleep(1)


def route(db, method, path, body):
    if method == "GET":
        if path == "/agents":
            return {"local": OFFLINE, "host": HOST, "skills": skills(),
                    "definitions": sorted(p.stem for p in (SOURCE/"agents").glob("*.md") if p.stem != "README")}
        if path == "/jobs":
            return [dict(r) for r in db.execute("SELECT id,kind,json_extract(spec,'$.agent') AS agent,state,created,occurrence FROM jobs ORDER BY rowid DESC LIMIT 50")]
        if path == "/schedules":
            return [dict(r) for r in db.execute("SELECT * FROM schedules")]
        if re.fullmatch(r"/jobs/[a-f0-9]{32}", path):
            row = db.execute("SELECT id,state,result FROM jobs WHERE id=?", (path[6:],)).fetchone()
            if row:
                return dict(row, result=json.loads(row['result'] or 'null'))
    if method == "POST":
        if not isinstance(body, dict):
            raise ValueError("Expected an object")
        if path == "/jobs":
            return enqueue(db, body)
        if path == "/schedules":
            return schedule(db, body)
        if path == "/unschedule":
            return {"removed": db.execute("DELETE FROM schedules WHERE name=?", (body["name"],)).rowcount}
        if path == "/claim":
            return claim(db, "host")
        if path == "/finish":
            return finish(db, body["id"], body["lease"], "host", body["ok"], body["result"])
    raise ValueError("Unknown operation or ID")


class Handler(BaseHTTPRequestHandler):
    def setup(self):
        super().setup()
        self.connection.settimeout(5)

    def respond(self, code, data):
        raw = json.dumps(data).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def handle_api(self):
        if self.command == "GET" and self.path == "/health":
            return self.respond(200 if WORKER.is_alive() else 503, {"ready": WORKER.is_alive()})
        if not hmac.compare_digest(self.headers.get("Authorization", "").encode(), b"Bearer " + TOKEN):
            return self.respond(401, {"error": "Unauthorized"})
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 <= length <= MAX_BODY or self.headers.get("Transfer-Encoding"):
                raise ValueError("Invalid body length")
            body = json.loads(self.rfile.read(length)) if length else {}
            with closing(connect()) as db:
                data = route(db, self.command, self.path, body)
        except (ValueError, KeyError, TypeError, sqlite3.ProgrammingError, RecursionError):
            return self.respond(400, {"error": "Invalid request, job ID, skill or schedule"})
        self.respond(200, data)

    do_GET = do_POST = handle_api

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    os.umask(0o077)
    TOKEN = Path("/run/token").read_bytes().strip()
    if len(TOKEN) < 32:
        raise SystemExit("Missing API key")
    setup()
    WORKER = threading.Thread(target=work, daemon=True)
    WORKER.start()
    HTTPServer(("0.0.0.0", 8765), Handler).serve_forever()
