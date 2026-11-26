"""Check inline Python source without evaluating the supplied program."""
from __future__ import annotations


def inline_source(argv):
    if argv[0] not in {"python", "python3", "py"}:
        return None
    args = iter(argv[1:])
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


def python_syntax_issue(argv, runner=None):
    source = inline_source(argv)
    if source is None:
        return None
    if source is False:
        return "missing source argument for -c"
    if runner is not None:
        # Isolated mode also prevents a project-local module from shadowing sys.
        probe = [argv[0], "-I", "-S", "-c",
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
