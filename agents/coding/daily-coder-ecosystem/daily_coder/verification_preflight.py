"""Check inline Python without evaluating the supplied program."""
from __future__ import annotations
import logging, re, shutil, subprocess
from pathlib import Path
_PY = re.compile(r"^python(\d+(\.\d+)*)?$|^py$")

def _resolve(argv):
    i = 1 if argv and Path(argv[0]).name == "env" else 0
    while 0 < i < len(argv) and (argv[i].startswith("-") or "=" in argv[i]): i += 1
    return (argv[i], argv[i + 1 :]) if i < len(argv) else ("", [])

def inline_source(argv):
    prog, rest = _resolve(argv)
    if not prog or not _PY.match(Path(prog).name): return None
    args = iter(rest)
    for arg in args:
        if arg == "-c":
            return next(args, False)
        if arg.startswith("-c"):
            return arg[2:]
        if arg in {"-W", "-X", "--check-hash-based-pycs"}:
            next(args, None)
        elif arg in {"-m", "-", "--"} or not arg.startswith("-"):
            break
    return None

def _shell_issue(prog, base, rest, runner):
    args, src, want = iter(rest), None, False
    for a in args:
        if a == "-o" or (a.startswith("-") and not a.startswith("--") and a.endswith("o")): next(args, None)
        elif a.startswith("-") and not a.startswith("--") and "c" in a: want = True
        elif not a.startswith("-"):
            src = a if want else None
            break
    if src is None: return "missing source argument for -c" if want else None
    exe = prog if runner is not None else shutil.which(base)
    if not exe:
        logging.getLogger(__name__).warning("shell %s unavailable on host: syntax not checked", base)
        return None
    try:
        res = (runner.run([exe, "-n", "-c", src], timeout=10) if runner is not None
               else subprocess.run([exe, "-n", "-c", src], capture_output=True, text=True, timeout=10))
    except subprocess.TimeoutExpired:
        return "shell syntax check timed out"
    rc = res.get("returncode") if runner is not None else res.returncode
    if rc == 127:
        logging.getLogger(__name__).warning("shell %s unavailable in worker: syntax not checked", base)
        return None
    err = (res.get("stderr") if runner is not None else res.stderr) or ""
    if rc != 0 or (runner is not None and (res.get("timeout") or res.get("cancelled"))):
        return "shell syntax check failed: " + (err or "syntax error")[-600:]

def python_syntax_issue(argv, runner=None):
    prog, rest = _resolve(argv)
    base = Path(prog).name if prog else ""
    if base in {"bash", "sh", "zsh"}: return _shell_issue(prog, base, rest, runner)
    source = inline_source(argv)
    if source is None:
        return None
    if source is False:
        return "missing source argument for -c"
    if runner is not None:
        # Isolated mode also prevents a project-local module from shadowing sys.
        probe = [prog, "-I", "-S", "-c",
                 "import sys; compile(sys.argv[1], '<verification>', 'exec')", source]
        result = runner.run(probe, timeout=20)
        if result.get("returncode") != 0 or result.get("timeout") or result.get("cancelled"):
            return "worker syntax check failed: " + (result.get("stderr") or "interpreter unavailable")[-600:]
        return None
    try:
        compile(source, "<verification>", "exec", dont_inherit=True)
    except (SyntaxError, ValueError) as exc:
        return f"invalid inline Python: {exc}"
    return None
