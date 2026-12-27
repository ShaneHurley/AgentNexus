"""Static and control-based preflight checks for simpleIDE."""
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess

BUILTINS = frozenset({
    "cd", "test", "[", "true", "false", "exit", "export", "set",
    "if", "for", "while", "until", "case", "[[", "!", ".", "source", "exec", "time", "command",
})
BROKEN_RE = re.compile(r"FileNotFoundError|No such file|SyntaxError|command not found", re.I)


def _check_parse(root, name, command):
    try:
        tokens = shlex.split(command)
    except ValueError as err:
        return f"BROKEN quoting: {err}"
    syn = subprocess.run(["/bin/sh", "-n", "-c", command], text=True, capture_output=True, timeout=10)
    if syn.returncode != 0:
        first = (syn.stderr or syn.stdout or "syntax error").splitlines()[0]
        return f"BROKEN shell syntax: {first}"
    idx = 0
    while idx < len(tokens) and (re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*=.*", tokens[idx]) or tokens[idx] == "env"):
        idx += 1
    if idx < len(tokens):
        prog = tokens[idx]
        if not prog.startswith(("(", "{")) and prog not in BUILTINS:
            cand = root / prog
            found = shutil.which(prog) or (Path(prog).is_file() and os.access(prog, os.X_OK))
            if not found and not (cand.is_file() and os.access(cand, os.X_OK)):
                return f"BROKEN not found: {prog}"
            if re.fullmatch(r"python(\d+(\.\d+)*)?", Path(prog).name, re.I):
                rest = tokens[idx + 1 :]
                head = rest[: rest.index("-m")] if "-m" in rest else rest
                if "-c" in head:
                    ci = head.index("-c")
                    if ci + 1 < len(head):
                        try:
                            compile(head[ci + 1], f"<check {name}>", "exec")
                        except SyntaxError as err:
                            return f"BROKEN python -c syntax error line {err.lineno}: {err.msg}"
    return None


def _dir_hashes(cdir, sha):
    if not cdir.is_dir():
        return {}
    return {
        str(p.relative_to(cdir)): sha(p.read_bytes())
        for p in sorted(cdir.rglob("*"))
        if p.is_file()
    }


def _run_control(command, cdir, art_path, root, timeout=300):
    env = dict(os.environ, SX_PROJECT_ROOT=str(root))
    try:
        res = subprocess.run(command, shell=True, cwd=cdir, env=env, capture_output=True, text=True, timeout=timeout)
        out = (res.stdout or "") + (res.stderr or "")
        art_path.write_text(out, encoding="utf-8")
        return res.returncode, out, None
    except subprocess.TimeoutExpired as err:
        out = (err.stdout or "") + (err.stderr or "")
        art_path.write_text(out, encoding="utf-8")
        return -1, out, "timeout"
    except OSError as err:
        art_path.write_text(str(err), encoding="utf-8")
        return -1, str(err), "missing" if isinstance(err, FileNotFoundError) else "infra"


def _classify_fail(command, cdir, code, out, exc_cls, expect):
    if exc_cls == "timeout":
        return "BROKEN-CONTROL", "timeout"
    if exc_cls or not cdir.is_dir() or code in (126, 127) or BROKEN_RE.search(out):
        cls = "missing" if (exc_cls == "missing" or "No such file" in out or "FileNotFoundError" in out) else "infra"
        return "BROKEN-CONTROL", cls
    if "pytest" in command and code in (2, 3, 4, 5):
        return "BROKEN-CONTROL", f"pytest-exit-{code}"
    if code == 0:
        return "NON-DISCRIMINATING", "exited 0"
    if expect and expect not in out:
        return "WRONG-REASON", f"missing expect {expect!r}"
    return None, None


def preflight_cmd(root, name, task, check_config, store_root, sha):
    cfg = check_config(root)
    if cfg is None:
        print("preflight: .simpleide/config.json not found")
        return 2
    checks = cfg["checks"]
    names = [name] if name else list(checks)
    if not names or any(n not in checks for n in names):
        print("preflight: unknown or empty check")
        return 2
    controls_cfg = cfg.get("controls", {})
    root_res = root.resolve()
    for n in names:
        cdef = controls_cfg.get(n, {})
        for kind_k in ("pass", "fail"):
            for entry in cdef.get(kind_k, []):
                if kind_k == "fail":
                    if not isinstance(entry, dict) or not isinstance(entry.get("dir"), str) or not entry["dir"]:
                        print("preflight: fail control needs dir and expect")
                        return 2
                    if not isinstance(entry.get("expect"), str) or not entry["expect"].strip():
                        print("preflight: fail control needs dir and expect")
                        return 2
                    d = entry["dir"]
                else:
                    d = entry.get("dir") if isinstance(entry, dict) else entry
                    if not isinstance(d, str) or not d:
                        print("preflight: control needs dir")
                        return 2
                if Path(d).is_absolute() or ".." in Path(d).parts:
                    print("preflight: control path escapes project")
                    return 2
                try:
                    (root / d).resolve().relative_to(root_res)
                except (ValueError, OSError):
                    print("preflight: control path escapes project")
                    return 2

    confirmed = cfg.get("confirmed") is True
    ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    art_dir = store_root(root) / ".simpleide/artifacts/preflight"
    art_dir.mkdir(parents=True, exist_ok=True)
    lines, report, failed = [], {}, False
    if not confirmed and any(n in controls_cfg for n in names):
        lines.append("controls skipped: configuration unconfirmed")
    for n in names:
        cmd = checks[n]
        err = _check_parse(root, n, cmd)
        entry = {"command": cmd, "controls": []}
        if err:
            failed = True
            entry["result"] = err
            lines.append(f"preflight {n}: {err}")
        else:
            ctrl_err = None
            if confirmed and n in controls_cfg:
                cdef = controls_cfg[n]
                for i, item in enumerate(cdef.get("pass", [])):
                    d = item["dir"] if isinstance(item, dict) else item
                    cdir = root / d
                    ap = art_dir / f"{ts}-{n}-pass-{i}.txt"
                    code, _, exc_cls = _run_control(cmd, cdir, ap, root)
                    rec = {"kind": "pass", "dir": d, "files": _dir_hashes(cdir, sha),
                           "exit_code": code, "artifact": str(ap)}
                    entry["controls"].append(rec)
                    if exc_cls or code != 0:
                        ctrl_err = f"CONTROL-FAIL pass {d}: {exc_cls or f'exit {code}'}"
                        break
                if not ctrl_err:
                    for i, item in enumerate(cdef.get("fail", [])):
                        d = item["dir"] if isinstance(item, dict) else item
                        expect = item.get("expect") if isinstance(item, dict) else None
                        cdir = root / d
                        ap = art_dir / f"{ts}-{n}-fail-{i}.txt"
                        code, out, exc_cls = _run_control(cmd, cdir, ap, root)
                        rec = {"kind": "fail", "dir": d, "files": _dir_hashes(cdir, sha),
                               "exit_code": code, "artifact": str(ap)}
                        entry["controls"].append(rec)
                        kind, detail = _classify_fail(cmd, cdir, code, out, exc_cls, expect)
                        if kind:
                            if kind == "WRONG-REASON":
                                ctrl_err = f"WRONG-REASON {d}"
                            elif kind == "BROKEN-CONTROL":
                                ctrl_err = f"BROKEN-CONTROL {d}: {detail}"
                            else:
                                ctrl_err = f"{kind} fail {d}: {detail}"
                            break
            if ctrl_err:
                failed = True
                entry["result"] = ctrl_err
                lines.append(f"preflight {n}: {ctrl_err}")
            else:
                entry["result"] = "ok"
                lines.append(f"preflight {n}: ok")
        report[n] = entry
    (art_dir / f"{ts}.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print("\n".join(lines[:15]))
    return 1 if failed else 0
