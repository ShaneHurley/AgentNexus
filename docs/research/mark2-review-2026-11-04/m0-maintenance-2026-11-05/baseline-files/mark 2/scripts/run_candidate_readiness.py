#!/usr/bin/env python3
"""Freeze an explicitly selected readiness packaging revision without inference, or run once under separate live authority.

AWAITING_ALIGNMENT requires same-session host inspection, never automatic PASS.
This script neither accepts nor promotes; offline maintenance never uses --execute.
"""
from pathlib import Path
import argparse
import json
import importlib.util
import os
import subprocess

_spec = importlib.util.spec_from_file_location("_readiness_fixture_revision", Path(__file__).with_name("readiness_fixture_revision.py"))
_revision = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_revision)
REVISION, freeze, load_revision = _revision.REVISION, _revision.freeze, _revision.load_revision


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fixture-revision", choices=_revision.REVISIONS, required=True)
    parser.add_argument("--bundle", type=Path, help="Exact separately verified installation; required for live execution")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--configuration", type=Path, help="Existing frozen candidates/provider-configs directory; required for live execution")
    parser.add_argument("--transport-evidence", type=Path, help="Passing installed-runtime offline transport gate for exact fixture/runtime; required for --execute")
    parser.add_argument("--source", help="Explicit current human live authority; required for --execute")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--freeze-only", action="store_true", help="Freeze public evaluation cases; no runtime task or provider")
    mode.add_argument("--execute", action="store_true", help="One separately authorized live evaluation; no automatic replacement")
    args = parser.parse_args()
    if args.execute and (args.bundle is None or args.configuration is None or args.transport_evidence is None or not args.source or not args.source.strip()):
        parser.error("--execute requires --bundle, --configuration, --transport-evidence and --source; maintenance alone authorizes no inference")
    fixture = load_revision(args.fixture_revision)  # Verify before creating output or provider requests.
    if args.execute:
        if args.fixture_revision != REVISION:
            parser.error("Historical v2/v3 packaging is not eligible for another live evaluation")
        evidence = json.loads(args.transport_evidence.read_text())
        installation = json.loads((args.bundle / "installation.json").read_text())["installation"]
        if not _revision.transport_gate_passes(evidence, fixture, installation):
            parser.error("Current exact installed-runtime transport gate must pass every worker/context/reviewer bound before live execution")
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=False)
    output.chmod(0o700)
    freeze(fixture, output / "frozen-fixture.json")
    freeze_hash = _revision.sha((output / "frozen-fixture.json").read_bytes())
    if args.freeze_only:
        print(json.dumps({"revision": fixture["revision"], "manifest_ref": fixture["manifest_ref"],
                          "freeze": str(output / "frozen-fixture.json"), "freeze_sha256": freeze_hash, "provider_calls": 0, "runtime_operations": 0}))
        return 0
    runner = Path(__file__).with_name("candidate_readiness_fixture.py")
    copied = output / "fixture-runner.py"
    copied.write_bytes(runner.read_bytes())
    bundle = args.bundle.resolve()
    command = [str(bundle / "venv/bin/python"), "-I", "-B", str(copied), str(bundle), str(output), args.source, str(args.configuration.resolve()), freeze_hash]
    result = subprocess.run(command, cwd=output, env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}, capture_output=True, text=True)
    (output / "process-result.json").write_text(json.dumps({"command": command, "returncode": result.returncode,
                                                          "stdout": result.stdout, "stderr": result.stderr}, indent=2) + "\n")
    print(result.stdout)
    print(json.dumps({"attempt_directory": str(output), "returncode": result.returncode,
                      "required_closeout": "Host inspects current sources/receipts and separately aligns, accepts and explicitly promotes only if authorized and valid"}))
    return result.returncode


if __name__ == "__main__":
    raise SystemExit(main())
