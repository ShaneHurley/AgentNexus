#!/usr/bin/env python3
"""Allowlisted internal wheel/archive builder and reproducible installed-package verification."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import zipfile

root = Path(__file__).resolve().parents[1]
parser = argparse.ArgumentParser(description="Build and optionally install/verify Mark 2 distribution.")
parser.add_argument("--output", type=Path, default=root / "dist")
parser.add_argument("--internal", action="store_true", help="Licensing/live certification remain unreleased")
parser.add_argument("--install-dir", type=Path, help="Target directory to create installed environment (default: dist/<versioned-name>)")
parser.add_argument("--install", action="store_true", help="Build and install wheel into an isolated venv")
parser.add_argument("--verify", action="store_true", help="Run full validate/doctor and offline acceptance tests on the installed build")
parser.add_argument("--set-active", action="store_true", help="Set this built installation as dist/active_installation for the bridge")
args = parser.parse_args()

if not args.internal:
    raise SystemExit("Public release blocked: shared provider licensing and live host qualification remain unresolved. Use --internal for review artifacts.")

# 1. Validate resources and check projections
subprocess.run([sys.executable, str(root / "scripts/validate_resources.py")], check=True)
subprocess.run([sys.executable, str(root / "scripts/generate_projections.py"), "--check"], check=True)

# 2. Build wheel
args.output.mkdir(parents=True, exist_ok=True)
subprocess.run([
    sys.executable, "-m", "pip", "wheel", "--no-deps", "--no-build-isolation", "--no-index",
    str(root), "--wheel-dir", str(args.output)
], check=True)

wheels = sorted(args.output.glob("*.whl"), key=lambda p: p.stat().st_mtime, reverse=True)
if not wheels:
    raise RuntimeError(f"No wheels built in {args.output}")
latest_wheel = wheels[0]

# 3. Build source zip archive
roots = {"src", "scripts", "docs", "tests", "benchmarks", ".github"}
files = {"README.md", "CHANGELOG.md", "THIRD_PARTY_NOTICES.md", "pyproject.toml", "bootstrap.py", ".gitignore", "requirements-dev.txt"}
archive = args.output / "mark2-coder-0.1.0-internal.zip"
with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED) as target:
    for path in sorted(root.rglob("*")):
        relative = path.relative_to(root)
        if path.is_file() and not path.is_symlink() and (relative.parts[0] in roots or str(relative) in files):
            if any(part in {"__pycache__", ".pytest_cache", ".venv", ".mark2", "dist", "build"} or part.endswith(".egg-info") for part in relative.parts):
                continue
            target.write(path, f"{root.name}/{relative.as_posix()}")

result = {
    "wheel": str(latest_wheel),
    "archive": str(archive),
    "status": "INTERNAL_REVIEW_ARTIFACT",
}

# 4. Optional installed environment and verification
if args.install or args.install_dir or args.verify:
    install_path = args.install_dir or (args.output / "g04-g05-verified")
    install_path.mkdir(parents=True, exist_ok=True)
    venv_dir = install_path / "venv"

    # Create isolated venv
    subprocess.run([sys.executable, "-m", "venv", "--system-site-packages", str(venv_dir)], check=True)

    # Install the built wheel into the venv
    venv_pip = venv_dir / "bin/pip"
    subprocess.run([str(venv_pip), "install", "--no-deps", "--no-index", str(latest_wheel)], check=True)

    # Copy wheel into install_path / artifacts
    art_dir = install_path / "artifacts"
    art_dir.mkdir(parents=True, exist_ok=True)
    import shutil
    shutil.copyfile(latest_wheel, art_dir / latest_wheel.name)

    # Verify import source is inside venv, not development checkout
    verify_import_code = """
import sys
from pathlib import Path
import mark2
pkg_path = Path(mark2.__file__).resolve()
expected_prefix = Path(sys.argv[1]).resolve()
assert str(pkg_path).startswith(str(expected_prefix)), f"Imported mark2 from {pkg_path}, expected inside {expected_prefix}"
"""
    clean_env = dict(os.environ)
    clean_env.pop("PYTHONPATH", None)
    subprocess.run([str(venv_dir / "bin/python"), "-c", verify_import_code, str(venv_dir)], check=True, env=clean_env)

    # Generate installation.json using the venv python
    meta_gen_code = """
import json
from mark2.installations import current_installation
from mark2.resources import validate_resources
data = {
    "installation": current_installation(),
    "resources": validate_resources()
}
print(json.dumps(data, indent=2))
"""
    meta_proc = subprocess.run([str(venv_dir / "bin/python"), "-c", meta_gen_code], check=True, capture_output=True, text=True, env=clean_env)
    (install_path / "installation.json").write_text(meta_proc.stdout)
    install_meta = json.loads(meta_proc.stdout)

    launcher_bin = venv_dir / "bin/mark2"
    assert launcher_bin.is_file() and os.access(launcher_bin, os.X_OK)

    result["installed_launcher"] = str(launcher_bin)
    result["installation_path"] = str(install_path)
    result["runtime_hash"] = install_meta["resources"]["runtime_hash"]
    result["resource_hash"] = install_meta["resources"]["resource_hash"]
    result["assets"] = install_meta["resources"]["assets"]

    if args.verify:
        # Run mark2 validate
        val_proc = subprocess.run([str(launcher_bin), "validate"], check=True, capture_output=True, text=True, env=clean_env)
        val_data = json.loads(val_proc.stdout)
        assert val_data["status"] == "VALID"
        assert val_data["runtime_hash"] == install_meta["resources"]["runtime_hash"]
        assert val_data["assets"] == 111

        # Run representative offline acceptance commands outside checkout
        with tempfile.TemporaryDirectory(prefix="mark2_install_verify_") as tmp_proj:
            proj_dir = Path(tmp_proj)
            (proj_dir / "item.txt").write_text("initial\n")

            # mark2 doctor
            doc_proc = subprocess.run([str(launcher_bin), "doctor", "--project", str(proj_dir), "--metadata-only"], check=True, capture_output=True, text=True, env=clean_env)
            doc_data = json.loads(doc_proc.stdout)
            assert doc_data["resources"]["assets"] == 111

            # mark2 init preview
            init_prev = subprocess.run([str(launcher_bin), "init", "--project", str(proj_dir), "--host", "generic", "--preview"], check=True, capture_output=True, text=True, env=clean_env)
            prev_data = json.loads(init_prev.stdout)
            assert "transaction_id" in prev_data and "expected_hash" in prev_data

            # mark2 init apply
            subprocess.run([
                str(launcher_bin), "init", "--project", str(proj_dir),
                "--apply-transaction", prev_data["transaction_id"],
                "--expected-hash", prev_data["expected_hash"]
            ], check=True, capture_output=True, text=True, env=clean_env)

            # mark2 status
            stat_proc = subprocess.run([str(launcher_bin), "status", "--project", str(proj_dir), "--json"], check=True, capture_output=True, text=True, env=clean_env)
            stat_data = json.loads(stat_proc.stdout)
            assert "project_id" in stat_data and "state_store" in stat_data

        result["verification"] = "PASSED_OFFLINE_ACCEPTANCE"

    if args.set_active:
        active_file = args.output / "active_installation"
        rel_path = install_path.name if install_path.parent == args.output else str(install_path)
        active_file.write_text(rel_path + "\n")
        result["active_installation_pointer"] = rel_path

print(json.dumps(result, indent=2))
