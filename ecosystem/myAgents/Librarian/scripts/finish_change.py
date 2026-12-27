#!/usr/bin/env python3
"""Finish one change: bundle it, prove the bundle, run checks, keep a receipt.

Run from the candidate root on a clean commit. Exit 0 only if the source
checkpoint verifies, every requested check passes and the disposable install
smoke ran. A missing wheelhouse is BLOCKED (exit 3), never a pass. No model
chooses files or writes the receipt. --release --out DIR instead builds the
Runtime and Review Kit ZIPs (see release_kit.py).
"""
import argparse
import datetime
import hashlib
import json
import os
from pathlib import Path
import platform
import subprocess
import sys
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parents[1]


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def git(*args):
    return subprocess.run(["git", "-C", ROOT, "-c", "core.fsmonitor=false", *args],
                          check=True, capture_output=True, text=True).stdout.strip()


def run(name, argv, attempt, cwd, env=None, timeout=1800):
    start = datetime.datetime.now(datetime.timezone.utc)
    try:
        done = subprocess.run(argv, cwd=cwd, env=env, stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT, timeout=timeout)
        code, output = done.returncode, done.stdout
    except (OSError, subprocess.TimeoutExpired) as exc:
        code, output = -1, str(exc).encode()
    log = attempt / f"{name}.log"
    log.write_bytes(output)
    end = datetime.datetime.now(datetime.timezone.utc)
    return {"name": name, "argv": [str(a) for a in argv], "exit": code,
            "started": start.isoformat(), "seconds": (end - start).total_seconds(),
            "log": log.name, "log_sha256": sha(log), "passed": code == 0}


def _expected_version():
    import re
    text = (ROOT / "librarian" / "__init__.py").read_text(encoding="utf-8")
    match = re.search(r'^__version__\s*=\s*["\']([^"\']+)["\']', text, re.MULTILINE)
    if not match:
        raise RuntimeError("Cannot determine librarian.__version__")
    return match.group(1)


