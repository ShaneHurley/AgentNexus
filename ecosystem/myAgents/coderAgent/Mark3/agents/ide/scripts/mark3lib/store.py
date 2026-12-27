"""SQLite state: tasks, nodes, needs, checks, receipts, events. Every change is one BEGIN IMMEDIATE transaction + one event."""
import json, os, sqlite3, time
from contextlib import contextmanager
from pathlib import Path

DDL = """
CREATE TABLE IF NOT EXISTS tasks (id TEXT PRIMARY KEY, repo TEXT, goal TEXT, size TEXT, route TEXT, sx_slug TEXT, base_commit TEXT, created_at INTEGER);
CREATE TABLE IF NOT EXISTS nodes (id TEXT PRIMARY KEY, task_id TEXT REFERENCES tasks, role TEXT, tier TEXT, host TEXT, brief_json TEXT,
  brief_sha256 TEXT, state TEXT, round INTEGER DEFAULT 0, worktree TEXT, session_id TEXT, commit_sha TEXT, lease_pid INTEGER, lease_born TEXT, updated_at INTEGER);
CREATE TABLE IF NOT EXISTS needs (node TEXT REFERENCES nodes, needs TEXT REFERENCES nodes, PRIMARY KEY (node, needs));
CREATE TABLE IF NOT EXISTS checks (id TEXT, task_id TEXT, command TEXT, kind TEXT, expect_fail TEXT, files_sha256 TEXT, frozen_commit TEXT, PRIMARY KEY (task_id, id));
CREATE TABLE IF NOT EXISTS receipts (id INTEGER PRIMARY KEY, node TEXT, body_json TEXT, created_at INTEGER);
CREATE TABLE IF NOT EXISTS events (id INTEGER PRIMARY KEY, task_id TEXT, node TEXT, kind TEXT, detail TEXT, at INTEGER);
"""
# state -> allowed next states
FLOW = {"queued": {"ready"}, "ready": {"leased"}, "leased": {"running", "ready"}, "running": {"collected"},
        "collected": {"checking", "needs-you"}, "checking": {"passed", "failed", "broken"},
        "failed": {"ready", "needs-you"}, "broken": {"needs-you"}, "passed": {"kept", "dropped"}}
READ_ONLY = {"scout", "reviewer"}


