"""Verify the supported read-only release and gate full deployment claims."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

from package_release import KIT, tree_sha256

ORIGINAL = "ef06448586c9e4a9ed81f4ea2e48ca59dc37a886ff914fd528f9af9a990887c3"
REPORTS = Path(os.environ.get("NEXUS_REPORTS_DIR") or (Path(tempfile.gettempdir()) / "nexus-verify-reports"))
COMMANDS = {
    "fixture": ["review/handoff/acceptance.py", "--self-test"],
    "regression": ["-m", "unittest", "discover", "-s", "tests", "-v"],
    "acceptance": ["review/handoff/acceptance.py", "--through", "5"],
    "demo": ["scripts/demo.py"],
    "client-demo": ["scripts/client_demo.py"],
    "review-1": ["-IB", "tests/regression/review/review_checks.py"],
    "continuity": ["-IB", "tests/regression/original/continuity_gate.py"],
    "frozen": ["-IB", "tests/regression/original/frozen_gate.py"],
    "round-2": ["-IB", "tests/regression/round2/round2_checks.py"],
    "round-3": ["-IB", "tests/regression/round3/round3_checks.py", "."],
    "citations": ["-IB", "tests/regression/round2/citation_audit.py",
                  "tests/regression/original/frozen_gate.py", "--enforce"],
    "round-5": ["-IB", "tests/regression/round5/round5_checks.py", "."],
    # 0.3.1 also drops k12_identifier_words (N23-12) and k16_secrets_pass_through (N23-16): both pin the
    # old limitation as "expected" and fail precisely because 0.3.x fixed it (identifier words now match
    # camelCase code; secrets in excerpts are redacted). Their positive replacements are
    # tests/test_v031_n23.py. The pinned round8_gates.py is deliberately left unchanged.
    # 0.2.5 repairs R02/R03/R08/R11/A01 supersede 0.2.4 gates n02_*, n03_*, n04_*, n05_blocked,
    # n14_future_runs, and k10_inverse_traversal (as well as 0.2.4 acceptance.py L125 candidate next=="satisfied").
    "round-8": ["-IB", "tests/regression/round8/gates/round8_gates.py", ".", "--only",
                "n01_superseded_step_withheld", "n01_chain_and_unrelated_change",
                "n01_approval_and_withdrawal", "n01_inaccessible_reference",
                "n06_closed_stays_closed", "n06_two_workers_projects_and_retry",
                "n07_choices_carry_ids", "n07_check_task",
                "n08_review_never_revives", "n08_revoke_mistaken_link",
                "n09_edited_obsolete", "n09_path_reuse", "n09_two_replacements_conflict",
                "n11_ownership", "n13_metadata", "n15_no_references",
                "x_expansion_history_and_map"],
    "heldout": ["scripts/heldout.py"],
}
REQUIRED_IDS = {f"T{number:02d}" for number in range(1, 17)}
FULL_BLOCKERS = [
    "production operator identity and live approval service unavailable",
    "production AgentNexus host unavailable",
]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--full", action="store_true", help="Require production filing and integration gates")
    parser.add_argument("--runtime-only", action="store_true", help="Run this install’s test suites without checking external reports")
    parser.add_argument("--archive", type=Path, help="Shipped ZIP that --evidence must describe")
    parser.add_argument("--evidence", type=Path, help="Clean-install record written for that ZIP")
    args = parser.parse_args()
    if bool(args.archive) != bool(args.evidence):
        parser.error("Give --archive and --evidence together")
    REPORTS.mkdir(exist_ok=True)
    failures = []
    if hashlib.sha256((KIT / "review/handoff/acceptance.py").read_bytes()).hexdigest() != ORIGINAL:
        failures.append("Acceptance runner digest changed")
    for folder in (KIT / "tests/regression", KIT / "tests/regression/round8"):
        for item in (folder / "SHA256SUMS").read_text().splitlines():
            sha, name = item.split(maxsplit=1)
            if hashlib.sha256((folder / name).read_bytes()).hexdigest() != sha:
                failures.append(f"Acceptance file changed: {name}")
    results = {}
    if not failures:
        for name, arguments in COMMANDS.items():
            process = subprocess.run([sys.executable, *arguments], cwd=KIT,
                                     stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                     text=True, timeout=180)
            (REPORTS / f"{name}.log").write_text(process.stdout)
            results[name] = process.returncode
            if process.returncode != 0:
                failures.append(f"{name} returned {process.returncode}")
            if name == "regression":
                ids = set(re.findall(r"\btest_(T\d{2})_\w+\s+\(.+?\)\s+\.\.\.\s+ok", process.stdout))
                if not REQUIRED_IDS <= ids or process.stdout.count("test_repair_") < 5 or "skipped" in process.stdout.lower():
                    failures.append("Regression is missing a required pass or contains a skip")
    if args.archive:
        try:
            record = json.loads(args.evidence.read_text())
            if not record["passed"] or record["archive_sha256"] != hashlib.sha256(args.archive.read_bytes()).hexdigest():
                failures.append("Clean install evidence does not describe this exact ZIP")
        except (OSError, ValueError, KeyError, TypeError):
            failures.append("Missing clean install evidence for the ZIP")
    if not args.runtime_only:
        try:
            clean = json.loads((REPORTS / "clean-install.json").read_text())
            if not clean["passed"] or not clean["unmodified_acceptance_passed"] or (
                clean["source_tree_sha256"] != tree_sha256()
            ):
                failures.append("Clean install evidence is missing or belongs to a different source tree")
            evaluation = json.loads((REPORTS / "evaluation.json").read_text())
            held = evaluation["smoke"]["summary"]["held_out"]["recipe"]
            if (evaluation["smoke"]["questions"] != 60 or held["required"] <= 0
                    or held["recovered"] != 40 or held["conflict_fp"] or held["conflict_fn"]
                    or held["wrong_project_files"] or held["invalid_citations"]
                    or held["incorrect_claims"]):
                failures.append("Synthetic evidence quality gate failed")
            if any(evaluation[key + "_source_sha256"] != tree_sha256() for key in ("smoke", "scale")):
                failures.append("Evaluation was built against a different source tree")
            if not {100, 1000, 10000, 100000} <= {sample["files"] for sample in evaluation["scale"]}:
                failures.append("Scale evaluation is missing a required sample")
        except (OSError, ValueError, KeyError, TypeError):
            failures.append("Missing clean install or evaluation report")
    full_passed = not failures and not FULL_BLOCKERS
    verdict = {"read_only_passed": not failures, "full_passed": full_passed,
               "full_requested": args.full, "commands": results,
               "failures": failures, "full_blockers": FULL_BLOCKERS,
               "source_tree_sha256": tree_sha256(), "required_test_ids": sorted(REQUIRED_IDS)}
    (REPORTS / "verification.json").write_text(json.dumps(verdict, indent=2) + "\n")
    print(json.dumps(verdict, indent=2))
    return int(bool(failures) or (args.full and not full_passed))


if __name__ == "__main__":
    raise SystemExit(main())
