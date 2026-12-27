"""mark3 job queue, run end to end with fake tools in real Git projects. No model, no network."""
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import time

import pytest

MARK3 = Path(__file__).resolve().parents[1] / "scripts" / "mark3"
CHECK = 'python3 -c "import calc; assert calc.add(2, 2) == 4"'
FAKE = r'''#!{python}
import json, os, sys, time
name, args = os.path.basename(sys.argv[0]), sys.argv[1:]
home = os.environ["HOME"]
if name == "codex" and args[:1] == ["app-server"]:
    used = 100 - float(open(home + "/codex_left").read())
    for line in sys.stdin:
        m = json.loads(line)
        if "id" in m:
            w = {"usedPercent": used}
            print(json.dumps({"id": m["id"], "result": {"rateLimits": {"primary": {**w, "windowDurationMins": 300}, "secondary": {**w, "windowDurationMins": 10080}}}
                              if "rateLimits" in m["method"] else {}}), flush=True)
    sys.exit(0)
if args[:1] in (["usage"], ["auth"]):
    sys.exit(1)
brief = args[-1] if name == "agy" else sys.stdin.read()
with open(home + "/calls", "a") as f:
    f.write(json.dumps({"tool": name, "argv": args, "cwd": os.getcwd(), "brief": brief, "keys": [k for k in os.environ if k.endswith("_API_KEY")]}) + "\n")
n = sum(1 for _ in open(home + "/calls"))
exec(open(home + "/act").read())
'''
FIX = 'open("calc.py","w").write("def add(a, b):\\n    return a + b\\n")\n'
LIMIT = 'print(json.dumps({"type":"result","is_error":True,"result":"You have hit your usage limit"})); sys.exit(1)\n'


@pytest.fixture
def q(tmp_path):
    return Q(tmp_path)


class Q:
    def __init__(self, root):
        self.home, self.repo, bins = root / "home", root / "project", root / "bin"
        for d in (self.home, self.repo, bins):
            d.mkdir()
        for name in ("codex", "claude", "agy"):
            (bins / name).write_text(FAKE.replace("{python}", sys.executable))
            (bins / name).chmod(0o755)
        self.env = {"PATH": f"{bins}:{os.path.dirname(sys.executable)}:/usr/bin:/bin", "HOME": str(self.home), "OPENAI_API_KEY": "x", "MARK3_WAIT": "0.2"}
        self.left(90)
        self.act(FIX)
        self.git("init", "-q", "-b", "main")
        self.git("config", "user.email", "t@t")
        self.git("config", "user.name", "t")
        (self.repo / "calc.py").write_text("def add(a, b):\n    return a - b\n")
        (self.repo / "notes.txt").write_text("old\n")
        self.git("add", ".")
        self.git("commit", "-qm", "base")

    def git(self, *a):
        return subprocess.run(["git", *a], cwd=self.repo, env=self.env, capture_output=True, text=True, check=True).stdout.strip()

    def left(self, n):
        (self.home / "codex_left").write_text(str(n))

    def act(self, code):
        (self.home / "act").write_text(code)

    def __call__(self, *a, ok=True, cwd=None):
        r = subprocess.run([sys.executable, str(MARK3), *a], cwd=cwd or self.repo, env=self.env, capture_output=True, text=True, timeout=60)
        assert (r.returncode == 0) == ok, r.stdout + r.stderr
        return r.stdout + r.stderr

    def calls(self):
        p = self.home / "calls"
        return [json.loads(x) for x in p.read_text().splitlines()] if p.exists() else []

    def job(self, n=1):
        return json.loads((self.home / f".mark3/jobs/{n}/job.json").read_text())

    def start(self, *a):
        return subprocess.Popen([sys.executable, str(MARK3), "run", *a], cwd=self.repo, env=self.env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)

    def until(self, test):
        end = time.time() + 20
        while not test():
            assert time.time() < end, "timed out"
            time.sleep(.05)


