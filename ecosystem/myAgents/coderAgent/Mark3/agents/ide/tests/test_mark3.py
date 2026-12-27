"""mark3 launcher, exercised end to end against fake codex/claude/agy executables."""
import json
import os
from pathlib import Path
import pty
import subprocess
import sys

import pytest

MARK3 = Path(__file__).resolve().parents[1] / "scripts" / "mark3"
TASK = """fix "the" export's $HOME path; rm -rf / `echo hi`"""

FAKE = r'''#!{python}
import json, os, sys
name, args = os.path.basename(sys.argv[0]), sys.argv[1:]
with open(os.environ["FAKE_LOG"], "a") as f:
    keys = sorted(k for k in os.environ if k.endswith(("_API_KEY", "_AUTH_TOKEN", "_BASE_URL")))
    f.write(json.dumps({"tool": name, "argv": args, "cwd": os.getcwd(), "keys": keys}) + "\n")
if name == "codex" and args[:1] == ["app-server"]:
    quota = os.environ.get("FAKE_CODEX")
    if os.path.exists(os.environ.get("FAKE_AFTER", "")):
        quota = os.environ["FAKE_CODEX_AFTER"]
    if not quota:
        sys.exit(1)
    for line in sys.stdin:
        m = json.loads(line)
        if "id" not in m:
            continue
        r = {"account/read": {"account": {"type": "chatgpt", "email": os.environ.get("FAKE_EMAIL2", "27sxyz@gmail.com") if os.path.exists(os.environ.get("FAKE_AFTER", "")) else "27sxyz@gmail.com"}},
             "account/rateLimits/read": json.loads(quota)}.get(m["method"], {})
        print(json.dumps({"id": m["id"], "result": r}), flush=True)
    sys.exit(0)
if name == "agy" and args[:1] == ["usage"]:
    if not os.environ.get("FAKE_AGY"):
        sys.exit(1)
    print(os.environ["FAKE_AGY"])
    sys.exit(0)
if name == "claude" and args[:2] == ["auth", "status"]:
    print(json.dumps({"loggedIn": True, "email": "27sxyz@gmail.com"}))
    sys.exit(0)
print("FAKE-SESSION", name)
if os.environ.get("FAKE_AFTER"):
    open(os.environ["FAKE_AFTER"], "w").close()
'''


def codex_q(five_hour, weekly):
    return json.dumps({"rateLimits": {
        "primary": {"usedPercent": 100 - five_hour, "windowDurationMins": 300},
        "secondary": {"usedPercent": 100 - weekly, "windowDurationMins": 10080}}})


def agy_q(**windows):
    buckets = [{"window": {"five_hour": "5h"}.get(k, k), "remaining_fraction": v / 100} for k, v in windows.items()]
    groups = [{"name": "Other Models", "buckets": [{"window": "5h", "remaining_fraction": 0.99}]},
              {"name": "Gemini Models", "buckets": buckets}]
    return json.dumps({"command": {"name": "usage", "data": {"groups": groups}}})


@pytest.fixture
def env(tmp_path):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    for name in ("codex", "claude", "agy"):
        path = bin_dir / name
        path.write_text(FAKE.replace("{python}", sys.executable))
        path.chmod(0o755)
    project = tmp_path / "project"
    project.mkdir()
    (tmp_path / "home").mkdir()
    values = {"PATH": f"{bin_dir}:/usr/bin:/bin", "HOME": str(tmp_path / "home"),
              "FAKE_LOG": str(tmp_path / "log.jsonl"), "OPENAI_API_KEY": "sk-x",
              "ANTHROPIC_API_KEY": "sk-y", "GEMINI_API_KEY": "g", "GOOGLE_API_KEY": "g2",
              "FAKE_CODEX": codex_q(60, 60), "FAKE_AGY": agy_q(five_hour=60, weekly=60)}
    return {"vars": values, "project": project, "log": tmp_path / "log.jsonl"}


