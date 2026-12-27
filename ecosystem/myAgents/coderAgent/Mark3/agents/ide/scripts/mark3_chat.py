"""mark3 chat: a talk-to-it terminal for Mark 3.

Plain English goes to a read-only model that knows the Mark 3 commands and this folder.
When it suggests a command (a line starting "RUN: mark3 ..."), you are asked before it runs.
Mark 3 commands (status, list, plan "...", diff 3, keep 3, bench, ...) run directly.
"!cmd" runs a shell command. "/help" lists everything.

The logic lives in Session (no printing), so a GUI can drive the same object later.
"""
import json, os, readline, shlex, subprocess, sys, threading, time, uuid
from pathlib import Path

HOME = Path.home() / ".mark3"
HISTORY = HOME / "chat_history"
WORDS = {"status", "list", "do", "plan", "add", "run", "stop", "diff", "keep", "drop", "retry", "undo", "review",
         "doctor", "log", "clean", "answer", "bench", "up", "continue"}
MODELS = {"haiku": "haiku", "sonnet": "sonnet", "opus": "opus"}
GUIDE = """You are the Mark 3 assistant, talking to Shane in a terminal inside the folder {folder}.
Mark 3 is his own job queue for coding agents. Be brief and plain: short sentences, no long lists.
You can read files here (Read, Grep, Glob) but you cannot edit or run anything.
To get work done, suggest exactly one command on its own line, starting with "RUN: ", for example
RUN: mark3 plan "add a timeout to the TMC read, and a test that fails without it"
Commands: mark3 status | list | doctor | log | do "goal of any size" | plan "goal and how you'd know it works" | add "task" --check "cmd" |
run | stop | diff N | review N | keep N | undo N | drop N | retry N | bench [--sim] | up.
For a goal with several parts, suggest do. Otherwise prefer plan over add. Never suggest keep before the user has seen diff and review.
Current state:
{state}"""

C = {"dim": "\033[2m", "b": "\033[1m", "g": "\033[32m", "y": "\033[33m", "c": "\033[36m", "r": "\033[31m", "x": "\033[0m"}
if not sys.stdout.isatty() or os.environ.get("NO_COLOR"):
    C = {k: "" for k in C}


class Session:
    """One conversation. Returns plain data so a GUI can reuse it."""

    def __init__(self, launcher, folder=None, senior=False):
        self.m, self.folder = launcher, Path(folder or os.getcwd())
        self.senior = senior
        self.id, self.turns, self.model, self.tokens = str(uuid.uuid4()), 0, "sonnet", 0
        self.mark3 = str(Path(launcher.__file__).resolve())

    def state(self):
        out = subprocess.run([sys.executable, self.mark3, "list"], cwd=self.folder, capture_output=True,
                             text=True, timeout=30)
        branch = subprocess.run(["git", "branch", "--show-current"], cwd=self.folder, capture_output=True, text=True)
        return "git branch: %s\nqueue:\n%s" % (branch.stdout.strip() or "not a git project",
                                               (out.stdout + out.stderr).strip()[-1500:] or "empty")

    def say(self, text):
        """Send one message. Returns {reply, runs, tokens, seconds} or {error}."""
        binary = self.m.executable("claude")
        if not binary:
            return {"error": "claude is not installed or not logged in"}
        argv = [binary, "-p", "--restricted", "--strict-mcp-config", "--disable-slash-commands",
                "--permission-prompts", "none", "--tools", "Read,Grep,Glob", "--output-format", "json",
                "--model", MODELS[self.model]]
        if self.turns:
            argv += ["--resume", self.id]
        else:
            argv += ["--session-id", self.id, "--append-system-prompt",
                     GUIDE.format(folder=self.folder, state=self.state())]
        start = time.time()
        try:
            p = subprocess.run(argv, input=text, cwd=self.folder, env=self.m.clean_env(), capture_output=True,
                               text=True, timeout=600)
        except subprocess.TimeoutExpired:
            return {"error": "no answer after 10 minutes"}
        try:
            data = json.loads(p.stdout.strip().splitlines()[-1])
        except (ValueError, IndexError):
            return {"error": (p.stderr or p.stdout or "no output").strip()[-600:]}
        if data.get("is_error"):
            return {"error": str(data.get("result") or data)[-600:]}
        self.turns += 1
        u = data.get("usage") or {}
        used = sum(int(u.get(k) or 0) for k in ("input_tokens", "output_tokens", "cache_creation_input_tokens",
                                                "cache_read_input_tokens"))
        self.tokens += used
        reply = data.get("result") or ""
        runs = [line.strip()[5:].strip() for line in reply.splitlines() if line.strip().startswith("RUN: ")]
        return {"reply": reply, "runs": runs, "tokens": used, "seconds": round(time.time() - start, 1)}

    def command(self, line):
        """Run a mark3 command line (without the leading 'mark3'). Streams to this terminal."""
        words = shlex.split(line)
        if words and words[0] == "mark3":
            words = words[1:]
        if self.senior and words[:1] != ["senior"]:
            words = ["senior", *words]
        return subprocess.run([sys.executable, self.mark3, *words], cwd=self.folder).returncode