def test_add_run_keep_changes_branch_only_at_keep(q):
    head = q.git("rev-parse", "HEAD")
    (q.repo / "notes.txt").write_text("my unsaved edit\n")
    assert "fails now, as it should" in q("add", "fix add", "--check", CHECK) and q.calls() == []
    q("run")
    assert q.job()["state"] == "done" and q.git("rev-parse", "HEAD") == head and "a - b" in (q.repo / "calc.py").read_text()
    [call] = q.calls()
    assert call["tool"] == "codex" and call["keys"] == [] and Path(call["cwd"]).name == "work" and CHECK in call["brief"]
    assert "a + b" in q("diff", "1")
    q("keep", "1")
    assert "a + b" in (q.repo / "calc.py").read_text() and (q.repo / "notes.txt").read_text() == "my unsaved edit\n"
    assert q.git("branch", "--list", "mark3/*") == "" and len(q.git("worktree", "list").splitlines()) == 1
    assert "kept 1 of 1" in q("log") and "no jobs waiting" in q("list")


@pytest.mark.parametrize("check,why", [("true", "already passes"), ("no-such-command", "doesn't run"), ("python3 -m pytest missing_test.py", "doesn't run")])
def test_bad_checks_are_refused_before_any_model(q, check, why):
    if "pytest" in check and subprocess.run(["python3", "-m", "pytest", "--version"], env=q.env, capture_output=True).returncode:
        pytest.skip("pytest is not on this PATH")
    assert why in q("add", "x", "--check", check, ok=False)
    assert "no jobs waiting" in q("list") and q.calls() == []


def test_second_try_gets_failure_and_stronger_model_then_stops(q):
    q.left(5)
    q.act('open("calc.py","a").write("# try\\n")')
    q("add", "--easy", "fix add", "--check", CHECK)
    q("run")
    a, b = q.calls()
    assert a["argv"][-1] == "haiku" and b["argv"][-1] == "opus" and "--restricted" in a["argv"]
    assert "NOT GOOD ENOUGH" not in a["brief"] and "AssertionError" in b["brief"]
    assert q.job()["state"] == "needs you"
    assert "not done" in q("keep", "1", ok=False)
    q.act(FIX)
    q("retry", "1")
    q("run")
    assert q.job()["state"] == "done"


def test_out_of_quota_midway_moves_to_next_tool_with_work_saved(q):
    q.act('if name == "codex":\n    open("part.py","w").write("x = 1\\n")\n    ' + LIMIT + 'assert os.path.exists("part.py")\n' + FIX)
    q("add", "fix add", "--check", CHECK)
    q("run")
    assert [c["tool"] for c in q.calls()] == ["codex", "claude"]
    assert q.job()["state"] == "done" and q.job()["tries"] == 0
    assert q.git("show", "--name-only", "--format=", q.job()["commit"]).split() == ["calc.py", "part.py"]


def test_waits_without_a_model_until_quota_returns(q):
    q("add", "fix add", "--check", CHECK)
    q.left(5)
    p = q.start("--codex")
    time.sleep(2)
    assert q.calls() == [] and p.poll() is None
    q.left(90)
    out = p.communicate(timeout=30)[0]
    assert "no model running" in out and q.job()["state"] == "done" and len(q.calls()) == 1


@pytest.mark.parametrize("how", ["stop", "ctrl-c", "close window"])
def test_stopping_ends_worker_and_keeps_work(q, how):
    q.act('open("part.py","w").write("x = 1\\n"); open(home + "/pid","w").write(str(os.getpid())); time.sleep(60) if n == 1 else None\n' + FIX)
    q("add", "fix add", "--check", CHECK)
    p = q.start()
    q.until(lambda: (q.home / "pid").exists() and (q.home / "pid").read_text())
    if how == "stop":
        q("stop")
    else:
        p.send_signal(signal.SIGINT if how == "ctrl-c" else signal.SIGHUP)
    p.communicate(timeout=20)
    with pytest.raises(ProcessLookupError):
        os.kill(int((q.home / "pid").read_text()), 0)
    assert q.job()["state"] == "waiting"
    q("run")
    assert q.job()["state"] == "done" and "part.py" in q.git("show", "--name-only", "--format=", q.job()["commit"])


