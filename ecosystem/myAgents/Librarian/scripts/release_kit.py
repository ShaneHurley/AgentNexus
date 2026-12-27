#!/usr/bin/env python3
"""Build and check the Runtime and Review Kit ZIPs from one clean commit.

verify DIR          check a release output folder
check KIT           inside an extracted Review Kit: validate, install, verify
verify-runtime DIR  inside an extracted Runtime: check the file hashes
"""
import ast
import io
import json
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
import zlib

sys.path.insert(0, str(Path(__file__).resolve().parent))  # -I omits the script folder
import bundle_change as bundle
import finish_change as finish
from bundle_change import digest, require

TOP, KIT_TOP = "nexus-librarian", "nexus-review-kit"
ENTRY_SCRIPTS = ("deploy", "demo", "trial_preflight", "sweep", "release_kit")
RUNTIME_ROOT = {"README.md", "pyproject.toml", "requirements.lock", "librarian.sh"}
REVIEW_ROOT = {".gitignore", "agents", "check-agents.sh", "run-agentnexus-audit.sh", "run-nexus-system-review.sh"}
REVIEW_ONLY_DOCS = {"docs/project/BUILD_STATUS.md", "docs/project/NEXT_STEPS.md"}
REVIEW_TREES = {"tests", "review", "scripts", "oversight", "examples", "checks", "components", "registry", "engine"}
PINNED_INVENTORY = Path(__file__).resolve().parent / "gate-inventory-0.3.2.json"


def parse_json_strict(raw):
    """Parse JSON bytes/str, rejecting duplicate object keys."""
    def no_dups(pairs):
        obj = {}
        for k, v in pairs:
            if k in obj:
                raise ValueError(f"Duplicate JSON key: {k!r}")
            obj[k] = v
        return obj
    text = raw.decode("utf-8") if isinstance(raw, (bytes, bytearray)) else raw
    return json.loads(text, object_pairs_hook=no_dups)


def script_closure(files):
    todo, found = list(ENTRY_SCRIPTS), set()
    while todo:
        name = todo.pop()
        path = f"scripts/{name}.py"
        if path in found:
            continue
        require(path in files, f"Missing script {path}")
        found.add(path)
        for node in ast.walk(ast.parse(files[path][0])):
            names = ([a.name for a in node.names] if isinstance(node, ast.Import)
                     else [node.module or ""] if isinstance(node, ast.ImportFrom) else [])
            for module in (n.split(".")[0] for n in names):
                require(module not in {"tests", "handoff", "repair_checks"},
                        f"{path} imports development-only {module}")
                if f"scripts/{module}.py" in files:
                    todo.append(module)
    return found


def in_runtime(name, scripts):
    """Every tracked path must be classified. Unknown paths fail."""
    if name in REVIEW_ONLY_DOCS:
        return False
    top = name.split("/")[0]
    if (name in RUNTIME_ROOT or name in scripts
            or re.fullmatch(r"librarian/(.+\.py|migrations/\d{3}\.sql)|native/.+\.c|docs/.+\.md", name)):
        return True
    require(name in REVIEW_ROOT or ("/" in name and top in REVIEW_TREES),
            f"Unclassified tracked path {name}")
    return False


def archive(top, data):
    sums = "".join(f"{digest(raw)}  {n}\n" for n, (raw, _) in sorted(data.items()))
    data = dict(data, SHA256SUMS=(sums.encode(), 0o100644))
    return bundle.encode({f"{top}/{n}": v for n, v in data.items()})


def as_json(value):
    return (json.dumps(value, indent=2, sort_keys=True) + "\n").encode()


def ledger(gate_map, commit, runtime_sha):
    parsed = parse_json_strict(gate_map)
    gates = parsed.get("gates")
    require(isinstance(gates, dict) and gates, "Gate map missing non-empty gates object")
    inv = parse_json_strict(PINNED_INVENTORY.read_bytes())
    expected_tech = set(inv["technical"])
    expected_ext = set(inv["external"])
    expected_all = expected_tech | expected_ext
    actual_all = set(gates.keys())
    missing = sorted(expected_all - actual_all)
    unknown = sorted(actual_all - expected_all)
    require(not missing, f"Missing pinned gate IDs: {missing}")
    require(not unknown, f"Unknown gate IDs (use supplement for new checks): {unknown}")
    rows = {"technical": {}, "external": {}}
    for key, row in gates.items():
        require(isinstance(row, dict), f"Malformed gate row: {key}")
        kind = "external" if key.startswith("E") else "technical"
        rows[kind][key] = {**{k: row[k] for k in ("checkpoint", "stage", "owner", "expected")},
                           "state": "TODO"}
    require(sorted(rows["external"]) == ["E01", "E02", "E03"], "Unexpected external gates")
    require(set(rows["technical"]) == expected_tech, "Technical gate set mismatch")
    out = {"commit": commit, "runtime_sha256": runtime_sha, "carried_passes": 0, **rows}
    if "supplement" in parsed:
        out["supplement"] = parsed["supplement"]
    return out


