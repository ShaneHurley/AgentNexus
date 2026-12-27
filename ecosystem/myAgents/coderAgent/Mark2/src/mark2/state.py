"""One private SQLite authority per project; durable operations precede effects."""
from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime
import json
import os
from pathlib import Path
import sqlite3
import time
import uuid

from .errors import require
from .project import binding, ensure_private, root_path
from .util import atomic_write, canonical, digest, now

SCHEMA_VERSION = 1


def active_budget_remaining(task, body):
    budget = float(body.get("active_seconds_budget", 18000.0 if body.get("execution_policy") == "durable_active_budget" else max(0.0, task["deadline"] - time.time())))
    consumed = float(body.get("active_seconds_consumed", 0.0))
    return max(0.0, budget - consumed)


def is_durable_execution(task, body, grant=None):
    if grant is not None:
        if grant.get("schema") == "authorization/v1":
            return False
        if grant.get("schema") == "authorization/v2":
            return grant.get("execution_policy") == "durable_active_budget"
    if body.get("execution_policy") == "durable_active_budget":
        return True
    return False


class Store:
    def __init__(self, root, *, _rebind_transaction=None):
        self.root = root_path(root)
        self.binding = binding(self.root, _rebind_transaction=_rebind_transaction)
        self.project_id = self.binding["project_id"]
        self.directory = ensure_private(self.root)
        self.path = self.directory / "state.sqlite3"
        require(not self.path.is_symlink(), "STATE_PATH", "Invalid state store path")
        if self.path.exists():
            require(self.path.stat().st_nlink == 1, "STATE_PATH", "State must not be hard-linked")
        with self.connect() as db:
            version = db.execute("PRAGMA user_version").fetchone()[0]
            require(version in (0, SCHEMA_VERSION), "STATE_VERSION", "Unsupported state version; use a compatible reader, never overwrite the database")
            if version == 0:
                db.executescript("""
                BEGIN IMMEDIATE;
                CREATE TABLE IF NOT EXISTS metadata(key TEXT PRIMARY KEY,value TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS tasks(id TEXT PRIMARY KEY,body TEXT NOT NULL,status TEXT NOT NULL,revision INTEGER NOT NULL DEFAULT 0,epoch INTEGER NOT NULL DEFAULT 0,remaining INTEGER NOT NULL,deadline REAL NOT NULL);
                CREATE TABLE IF NOT EXISTS plans(hash TEXT PRIMARY KEY,task_id TEXT NOT NULL,body TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS authorizations(id TEXT PRIMARY KEY,task_id TEXT NOT NULL,body TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS runs(id TEXT PRIMARY KEY,task_id TEXT NOT NULL,body TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS work_items(id TEXT PRIMARY KEY,task_id TEXT NOT NULL,body TEXT NOT NULL,status TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS invocations(key TEXT PRIMARY KEY,task_id TEXT NOT NULL,state TEXT NOT NULL,args_hash TEXT NOT NULL,result TEXT,reserved INTEGER NOT NULL,epoch INTEGER NOT NULL,fence INTEGER NOT NULL);
                CREATE TABLE IF NOT EXISTS tool_receipts(hash TEXT PRIMARY KEY,operation_key TEXT UNIQUE NOT NULL,task_id TEXT NOT NULL,body TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS events(seq INTEGER PRIMARY KEY AUTOINCREMENT,event_id TEXT UNIQUE NOT NULL,task_id TEXT NOT NULL,body TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS leases(task_id TEXT PRIMARY KEY,owner TEXT NOT NULL,fence INTEGER NOT NULL,expires REAL NOT NULL);
                CREATE TABLE IF NOT EXISTS budget_reservations(operation_key TEXT PRIMARY KEY,task_id TEXT NOT NULL,amount INTEGER NOT NULL,status TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS continuations(id TEXT PRIMARY KEY,task_id TEXT NOT NULL,body TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS history_facts(id TEXT PRIMARY KEY,project_id TEXT NOT NULL,body TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS setup_transactions(id TEXT PRIMARY KEY,body TEXT NOT NULL);
                CREATE TRIGGER IF NOT EXISTS immutable_receipts_update BEFORE UPDATE ON tool_receipts BEGIN SELECT RAISE(ABORT,'immutable receipt'); END;
                CREATE TRIGGER IF NOT EXISTS immutable_receipts_delete BEFORE DELETE ON tool_receipts BEGIN SELECT RAISE(ABORT,'immutable receipt'); END;
                CREATE TRIGGER IF NOT EXISTS immutable_plans_update BEFORE UPDATE ON plans BEGIN SELECT RAISE(ABORT,'immutable plan'); END;
                CREATE TRIGGER IF NOT EXISTS immutable_plans_delete BEFORE DELETE ON plans BEGIN SELECT RAISE(ABORT,'immutable plan'); END;
                CREATE TRIGGER IF NOT EXISTS immutable_events_update BEFORE UPDATE ON events BEGIN SELECT RAISE(ABORT,'immutable event'); END;
                CREATE TRIGGER IF NOT EXISTS immutable_events_delete BEFORE DELETE ON events BEGIN SELECT RAISE(ABORT,'immutable event'); END;
                PRAGMA user_version=1;
                """)
                db.execute("INSERT OR IGNORE INTO metadata VALUES('project_id',?)", (self.project_id,))
                db.commit()
            require(db.execute("SELECT value FROM metadata WHERE key='project_id'").fetchone()[0] == self.project_id,
                    "STATE_IDENTITY", "State belongs to another project")
        os.chmod(self.path, 0o600)

    def connect(self):
        db = sqlite3.connect(self.path, timeout=5, isolation_level=None)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("PRAGMA busy_timeout=5000")
        db.execute("PRAGMA synchronous=FULL")
        return db

    @contextmanager
    def transaction(self):
        db = self.connect()
        try:
            db.execute("BEGIN IMMEDIATE")
            yield db
            db.commit()
        except BaseException:
            db.rollback()
            raise
        finally:
            db.close()

    def artifact(self, value):
        data = value if isinstance(value, bytes) else canonical(value).encode()
        key = digest(data)
        path = self.directory / "artifacts" / key[7:]
        require(not path.parent.is_symlink() and not path.is_symlink(), "ARTIFACT_PATH", "Invalid artifact location")
        if path.exists():
            require(path.read_bytes() == data, "ARTIFACT_CORRUPT", "Artifact hash collision or corruption")
        else:
            atomic_write(path, data)
        return key

    def read_artifact(self, key):
        import re
        require(isinstance(key, str) and re.fullmatch(r"sha256:[a-f0-9]{64}", key), "ARTIFACT_ID", "Invalid artifact identity")
        path = self.directory / "artifacts" / key[7:]
        require(not path.is_symlink() and path.is_file(), "ARTIFACT_MISSING", "Artifact is unavailable")
        data = path.read_bytes()
        require(digest(data) == key, "ARTIFACT_CORRUPT", "Artifact content changed")
        return data

    def event(self, db, task, event, **body):
        payload = {"event": event, "at": now(), "actor": "runtime", "contract": "state/v1", **body}
        db.execute("INSERT INTO events(event_id,task_id,body) VALUES(?,?,?)", (str(uuid.uuid4()), task, canonical(payload)))

    def task(self, task_id):
        with self.connect() as db:
            row = db.execute("SELECT * FROM tasks WHERE id=?", (task_id,)).fetchone()
        require(row is not None, "TASK_MISSING", "Task does not exist in this project store")
        return dict(row)

    def acquire(self, task_id, owner, *, seconds=60):
        require(1 <= seconds <= 3600, "LEASE_DURATION", "Invalid lease duration")
        with self.transaction() as db:
            row = db.execute("SELECT * FROM leases WHERE task_id=?", (task_id,)).fetchone()
            require(row is None or row["expires"] <= time.time() or row["owner"] == owner,
                    "LEASE_BUSY", "Another owner holds this task")
            fence = (row["fence"] if row else 0) + 1
            db.execute("INSERT OR REPLACE INTO leases VALUES(?,?,?,?)", (task_id, owner, fence, time.time() + seconds))
            return fence

    def release(self, task_id, owner, fence):
        with self.transaction() as db:
            db.execute("UPDATE leases SET expires=0 WHERE task_id=? AND owner=? AND fence=?", (task_id, owner, fence))

    def renew_lease(self, task_id, owner, fence, *, seconds=3600):
        require(1 <= seconds <= 3600, "LEASE_DURATION", "Invalid lease duration")
        with self.transaction() as db:
            db.execute("UPDATE leases SET expires=? WHERE task_id=? AND owner=? AND fence=? AND expires>?", (time.time() + seconds, task_id, owner, fence, time.time()))
            require(db.execute("SELECT changes()").fetchone()[0] == 1, "STALE_OWNER", "Coordinator lease expired or another owner replaced it")

    @contextmanager
    def control(self, task_id):
        owner = uuid.uuid4().hex
        workspace = self.acquire("__workspace__", owner, seconds=3600)
        fence = None
        try:
            fence = self.acquire(task_id, owner, seconds=3600)
            yield owner, fence
        finally:
            if fence is not None:
                self.release(task_id, owner, fence)
            self.release("__workspace__", owner, workspace)

    def admit(self, task_id, key, args_hash, owner, fence, epoch, *, request_ref=None, expected_plan_hash=None, expected_authorization=None, provider_binding=None, timeout_seconds=None):
        with self.transaction() as db:
            task = db.execute("SELECT * FROM tasks WHERE id=?", (task_id,)).fetchone()
            require(task is not None and task["epoch"] == epoch and task["status"] in {"READY_TO_BUILD", "EXECUTING", "VERIFYING", "REVIEWING", "REPAIR"},
                    "TASK_INELIGIBLE", "Task is cancelled, paused, terminal, uncertain, or has a stale epoch")
            current_body = json.loads(task["body"])
            require(not current_body.get("cancel_requested"), "CANCELLED", "Cancellation intent prevents further dispatch")
            from .activation import ensure_active
            ensure_active(db, self.project_id, task_id, current_body)
            if expected_plan_hash is not None:
                require(current_body["plan_hash"] == expected_plan_hash and current_body["authorization_ref"] == expected_authorization,
                        "PLAN_STALE", "Plan/authorization changed before operation admission")
            lease = db.execute("SELECT * FROM leases WHERE task_id=?", (task_id,)).fetchone()
            require(lease and lease["owner"] == owner and lease["fence"] == fence and lease["expires"] > time.time(),
                    "STALE_OWNER", "Lease expired or ownership changed")
            previous = db.execute("SELECT * FROM invocations WHERE key=?", (key,)).fetchone()
            if previous:
                require(previous["task_id"] == task_id and previous["args_hash"] == args_hash, "OPERATION_CONFLICT", "Operation key was used for a different request")
                require(previous["state"] == "complete", "RECONCILIATION_REQUIRED", "Prior operation outcome is unresolved; automatic replay denied")
                return json.loads(previous["result"])
            grant_val = None
            if current_body.get("authorization_ref"):
                a_row = db.execute("SELECT body FROM authorizations WHERE id=? AND task_id=?", (current_body["authorization_ref"], task_id)).fetchone()
                grant_val = json.loads(a_row[0]) if a_row else None
            is_durable = is_durable_execution(task, current_body, grant_val)
            if is_durable:
                require(task["remaining"] > 0 and active_budget_remaining(task, current_body) > 0, "BUDGET_EXHAUSTED", "Operation or time allowance exhausted")
                abs_dl = current_body.get("absolute_deadline")
                if abs_dl is not None:
                    abs_ts = abs_dl if isinstance(abs_dl, (int, float)) else datetime.fromisoformat(abs_dl).timestamp()
                    require(time.time() < abs_ts, "BUDGET_EXHAUSTED", "Absolute task deadline expired")
            else:
                require(task["remaining"] > 0 and task["deadline"] > time.time(), "BUDGET_EXHAUSTED", "Operation or time allowance exhausted")
            if provider_binding:
                binding = current_body.get("provider_bindings", {}).get(provider_binding["key"])
                require(binding == provider_binding["value"], "PROVIDER_PIN_MISSING", "Provider assessment changed before admission")
                binding["admitted"] = True
            alloc_sec = float(timeout_seconds if timeout_seconds is not None else 180.0)
            current_body.setdefault("active_reservations", {})[key] = {
                "allocated_seconds": alloc_sec,
                "admitted_at": time.time(),
            }
            db.execute("UPDATE tasks SET body=?,remaining=remaining-1,status='EXECUTING',revision=revision+1 WHERE id=?", (canonical(current_body), task_id))
            db.execute("INSERT INTO invocations VALUES(?,?, 'dispatched', ?,?,1,?,?)",
                       (key, task_id, args_hash, canonical({"status": "DISPATCHED", "allocated_seconds": alloc_sec}), epoch, fence))
            db.execute("INSERT INTO budget_reservations VALUES(?,?,1,'reserved')", (key, task_id))
            self.event(db, task_id, "operation_admitted", key=key, fence=fence, epoch=epoch, request_ref=request_ref, allocated_seconds=alloc_sec)
            return None

    def finish(self, task_id, key, receipt, owner, fence, epoch, *, current_inventory=None, elapsed_seconds=None):
        key_hash = self.artifact(receipt)
        with self.transaction() as db:
            lease = db.execute("SELECT * FROM leases WHERE task_id=?", (task_id,)).fetchone()
            task = db.execute("SELECT * FROM tasks WHERE id=?", (task_id,)).fetchone()
            task_body = json.loads(task["body"])
            current = bool(lease and lease["owner"] == owner and lease["fence"] == fence and lease["expires"] > time.time() and task["epoch"] == epoch and
                           task_body["plan_hash"] == receipt["plan_hash"] and task_body["authorization_ref"] == receipt["authorization_ref"])
            from .inputs import receipt_scope_matches
            current=current and receipt_scope_matches(task_body,receipt)
            # Retain evidence even when cancellation or fencing makes it ineligible.
            db.execute("INSERT INTO tool_receipts VALUES(?,?,?,?)", (key_hash, key, task_id, canonical(receipt)))
            final = receipt["outcome"] == "final" and current
            db.execute("UPDATE invocations SET state=?,result=? WHERE key=? AND task_id=?", ("complete" if final else "uncertain", canonical({"receipt": key_hash}), key, task_id))
            db.execute("UPDATE budget_reservations SET status=? WHERE operation_key=?", ("settled" if final else "uncertain", key))
            if "active_reservations" in task_body:
                task_body["active_reservations"].pop(key, None)
            if elapsed_seconds is not None and elapsed_seconds > 0:
                task_body["active_seconds_consumed"] = task_body.get("active_seconds_consumed", 0.0) + float(elapsed_seconds)
            if not final:
                db.execute("UPDATE tasks SET body=?,status='UNCERTAIN',revision=revision+1 WHERE id=?", (canonical(task_body), task_id))
            else:
                if current_inventory is not None:
                    task_body["current_inventory"] = current_inventory
                new_status = task["status"]
                if task["status"] == "UNCERTAIN" and not db.execute("SELECT 1 FROM invocations WHERE task_id=? AND state!='complete'", (task_id,)).fetchone():
                    new_status = "READY_TO_BUILD"
                db.execute("UPDATE tasks SET body=?,status=?,revision=revision+1 WHERE id=?", (canonical(task_body), new_status, task_id))
            self.event(db, task_id, "operation_recorded", receipt=key_hash, eligible=final, elapsed_seconds=elapsed_seconds)
        return {"receipt": key_hash}

    def uncertain(self, task_id, key, *, result=None, elapsed_seconds=None):
        with self.transaction() as db:
            task = db.execute("SELECT body FROM tasks WHERE id=?", (task_id,)).fetchone()
            task_body = json.loads(task[0]) if task else {}
            if "active_reservations" in task_body:
                task_body["active_reservations"].pop(key, None)
            if elapsed_seconds is not None and elapsed_seconds > 0:
                task_body["active_seconds_consumed"] = task_body.get("active_seconds_consumed", 0.0) + float(elapsed_seconds)
            db.execute("UPDATE invocations SET state='uncertain' WHERE key=? AND task_id=?", (key, task_id))
            if result is not None:
                db.execute("UPDATE invocations SET result=? WHERE key=? AND task_id=?", (canonical(result), key, task_id))
            db.execute("UPDATE budget_reservations SET status='uncertain' WHERE operation_key=?", (key,))
            db.execute("UPDATE tasks SET body=?,status='UNCERTAIN',revision=revision+1 WHERE id=?", (canonical(task_body), task_id))
            self.event(db, task_id, "outcome_unknown", key=key, elapsed_seconds=elapsed_seconds)

    def settle_crashed_reservations(self, task_id):
        with self.transaction() as db:
            task = db.execute("SELECT * FROM tasks WHERE id=?", (task_id,)).fetchone()
            if not task:
                return 0.0
            dispatched = db.execute("SELECT key, result FROM invocations WHERE task_id=? AND state='dispatched'", (task_id,)).fetchall()
            if not dispatched:
                return 0.0
            lease = db.execute("SELECT expires FROM leases WHERE task_id=?", (task_id,)).fetchone()
            if lease and lease["expires"] > time.time():
                return 0.0
            body = json.loads(task["body"])
            reservations = body.get("active_reservations", {})
            total_charged = 0.0
            for row in dispatched:
                key = row["key"]
                allocated = 180.0
                if key in reservations and "allocated_seconds" in reservations[key]:
                    allocated = float(reservations[key]["allocated_seconds"])
                elif row["result"]:
                    try:
                        res_obj = json.loads(row["result"])
                        allocated = float(res_obj.get("allocated_seconds", 180.0))
                    except Exception:
                        pass
                db.execute("UPDATE invocations SET state='uncertain' WHERE key=? AND task_id=?", (key, task_id))
                db.execute("UPDATE budget_reservations SET status='uncertain' WHERE operation_key=?", (key,))
                reservations.pop(key, None)
                total_charged += allocated

            body["active_reservations"] = reservations
            body["active_seconds_consumed"] = body.get("active_seconds_consumed", 0.0) + total_charged
            db.execute("UPDATE tasks SET body=?,status='UNCERTAIN',revision=revision+1 WHERE id=?", (canonical(body), task_id))
            self.event(db, task_id, "crashed_operations_settled", charged_seconds=total_charged, count=len(dispatched))
            return total_charged
