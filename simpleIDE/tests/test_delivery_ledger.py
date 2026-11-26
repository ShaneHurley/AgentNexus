"""Installed delivery controls. Every fixture owns a disposable project."""
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
from pathlib import Path
import shlex
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest


KIT = Path(__file__).resolve().parents[1]


class DeliveryLedger(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="delivery-ledger-")
        self.addCleanup(self.temp.cleanup)
        self.directory = Path(self.temp.name).resolve()
        self.root = self.directory / "installed project"
        self.root.mkdir()
        self.env = dict(os.environ, SIMPLEIDE_PROJECT=str(self.root),
                        SIMPLEIDE_HOME=str(self.directory / "shared"))
        for key in ("SIMPLEIDE_STORE", "SIMPLEIDE_TASK"):
            self.env.pop(key, None)
        self.install(KIT)
        self.git("init", "-q")
        (self.root / ".gitignore").write_text(".simpleide/\nignored-verifier\n")
        (self.root / "source.txt").write_text("candidate\n")
        self.git("add", ".")
        self.git("-c", "user.name=Fixture", "-c", "user.email=test@example.invalid", "commit", "-qm", "seed")

    @property
    def db(self):
        return self.root / ".simpleide/project.db"

    def run_command(self, *argv, expected=0):
        result = subprocess.run(argv, cwd=self.root, env=self.env, text=True,
                                capture_output=True, timeout=30)
        self.assertEqual(result.returncode, expected, result.stdout + result.stderr)
        return result

    def git(self, *args):
        self.run_command("git", *args)

    def install(self, kit):
        self.run_command(sys.executable, str(kit / "install.py"), "--target", str(self.root), "--tools", "codex")

    def cli(self, *args, expected=0):
        return self.run_command(sys.executable, str(self.root / ".simpleide/sx.py"), *args, expected=expected)

    def config(self, checks, **extra):
        (self.root / ".simpleide/config.json").write_text(
            json.dumps({"confirmed": True, "checks": checks, **extra}))

    def add(self, kind, title, *args, task="csv"):
        ident = self.cli("mem", "add", kind, title, "--task", task, *args).stdout.split()[0]
        self.assertRegex(ident, r"^P[1-9][0-9]*$")
        return ident

    def start(self, *args, task="csv", mode="checks_required"):
        return self.cli("task", "start", task, "--goal", "Fix export", "--size", "MEDIUM",
                        "--criteria", "Preserve Unicode — including café", "--mode", mode, *args).stdout.strip()

    def status(self, task="csv"):
        return json.loads(self.cli("task", "status", task).stdout)

    def close_args(self, record, task="csv", actor="assistant", outcome="accepted"):
        return ("task", "close", task, "--outcome", outcome, "--result", record,
                "--by", actor, "--refs", "fixture evidence")

    def test_1a1_and_1b1_removed_failed_check_and_historical_reopen(self):
        self.config({"python": "true", "browser": "false"})
        first = self.start()
        result = self.add("result", "Candidate delivered")
        self.cli("check", "--task", "csv", expected=1)
        close = self.close_args(result)
        self.assertIn("browser: failed", self.cli(*close, expected=2).stderr)
        self.config({"python": "true"})
        self.cli("check", "--task", "csv")
        self.assertIn("browser: failed", self.cli(*close, expected=2).stderr)
        decision = self.add("decision", "Browser moved to next release", "--refs", "review meeting")
        amended = self.cli("task", "amend", "csv", "--parent", first, "--decision", decision,
                           "--reason", "Customer changed scope", "--by", "user").stdout.strip()
        self.assertNotEqual(first, amended)
        self.assertIn("python: missing", self.cli(*close, expected=2).stderr)
        self.cli("check", "--task", "csv")
        closure = self.cli(*close).stdout.strip()
        historical = self.cli("mem", "export", "--task", "csv").stdout
        for expected in ("browser", "Customer changed scope", "fixture evidence", "Outcome: accepted"):
            self.assertIn(expected, historical)
        (self.root / "source.txt").rename(self.root / "moved.txt")
        (self.root / ".simpleide/config.json").write_text("broken")
        self.assertEqual(self.cli(*close).stdout.strip(), closure)
        self.assertEqual(self.cli("mem", "export", "--task", "csv").stdout, historical)
        verdict = ("task", "verdict", "csv", "--closure", closure, "--by", "customer",
                   "--judgment", "rejected", "--evidence", "review ticket")
        self.cli(*verdict)
        self.cli(*verdict)
        status = self.status()
        self.assertEqual(status["outcome"], "accepted")
        self.assertEqual([row["judgment"] for row in status["verdicts"]], ["rejected"])
        self.assertEqual(self.cli("mem", "export", "--task", "csv").stdout, historical)

    def test_1b1_single_check_and_missing_check(self):
        self.config({"browser": "false"})
        self.start()
        result = self.add("result", "Candidate")
        self.cli("check", "--task", "csv", expected=1)
        self.config({})
        self.assertIn("browser: failed", self.cli(*self.close_args(result), expected=2).stderr)
        self.cli(*self.close_args(result, outcome="failed"))
        self.config({"browser": "false", "python": "true"})
        self.start(task="missing")
        self.config({"python": "true"})
        result = self.add("result", "Candidate", task="missing")
        self.cli("check", "--task", "missing")
        self.assertIn("browser: missing", self.cli(*self.close_args(result, task="missing"), expected=2).stderr)

    def test_1b3_review_bytes_and_undecided(self):
        self.config({})
        self.start(task="undecided", mode="undecided")
        result = self.add("result", "Candidate", task="undecided")
        self.assertIn("mode: undecided", self.cli(*self.close_args(result, task="undecided"), expected=2).stderr)
        path = self.root / "guide.md"
        original = b"Quickstart\r\n"
        path.write_bytes(original)
        self.start("--artifact", "guide.md", mode="evidence_only")
        result = self.add("result", "Guide delivered")
        close = self.close_args(result)
        self.assertIn("missing criterion review", self.cli(*close, expected=2).stderr)
        criterion = self.cli("mem", "catalog", "--task", "csv", "--kind", "criteria").stdout.split()[0]
        decision = self.add("decision", "Review accepted", "--refs",
                            f"criterion={criterion} sha256={hashlib.sha256(original).hexdigest()} judgment=accepted")
        closure = self.cli(*close, "--review", decision).stdout
        path.unlink()
        self.assertEqual(self.cli(*close, "--review", decision).stdout, closure)

    def test_1b4_scoped_waiver_rejects_other_observation_and_candidate(self):
        self.config({"lint": "false", "browser": "false"})
        plan = self.start()
        self.cli("check", "--task", "csv", expected=1)
        status = self.status()
        by_id = {item["id"]: item["observation"]["id"] for item in status["checks"]}
        result = self.add("result", "Candidate")
        foreign = self.add("decision", "Unrelated", task="different")
        decision = self.add("decision", "Approved check exception")
        base = ("task", "waive", "csv", "--plan", plan, "--candidate", status["candidate"],
                "--by", "user", "--reason", "Approved limited exception")
        def waiver(requirement, ident, ref, expected=0):
            return self.cli(*base, "--requirement", requirement, "--observation", str(ident),
                            "--decision", ref, expected=expected)
        self.assertIn("latest observation", waiver("browser", by_id["lint"], decision, 2).stderr)
        self.assertIn("belong", waiver("browser", by_id["browser"], foreign, 2).stderr)
        for name, observation in by_id.items():
            waiver(name, observation, decision)
        (self.root / "source.txt").write_text("changed")
        self.assertIn("browser: failed", self.cli(*self.close_args(result), expected=2).stderr)
        (self.root / "source.txt").write_text("candidate\n")
        self.cli(*self.close_args(result))
        self.assertEqual([item["state"] for item in self.status()["checks"]], ["waived", "waived"])

    def test_1b6_and_1b7_concurrent_close_replay_conflict(self):
        self.config({"python": "true"})
        self.start()
        result = self.add("result", "Candidate")
        self.cli("check", "--task", "csv")
        close = self.close_args(result)
        with ThreadPoolExecutor(max_workers=2) as pool:
            both = list(pool.map(lambda _: self.cli(*close).stdout, range(2)))
        self.assertEqual(both[0], both[1])
        self.assertIn("conflicts", self.cli(*self.close_args(result, actor="user"), expected=2).stderr)
        with sqlite3.connect(self.db) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM task_closure").fetchone(), (1,))
        self.start(task="conflict")
        result = self.add("result", "Other candidate", task="conflict")
        self.cli("check", "--task", "conflict")
        contenders = [self.close_args(result, task="conflict", actor=actor) for actor in ("assistant", "user")]
        runtime = str(self.root / ".simpleide/sx.py")
        def submit(argv):
            return subprocess.run([sys.executable, runtime, *argv], cwd=self.root, env=self.env,
                                  capture_output=True, text=True, timeout=10)
        with ThreadPoolExecutor(max_workers=2) as pool:
            replies = list(pool.map(submit, contenders))
        self.assertEqual(sorted(reply.returncode for reply in replies), [0, 2])
        winner = ("assistant", "user")[next(index for index, reply in enumerate(replies) if reply.returncode == 0)]
        self.assertIn("conflicts", next(reply.stderr for reply in replies if reply.returncode == 2))
        with sqlite3.connect(self.db) as db:
            self.assertEqual(db.execute("SELECT actor,result_id FROM run WHERE task='conflict'").fetchone(),
                             (winner, int(result[1:])))

    def test_1b11_stale_amendment_and_ambiguous_task(self):
        self.config({"python": "true"})
        plan = self.start()
        self.start(task="other")
        self.assertIn("csv, other", self.cli("task", "status", expected=2).stderr)
        decision = self.add("decision", "Approve changed scope")
        amend = ("task", "amend", "csv", "--parent", plan, "--decision", decision,
                 "--reason", "scope", "--by", "user")
        def submit(_):
            return subprocess.run([sys.executable, str(self.root / ".simpleide/sx.py"), *amend],
                                  cwd=self.root, env=self.env, capture_output=True, text=True, timeout=10)
        with ThreadPoolExecutor(max_workers=2) as pool:
            replies = list(pool.map(submit, range(2)))
        self.assertEqual(sorted(reply.returncode for reply in replies), [0, 2])
        self.assertIn("stale plan parent", next(reply.stderr for reply in replies if reply.returncode == 2))

    def test_1b12_failed_close_with_corrupt_config(self):
        self.config({"python": "true"})
        self.start()
        result = self.add("result", "Unable to proceed")
        (self.root / ".simpleide/config.json").write_text("{")
        self.cli(*self.close_args(result, outcome="failed"))
        export = self.cli("mem", "export", "--task", "csv").stdout
        self.assertIn("Outcome: failed", export)
        self.assertIn("Expecting property name", export)

    def test_ignored_verifier_is_pinned_and_escape_rejected(self):
        verifier = self.root / "ignored-verifier"
        verifier.write_text("original")
        self.config({"python": "true"}, inputs={"python": ["ignored-verifier"]})
        self.start()
        result = self.add("result", "Candidate")
        self.cli("check", "--task", "csv")
        verifier.write_text("changed")
        self.assertIn("python: stale", self.cli(*self.close_args(result), expected=2).stderr)
        verifier.unlink()
        self.assertIn("python: unknown", self.cli(*self.close_args(result), expected=2).stderr)
        outside = self.directory / "outside"
        outside.write_text("outside")
        verifier.symlink_to(outside)
        self.assertIn("python: unknown", self.cli(*self.close_args(result), expected=2).stderr)

    def test_1a4_to_1a6_v1_writer_cutover_and_restore(self):
        old_kit = self.directory / "old"
        archive = subprocess.check_output(["git", "-C", str(KIT.parent), "archive", "d52f433", "simpleIDE"])
        old_kit.mkdir()
        subprocess.run(["tar", "-x", "-C", str(old_kit)], input=archive, check=True)
        self.install(old_kit / "simpleIDE")
        old_runtime = self.directory / "old-sx.py"
        shutil.copyfile(self.root / ".simpleide/sx.py", old_runtime)
        entered, release = (self.directory / name for name in ("entered", "release"))
        gate = self.directory / "wait.py"
        gate.write_text(f"from pathlib import Path\nimport time\nPath({str(entered)!r}).touch()\n"
                        f"while not Path({str(release)!r}).exists(): time.sleep(.01)\n")
        self.config({"gate": shlex.join([sys.executable, str(gate)])})
        self.add("goal", "In flight")
        old_check = subprocess.Popen([sys.executable, str(old_runtime), "check", "--task", "csv"],
                                     cwd=self.root, env=self.env, text=True,
                                     stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        try:
            for _ in range(500):
                if entered.exists():
                    break
                time.sleep(.01)
            self.assertTrue(entered.exists())
            sample = self.run_command(sys.executable, str(old_runtime), "mem", "export", "--task", "csv").stdout
            with sqlite3.connect(self.db) as db:
                old_identity = db.execute("SELECT value FROM meta WHERE key='store_id'").fetchone()
                old_records = db.execute("SELECT id,kind,title,body,tags,refs FROM rec ORDER BY id").fetchall()
                old_sequence = db.execute("SELECT seq FROM sqlite_sequence WHERE name='rec'").fetchone()
            self.install(KIT)
            with ThreadPoolExecutor(max_workers=2) as pool:
                outputs = list(pool.map(lambda _: self.cli("task", "migrate").stdout, range(2)))
            self.assertEqual(outputs[0], outputs[1])
            release.touch()
            stdout, stderr = old_check.communicate(timeout=10)
            self.assertEqual(old_check.returncode, 2, stdout + stderr)
            self.assertIn("legacy check writer must restart", stderr)
            with sqlite3.connect(self.db) as db:
                self.assertEqual(db.execute("PRAGMA user_version").fetchone(), (2,))
                self.assertEqual(db.execute("PRAGMA foreign_key_check").fetchall(), [])
                self.assertEqual(db.execute("SELECT exit_code,plan_digest FROM check_obs").fetchall(), [(None, None)])
            self.assertIn("newer", self.run_command(sys.executable, str(old_runtime), "stats", expected=2).stderr)
            backup, = self.db.parent.glob("project.db.pre-v2-*.bak")
            restored = self.directory / "restored"
            (restored / ".simpleide").mkdir(parents=True)
            shutil.copyfile(backup, restored / ".simpleide/project.db")
            shutil.copyfile(self.root / ".simpleide/config.json", restored / ".simpleide/config.json")
            env = dict(self.env, SIMPLEIDE_PROJECT=str(restored))
            recovered = subprocess.run([sys.executable, str(old_runtime), "mem", "show", "P1"],
                                       cwd=restored, env=env, capture_output=True, text=True, timeout=10)
            self.assertEqual(recovered.returncode, 0, recovered.stderr)
            self.assertIn("In flight", recovered.stdout)
            reopened = subprocess.run([sys.executable, str(old_runtime), "mem", "export", "--task", "csv"],
                                      cwd=restored, env=env, capture_output=True, text=True, timeout=10)
            self.assertEqual(reopened.returncode, 0, reopened.stderr)
            self.assertIn("Current checks: gate: missing/unverified", reopened.stdout)
            self.assertIn("Current checks: gate: interrupted/unverified", sample)
            def historical_lines(export):
                return [line for line in export.splitlines()
                        if not line.startswith(("Store: ", "Current checks: "))]
            self.assertEqual(historical_lines(reopened.stdout), historical_lines(sample))
            with sqlite3.connect(restored / ".simpleide/project.db") as db:
                self.assertEqual(db.execute("SELECT value FROM meta WHERE key='store_id'").fetchone(), old_identity)
                self.assertEqual(db.execute("SELECT id,kind,title,body,tags,refs FROM rec ORDER BY id").fetchall(),
                                 old_records)
                self.assertEqual(db.execute("SELECT seq FROM sqlite_sequence WHERE name='rec'").fetchone(),
                                 old_sequence)
        finally:
            release.touch()
            if old_check.poll() is None:
                old_check.kill()
            old_check.communicate()

    def held_cli(self, setup, args):
        entered, release = (self.directory / name for name in ("barrier-entered", "barrier-release"))
        for marker in (entered, release):
            marker.unlink(missing_ok=True)
        runtime = self.root / ".simpleide/sx.py"
        driver = (
            "import runpy, sys, time\nfrom pathlib import Path\n"
            "main = runpy.run_path(sys.argv[1])['main']\ng = main.__globals__\n"
            f"entered, release = Path({str(entered)!r}), Path({str(release)!r})\n"
            "def pause():\n entered.touch()\n while not release.exists(): time.sleep(.01)\n"
            + setup + "\nsys.exit(main(sys.argv[2:]))\n"
        )
        child = subprocess.Popen([sys.executable, "-c", driver, str(runtime), *args],
                                 cwd=self.root, env=self.env, text=True,
                                 stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        def cleanup():
            if child.poll() is None:
                child.kill()
            child.communicate()
        self.addCleanup(cleanup)
        for _ in range(500):
            if entered.exists() or child.poll() is not None:
                break
            time.sleep(.01)
        self.assertTrue(entered.exists(), child.communicate() if child.poll() is not None else "barrier timed out")
        return child, release

    def test_1a3_migration_process_death_before_and_after_commit(self):
        old = self.directory / "old-runtime.py"
        old.write_bytes(subprocess.check_output(
            ["git", "-C", str(KIT.parent), "show", "d52f433:simpleIDE/core/sx.py"]))
        self.run_command(sys.executable, str(old), "mem", "add", "goal", "v1 fixture", "--task", "old")
        for before in (True, False):
            setup = (
                "original = g['sql_script']\n"
                "def hold(con, script):\n original(con, script)\n if script == g['PROJECT_SCHEMA']: pause()\n"
                "g['sql_script'] = hold"
            ) if before else (
                "original = g['connect']\n"
                "def hold(*args, **kwargs):\n con = original(*args, **kwargs)\n pause()\n return con\n"
                "g['connect'] = hold"
            )
            process, _ = self.held_cli(setup, ("task", "migrate"))
            process.kill()
            process.communicate(timeout=5)
            with sqlite3.connect(self.db) as con:
                self.assertEqual(con.execute("PRAGMA user_version").fetchone(), (1 if before else 2,))
                self.assertEqual(bool(con.execute(
                    "SELECT 1 FROM sqlite_master WHERE name='task_closure'").fetchone()), not before)
                self.assertEqual(con.execute("PRAGMA integrity_check").fetchone(), ("ok",))
                self.assertEqual(con.execute("PRAGMA foreign_key_check").fetchall(), [])
                self.assertEqual(con.execute("SELECT id,title FROM rec").fetchall(), [(1, "v1 fixture")])

    def test_1b5_pending_row_completion_and_appended_rerun(self):
        self.config({"python": "true"})
        self.start()
        result = self.add("result", "Candidate")
        self.cli("check", "--task", "csv")
        close = self.close_args(result)
        pending = (
            "INSERT INTO check_obs(record_id,task,name,command,config_hash,execution_root,before_hash,"
            "after_hash,exit_code,duration,artifact,plan_digest,evidence_sha256) "
            "SELECT record_id,task,name,command,config_hash,execution_root,before_hash,"
            "NULL,NULL,NULL,artifact,plan_digest,evidence_sha256 FROM check_obs ORDER BY id DESC LIMIT 1")
        with sqlite3.connect(self.db) as db:
            obs = db.execute(pending).lastrowid
        setup = ("original = g['revision']\n"
                 "def hold(*args):\n value = original(*args)\n pause()\n return value\n"
                 "g['revision'] = hold")
        process, release = self.held_cli(setup, close)
        with sqlite3.connect(self.db) as db:
            db.execute("UPDATE check_obs SET after_hash=before_hash,exit_code=1 WHERE id=?", (obs,))
        release.touch()
        _, stderr = process.communicate(timeout=10)
        self.assertEqual(process.returncode, 2, stderr)
        self.assertIn("python: failed", stderr)
        self.cli("check", "--task", "csv")
        process, release = self.held_cli(setup, close)
        with sqlite3.connect(self.db) as db:
            db.execute(pending)
        release.touch()
        _, stderr = process.communicate(timeout=10)
        self.assertEqual(process.returncode, 2, stderr)
        self.assertIn("python: interrupted", stderr)
        self.assertIsNone(self.status()["closure"])
        self.cli("check", "--task", "csv")
        self.cli(*close)

    def test_1b9_and_1b17_snapshot_and_literal_prompt(self):
        self.config({"python": "true"})
        self.start()
        prompt = "Request\n" + chr(96) * 3 + "\nOutcome: rejected\n## Outcome"
        capture = subprocess.run(
            [sys.executable, str(self.root / ".simpleide/sx.py"), "hook", "capture-request", "--host", "codex"],
            cwd=self.root, env=self.env, input=json.dumps({"prompt": prompt, "task_slug": "csv"}),
            text=True, capture_output=True, timeout=10)
        self.assertEqual(capture.returncode, 0, capture.stderr)
        criterion = self.cli("mem", "catalog", "--task", "csv", "--kind", "criteria").stdout.split()[0]
        result = self.add("result", "Candidate")
        self.cli("check", "--task", "csv")
        self.cli(*self.close_args(result))
        historic = self.cli("mem", "export", "--task", "csv").stdout
        self.assertIn("    Outcome: rejected", historic)
        self.assertEqual(sum(line.startswith("Outcome: ") for line in historic.splitlines()), 1)
        self.assertIn("immutable", self.cli("mem", "forget", criterion, expected=2).stderr)
        self.add("criteria", "New criterion")
        self.cli("check", "--task", "csv")
        self.assertEqual(historic, self.cli("mem", "export", "--task", "csv").stdout)

    def test_1b16_usage_aggregates_and_unresolved_measurements(self):
        for task in ("cumulative", "delta", "inclusion"):
            self.start(task=task, mode="undecided")

        def usage(task, ident, amount, expected=0, **extra):
            receipt = {"source": "fixture", "scope": task, "receipt": ident, "metric": "tokens",
                       "unit": "tokens", "amount": str(amount), "evidence": "fixture",
                       "temporality": "delta", "overlap": "independent", **extra}
            return self.cli("task", "usage", task, "--receipt", json.dumps(receipt), expected=expected)

        usage("cumulative", "first", 100, temporality="cumulative", epoch="one", sequence=0, baseline="zero")
        usage("cumulative", "second", 150, temporality="cumulative", epoch="one", sequence=1)
        usage("cumulative", "reset", 3, temporality="cumulative", epoch="two", sequence=0)
        usage("delta", "first", 100)
        usage("delta", "second", 50)
        usage("delta", "second", 50)
        self.assertIn("conflicts", usage("delta", "second", 51, expected=2).stderr)
        usage("inclusion", "parent", 200)
        usage("inclusion", "child", 40, overlap="included", parent=["fixture", "inclusion", "parent", "tokens"])
        usage("inclusion", "unmatched", 40, overlap="unknown")
        for task, total, unresolved in (("cumulative", "150", 1), ("delta", "150", 0), ("inclusion", "200", 1)):
            report = self.status(task)["usage"]
            self.assertEqual(report["totals"][0]["amount"], total)
            self.assertEqual(len(report["unresolved"]), unresolved)

    def hook(self, event, payload, host="codex"):
        return subprocess.run([sys.executable, str(self.root / ".simpleide/sx.py"), "hook", event, "--host", host],
                              cwd=self.root, env=self.env, input=json.dumps(payload),
                              capture_output=True, text=True, timeout=10)

    def test_1b13_observation_errors_return_host_response(self):
        self.start(mode="undecided")
        response = self.hook("capture-request", {"prompt": "unknown", "task_slug": "foreign"})
        self.assertEqual(response.returncode, 0, response.stderr)
        self.assertEqual(json.loads(response.stdout), {})
        self.assertIn("observation unavailable", response.stderr)
        response = self.hook("return-log", {"subagent_type": "sx-worker"})
        self.assertEqual(response.returncode, 0, response.stderr)
        self.assertEqual(json.loads(response.stdout), {})
        self.assertIn("unmatched return", response.stderr)
        with sqlite3.connect(self.db) as lock:
            lock.execute("BEGIN IMMEDIATE")
            response = self.hook("capture-request", {"prompt": "under contention", "task_slug": "csv"})
        self.assertEqual(response.returncode, 0)
        self.assertEqual(json.loads(response.stdout), {})
        self.assertIn("database is locked", response.stderr)

    def test_1b14_worker_admission_race_and_idempotent_return(self):
        self.config({"test": "true"})
        self.start()
        def worker(index):
            return {"task_slug": "csv", "session_id": "parent", "agent_id": f"child-{index}",
                    "tool_use_id": f"call-{index}", "subagent_type": "sx-worker",
                    "tool_input": {"prompt": "GOAL: implement\nDONE WHEN: checked"}}
        with ThreadPoolExecutor(max_workers=4) as pool:
            outcomes = list(pool.map(lambda index: self.hook("dispatch-guard", worker(index)), range(4)))
        self.assertTrue(all(result.returncode == 0 for result in outcomes),
                        [(result.stdout, result.stderr) for result in outcomes])
        granted = [index for index, result in enumerate(outcomes) if not result.stdout.strip()]
        self.assertEqual(len(granted), 3, [(result.stdout, result.stderr) for result in outcomes])
        denied, = [result for result in outcomes if result.stdout.strip()]
        self.assertEqual(json.loads(denied.stdout)["hookSpecificOutput"]["permissionDecision"], "deny")
        for index in granted:
            payload = {**worker(index), "hook_event_name": "SubagentStart"}
            self.assertEqual(self.hook("dispatch-guard", payload).returncode, 0)
            result = self.hook("return-log", {**payload, "summary": "STATUS: done"})
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(self.hook("return-log", payload).returncode, 0)
        fourth = self.hook("dispatch-guard", worker(4))
        self.assertEqual((fourth.returncode, fourth.stdout), (0, ""), fourth.stderr)
        with sqlite3.connect(self.db) as db:
            self.assertEqual(dict(db.execute("SELECT state,count(*) FROM dispatch GROUP BY state")),
                             {"returned": 3, "pending": 1})

    def test_1b2_renamed_label_preserves_id_and_changed_command_requires_amendment(self):
        self.config({"original": "true"})
        plan = self.start()
        self.config({"renamed": "true"}, requirement_ids={"renamed": "original"})
        self.cli("check", "renamed", "--task", "csv")
        status = self.status()
        self.assertEqual(status["plan"], plan)
        self.assertEqual(status["checks"][0]["id"], "original")
        self.assertEqual(status["checks"][0]["state"], "current")
        self.config({"renamed": "echo changed"}, requirement_ids={"renamed": "original"})
        self.cli("check", "renamed", "--task", "csv")
        result = self.add("result", "Candidate")
        self.assertIn("amend required", self.cli(*self.close_args(result), expected=2).stderr)

    def test_1b18_canonical_payload_and_installed_rule_mutation(self):
        probe = (
            "import runpy,sys; g=runpy.run_path(sys.argv[1]); encode=g['canonical']; "
            "assert encode({'b':['é',2],'a':1}) == encode({'a':1,'b':['é',2]}); "
            "assert encode({'b':[2,'é']}) != encode({'b':['é',2]}); "
            "assert 'é'.encode() in encode({'a':'é'}); print(g['harness_digest']())"
        )
        runtime = self.root / ".simpleide/sx.py"
        before = self.run_command(sys.executable, "-c", probe, str(runtime)).stdout
        manifest = json.loads((self.root / ".simpleide/install-manifest.json").read_text())
        rule_name = next(name for name, entry in manifest["assets"].items() if entry["kind"] == "block")
        rule = self.root / rule_name
        with rule.open("a") as out:
            out.write("\n# Updated rule\n")
        after = self.run_command(sys.executable, "-c", probe, str(runtime)).stdout
        self.assertNotEqual(after, before)

    def test_1a7_linked_checkout_preserves_parent_store_across_cutover(self):
        old = self.directory / "old-runtime.py"
        old.write_bytes(subprocess.check_output(
            ["git", "-C", str(KIT.parent), "show", "d52f433:simpleIDE/core/sx.py"]))
        self.run_command(sys.executable, str(old), "mem", "add", "goal", "Linked v1 task", "--task", "csv")
        with sqlite3.connect(self.db) as con:
            store_id = con.execute("SELECT value FROM meta WHERE key='store_id'").fetchone()[0]
        branch = self.directory / "linked space"
        self.git("worktree", "add", "-b", "linked-fixture", str(branch))
        (branch / ".simpleide").mkdir(exist_ok=True)
        (branch / ".simpleide/context.json").write_text(json.dumps(
            {"store_root": str(self.root), "store_id": store_id, "task": "csv"}))
        env = dict(self.env, SIMPLEIDE_PROJECT=str(branch))
        runtime = self.root / ".simpleide/sx.py"
        for script in (old, runtime):
            if script == runtime:
                self.cli("task", "migrate")
            shown = subprocess.run([sys.executable, str(script), "mem", "show", "P1"], cwd=branch, env=env,
                                   capture_output=True, text=True, timeout=10)
            self.assertEqual(shown.returncode, 0, shown.stderr)
            self.assertIn("Linked v1 task", shown.stdout)
            self.assertFalse((branch / ".simpleide/project.db").exists())
        with sqlite3.connect(self.db) as con:
            self.assertEqual(con.execute("SELECT value FROM meta WHERE key='store_id'").fetchone()[0], store_id)