def test_crashed_runner_recovers_and_never_runs_two_workers(q):
    q.act('open(home + "/pid%d" % n,"w").write(str(os.getpid())); time.sleep(60) if n == 1 else None\n' + FIX)
    q("add", "fix add", "--check", CHECK)
    p = q.start()
    q.until(lambda: (q.home / "pid1").exists() and (q.home / "pid1").read_text() and q.job().get("born"))
    p.kill()
    p.communicate()
    os.kill(int((q.home / "pid1").read_text()), 0)
    q("run")
    stat = subprocess.run(["ps", "-o", "stat=", "-p", (q.home / "pid1").read_text()], capture_output=True, text=True).stdout.strip()
    assert (not stat or stat.startswith("Z")) and q.job()["state"] == "done" and len(q.calls()) == 2


def test_second_runner_is_refused(q):
    q.act("time.sleep(60)")
    q("add", "x")
    p = q.start()
    q.until(q.calls)
    assert "already running" in q("run", ok=False)
    assert "is running" in q("drop", "1", ok=False)
    q("stop")
    p.communicate(timeout=20)


def test_changing_the_check_files_is_flagged(q):
    (q.repo / "check.py").write_text("import calc; assert calc.add(2, 2) == 4\n")
    q.git("add", ".")
    q.git("commit", "-qm", "check")
    q.act('open("check.py","w").write("pass\\n")')
    q("add", "fix add", "--check", "python3 check.py")
    q("run")
    assert "affect the check: check.py" in q("list") and "LOOK HERE" in q("diff", "1")


def test_worker_git_tricks_do_not_move_the_branch(q):
    q.act(FIX + 'import subprocess\nsubprocess.run(["git","add","."]); subprocess.run(["git","-c","user.name=x","-c","user.email=x","commit","-qm","mine"])\nopen(".git","w").write("gitdir: /nowhere")\n')
    head = q.git("rev-parse", "main")
    q("add", "fix add", "--check", CHECK)
    q("run")
    assert q.job()["state"] == "done" and q.git("rev-parse", "main") == head
    assert q.git("rev-parse", q.job()["commit"] + "^") == head


def test_keep_after_branch_moved_and_conflict_leaves_branch_alone(q):
    q("add", "fix add", "--check", CHECK)
    q("add", "fix add again", "--check", CHECK)
    q("run")
    (q.repo / "notes.txt").write_text("new\n")
    q.git("commit", "-qam", "moved")
    assert "checks passed on your current branch" in q("keep", "1")
    (q.repo / "calc.py").write_text("def add(a, b):\n    return sum((a, b))\n")
    q.git("commit", "-qam", "different")
    head = q.git("rev-parse", "HEAD")
    assert "branch is unchanged" in q("keep", "2", ok=False)
    assert q.git("rev-parse", "HEAD") == head and q.git("status", "--porcelain") == "" and q.job(2)["state"] == "done"
    q("drop", "2")
    assert q.git("branch", "--list", "mark3/*") == ""


def test_unsaved_edit_in_the_way_is_never_overwritten(q):
    q("add", "fix add", "--check", CHECK)
    q("run")
    (q.repo / "calc.py").write_text("mine\n")
    q("keep", "1", ok=False)
    assert (q.repo / "calc.py").read_text() == "mine\n" and q.job()["state"] == "done"


def test_no_changes_and_no_check_need_a_person(q):
    q.act('print("I need the export file")')
    q("add", "fix add", "--check", CHECK)
    q("run")
    assert "changed nothing" in q("list") and "I need the export file" in q("list") and len(q.calls()) == 1
    q.act(FIX)
    assert "judge the result" in q("add", "tidy")
    q("run")
    assert "not checked" in q("list")


def test_signed_out_everywhere_waits_and_stops_cleanly(q):
    q.act('sys.stderr.write("Not logged in. Please run /login"); sys.exit(1)')
    q("add", "fix add", "--check", CHECK)
    p = q.start()
    q.until(lambda: len(q.calls()) == 2)
    time.sleep(1)
    q("stop")
    assert "is not signed in" in p.communicate(timeout=20)[0] and len(q.calls()) == 2 and q.job()["tries"] == 0


def test_antigravity_only_when_named_and_pasted_comments_ignored(q):
    q("add", "fix add", "--check", CHECK)
    q("run", "--agy", "#", "works", "through", "the", "queue;", "leave")
    assert [c["tool"] for c in q.calls()] == ["agy"] and q.job()["state"] == "done" and '{"useG1Credits":false}' in q.calls()[0]["argv"]