def smoke(bundle, wheelhouse, attempt, scratch):
    """Install the bundled bytes offline in a fresh path with spaces."""
    home = scratch / "private home"
    home.mkdir(mode=0o700)
    with zipfile.ZipFile(bundle) as archive:
        archive.extractall(scratch / "fresh kit")
        launcher_mode = archive.getinfo("nexus-librarian/librarian.sh").external_attr >> 16
    kit = scratch / "fresh kit/nexus-librarian"
    (kit / "librarian.sh").chmod(launcher_mode & 0o777)
    env = {"PATH": os.environ["PATH"], "HOME": str(home), "TMPDIR": str(scratch),
           "LIBRARIAN_HOME": str(scratch / "state"), "PIP_NO_INDEX": "1",
           "PIP_DISABLE_PIP_VERSION_CHECK": "1", "PYTHONDONTWRITEBYTECODE": "1"}
    expected_version = _expected_version()
    steps = [("install", [sys.executable, "scripts/deploy.py", "--wheelhouse", wheelhouse]),
             ("origin", [kit / ".venv/bin/python", "-I", "-c",
                         "import librarian,pathlib,sys; "
                         "venv=pathlib.Path(sys.argv[1]).resolve(); "
                         "mod=pathlib.Path(librarian.__file__).resolve(); "
                         "sys.exit(0 if mod.is_relative_to(venv) and 'site-packages' in mod.parts else f'bad origin {mod}')",
                         str(kit / ".venv")]),
             ("version", [kit / ".venv/bin/python", "-I", "-c",
                          "import librarian,sys; "
                          "sys.exit(0 if librarian.__version__ == sys.argv[1] else f'bad version {librarian.__version__}')",
                          expected_version]),
             ("preflight", [sys.executable, "scripts/trial_preflight.py"])]
    results = []
    for name, argv in steps:
        run_cwd = scratch if name in ("origin", "version") else kit
        results.append(run(name, argv, attempt, run_cwd, env))
        if not results[-1]["passed"]:
            break
    if all(r["passed"] for r in results):
        # Functional installed CLI checks from outside the checkout
        proj = scratch / "smoke proj"
        proj.mkdir(exist_ok=True)
        (proj / "note.md").write_text("# Smoke note\nhello offline nexus\n", encoding="utf-8")
        ws = "smoke"
        cli = [kit / ".venv/bin/python", "-I", "-m", "librarian"]
        func_steps = [
            ("doctor", [*cli, "doctor"]),
            ("init", [*cli, "init", str(proj), "--name", ws]),
            ("scan", [*cli, "scan", "--workspace", ws, "--wait"]),
            ("search", [kit / ".venv/bin/python", "-I", "-c",
                        "import json,subprocess,sys; "
                        "get=lambda q:json.loads(subprocess.check_output([sys.executable,'-I','-m',"
                        "'librarian','search','--workspace','smoke',q,'--json']))['data']['hits']; "
                        "sys.exit(0 if [h['path'] for h in get('offline')]==['note.md'] "
                        "and get('unfindablezzzz')==[] else 1)"]),
            ("project", [*cli, "project-root", ".", "smoke", "--workspace", ws]),
            ("denied-access", [kit / ".venv/bin/python", "-I", "-c",
                               "import subprocess,sys,json; "
                               "r=subprocess.run([sys.executable,'-I','-m','librarian','layout','--workspace',"
                               "'smoke','--project','smoke','--dry-run','--json'],capture_output=True); "
                               "sys.exit(0 if r.returncode==3 and json.loads(r.stdout)['error']['code']=='DENIED' else 1)"]),
            ("grant", [*cli, "grant-project", "smoke", "default", "--workspace", ws]),
            ("layout", [kit / ".venv/bin/python", "-I", "-c",
                        "import subprocess,sys,json,pathlib; "
                        "r=subprocess.check_output([sys.executable,'-I','-m','librarian','layout','--workspace',"
                        "'smoke','--project','smoke','--dry-run','--json']); "
                        "rows=json.loads(pathlib.Path(json.loads(r)['data']['rows_path']).read_text()); "
                        "sys.exit(0 if [v['old'] for v in rows]==['note.md'] else 1)"]),
        ]
        for name, argv in func_steps:
            results.append(run(name, argv, attempt, scratch, env))
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, help="default is change-bundles beside the checkout")
    parser.add_argument("--wheelhouse", type=Path,
                        default=os.environ.get("NEXUS_WHEELHOUSE"))
    parser.add_argument("--check", action="append", default=[], metavar="MODULE",
                        help="focused unittest module, for example tests.test_v031_grants")
    parser.add_argument("--python", default=sys.executable, help="interpreter for --check")
    parser.add_argument("--release", action="store_true", help="build release ZIPs into --out")
    args = parser.parse_args()
    os.umask(0o077)
    if args.release:
        if not args.out or args.check:
            parser.error("--release needs --out and takes no --check")
        sys.path.insert(0, str(ROOT / "scripts"))
        import release_kit
        try:
            return release_kit.release(ROOT, args.out.resolve(), args.wheelhouse)
        except (ValueError, OSError, KeyError, subprocess.CalledProcessError) as exc:
            sys.exit(f"Release failed. {exc}")
    out = (args.out or ROOT.parent / "change-bundles").resolve()
    tool = [sys.executable, "-IB", ROOT / "scripts/bundle_change.py", "--repo", ROOT, "--out", out]
    built = subprocess.run(tool, capture_output=True, text=True)
    checked = subprocess.run([*tool, "--check"], capture_output=True, text=True)
    if built.returncode or checked.returncode:
        sys.exit(built.stderr + checked.stderr or "Checkpoint failed.")
    checkpoint = json.loads(checked.stdout)
    commit = checkpoint["commit"]
    parent = out / "attempts" / commit
    parent.mkdir(parents=True, exist_ok=True)
    number = 1
    while (parent / f"{number:03}").exists():
        number += 1
    attempt = parent / f"{number:03}"
    attempt.mkdir()

    checks, blocked = [], []
    for module in args.check:
        # Source-imported focused run: diagnostic only, not installed evidence.
        env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
        result = run(module, [args.python, "-m", "unittest", module], attempt, ROOT, env)
        checks.append(dict(result, origin="source (diagnostic)"))
    if args.wheelhouse and Path(args.wheelhouse).is_dir():
        with tempfile.TemporaryDirectory(prefix="nexus smoke ") as temp:
            checks += smoke(checkpoint["bundle"], Path(args.wheelhouse).resolve(),
                            attempt, Path(temp).resolve())
    else:
        blocked.append("install smoke: no wheelhouse (set NEXUS_WHEELHOUSE or --wheelhouse)")

    sys.path.insert(0, str(ROOT / "scripts"))
    import release_kit
    failed = [c["name"] for c in checks if not c["passed"]]
    status = release_kit.status_of(checks, blocked)
    changed = git("show", "--format=", "--name-status", "--first-parent", commit).splitlines()
    restore_recipe = (
        f"shasum -a 256 -c '{checkpoint['bundle']}.sha256' && "
        f"mkdir -p restore-{commit[:12]} && "
        f"python3.12 -m zipfile -e '{checkpoint['bundle']}' restore-{commit[:12]}"
    )
    expected_version = _expected_version()
    receipt = {"commit": commit, "parents": git("show", "-s", "--format=%P", commit).split(),
               "bundle": checkpoint["bundle"], "bundle_sha256": checkpoint["sha256"],
               "tracked": checkpoint["tracked"], "changed": changed, "checks": checks,
               "blocked": blocked, "failed": failed, "status": status,
               "mandatory_profile": f"v{expected_version}-m0",
               "restore_recipe": restore_recipe,
               "python": platform.python_version(), "platform": platform.platform(),
               "release_approved": False}
    (attempt / "receipt.json").write_text(json.dumps(receipt, indent=2) + "\n")
    print(json.dumps({"status": status, "receipt": str(attempt / "receipt.json"),
                      "bundle": checkpoint["bundle"], "sha256": checkpoint["sha256"],
                      "commit": commit, "passed": sum(c["passed"] for c in checks),
                      "failed": failed, "blocked": blocked}))
    return {"PASS": 0, "FAIL": 1, "BLOCKED": 3}[status]


if __name__ == "__main__":
    raise SystemExit(main())
