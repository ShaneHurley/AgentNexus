"""Read-only runtime audit; writes only disposable fixture projects."""
import json
from pathlib import Path
import tempfile
from unittest.mock import patch

from mark2.bootstrap import setup
from mark2.discovery import discover_scope
from mark2.policy import denied
from mark2.preflight import check_preflight
from mark2.resources import validate_resources


def main():
    results = {"identity": validate_resources()}
    with tempfile.TemporaryDirectory(prefix="mark2-g07-g09-audit-") as temp:
        root = Path(temp).resolve() / "project"
        root.mkdir()
        setup(root)
        clean = check_preflight(root, execution_mode="local")
        results["no_provider_config"] = {
            k: clean[k] for k in ("execution_ready", "offline_ready", "live_ready")
        }
        routes = [{"id": "mock-route", "provider": "mock", "model": "expected",
                   "billing": "subscription", "authorized": True, "available": True}]
        configs = {"mock-route": {"provider": "mock", "model": "wrong", "offline": True}}
        bad = check_preflight(root, execution_mode="local", routes=routes, provider_configs=configs)
        results["provider_mismatch"] = {
            "provider_status": bad["conditions"]["provider"]["status"],
            "status": bad["status"], "execution_ready": bad["execution_ready"],
            "blockers": bad["blockers"],
        }

        restricted = root / "Private/parser.py"
        restricted.parent.mkdir()
        restricted.write_text("def restricted_parser():\n    return 1\n")
        policy_file = root / ".mark2/policies.json"
        policy = json.loads(policy_file.read_text())
        policy["deny_paths"] = ["private"]
        policy_file.write_text(json.dumps(policy))
        reads = set()
        original = Path.read_bytes

        def tracked_read(path):
            if path.is_relative_to(root):
                reads.add(path.relative_to(root).as_posix())
            return original(path)

        with patch.object(Path, "read_bytes", tracked_read):
            proposal = discover_scope(root, "Fix restricted_parser")
        results["case_normalized_policy"] = {
            "canonical_policy_denies": denied("Private/parser.py", policy),
            "discovery_files": proposal["files"],
            "restricted_file_read": "Private/parser.py" in reads,
            "preflight_scope_status": check_preflight(
                root, execution_mode="local", paths=["Private/parser.py"]
            )["conditions"]["scope"]["status"],
        }
        policy_file.write_text("{ invalid JSON")
        try:
            proposal = discover_scope(root, "Fix restricted_parser")
            results["malformed_policy"] = {"raised": False, "files": proposal["files"]}
        except Exception as exc:
            results["malformed_policy"] = {"raised": True, "error": type(exc).__name__}

        policy["deny_paths"] = []
        policy_file.write_text(json.dumps(policy))
        scan_dir = root / "scan"
        scan_dir.mkdir()
        for i in range(4100):
            (scan_dir / f"service_{i:04d}.py").write_text("def service(): return 1\n")
        reads.clear()
        with patch.object(Path, "read_bytes", tracked_read):
            proposal = discover_scope(root, "Fix service", max_files=32)
        results["advertised_scan_and_candidate_bounds"] = {
            "unique_scan_files_read": sum(p.startswith("scan/") for p in reads),
            "returned_candidates": len(proposal["files"]),
            "reported_bounded": proposal["bounded"],
        }
    print(json.dumps(results, indent=2))


if __name__ == "__main__":
    main()