def run(env, *args, **extra):
    return subprocess.run([sys.executable, str(MARK3), *args], cwd=env["project"], text=True,
                          capture_output=True, env={**env["vars"], **extra}, timeout=60)


def run_tty(env, *args, answer="\n", **extra):
    pid, fd = pty.fork()
    if pid == 0:
        os.chdir(env["project"])
        os.execve(sys.executable, [sys.executable, str(MARK3), *args], {**env["vars"], **extra})
    os.write(fd, answer.encode())                            # answers "Did you keep the result?"
    out = b""
    while True:
        try:
            data = os.read(fd, 65536)
        except OSError:
            break
        if not data:
            break
        out += data
    _, status = os.waitpid(pid, 0)
    return os.waitstatus_to_exitcode(status), out.decode(errors="replace")


def calls(env):
    lines = env["log"].read_text().splitlines() if env["log"].exists() else []
    return [json.loads(line) for line in lines]


def launches(env):
    reads = (["app-server"], ["usage"], ["auth"])
    return [c for c in calls(env) if c["argv"][:1] not in reads]


def picked(out):
    return out.split("mark3: ", 1)[1].split()[0]


@pytest.fixture
def senior(env):
    project = env["project"].parent / "Senior Design"
    for name in ("package.json", "backend/server.js", "bench/run.sh"):
        path = project / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.touch()
    env["vars"]["MARK3_SENIOR"] = str(project)
    return project


def test_senior_launches_a_task_in_its_project(env, senior):
    code, output = run_tty(env, "senior", "--codex", TASK)
    assert code == 0, output
    [call] = launches(env)
    assert call["cwd"] == str(senior.resolve())
    assert call["argv"][-1].endswith(f"Task: {TASK}")


def test_senior_test_lists_and_runs_native_command(env, senior):
    listed = run(env, "senior", "test", "--list")
    assert listed.returncode == 0, listed.stderr
    assert "engine" in listed.stdout and "npm test" in listed.stdout
    npm = Path(env["vars"]["PATH"].split(os.pathsep)[0]) / "npm"
    npm.write_text('#!/bin/sh\nprintf "%s:%s\\n" "$PWD" "$1"\nexit 7\n')
    npm.chmod(0o755)
    checked = run(env, "senior", "test", "engine")
    assert checked.returncode == 7, checked.stderr
    assert f"{senior.resolve()}:test" in checked.stdout
    assert not calls(env)


def test_senior_missing_project_stops_without_using_a_model(env, senior):
    result = run(env, "senior", "--codex", "fix this", MARK3_SENIOR=str(senior / "missing"))
    assert result.returncode == 2
    assert "MARK3_SENIOR" in result.stderr
    assert not calls(env)


def test_senior_chat_keeps_bench_simulated(env, senior):
    result = subprocess.run([sys.executable, str(MARK3), "senior"], cwd=env["project"], text=True,
                            input="/new\nbench --dry-run\n/quit\n", capture_output=True,
                            env=env["vars"], timeout=10)
    assert result.returncode == 0, result.stderr
    assert f"Senior Design (sim) — {senior.resolve()}" in result.stdout
    assert "http://127.0.0.1:8880" in result.stdout
    assert not calls(env)


def test_status_shows_every_window_masked_account_and_unknowns(env):
    r = run(env, "status", FAKE_CODEX=codex_q(10, 7), FAKE_AGY=agy_q(weekly=93))
    assert r.returncode == 0, r.stderr
    lines = {line.split()[0]: line for line in r.stdout.splitlines() if line.strip()}
    assert "5-hour 10%" in lines["codex"] and "weekly 7%" in lines["codex"] and "low" in lines["codex"]
    assert "weekly 93%, 5-hour: unknown" in lines["antigravity"] and "unknown" in lines["antigravity"].split()[1]
    assert "93% left" not in r.stdout
    assert lines["claude"].split()[1] == "unknown"
    assert "27s***@gmail.com" in lines["codex"] and "27s***@gmail.com" in lines["claude"]
    assert "27sxyz" not in r.stdout
    assert not launches(env)


