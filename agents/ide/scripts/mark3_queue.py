"""Mark 3 job queue. Plain Python runs the queue; a model runs only while it is writing code.

  mark3 add "task" --check "command"   queue a job (the check must fail now and pass later)
  mark3 run                            work through the queue; leave the window open
  mark3 list | stop                    see jobs | stop the runner, keep the queue
  mark3 diff N | keep N | drop N | retry N

Every job works in its own Git copy under ~/.mark3/jobs. Your branch changes only with keep.
"""
from contextlib import contextmanager
import fcntl
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import signal
import subprocess
import sys
import tempfile
import time

TRIES, LAUNCHES, CHECK_SECONDS = 2, 6, 900
TIRED = re.compile(r"usage limit|hit your[^.]{0,30}limit|(session|weekly|rate|5-hour) limit|quota (reached|exceeded)|"
                   r"resource_exhausted|no capacity|\b429\b|\b503\b", re.I)
LOGIN = re.compile(r"not logged in|please run /login|login required|unauthenticated|invalid authentication|\b401\b", re.I)
SECRETS = (".ssh", ".aws", ".gnupg", ".codex", ".claude", ".claude.json", ".gemini", ".config/gh", ".config/gcloud", ".netrc",
           ".git-credentials", ".npmrc", ".pypirc", ".kube", ".docker", "Library/Keychains", "Library/Cookies")
BORROW = (".venv", "node_modules")                       # ignored folders a check needs; linked in only while it runs


class Stop(Exception):
    """Say why and change nothing more."""


def git(where, *args, env=None, ok=False):
    r = subprocess.run(["git", "-c", "core.hooksPath=/dev/null", "-C", str(where), *args], capture_output=True, text=True,
                       errors="replace", env={**os.environ, **(env or {})})
    if r.returncode and not ok:
        raise Stop("git %s: %s" % (args[0], (r.stderr or r.stdout).strip()[-400:]))
    return r.stdout.strip() if not r.returncode else None


def born(pid):
    return subprocess.run(["ps", "-o", "lstart=", "-p", str(pid)], capture_output=True, text=True,
                          env={**os.environ, "LC_ALL": "C"}).stdout.strip()


def end(pid):
    """End a worker and everything it started."""
    for sig in (signal.SIGTERM, signal.SIGKILL):
        try:
            os.killpg(pid, sig)
            time.sleep(.5)
        except (ProcessLookupError, PermissionError):
            return


def fence(argv, folder, tmp):
    """macOS: the check runs code a model wrote, so no internet, no writes outside the copy, no login folders."""
    if sys.platform != "darwin":
        return argv
    q, real = json.dumps, os.path.realpath
    rules = ("(version 1)(allow default)(deny network*)"
             '(allow network-bind network-inbound (local ip "localhost:*"))(allow network-outbound (remote ip "localhost:*"))'
             '(deny file-write*)(allow file-write* (subpath %s) (subpath %s) (literal "/dev/null") (literal "/dev/zero") (literal "/dev/tty"))'
             "(deny file-read* %s)(deny appleevent-send)" % (q(real(folder)), q(real(tmp)),
             " ".join("(subpath %s)" % q(real(Path.home() / s)) for s in SECRETS)))
    return ["/usr/bin/sandbox-exec", "-p", rules, *argv]