def test_subfolder_and_borrowed_venv(q):
    (q.repo / "pkg").mkdir()
    (q.repo / "pkg/a.txt").write_text("a")
    (q.repo / ".gitignore").write_text(".venv/\n")
    q.git("add", ".")
    q.git("commit", "-qm", "pkg")
    (q.repo / ".venv/bin").mkdir(parents=True)
    (q.repo / ".venv/bin/mytool").write_text("#!/bin/sh\ngrep -q b a.txt\n")
    (q.repo / ".venv/bin/mytool").chmod(0o755)
    q.act('open("pkg/a.txt","w").write("b")')
    q("add", "change a", "--check", "../.venv/bin/mytool && mytool", cwd=q.repo / "pkg")
    q("run")
    assert q.job()["state"] == "done" and q.git("show", "--name-only", "--format=", q.job()["commit"]) == "pkg/a.txt"
    assert (q.repo / ".venv/bin/mytool").exists()


def test_plain_tasks_starting_with_queue_words_still_open_a_session(q):
    assert "interactive sessions only" in q("run the tests", ok=False)
    assert "interactive sessions only" in q("list", "all", "bugs", ok=False)


@pytest.mark.parametrize("tool,left,row,shown", [
    ("codex", 90, {"type": "turn.completed", "usage": {"input_tokens": 10000, "cached_input_tokens": 8000, "output_tokens": 2000, "reasoning_output_tokens": 1500}}, "12.0k tokens, 8.0k of them cached"),
    ("claude", 5, {"type": "result", "result": "ok", "usage": {"input_tokens": 100, "cache_read_input_tokens": 8000, "cache_creation_input_tokens": 1900, "output_tokens": 2000, "service_tier": "x"}}, "12.0k tokens, 8.0k of them cached"),
    ("codex", 90, {"type": "other"}, "tokens unknown"),
])
def test_job_tokens_are_logged_once_and_never_guessed(q, tool, left, row, shown):
    q.left(left)
    q.act(FIX + "print(json.dumps(%r))" % row)
    q("add", "fix add", "--check", CHECK)
    q("run")
    assert q.calls()[0]["tool"] == tool
    assert shown in q("list") and shown in q("log")