def spinner(stop, label):
    frames = "⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏"
    i = 0
    while not stop.is_set():
        sys.stdout.write("\r%s%s %s%s" % (C["dim"], frames[i % len(frames)], label, C["x"]))
        sys.stdout.flush()
        i += 1
        stop.wait(0.1)
    sys.stdout.write("\r" + " " * (len(label) + 4) + "\r")


HELP = """%(b)sTalk normally%(x)s and Mark 3 answers. It can read this folder but never changes it.
When it suggests a command you'll be asked %(c)sRun it? [y/N]%(x)s first.

%(b)sDirect commands%(x)s (no model, no tokens):
  status  list  doctor  log  do "big goal"  plan "goal"  run  stop  diff N  review N  keep N  undo N  bench  up
%(b)sOther%(x)s
  !cmd          run a shell command here         /model haiku|sonnet|opus   cheaper or smarter chat
  /new          start a fresh conversation       /tokens   tokens used this session
  /help         this list                        /quit     leave (Ctrl-D works too)"""


def main(launcher, senior=False):
    HOME.mkdir(parents=True, exist_ok=True)
    try:
        readline.read_history_file(HISTORY)
    except OSError:
        pass
    s = Session(launcher, senior=senior)
    print("%sMark 3%s  ·  %s  ·  chat model %s" % (C["b"], C["x"], s.folder, s.model))
    print("%sType a question or a goal. /help for commands. Ctrl-D to leave.%s" % (C["dim"], C["x"]))
    s.command("list")
    while True:
        try:
            line = input("\n%smark3 ›%s " % (C["c"], C["x"])).strip()
        except (EOFError, KeyboardInterrupt):
            print()
            break
        if not line:
            continue
        first = line.split()[0].lower()
        if first in ("/quit", "/exit", "quit", "exit"):
            break
        if first in ("/help", "help", "?"):
            print(HELP % C)
            if senior:
                print('Senior Design: test --list, test <suite>, bench (simulated), bench --live')
        elif first == "/new":
            s = Session(launcher, senior=senior)
            print("Fresh conversation.")
        elif first == "/tokens":
            print("%d tokens over %d messages (as reported by Claude)." % (s.tokens, s.turns))
        elif first == "/model":
            name = line.split()[1].lower() if len(line.split()) > 1 else ""
            if name in MODELS:
                s.model = name
                print("Chat model: %s" % name)
            else:
                print("Use /model haiku, sonnet or opus.")
        elif line.startswith("!"):
            subprocess.run(line[1:], shell=True, cwd=s.folder)
        elif first in WORDS or first == "mark3" or (senior and first == "test"):
            try:
                s.command(line)
            except ValueError as e:
                print("%s%s%s" % (C["r"], e, C["x"]))
        else:
            stop = threading.Event()
            t = threading.Thread(target=spinner, args=(stop, "thinking (%s)" % s.model), daemon=True)
            t.start()
            try:
                r = s.say(line)
            finally:
                stop.set()
                t.join()
            if "error" in r:
                print("%s%s%s" % (C["r"], r["error"], C["x"]))
                continue
            print(r["reply"])
            print("%s%s tokens · %ss%s" % (C["dim"], format(r["tokens"], ","), r["seconds"], C["x"]))
            for cmd in r["runs"]:
                try:
                    ok = input("%sRun it?%s %s%s%s [y/N] " % (C["y"], C["x"], C["b"], cmd, C["x"])).strip().lower()
                except (EOFError, KeyboardInterrupt):
                    print()
                    ok = ""
                if ok in ("y", "yes"):
                    s.command(cmd)
    try:
        readline.write_history_file(HISTORY)
    except OSError:
        pass
    return 0
