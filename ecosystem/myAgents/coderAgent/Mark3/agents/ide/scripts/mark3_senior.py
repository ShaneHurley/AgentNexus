"""The Senior Design checkout and its existing host-side test commands."""
import argparse
import os
from pathlib import Path
import shlex
import subprocess
import sys


DEFAULT_PROJECT = Path(__file__).resolve().parents[6] / "projects/seniordesign"
BENCH_PYTHON = os.environ.get("BENCH_PYTHON") or next(
    (str(p) for p in sorted(Path.home().glob(".espressif/python_env/idf5.5_py3.*_env/bin/python"), reverse=True)
     if os.access(p, os.X_OK)), "python3")
TESTS = {
    "engine": ("Dispenser engine (C++ unit test)", ["npm", "test"]),
    "e2e": ("Backend + simulator end to end", ["npm", "run", "test:e2e"]),
    "dose": ("Open/close, loading, homing and caregiver alert", ["npm", "run", "test:dose"]),
    "system": ("Whole system: website, backend, missed-dose alert, dispenser", ["npm", "run", "test:system"]),
    "bench": ("Bench server tests (fixtures)",
              [BENCH_PYTHON, "-m", "unittest", "discover", "-s", "bench/tests"]),
    "wheelfw": ("Wheel diagnostic firmware build", ["python3", "docs/board-bring-up/build-wheel-diagnostic.py",
                "--enable-jog", "--enable-solenoid", "/tmp/mark3-wheel-check.bin"]),
    "ui": ("Display UI test (desktop build)", ["npm", "run", "test:ui"]),
    "link": ("Link protocol test (desktop build)", ["npm", "run", "test:link"]),
    "storage": ("Storage / outbox test (desktop build)", ["npm", "run", "test:storage"]),
}


def project_path():
    return Path(os.environ.get("MARK3_SENIOR") or DEFAULT_PROJECT).expanduser().resolve()


def project():
    path = project_path()
    if not all((path / name).is_file() for name in ("package.json", "backend/server.js")):
        raise ValueError(f"Senior Design checkout not found at {path}. Set MARK3_SENIOR to its root.")
    return path


def test(argv):
    parser = argparse.ArgumentParser(prog="mark3 senior test", description=__doc__)
    parser.add_argument("suite", nargs="?", choices=TESTS, default="engine")
    parser.add_argument("--list", action="store_true", help="list the available suites")
    parser.add_argument("--dry-run", action="store_true", help="print the command")
    args = parser.parse_args(argv)
    if args.list:
        for name, (label, command) in TESTS.items():
            print(f"{name:8} {label} ({shlex.join(command)})")
        return 0
    command = TESTS[args.suite][1]
    print(f"cd {shlex.quote(os.getcwd())} && {shlex.join(command)}", flush=True)
    if args.dry_run:
        return 0
    try:
        return subprocess.run(command).returncode
    except FileNotFoundError as error:
        print(f"mark3: {error}", file=sys.stderr)
        return 127
