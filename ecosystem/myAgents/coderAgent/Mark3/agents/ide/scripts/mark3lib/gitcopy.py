"""Fresh Git copies and helpers. Never touches the user's working tree."""
import os
from contextlib import contextmanager
import hashlib, shlex, subprocess, tempfile
from pathlib import Path


def git(repo, *args, check=True):
    p = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True)
    if check and p.returncode: raise RuntimeError(f"git {' '.join(args)}: {p.stderr.strip()[:300]}")
    return p.stdout.strip()


def copy_at(repo, commit, dest=None):
    dest = Path(dest or tempfile.mkdtemp(prefix="mark3-copy-"))
    subprocess.run(["git", "clone", "-q", "--no-checkout", str(repo), str(dest)], check=True, capture_output=True)
    git(dest, "checkout", "-q", "--detach", commit)
    return dest


def tree_sha256(root, folder):
    h = hashlib.sha256()
    base = Path(root) / folder
    for f in sorted(p for p in base.rglob("*") if p.is_file()):
        h.update(str(f.relative_to(base)).encode() + b"\0" + f.read_bytes() + b"\0")
    return h.hexdigest()


def classify(code, output, command, timed_out=False):
    """PASS / FAIL / BROKEN. BROKEN = the check could not run, which a retry never fixes."""
    argv = shlex.split(command) if command else []
    pytest = "pytest" in argv or "pytest" in command
    if timed_out or code in (126, 127): return "BROKEN"
    if code == 0: return "PASS"
    if pytest and code in (2, 3, 4, 5): return "BROKEN"
    if any(m in output for m in ("SyntaxError", "IndentationError", "No such file or directory", "can't open file", "command not found")):
        return "BROKEN"
    return "FAIL"


@contextmanager
def check_copy(repo, commit):
    with tempfile.TemporaryDirectory(prefix="mark3-check-") as scratch:
        yield copy_at(repo, commit, Path(scratch) / "repo")


def run_check(cwd, command, timeout=300):
    from mark3_queue import fence, end
    with tempfile.TemporaryDirectory() as tmp:
        env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "HOME": tmp,
               "TMPDIR": tmp, "PYTHONDONTWRITEBYTECODE": "1", "PYTHONNOUSERSITE": "1"}
        argv = fence(["/bin/sh", "-c", command], cwd, tmp)
        with tempfile.TemporaryFile() as output:
            p = subprocess.Popen(argv, cwd=cwd, env=env, stdin=subprocess.DEVNULL,
                                 stdout=output, stderr=subprocess.STDOUT, start_new_session=True)
            try:
                code = p.wait(timeout)
            except subprocess.TimeoutExpired:
                return "BROKEN", 124, f"timeout after {timeout}s"
            finally:
                end(p.pid)
                p.wait()
            output.seek(max(0, output.tell() - 64000))
            text = output.read().decode(errors="replace")
            if "sandbox-exec:" in text and code:
                return "BROKEN", code, text
            return classify(code, text, command), code, text