class Queue:
    def __init__(self, m):
        self.m, self.home = m, m.LOG.parent
        self.jobs = self.home / "jobs"
        self.home.mkdir(mode=0o700, exist_ok=True)
        self.jobs.mkdir(mode=0o700, exist_ok=True)

    # ---------- job files ----------
    def load(self, n):
        try:
            return json.loads((self.jobs / str(int(n)) / "job.json").read_text())
        except (OSError, ValueError):
            raise Stop("no job %s; see: mark3 list" % n)

    def save(self, job, **change):
        job.update(change)
        path = self.jobs / str(job["id"]) / "job.json"
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(job))
        tmp.replace(path)

    def all(self):
        ids = sorted(int(p.parent.name) for p in self.jobs.glob("*/job.json") if p.parent.name.isdigit())
        return [self.load(n) for n in ids]

    @contextmanager
    def lock(self, name, why):
        with open(self.home / name, "w") as f:
            try:
                fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError:
                raise Stop(why)
            yield

    # ---------- checks ----------
    def check(self, job, commit):
        """Run the check on a clean copy of one commit. Returns (passed | failed | broken, output)."""
        with tempfile.TemporaryDirectory(dir=self.home, prefix="check-") as d, tempfile.TemporaryDirectory() as tmp:
            copy = Path(d) / "copy"
            test = subprocess.run(fence(["/usr/bin/true"], d, tmp), capture_output=True, text=True)
            if test.returncode:                          # otherwise a broken sandbox would look like a failing check
                raise Stop("the check sandbox does not work on this Mac: " + test.stderr.strip()[-300:])
            git(job["repo"], "worktree", "add", "--detach", "--quiet", str(copy), commit)
            try:
                for name in BORROW:
                    if (Path(job["repo"]) / name).is_dir() and not os.path.lexists(copy / name):
                        (copy / name).symlink_to(Path(job["repo"]) / name)
                env = {**self.m.clean_env(), "TMPDIR": tmp, "PYTHONDONTWRITEBYTECODE": "1",
                       "PATH": str(copy / ".venv/bin") + os.pathsep + os.environ.get("PATH", "/usr/bin:/bin")}
                cwd = copy / job["sub"]
                if not cwd.is_dir():
                    return "broken", "the folder %s is not in this commit" % job["sub"]
                with open(Path(tmp) / "out", "w+b") as out:
                    p = subprocess.Popen(fence(["/bin/sh", "-c", job["check"]], copy, tmp), cwd=cwd, env=env, stdin=subprocess.DEVNULL,
                                         stdout=out, stderr=subprocess.STDOUT, start_new_session=True)
                    try:
                        code = p.wait(CHECK_SECONDS)
                    except subprocess.TimeoutExpired:
                        code = "timeout"
                    finally:
                        end(p.pid)
                        p.wait()
                    out.seek(max(0, out.seek(0, 2) - 4000))
                    text = out.read().decode(errors="replace").strip()
            finally:
                for name in BORROW:
                    if (copy / name).is_symlink():
                        (copy / name).unlink()
                git(job["repo"], "worktree", "remove", "--force", str(copy), ok=True)
        if code == 0:
            return "passed", text
        bad = code in ("timeout", 126, 127) or "pytest" in job["check"] and code in (3, 4, 5)
        return ("broken" if bad else "failed"), "%s\n(exit %s)" % (text, code)

    # ---------- commands ----------
    def add(self, words):
        check, easy, minutes, task = "", False, 30, []
        it = iter(words)
        for w in it:
            if w in ("--check", "--minutes"):
                value = next(it, "")
                if not value:
                    raise Stop(w + " needs a value")
                if w == "--check":
                    check = value
                else:
                    minutes = int(value) if value.isdigit() and int(value) else 30
            elif w == "--easy":
                easy = True
            elif w.startswith("--"):
                raise Stop("unknown option " + w)
            else:
                task.append(w)
        if not task:
            raise Stop("say what to do: mark3 add \"fix the export\" --check \"pytest tests/test_export.py\"")
        repo = git(Path.cwd(), "rev-parse", "--show-toplevel", ok=True)
        if not repo or not git(repo, "rev-parse", "HEAD", ok=True):
            raise Stop("run this inside a Git project that has at least one commit")
        job = {"repo": repo, "base": git(repo, "rev-parse", "HEAD"), "sub": os.path.relpath(os.path.realpath(Path.cwd()), os.path.realpath(repo)),
               "task": " ".join(task), "check": check, "easy": easy, "minutes": minutes, "tries": 0, "launches": 0, "state": "waiting",
               "note": "", "warn": "", "commit": "", "feedback": "", "added": int(time.time())}
        if check:
            print("Testing the check first (no model)...", flush=True)
            result, text = self.check(job, job["base"])
            if result == "passed":
                raise Stop("not added: the check already passes, so either the job is done or the check doesn't test it")
            if result == "broken":
                raise Stop("not added: the check itself doesn't run\n" + text[-1200:])
        n = max([int(p.name) for p in self.jobs.iterdir() if p.name.isdigit()] or [0]) + 1
        while True:
            try:
                (self.jobs / str(n)).mkdir(mode=0o700)
                break
            except FileExistsError:
                n += 1
        self.save(job, id=n)
        print("Job %d added. %s\nStart the queue with: mark3 run" % (n, "The check fails now, as it should." if check else "It has no check, so you will have to judge the result."))
        if git(repo, "status", "--porcelain", "--untracked-files=no"):
            print("Note: it starts from your last commit. Edits you haven't committed are not included.")

    def list(self):
        for j in self.all():
            if j["state"] in ("kept", "dropped"):
                continue
            print("%3d  %-9s  %s: %s" % (j["id"], j["state"], Path(j["repo"]).name, j["task"][:70]))
            for text in (j["note"], j["warn"], "used: " + "; then ".join(j["cost"]) if j.get("cost") else ""):
                if text:
                    print("     " + text.strip().replace("\n", "\n     ")[-700:])
            if j["state"] == "done":
                print("     next: mark3 diff %d, then mark3 keep %d or mark3 drop %d" % ((j["id"],) * 3))
            elif j["state"] == "needs you":
                print("     next: mark3 diff %d, then mark3 retry %d or mark3 drop %d" % ((j["id"],) * 3))
        if not any(j["state"] not in ("kept", "dropped") for j in self.all()):
            print("no jobs waiting")

    def branch(self, job):
        return "mark3/job-%d" % job["id"]

    def idle(self, n):
        job = self.load(n)
        if job["state"] in ("running", "kept", "dropped"):
            raise Stop("job %d is %s" % (job["id"], job["state"]))
        return job

    def diff(self, n):
        job = self.load(n)
        if not job["commit"]:
            raise Stop("job %d has no changes to show" % job["id"])
        print(git(job["repo"], "diff", "--no-ext-diff", "--stat", "-p", job["base"], job["commit"]))
        if job["warn"]:
            print("\nLOOK HERE: " + job["warn"])

    def keep(self, n):
        job = self.idle(n)
        if job["state"] != "done":
            raise Stop("job %d is not done" % job["id"])
        repo, git_dir = job["repo"], Path(git(job["repo"], "rev-parse", "--absolute-git-dir"))
        if any((git_dir / x).exists() for x in ("MERGE_HEAD", "CHERRY_PICK_HEAD", "REVERT_HEAD", "rebase-merge", "rebase-apply")):
            raise Stop("finish the merge or rebase you have open first")
        head = git(repo, "rev-parse", "HEAD")
        if head == job["base"]:
            git(repo, "merge", "--ff-only", job["commit"])
        else:
            try:
                git(repo, "cherry-pick", "--allow-empty", job["commit"])
            except Stop as e:
                if (git_dir / "CHERRY_PICK_HEAD").exists():
                    git(repo, "cherry-pick", "--abort", ok=True)
                raise Stop("could not add it to your branch, and your branch is unchanged. The job is still saved.\n%s" % e)
            if job["check"]:
                print("Your branch had moved on, so run the check again: " + job["check"])
        self.clean(job)
        self.save(job, state="kept", note="")
        self.answer(job, "y")
        print("Job %d is now on your branch as a commit. Nothing was pushed." % job["id"])

    def drop(self, n):
        job = self.idle(n)
        self.clean(job)
        self.save(job, state="dropped", note="")
        self.answer(job, "n")
        print("Job %d dropped. Your branch was not touched." % job["id"])

    def retry(self, n):
        job = self.idle(n)
        self.save(job, state="waiting", tries=0, launches=0, note="you asked for another try")
        print("Job %d is waiting again. Start the queue with: mark3 run" % job["id"])

    def clean(self, job):
        git(job["repo"], "worktree", "remove", "--force", "--force", str(self.jobs / str(job["id"]) / "work"), ok=True)
        shutil.rmtree(self.jobs / str(job["id"]) / "work", ignore_errors=True)
        git(job["repo"], "worktree", "prune", ok=True)
        git(job["repo"], "branch", "-D", self.branch(job), ok=True)

    def answer(self, job, kept):
        """Fill in kept or not on this job's log lines."""
        if not self.m.LOG.is_file():
            return
        rows = []
        for line in self.m.LOG.read_text(errors="replace").splitlines():
            try:
                e = json.loads(line)
                rows.append(json.dumps({**e, "kept": kept}) if e.get("job") == job["id"] else line)
            except (ValueError, AttributeError):
                rows.append(line)
        tmp = self.m.LOG.with_suffix(".tmp")
        with os.fdopen(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as f:
            f.write("\n".join(rows) + "\n")
        tmp.replace(self.m.LOG)

    def stop(self):
        try:
            with self.lock("run.lock", "running"):
                print("the queue is not running")
        except Stop:
            (self.home / "stop").touch()
            print("Stopping. The current job goes back to waiting with its work saved.")

    # ---------- running ----------
    def command(self, tool, binary, job, work):
        second = job["tries"] > 0
        if tool == "codex":
            effort = "high" if second else "low" if job["easy"] else "medium"
            return [binary, "exec", "--json", "--ephemeral", "--ignore-user-config", "-c", 'forced_login_method="chatgpt"', "-c", 'approval_policy="never"',
                    "-c", 'model_reasoning_effort="%s"' % effort, "-s", "workspace-write", "-C", str(work), "-"]
        if tool == "claude":                             # no shell and no web; it can only read and edit files in the copy
            model = "opus" if second else "haiku" if job["easy"] else "sonnet"
            return [binary, "-p", "--restricted", "--strict-mcp-config", "--no-session-persistence", "--disable-slash-commands", "--disallowedTools", "WebSearch",
                    "--permission-prompts", "none", "--permission-mode", "acceptEdits", "--output-format", "json", "--model", model]
        return [binary, "--settings", '{"useG1Credits":false}', "--sandbox", "--output-format", "json", "--print-timeout", "%dm" % job["minutes"], "-p", self.brief(job)]

    @staticmethod
    def brief(job):
        text = ["Finish this coding task in the current folder. Make the smallest complete change.", "TASK\n" + job["task"]]
        if job["sub"] != ".":
            text.append("The person was working in: " + job["sub"])
        if job["check"]:
            text.append("A separate check decides if this is done:\n%s\nDo not edit, weaken or work around that check or its test files." % job["check"])
        text.append("Read only what you need. Files here may already hold part of the work: continue from them.\n"
                    "Do not commit, push, install packages or start other agents. If something essential is missing, change nothing and say what.")
        if job["feedback"]:
            text.append("THE LAST TRY DID NOT PASS. Find out why before editing.\n" + job["feedback"][-3000:])
        return "\n\n".join(text) + "\n"

    @staticmethod
    def tokens(folder):
        """Codex counts cached and reasoning tokens inside input and output. Claude counts cache tokens separately."""
        out, total, cached = (folder / "stdout").read_text(errors="replace"), 0, 0
        try:
            rows = [json.loads(out)]
        except ValueError:
            rows = []
            for line in out.splitlines():
                try:
                    rows.append(json.loads(line))
                except ValueError:
                    continue
        for row in rows:
            u = row.get("usage") if isinstance(row, dict) else None
            if isinstance(u, dict):
                n = lambda *keys: sum(u[k] for k in keys if type(u.get(k)) is int)
                total += n("input_tokens", "output_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")
                cached += n("cached_input_tokens", "cache_read_input_tokens")
        return {"total": total, "cached": cached} if total else None

    def trouble(self, folder, code):
        """Account problems, which must not use up a try."""
        out, err = [(folder / n).read_text(errors="replace")[-200_000:] for n in ("stdout", "stderr")]
        errors = [err] if code else []
        for line in [out, *out.splitlines()]:
            try:
                row = json.loads(line)
            except ValueError:
                continue
            if isinstance(row, dict) and (row.get("is_error") or row.get("error") or row.get("type") in ("error", "turn.failed") or row.get("status") == "ERROR"):
                errors.append(json.dumps(row))
        text = " ".join(errors)
        return "ran out of quota" if TIRED.search(text) else "is not signed in" if LOGIN.search(text) else ""

    def pick(self, allowed, blocked):
        notes, seen = [], {}
        for tool in allowed:
            if blocked.get(tool, (0, ""))[0] > time.time():
                notes.append("%s %s" % (tool, blocked[tool][1]))
                continue
            seen[tool] = self.m.quota(tool)
            if seen[tool][0] in ("low", "missing"):
                notes.append("%s: %s" % (tool, seen[tool][1]))
        for state in ("ok", "unknown"):
            for tool in allowed:
                if tool in seen and seen[tool][0] == state:
                    return tool, seen[tool], ""
        return None, None, "; ".join(notes)

    def workspace(self, job):
        work = self.jobs / str(job["id"]) / "work"
        if not work.is_dir():
            git(job["repo"], "worktree", "prune")
            git(job["repo"], "worktree", "add", "--detach", "--quiet", str(work), job["commit"] or job["base"])
            self.save(job, gitdir=git(work, "rev-parse", "--absolute-git-dir"))
        return work

    def collect(self, job, work):
        """Turn the folder into one commit on a side branch. Uses the saved Git folder, not whatever the worker left."""
        env = {"GIT_DIR": job["gitdir"], "GIT_WORK_TREE": str(work)}
        if not git(job["repo"], "config", "user.email", ok=True):
            env.update(GIT_AUTHOR_NAME="Mark 3", GIT_AUTHOR_EMAIL="mark3@localhost", GIT_COMMITTER_NAME="Mark 3", GIT_COMMITTER_EMAIL="mark3@localhost")
        git(work, "read-tree", job["base"], env=env)
        git(work, "add", "-A", ".", env=env)
        tree = git(work, "write-tree", env=env)
        if tree == git(job["repo"], "rev-parse", job["base"] + "^{tree}"):
            return ""
        commit = git(work, "commit-tree", tree, "-p", job["base"], "-m", "%s\n\nMark 3 job %d" % (job["task"].splitlines()[0][:72], job["id"]), env=env)
        git(job["repo"], "update-ref", "refs/heads/" + self.branch(job), commit)
        changed = git(job["repo"], "-c", "core.quotePath=false", "diff", "--name-only", "--no-renames", job["base"], commit).splitlines()
        try:
            named = [os.path.normpath(os.path.join(job["sub"], w.split("::")[0])) for w in shlex.split(job["check"])]
        except ValueError:
            named = []
        odd = [f for f in changed if any(n != "." and (f == n or f.startswith(n + "/")) for n in named)
               or os.path.basename(f) in ("conftest.py", "pytest.ini", "tox.ini", "setup.cfg", "package.json", "Makefile")]
        self.save(job, commit=commit, warn="it changed files that affect the check: " + ", ".join(odd[:8]) if odd else "")
        return commit

    def one(self, job, tool, seen):
        """One worker run. Returns why the tool must rest, or ''."""
        work, folder = self.workspace(job), self.jobs / str(job["id"])
        argv, start = self.command(tool, self.m.executable(tool), job, work), time.time()
        (folder / "brief.md").write_text(self.brief(job))
        self.save(job, state="running", launches=job["launches"] + 1, note="working with " + tool, pid=0)
        code = None
        with open(folder / "brief.md", "rb") as brief, open(folder / "stdout", "wb") as out, open(folder / "stderr", "wb") as err:
            p = subprocess.Popen(argv, cwd=work, env=self.m.clean_env(), stdin=brief if tool != "antigravity" else subprocess.DEVNULL,
                                 stdout=out, stderr=err, start_new_session=True)
            try:
                self.save(job, pid=p.pid, born=born(p.pid))
                while code is None:
                    try:
                        code = p.wait(1)
                    except subprocess.TimeoutExpired:
                        if (self.home / "stop").exists():
                            raise KeyboardInterrupt
                        if time.time() - start > 60 * job["minutes"]:
                            code = "timeout"
            finally:
                end(p.pid)
                p.wait()
        tokens = self.tokens(folder)
        self.save(job, cost=job.get("cost", []) + [self.m.amount(tokens)])
        self.m.record(tool, job["task"], start, seen, job=job, tokens=tokens)
        rest = self.trouble(folder, code)
        commit = self.collect(job, work)
        if not commit and rest:
            self.save(job, state="waiting", note="%s %s before it changed anything" % (tool, rest))
            return rest
        if not commit:
            said = (folder / "stdout").read_text(errors="replace")[-600:] + (folder / "stderr").read_text(errors="replace")[-600:]
            self.save(job, state="needs you", note="%s changed nothing (exit %s)\n%s" % (tool, code, said.strip()))
            return rest
        if not job["check"]:
            done = not rest and code == 0
            self.save(job, state="done" if done else "waiting" if rest else "needs you",
                      note="finished with %s, not checked" % tool if done else "%s %s; its work is saved" % (tool, rest or "stopped early (exit %s)" % code))
            return rest
        result, text = self.check(job, commit)
        if result == "passed":
            self.save(job, state="done", note="the check passes (%s)" % tool, feedback="")
        elif rest:
            self.save(job, state="waiting", note="%s %s; its work is saved" % (tool, rest), feedback=text)
        else:
            tries = job["tries"] + 1
            self.save(job, state="waiting" if tries < TRIES else "needs you", tries=tries, feedback=text,
                      note="try %d of %d: the check %s\n%s" % (tries, TRIES, "still fails" if result == "failed" else "doesn't run", text[-500:]))
        return rest

    def run(self, forced, every=300):
        allowed = forced or ["codex", "claude"]           # Antigravity joins only when you name it: its unattended editing is unproven
        with self.lock("run.lock", "the queue is already running in another window"):
            (self.home / "stop").unlink(missing_ok=True)
            for job in self.all():
                if job["state"] == "running":            # the last runner died
                    if job.get("pid") and job.get("born") and born(job["pid"]) == job["born"]:
                        end(job["pid"])
                    self.save(job, state="waiting", note="the queue stopped during this job; its work is saved")
            awake = subprocess.Popen(["caffeinate", "-i", "-w", str(os.getpid())]) if sys.platform == "darwin" else None

            def quit(*_):
                raise KeyboardInterrupt
            for sig in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
                signal.signal(sig, quit)
            blocked, said, job = {}, "", None
            try:
                while True:
                    job = next((j for j in self.all() if j["state"] == "waiting"), None)
                    if not job:
                        break
                    if job["launches"] >= LAUNCHES:
                        self.save(job, state="needs you", note="stopped after %d starts" % LAUNCHES)
                        continue
                    tool, seen, why = self.pick(allowed, blocked)
                    if not tool:
                        if why != said:
                            print("%s  waiting, no model running: %s" % (time.strftime("%H:%M"), why), flush=True)
                            said = why
                        for _ in range(max(1, int(every))):
                            if (self.home / "stop").exists():
                                raise KeyboardInterrupt
                            time.sleep(min(1, every))
                        continue
                    said = ""
                    print("%s  job %d  %s: %s" % (time.strftime("%H:%M"), job["id"], tool, job["task"][:60]), flush=True)
                    try:
                        rest = self.one(job, tool, seen)
                    except (Stop, OSError) as e:
                        self.save(job, state="needs you", note=str(e))
                        rest = ""
                    if rest:
                        blocked[tool] = (time.time() + (86400 if "signed" in rest else 1800), rest)
                    print("%s  job %d  %s: %s" % (time.strftime("%H:%M"), job["id"], job["state"], job["note"].splitlines()[0] if job["note"] else ""), flush=True)
                print("Queue finished. See results with: mark3 list")
            except KeyboardInterrupt:
                for sig in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
                    signal.signal(sig, signal.SIG_IGN)
                if job and job["state"] == "running":
                    self.save(job, state="waiting", note="stopped by you; its work is saved")
                print("Queue stopped. Continue with: mark3 run")
            finally:
                (self.home / "stop").unlink(missing_ok=True)
                if awake:
                    awake.terminate()


def wants(words):
    """Is this a queue command, or an ordinary task that starts with the same word?"""
    return bool(words) and (words[0] == "add" or words in (["run"], ["list"], ["stop"])
                            or len(words) == 2 and words[0] in ("diff", "keep", "drop", "retry") and words[1].isdigit())


def main(m, words, forced):
    try:
        q = Queue(m)
        if words[0] == "run":
            q.run(forced, float(os.environ.get("MARK3_WAIT", 300)))
        else:
            getattr(q, words[0])(*([words[1:]] if words[0] == "add" else words[1:]))
        return 0
    except Stop as e:
        print("mark3: %s" % e, file=sys.stderr)
        return 1