def payload(root, commit):
    files, version, _ = bundle.snapshot(root, commit)
    scripts = script_closure(files)
    runtime = {n: v for n, v in files.items() if in_runtime(n, scripts)}
    pins = re.findall(r"(?m)^([A-Za-z0-9_.-]+)==([^\s\\;]+)", files["requirements.lock"][0].decode())
    runtime["SBOM.json"] = (as_json({"version": version, "commit": commit,
                                     "dependencies": dict(pins)}), 0o100644)
    runtime_name = f"Nexus_Librarian_Runtime_{version}.zip"
    runtime_zip = archive(TOP, runtime)
    review = {"source/" + n: v for n, v in files.items()}
    review[runtime_name] = (runtime_zip, 0o100644)
    review["run_checks.sh"] = (files["scripts/run_checks.sh"][0], 0o100755)
    review["GATE_LEDGER.json"] = (as_json(ledger(files["scripts/gate-map.json"][0], commit,
                                                 digest(runtime_zip))), 0o100644)
    return version, {runtime_name: runtime_zip,
                     f"Nexus_Librarian_Review_Kit_{version}.zip": archive(KIT_TOP, review)}


def check_sums(read, names):
    """names must be exactly what SHA256SUMS lists, each with matching bytes."""
    listed = dict(line.split("  ", 1)[::-1] for line in read("SHA256SUMS").decode().splitlines())
    require(set(listed) == set(names) - {"SHA256SUMS"}, "File list differs from SHA256SUMS")
    for name, expected in listed.items():
        require(digest(read(name)) == expected, f"Changed file {name}")


def check_zip(raw, top):
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        names = z.namelist()
        require(len(set(names)) == len(names) and all(n.startswith(top + "/") for n in names),
                "Unsafe or duplicate member")
        check_sums(lambda n: z.read(f"{top}/{n}"), [n[len(top) + 1:] for n in names])
        return {n[len(top) + 1:]: z.read(n) for n in names}


def verify(folder):
    check_sums(lambda n: (folder / n).read_bytes(), os.listdir(folder))
    runtime, = folder.glob("Nexus_Librarian_Runtime_*.zip")
    review, = folder.glob("Nexus_Librarian_Review_Kit_*.zip")
    check_zip(runtime.read_bytes(), TOP)
    inner = check_zip(review.read_bytes(), KIT_TOP)
    require(inner[runtime.name] == runtime.read_bytes(), "Review Kit holds a different runtime")


def install(runtime, wheelhouse, attempt, scratch):
    if not (wheelhouse and Path(wheelhouse).is_dir()):
        return [], ["no wheelhouse (set NEXUS_WHEELHOUSE or --wheelhouse)"]
    return finish.smoke(runtime, Path(wheelhouse).resolve(), attempt, scratch), []


def status_of(checks, blocked):
    if not checks:
        return "BLOCKED" if blocked else "FAIL"
    names = [c.get("name") for c in checks]
    if any(not n for n in names) or len(names) != len(set(names)):
        return "FAIL"
    for c in checks:
        if c.get("stopped"):
            return "FAIL"
        if not c.get("skipped"):
            if not c.get("passed"):
                return "FAIL"
            if "exit" in c and c["exit"] != 0:
                return "FAIL"
    if any(c.get("skipped") or c.get("status") == "SKIP" for c in checks):
        return "BLOCKED" if blocked else "FAIL"
    return "BLOCKED" if blocked else "PASS"


def validate_receipt(receipt_path, expected_commit=None):
    """Strictly validate a checkpoint receipt and reject stale/tampered outputs."""
    data = parse_json_strict(Path(receipt_path).read_bytes())
    require(isinstance(data, dict), "Receipt must be a JSON object")
    for field in ("commit", "bundle", "bundle_sha256", "checks", "blocked", "status"):
        require(field in data, f"Receipt missing {field}")
    if expected_commit is not None:
        require(data["commit"] == expected_commit, "Receipt commit mismatch")
    bundle_path = Path(data["bundle"])
    require(bundle_path.is_file(), f"Receipt bundle missing: {bundle_path}")
    actual_sha = digest(bundle_path.read_bytes())
    require(actual_sha == data["bundle_sha256"], "Stale receipt: bundle SHA-256 mismatch")
    computed = status_of(data["checks"], data["blocked"])
    require(data["status"] == computed, f"Receipt status {data['status']} != computed {computed}")
    return data


