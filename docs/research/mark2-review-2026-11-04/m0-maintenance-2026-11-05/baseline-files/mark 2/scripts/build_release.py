#!/usr/bin/env python3
"""Allowlisted internal wheel/archive builder; no project state or research export."""
import argparse
import json
from pathlib import Path
import subprocess
import sys
import zipfile

root = Path(__file__).resolve().parents[1]
parser = argparse.ArgumentParser()
parser.add_argument("--output", type=Path, default=root / "dist")
parser.add_argument("--internal", action="store_true", help="Licensing/live certification remain unreleased")
args = parser.parse_args()
if not args.internal:
    raise SystemExit("Public release blocked: shared provider licensing and live host qualification remain unresolved. Use --internal for review artifacts.")
subprocess.run([sys.executable, str(root / "scripts/validate_resources.py")], check=True)
subprocess.run([sys.executable, str(root / "scripts/generate_projections.py"), "--check"], check=True)
args.output.mkdir(parents=True, exist_ok=True)
subprocess.run([sys.executable, "-m", "pip", "wheel", "--no-deps", "--no-build-isolation", "--no-index", str(root), "--wheel-dir", str(args.output)], check=True)
roots = {"src", "scripts", "docs", "tests", "benchmarks", ".github"}
files = {"README.md", "CHANGELOG.md", "THIRD_PARTY_NOTICES.md", "pyproject.toml", "bootstrap.py", ".gitignore", "requirements-dev.txt"}
archive = args.output / "mark2-coder-0.1.0-internal.zip"
with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED) as target:
    for path in sorted(root.rglob("*")):
        relative = path.relative_to(root)
        if path.is_file() and not path.is_symlink() and (relative.parts[0] in roots or str(relative) in files):
            if any(part in {"__pycache__", ".pytest_cache", ".venv", ".mark2", "dist", "build"} or part.endswith(".egg-info") for part in relative.parts):
                continue
            target.write(path, "mark 2/" + relative.as_posix())
print(json.dumps({"archive": str(archive), "status": "INTERNAL_REVIEW_ARTIFACT"}))