def test_status_unreadable_shows_unknown_never_a_number(env):
    r = run(env, "status", FAKE_CODEX="", FAKE_AGY="")
    lines = {line.split()[0]: line for line in r.stdout.splitlines() if line.strip()}
    for tool in ("codex", "antigravity"):
        assert lines[tool].split()[1] == "unknown" and "%" not in lines[tool]


def test_quota_is_read_fresh_every_run(env):
    run(env, "status")
    run(env, "status")
    assert sum(c["argv"][:1] == ["app-server"] for c in calls(env)) == 2
    assert sum(c["argv"][:1] == ["usage"] for c in calls(env)) == 2


@pytest.mark.parametrize("codex,agy,expected", [
    (codex_q(60, 60), agy_q(five_hour=60, weekly=60), "codex"),
    (codex_q(10, 60), agy_q(five_hour=60, weekly=60), "antigravity"),  # known-good beats unknown claude
    (codex_q(10, 60), agy_q(weekly=93), "claude"),                     # unknown group: Claude before Antigravity
    ("", agy_q(weekly=93), "codex"),                                   # unknown group: Codex first
    (codex_q(60, 19), "", "claude"),
])
def test_pick_order(env, codex, agy, expected):
    r = run(env, "--dry-run", "fix the export", FAKE_CODEX=codex, FAKE_AGY=agy)
    assert r.returncode == 0, r.stderr
    assert picked(r.stdout) == expected
    assert not launches(env)


@pytest.mark.parametrize("five_hour", [5, 0])
def test_antigravity_skipped_when_weekly_93_but_5_hour_low(env, five_hour):
    r = run(env, "--dry-run", "x", FAKE_CODEX=codex_q(10, 10),
            FAKE_AGY=agy_q(weekly=93, five_hour=five_hour))
    assert picked(r.stdout) == "claude"
    assert f"antigravity skipped (5-hour {five_hour}%" in r.stdout


def test_all_low_or_missing_refuses_without_a_force(env):
    (Path(env["vars"]["PATH"].split(":")[0]) / "claude").unlink()
    r = run(env, "--dry-run", "x", FAKE_CODEX=codex_q(10, 10), FAKE_AGY=agy_q(five_hour=5, weekly=5))
    assert r.returncode != 0 and "--codex" in r.stderr


def test_force_overrides_quota_with_warning(env):
    r = run(env, "--agy", "--dry-run", "x", FAKE_AGY=agy_q(five_hour=1, weekly=1))
    assert picked(r.stdout) == "antigravity" and "forced" in r.stdout and "below 20%" in r.stdout


def test_dry_run_prints_command_and_starts_nothing(env):
    r = run(env, "--dry-run", TASK)
    assert "codex" in r.stdout and "workspace-write" in r.stdout and TASK in r.stdout
    assert not launches(env)


@pytest.mark.parametrize("flag,tool", [("--codex", "codex"), ("--claude", "claude"), ("--agy", "agy")])
def test_launch_passes_task_as_one_argument_without_keys_or_project_files(env, flag, tool):
    code, out = run_tty(env, flag, TASK)
    assert code == 0, out
    assert f"FAKE-SESSION {tool}" in out
    [launch] = launches(env)
    assert launch["tool"] == tool and launch["cwd"] == str(env["project"].resolve())
    prompt = launch["argv"][-1]
    assert prompt.endswith(TASK) and "# Mark 3" in prompt
    assert launch["keys"] == []
    if tool == "agy":
        assert '{"useG1Credits":false}' in launch["argv"]
    assert list(env["project"].iterdir()) == []


def test_any_session_strips_keys_from_quota_reads_too(env):
    run(env, "status")
    assert all(c["keys"] == [] for c in calls(env))