class Store:
    def __init__(self, path):
        path = str(path)
        if path != ":memory:": Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path, isolation_level=None)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(DDL)

    @contextmanager
    def tx(self):
        self.db.execute("BEGIN IMMEDIATE")
        try:
            yield self.db
            self.db.execute("COMMIT")
        except BaseException:
            self.db.execute("ROLLBACK")
            raise

    def event(self, task_id, node, kind, detail=""):
        self.db.execute("INSERT INTO events(task_id,node,kind,detail,at) VALUES(?,?,?,?,?)", (task_id, node, kind, str(detail), int(time.time())))

    def add_task(self, id, repo, goal, size, route="scouted", base_commit="", sx_slug=None):
        with self.tx() as db:
            db.execute("INSERT INTO tasks VALUES(?,?,?,?,?,?,?,?)", (id, repo, goal, size, route, sx_slug, base_commit, int(time.time())))
            self.event(id, None, "task-added", goal)

    def add_brief(self, brief, sha256):
        with self.tx() as db:
            db.execute("INSERT INTO nodes(id,task_id,role,tier,host,brief_json,brief_sha256,state,updated_at) VALUES(?,?,?,?,?,?,?,?,?)",
                       (brief["brief_id"], brief["task_id"], brief["role"], brief["tier"], brief["host"], json.dumps(brief, sort_keys=True),
                        sha256, "queued", int(time.time())))
            for n in brief["needs"]:
                db.execute("INSERT INTO needs VALUES(?,?)", (brief["brief_id"], n))
            self.event(brief["task_id"], brief["brief_id"], "queued")

    def add_check(self, task_id, c, files_sha256, frozen_commit):
        with self.tx():
            self.db.execute("INSERT OR REPLACE INTO checks VALUES(?,?,?,?,?,?,?)",
                            (c["id"], task_id, c["command"], c["kind"], c["expect_fail"], files_sha256, frozen_commit))
            self.event(task_id, None, "check-frozen", f"{c['id']} {frozen_commit}")

    def node(self, id):
        return self.db.execute("SELECT * FROM nodes WHERE id=?", (id,)).fetchone()

    def move(self, id, new, **cols):
        with self.tx() as db:
            n = self.node(id)
            if n is None: raise KeyError(id)
            if new not in FLOW.get(n["state"], ()): raise ValueError(f"{id}: {n['state']} -> {new} is not allowed")
            sets = ", ".join(["state=?", "updated_at=?"] + [f"{k}=?" for k in cols])
            db.execute(f"UPDATE nodes SET {sets} WHERE id=?", (new, int(time.time()), *cols.values(), id))
            self.event(n["task_id"], id, f"{n['state']}->{new}", cols)

    def promote(self):
        """queued -> ready for nodes whose every needs node passed (or was kept). Returns ids promoted."""
        done = []
        for n in self.db.execute("SELECT id FROM nodes WHERE state='queued'").fetchall():
            blockers = self.db.execute("SELECT 1 FROM needs JOIN nodes d ON d.id=needs.needs WHERE needs.node=? AND d.state NOT IN ('passed','kept')",
                                       (n["id"],)).fetchall()
            if not blockers: self.move(n["id"], "ready"); done.append(n["id"])
        return done

    def tick(self, tokens_left=None, running_cap=3, writer_cap=2, pid=None, born=None):
        """Lease ready nodes under the caps. Writers <= writer_cap per task; the last slot is read-only only.
        tokens_left maps task_id -> remaining token budget. Returns leased node ids."""
        self.promote()
        leased, pid = [], pid or os.getpid()
        running = lambda: self.db.execute("SELECT COUNT(*) FROM nodes WHERE state IN ('leased','running')").fetchone()[0]
        for n in self.db.execute("SELECT * FROM nodes WHERE state='ready' ORDER BY updated_at, id").fetchall():
            if running() >= running_cap: break
            b = json.loads(n["brief_json"])
            writer = n["role"] not in READ_ONLY
            if writer:
                busy = self.db.execute("SELECT COUNT(*) FROM nodes WHERE task_id=? AND state IN ('leased','running') AND role NOT IN ('scout','reviewer')",
                                       (n["task_id"],)).fetchone()[0]
                if busy >= writer_cap or running() >= running_cap - 1:      # the last slot is read-only only
                    continue
            if tokens_left is not None and b["budget"]["tokens"] > tokens_left.get(n["task_id"], b["budget"]["tokens"]): continue
            self.move(n["id"], "leased", lease_pid=pid, lease_born=born)
            leased.append(n["id"])
        return leased

    def reclaim(self, alive):
        """leased nodes whose PID is gone go back to ready without spending a round."""
        for n in self.db.execute("SELECT id, lease_pid FROM nodes WHERE state='leased'").fetchall():
            if not alive(n["lease_pid"]): self.move(n["id"], "ready", lease_pid=None, lease_born=None)

    def fail(self, id, rounds=2):
        """failed -> ready with round+1 while rounds remain, else needs-you."""
        n = self.node(id)
        if n["round"] < rounds: self.move(id, "ready", round=n["round"] + 1)
        else: self.move(id, "needs-you")

    def receipt(self, node, body):
        with self.tx() as db:
            db.execute("INSERT INTO receipts(node,body_json,created_at) VALUES(?,?,?)", (node, json.dumps(body, sort_keys=True), int(time.time())))
            self.event(self.node(node)["task_id"], node, "receipt", body.get("host"))

    def receipts(self, task_id=None):
        q = "SELECT r.body_json FROM receipts r JOIN nodes n ON n.id=r.node" + (" WHERE n.task_id=?" if task_id else "")
        return [json.loads(r[0]) for r in self.db.execute(q, (task_id,) if task_id else ())]