def release(root, out, wheelhouse):
    commit = bundle.clean_head(root)
    require(not out.is_relative_to(root), "Output must be outside the checkout")
    version, zips = payload(root, commit)
    out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".partial-", dir=out) as temp, \
            tempfile.TemporaryDirectory(prefix="nexus release ") as scratch:
        stage = Path(temp) / "stage"
        stage.mkdir()
        for name, raw in zips.items():
            (stage / name).write_bytes(raw)
        logs = Path(scratch).resolve() / "logs"
        logs.mkdir()
        checks, blocked = install(stage / next(iter(zips)), wheelhouse, logs, logs.parent)
        # Every ledger row starts TODO and only a separate verifier can close one, so a build never passes.
        blocked.append("technical gates and E01-E03 are unverified (GATE_LEDGER.json)")
        status = status_of(checks, blocked)
        receipt = as_json({"commit": commit, "runtime_sha256": digest(next(iter(zips.values()))),
                           "checks": [dict(c, output=(logs / c["log"]).read_text(errors="replace")[-4000:])
                                      for c in checks], "blocked": blocked, "status": status})
        (stage / "install_receipt.json").write_bytes(receipt)
        manifest = as_json({
            "version": version, "commit": commit, "status": status,
            "verification": "install smoke only" if checks and all(c["passed"] for c in checks) else "UNVERIFIED",
            "artifacts": {n: digest(raw) for n, raw in zips.items()},
            "install_receipt_sha256": digest(receipt), "release_approved": False,
            "toolchain": {"python": platform.python_version(), "zlib": zlib.ZLIB_RUNTIME_VERSION,
                          "platform": platform.platform(),
                          "git": bundle.git(root, "version").decode().strip()},
            "pending_approvals": ["E01", "E02", "E03", "technical gates", "owner signature"]})
        (stage / "RELEASE_MANIFEST.json").write_bytes(manifest)
        (stage / "SHA256SUMS").write_text("".join(
            f"{digest(p.read_bytes())}  {p.name}\n" for p in sorted(stage.iterdir())))
        verify(stage)
        require(bundle.clean_head(root) == commit, "Checkout changed during packaging")
        number = 1
        while True:
            target = out / f"Nexus_Librarian_{version}_{commit[:12]}_{number:03}"
            if not os.path.lexists(target):
                try:
                    stage.rename(target)  # fails if another build filled it first
                    break
                except OSError:
                    if not os.path.lexists(target):
                        raise
            number += 1
    print(json.dumps({"status": status, "out": str(target), "commit": commit, "blocked": blocked,
                      "artifacts": {n: digest(raw) for n, raw in zips.items()},
                      "failed": [c["name"] for c in checks if not c["passed"]]}))
    return {"PASS": 0, "FAIL": 1, "BLOCKED": 3}[status]


def check_kit(kit):
    check_sums(lambda n: (kit / n).read_bytes(),
               [p.relative_to(kit).as_posix() for p in kit.rglob("*") if p.is_file()])
    runtime, = kit.glob("Nexus_Librarian_Runtime_*.zip")
    check_zip(runtime.read_bytes(), TOP)
    print("Hashes verified.")
    with tempfile.TemporaryDirectory(prefix="nexus review ") as temp:
        scratch = Path(temp).resolve()
        checks, blocked = install(runtime, os.environ.get("NEXUS_WHEELHOUSE"), scratch, scratch)
        if checks and all(c["passed"] for c in checks):
            source = scratch / "source copy"
            shutil.copytree(kit / "source", source)
            python = scratch / "fresh kit" / TOP / ".venv/bin/python"
            env = dict(os.environ, HOME=str(scratch / "private home"), PYTHONDONTWRITEBYTECODE="1",
                       LIBRARIAN_HOME=str(scratch / "verify state"))
            checks.append(finish.run("source-verification",
                                     [python, "scripts/verify_release.py", "--runtime-only"],
                                     scratch, source, env, timeout=3600))
        for c in checks:
            print(f"{c['name']}: exit {c['exit']}")
            if not c["passed"]:
                print((scratch / c["log"]).read_text(errors="replace")[-4000:])
    status = status_of(checks, blocked)
    print(status, *blocked)
    return {"PASS": 0, "FAIL": 1, "BLOCKED": 3}[status]


def main(argv):
    require(len(argv) == 2 and argv[0] in ("verify", "check", "verify-runtime"), __doc__)
    command, folder = argv[0], Path(argv[1]).resolve()
    if command == "check":
        return check_kit(folder)
    if command == "verify":
        verify(folder)
    else:
        for line in (folder / "SHA256SUMS").read_text().splitlines():
            expected, name = line.split("  ", 1)
            require(digest((folder / name).read_bytes()) == expected, f"Changed file {name}")
    print("Verified.")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except (ValueError, OSError, KeyError, subprocess.CalledProcessError, zipfile.BadZipFile) as exc:
        sys.exit(f"Release check failed. {exc}")