def test_never_signs_in_or_out(env):
    run(env, "status")
    run_tty(env, "x")
    run_tty(env, "--claude", "x")
    for c in calls(env):
        assert not {"login", "logout"} & set(c["argv"])


def test_interactive_only(env):
    r = run(env, "fix the export")
    assert r.returncode != 0 and "terminal" in r.stderr and not launches(env)


def test_continue_needs_handoff_and_accepts_force(env):
    r = run(env, "continue", "--dry-run")
    assert r.returncode != 0 and ".mark3/handoff.md" in r.stderr
    (env["project"] / ".mark3").mkdir()
    (env["project"] / ".mark3/handoff.md").write_text("Next step: rerun tests\n")
    code, out = run_tty(env, "continue", "--agy", FAKE_CODEX=codex_q(60, 60))
    assert code == 0, out
    [launch] = launches(env)
    assert launch["tool"] == "agy" and "Next step: rerun tests" in launch["argv"][-1]
    r = run(env, "continue", "--dry-run", FAKE_CODEX=codex_q(5, 60))
    assert picked(r.stdout) == "antigravity"


def entries(env):
    path = Path(env["vars"]["HOME"]) / ".mark3/log.jsonl"
    return [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []


def test_session_is_logged_with_quota_used_and_answer(env, tmp_path):
    code, out = run_tty(env, "fix the export", answer="y\n", FAKE_AFTER=str(tmp_path / "ran"), FAKE_CODEX_AFTER=codex_q(52, 59))
    assert code == 0, out
    [e] = entries(env)
    assert (e["tool"], e["task"], e["kept"], e["project"]) == ("codex", "fix the export", "y", "project")
    assert e["before"] == {"5-hour": 60.0, "weekly": 60.0} and e["after"] == {"5-hour": 52.0, "weekly": 59.0}
    assert "27sxyz" not in json.dumps(e)
    assert (Path(env["vars"]["HOME"]) / ".mark3/log.jsonl").stat().st_mode & 0o077 == 0
    shown = run(env, "log").stdout
    assert "5-hour 8%, weekly 1%" in shown and "kept 1 of 1 answered" in shown
    assert list(env["project"].iterdir()) == []


@pytest.mark.parametrize("after,email,expected", [
    (codex_q(90, 59), "27sxyz@gmail.com", "5-hour reset, weekly 1%"),
    (codex_q(52, 59), "other@gmail.com", "unknown (account changed)"),
    (codex_q(0, 59), "27sxyz@gmail.com", "ran out"),
    ("", "27sxyz@gmail.com", "unknown"),
])
def test_log_never_guesses_quota(env, tmp_path, after, email, expected):
    run_tty(env, "x", FAKE_AFTER=str(tmp_path / "ran"), FAKE_CODEX_AFTER=after, FAKE_EMAIL2=email)
    shown = run(env, "log").stdout
    assert expected in shown and ("account changed" in shown) == (email == "other@gmail.com")


def test_unknown_claude_quota_and_skipped_answer_stay_unknown(env):
    run_tty(env, "--claude", "x")
    [e] = entries(env)
    assert e["before"] == {} and e["kept"] == ""
    assert "unknown" in run(env, "log").stdout


def test_dry_run_and_status_log_nothing_and_empty_log_is_clear(env):
    run(env, "--dry-run", "x")
    run(env, "status")
    assert entries(env) == [] and "nothing logged yet" in run(env, "log").stdout


def test_bad_log_line_or_unwritable_log_never_breaks_a_session(env):
    log = Path(env["vars"]["HOME"]) / ".mark3/log.jsonl"
    log.parent.mkdir()
    log.write_text("broken\n")
    assert run(env, "log").returncode == 0
    log.unlink()
    log.mkdir()
    code, out = run_tty(env, "x")
    assert code == 0 and "could not save" in out
