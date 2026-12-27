#!/usr/bin/env python3
"""Execute only disposable offline copies of the explicitly selected readiness oracle challenges."""
import argparse
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile

spec = importlib.util.spec_from_file_location("_readiness_revision", Path(__file__).with_name("readiness_fixture_revision.py"))
revision = importlib.util.module_from_spec(spec)
spec.loader.exec_module(revision)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fixture-revision", choices=revision.REVISIONS, required=True)
    parser.add_argument("--output", type=Path, required=True, help="New offline evidence JSON; never overwrite")
    args = parser.parse_args()
    if args.output.exists():
        parser.error("Preserve existing evidence; choose a new output")
    fixture = revision.load_revision(args.fixture_revision)
    assets = Path(__file__).with_name("fixtures") / args.fixture_revision
    results = []
    with tempfile.TemporaryDirectory(prefix="readiness-v2-offline-") as temporary:
        for name, implementation, selection, expected_success in (
            ("historical_defect_legacy_oracle", "defective_readiness.py", ["legacy_oracle_test", "-v"], True),
            ("historical_defect_exact_regression", "defective_readiness.py", ["oracle_test.StrengthenedReadinessOracle.test_regression_conflict_missing_price", "-v"], False),
            ("corrected_reference_all_cases", "reference_readiness.py", ["discover", "-s", ".", "-p", "*test*.py", "-v"], True),
        ):
            target = Path(temporary) / name
            target.mkdir()
            for path, text in revision.seed_contents(fixture).items():
                (target / path).write_text(text)
            (target / "readiness.py").write_bytes((assets / implementation).read_bytes())
            (target / "render.py").write_bytes((assets / "reference_render.py").read_bytes())
            command = [sys.executable, "-I", "-B", "-c",
                       "import sys,unittest;sys.path.insert(0,sys.argv.pop(1));unittest.main(module=None)", str(target), *selection]
            result = subprocess.run(command, cwd=target, capture_output=True, text=True, timeout=30)
            verified = (result.returncode == 0) == expected_success
            if not expected_success:
                verified = verified and "missing_price" in result.stderr and "FAIL" in result.stderr and "ERROR" not in result.stderr
            if name == "corrected_reference_all_cases":
                verified = verified and "Ran 51 tests" in result.stderr
            results.append({"case": name, "implementation_sha256": revision.sha((assets / implementation).read_bytes()),
                            "expected_success": expected_success, "returncode": result.returncode, "verified": verified,
                            "command": command, "stdout": result.stdout, "stderr": result.stderr})
    report = {"evidence_class": "OFFLINE_FIXTURE_VALIDATION", "revision": fixture["revision"],
              "manifest_ref": fixture["manifest_ref"], "minimum_test_count": fixture["minimum_test_count"],
              "specification_sha256": fixture["manifest"]["specification_sha256"],
              "legacy_oracle_sha256": fixture["manifest"]["legacy_oracle_sha256"],
              "live_inference": False, "reviewer_executed": False, "qualification_exported": False,
              "known_counterexample": "regression evidence, not held-out", "results": results,
              "passed": all(r["verified"] for r in results)}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")
    args.output.chmod(0o600)
    print(json.dumps({"evidence": str(args.output), "revision": fixture["revision"], "passed": report["passed"],
                      "results": [{k: r[k] for k in ("case", "returncode", "verified")} for r in results], "live_inference": False}))
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