def test_ctrl_c_while_reading_quota_is_clean(q):
    (Path(q.env["PATH"].split(":")[0]) / "agy").write_text("#!/bin/sh\ntouch $HOME/reading\nsleep 30\n")
    p = subprocess.Popen([sys.executable, str(MARK3), "status"], cwd=q.repo, env=q.env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    q.until(lambda: (q.home / "reading").exists())
    p.send_signal(signal.SIGINT)
    out = p.communicate(timeout=20)[0]
    assert "Traceback" not in out and p.returncode == 130


TEST = "import calc\nassert calc.add(2, 2) == 4\n"


def reply(q, jobs, question="", work=FIX):
    plan = json.dumps({"type": "result", "structured_output": {"question": question, "jobs": jobs}, "usage": {"input_tokens": 5000, "output_tokens": 1000}})
    q.left(5)                                              # Claude plans
    q.act('if "PLAN ONLY" in brief:\n    print(%r)\nelse:\n    %s' % (plan, work.replace("\n", "\n    ")))


def plan(q, *a, answer="y\n", ok=True):
    r = subprocess.run([sys.executable, str(MARK3), "plan", *a], cwd=q.repo, env=q.env, input=answer, capture_output=True, text=True, timeout=60)
    assert (r.returncode == 0) == ok, r.stdout + r.stderr
    return r.stdout + r.stderr


def J(task, check, **files):
    return {"task": task, "check": check, "files": [{"path": k.replace("__", "/") + ".py", "content": v} for k, v in files.items()]}


def test_plan_shows_jobs_adds_on_yes_and_runs_in_order(q):
    reply(q, [J("fix add", "python3 t_add.py", t_add=TEST), J("add sub", "python3 t_sub.py", t_sub="import calc\nassert calc.sub(3, 1) == 2\n")],
          work='s = open("calc.py").read()\nopen("calc.py","w").write(s.replace("a - b", "a + b") if "fix add" in brief else s + "def sub(a, b):\\n    return a - b\\n")\nopen("t_add.py","w").write("pass")')
    out = plan(q, "fix the calculator")
    assert "assert calc.add(2, 2) == 4" in out and "6.0k tokens" in out and q.git("status", "--porcelain") == ""
    q("run")
    assert [q.job(n)["state"] for n in (1, 2)] == ["done", "done"] and q.job(2)["base"] == q.job(1)["commit"]
    assert q.git("show", q.job(1)["commit"] + ":t_add.py") + "\n" == TEST and q.git("show", q.job(2)["commit"] + ":t_add.py") + "\n" == TEST
    assert "keep job 1 first" in q("keep", "2", ok=False)
    q("keep", "1")
    q("keep", "2")
    assert "a + b" in (q.repo / "calc.py").read_text() and "def sub" in (q.repo / "calc.py").read_text() and len(q.calls()) == 3


def test_plan_no_or_question_adds_nothing(q):
    reply(q, [J("fix add", "python3 t.py", t=TEST)])
    assert "Nothing added" in plan(q, "x", answer="n\n")
    reply(q, [], question="Which calculator?")
    assert "Which calculator?" in plan(q, "x", ok=False)
    assert "no jobs waiting" in q("list")


@pytest.mark.parametrize("job,why", [
    (J("x", "python3 t.py", t="pass\n"), "already passes"), (J("x", "nope"), "doesn't run"), (J("x", "python3 x.py", **{"..__x": TEST}), "unsafe file"),
    (J("x", "python3 calc.py", calc=TEST), "already exists"), (J("x", "python3 x.py", **{".git__x": TEST}), "unsafe file")])
def test_plan_with_a_bad_check_is_refused(q, job, why):
    reply(q, [job])
    assert why in plan(q, "x", ok=False) and "no jobs waiting" in q("list") and len(q.calls()) == 1


def test_later_jobs_wait_when_an_earlier_one_fails_or_is_dropped(q):
    reply(q, [J("one", "python3 t.py", t=TEST), J("two", "python3 u.py", u="import calc\nassert calc.sub\n")], work='open("junk","a").write("x")')
    plan(q, "x")
    out = q("run")
    assert q.job(1)["state"] == "needs you" and q.job(2)["launches"] == 0 and "wait for an earlier job" in out
    q("drop", "1")
    assert q.job(2)["state"] == "dropped"


def test_job_already_done_by_an_earlier_one_starts_no_model(q):
    reply(q, [J("one", "python3 t.py", t=TEST), J("two", "python3 u.py", u=TEST)])
    plan(q, "x")
    q("run")
    assert q.job(2)["launches"] == 0 and "already passes" in q.job(2)["note"] and len(q.calls()) == 2
    q("keep", "1")
    q("keep", "2")


def test_worker_link_cannot_redirect_the_saved_test(q):
    reply(q, [J("one", "python3 sub/t.py", sub__t=TEST)], work='import shutil; shutil.rmtree("sub"); os.symlink(home, "sub")')
    plan(q, "x")
    q("run")
    assert not (q.home / "t.py").exists() and q.job()["state"] == "needs you"


def test_fixing_the_file_a_linter_names_is_not_flagged(q):
    q("add", "fix", "--check", "grep -q 'a + b' calc.py")
    q("run")
    assert q.job()["state"] == "done" and q.job()["warn"] == ""


def test_later_job_must_not_break_an_earlier_one(q):
    reply(q, [J("fix add", "python3 t.py", t=TEST), J("add sub", "python3 u.py", u="import calc\nassert calc.sub\n")],
          work='open("calc.py","w").write("def add(a, b):\\n    return a + b\\n" if "fix add" in brief else "def sub(a, b):\\n    return a - b\\n")')
    plan(q, "x")
    q("run")
    assert q.job(1)["state"] == "done" and q.job(2)["state"] == "needs you" and "python3 t.py" in q.job(2)["feedback"]


def test_keep_refuses_when_checks_fail_on_the_moved_branch(q):
    q("add", "fix add", "--check", CHECK + " && grep -q old notes.txt")
    q("run")
    (q.repo / "notes.txt").write_text("new\n")
    q.git("commit", "-qam", "moved")
    head = q.git("rev-parse", "HEAD")
    assert "branch is unchanged" in q("keep", "1", ok=False)
    assert q.git("rev-parse", "HEAD") == head and q.job()["state"] == "done" and len(q.git("worktree", "list").splitlines()) == 2


def test_undo_takes_a_kept_job_back_and_keeps_later_work(q):
    q("add", "fix add", "--check", CHECK)
    q("run")
    q("keep", "1")
    (q.repo / "later.txt").write_text("later\n")
    q.git("add", "later.txt")
    q.git("commit", "-qm", "later")
    (q.repo / "notes.txt").write_text("unsaved\n")
    assert "undone" in q("undo", "1")
    assert "a - b" in (q.repo / "calc.py").read_text() and (q.repo / "later.txt").exists() and (q.repo / "notes.txt").read_text() == "unsaved\n"
    assert "not kept" in q("undo", "1", ok=False)
    assert "kept 0 of 1" in q("log")


def test_undo_goes_newest_first_and_never_overwrites_edits(q):
    reply(q, [J("one", "python3 t.py", t=TEST), J("two", "python3 u.py", u="import os\nassert os.path.exists('two')\n")],
          work='open("calc.py","w").write("def add(a, b):\\n    return a + b\\n"); open("two","w").close() if os.path.exists("u.py") else None')
    plan(q, "x")
    q("run")
    q("keep", "1")
    q("keep", "2")
    assert "undo job 2 first" in q("undo", "1", ok=False)
    q("undo", "2")
    (q.repo / "calc.py").write_text("mine\n")
    q("undo", "1", ok=False)
    assert (q.repo / "calc.py").read_text() == "mine\n" and q.job(1)["state"] == "kept"


def test_review_uses_another_tool_changes_nothing_and_shows_problems(q):
    q("add", "fix add", "--check", CHECK)
    q("run")
    assert q.calls()[0]["tool"] == "codex"
    q.act('assert "REVIEW ONLY" in brief and "a + b" in brief\nprint(json.dumps({"type":"result","structured_output":{"problems":[{"serious":True,"where":"calc.py:2","problem":"breaks strings"}]}}))')
    commit = q.job()["commit"]
    out = q("review", "1")
    assert q.calls()[1]["tool"] == "claude" and "SERIOUS  calc.py:2: breaks strings" in out and q.job()["commit"] == commit
    assert "breaks strings" in q("list")
    q.act('print("looks fine to me")')
    assert "no usable review" in q("review", "1", ok=False)
    q.act(FIX + 'open("x","w").close()')
    q("retry", "1")
    q("run")
    assert "breaks strings" in q.calls()[-1]["brief"] and "breaks strings" not in q("list")


def test_review_problem_free_is_not_called_proof(q):
    q("add", "fix add", "--check", CHECK)
    q("run")
    q.act('print(json.dumps({"type":"result","structured_output":{"problems":[]}}))')
    assert "found no problems" in q("review", "1")


def test_doctor_finds_project_risks_without_changing_anything(q, tmp_path):
    (q.repo / ".env").write_text("SECRET=hunter2\n")
    q.git("add", "-f", ".env")
    q.git("commit", "-qm", "oops")
    (q.repo / "calc.py").write_text("x\n")
    before = q.git("status", "--porcelain")
    out = q("doctor", ok=False)
    assert "FIX   private files are saved in Git: .env" in out and "hunter2" not in out
    assert "LOOK  1 file has edits" in out and "LOOK  no online backup" in out
    assert q.git("status", "--porcelain") == before and not launched(q)
    empty = tmp_path / "empty"
    empty.mkdir()
    assert "not a Git project" in q("doctor", ok=False, cwd=empty)


def test_doctor_is_happy_with_a_backed_up_project(q, tmp_path):
    subprocess.run(["git", "init", "-q", "--bare", str(tmp_path / "remote")], check=True)
    q.git("remote", "add", "origin", str(tmp_path / "remote"))
    q.git("push", "-q", "-u", "origin", "main")
    out = q("doctor")
    assert "FIX" not in out and "ok    your last commit is backed up" in out and "Ready" in out


def launched(q):
    return q.calls()


def rounds(q, *plans, work=FIX):
    """Claude plans. Each planning call gets the next plan; a question is a string."""
    rows = [json.dumps({"type": "result", "structured_output": {"question": p if isinstance(p, str) else "", "jobs": [] if isinstance(p, str) else p}}) for p in plans]
    q.left(5)
    q.act('if "PLAN ONLY" in brief:\n    n = sum("PLAN ONLY" in json.loads(x)["brief"] for x in open(home + "/calls"))\n    print(%r[n - 1])\nelse:\n    %s' % (rows, work.replace("\n", "\n    ")))


GROW = 's = open("calc.py").read()\nopen("calc.py","w").write(s.replace("a - b", "a + b") if "fix add" in brief else s + "def sub(a, b):\\n    return a - b\\n")'
ADD, SUB = J("fix add", "python3 t_add.py", t_add=TEST), J("add sub", "python3 t_sub.py", t_sub="import calc\nassert calc.sub(3, 1) == 2\n")


def test_do_keeps_planning_until_nothing_is_left_and_branch_waits_for_keep(q):
    head = q.git("rev-parse", "HEAD")
    rounds(q, [ADD], [SUB], [], work=GROW)
    out = q("do", "fix the whole calculator")
    assert [q.job(n)["state"] for n in (1, 2)] == ["done", "done"] and q.job(2)["base"] == q.job(1)["commit"]
    assert q.git("rev-parse", "HEAD") == head and "mark3 keep 1 && mark3 keep 2" in out
    plans = [c["brief"] for c in q.calls() if "PLAN ONLY" in c["brief"]]
    assert len(plans) == 3 and "DONE: fix add" in plans[1] and "DONE: add sub" in plans[2]
    q("keep", "1")
    q("keep", "2")
    assert "def sub" in (q.repo / "calc.py").read_text()


def test_do_goes_on_with_other_parts_when_one_is_stuck_and_says_unfinished(q):
    bad = J("fix mul", "python3 t_mul.py", t_mul="import calc\nassert calc.mul(2, 3) == 6\n")
    rounds(q, [bad, SUB], [SUB], [], work=GROW.replace('"fix add" in brief', '"fix mul" in brief'))
    out = q("do", "fix it all", ok=False)
    assert [q.job(n)["state"] for n in (1, 2, 3)] == ["needs you", "dropped", "done"] and "NOT FINISHED" in out and "fix mul" in out
    assert "STUCK: fix mul" in [c["brief"] for c in q.calls() if "PLAN ONLY" in c["brief"]][1]


def test_do_repairs_a_bad_check_once_then_stops(q):
    good = J("fix add", "python3 t_add.py", t_add=TEST)
    rounds(q, [J("fix add", "true")], [good], [])
    q("do", "fix add please")
    assert q.job(1)["state"] == "done" and "already passes" in [c["brief"] for c in q.calls()][1]


def test_do_stops_on_repeated_bad_check_and_on_a_question(q):
    rounds(q, [J("x", "true")], [J("x", "true")], "Which calculator?")
    assert "already passes" in q("do", "a goal", ok=False)
    assert "Which calculator?" in q("do", "a goal", ok=False) and not (q.home / ".mark3/jobs/1").exists()


def test_do_refuses_unsaved_work_before_any_model(q):
    (q.repo / "new.py").write_text("x = 1\n")
    out = q("do", "fix add", ok=False)
    assert "new.py" in out and q.calls() == []
    rounds(q, [ADD], [])
    q("do", "--anyway", "fix add")
    assert q.job(1)["state"] == "done"


def test_do_again_continues_instead_of_starting_over(q):
    rounds(q, [ADD], "Need an answer", [SUB], [], work=GROW)
    assert "Need an answer" in q("do", "the goal", ok=False)
    q("do", "the goal")
    assert q.job(2)["base"] == q.job(1)["commit"] and "DONE: fix add" in q.calls()[3]["brief"]


def test_do_stopped_midway_does_not_plan_more(q):
    rounds(q, [ADD], [], work="open(home + '/busy', 'w').close()\ntime.sleep(30)")
    p = subprocess.Popen([sys.executable, str(MARK3), "do", "the goal"], cwd=q.repo, env=q.env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    q.until(lambda: (q.home / "busy").exists())
    q("stop")
    out = p.communicate(timeout=20)[0]
    assert p.returncode == 1 and "same command" in out and q.job(1)["state"] == "waiting" and len(q.calls()) == 2
