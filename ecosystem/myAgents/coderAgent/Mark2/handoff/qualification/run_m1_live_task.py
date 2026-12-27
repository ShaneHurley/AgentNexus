#!/usr/bin/env python3
"""One disposable live small task through an installed Mark 2 wheel. Not a mock fixture."""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
import argparse
import json
import os
import subprocess
import sys
import tempfile

IMAGE = "python@sha256:a6e34c598f2467ed0e9a8d349809fcd8b5c603269512df273a0bb1784edc11b1"
OLD = 'def split_labels(value):\n    return [part.strip() for part in value.split(",")]\n'
NEW = 'def split_labels(value):\n    return [label for part in value.split(",") if (label := part.strip())]\n'
TEST = """import unittest
from labels import split_labels

class LabelBehavior(unittest.TestCase):
    def test_empty(self): self.assertEqual(split_labels(''), [])
    def test_whitespace(self): self.assertEqual(split_labels('  '), [])
    def test_repeated_delimiters(self): self.assertEqual(split_labels('a,,,b,'), ['a', 'b'])
    def test_order_and_stripping(self): self.assertEqual(split_labels(' b, a '), ['b', 'a'])
"""


def _run(argv, cwd):
    env = dict(os.environ)
    env["MARK2_DOCKER_IMAGE"] = IMAGE
    completed = subprocess.run(argv, cwd=cwd, env=env, check=True)
    return completed.returncode


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--mark2-root", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    root = args.mark2_root.resolve()
    output = args.output.resolve()
    if output.exists():
        raise SystemExit("live fixture requires a NEW disposable output directory")
    output.mkdir(parents=True)
    python = sys.executable
    with tempfile.TemporaryDirectory(prefix="mark2-m1-wheel-") as folder:
        artifacts = Path(folder) / "artifacts"
        _run([python, str(root / "scripts/build_release.py"), "--internal", "--output", str(artifacts)], cwd=str(root))
        wheels = list(artifacts.glob("*.whl"))
        if len(wheels) != 1:
            raise SystemExit("expected one internal wheel")
        site = Path(folder) / "site"
        _run([python, "-m", "pip", "install", "--no-index", "--no-deps", "--target", str(site), str(wheels[0])], cwd=folder)
        project = output / "project"
        project.mkdir()
        (project / "labels.py").write_text(OLD)
        (project / "test_labels.py").write_text(TEST)
        provider = json.loads((root / "handoff/qualification/codex-0.164-provider.json").read_text())
        route = json.loads((root / "handoff/qualification/codex-0.164-route.json").read_text())
        payload = {
            "site": str(site),
            "project": str(project),
            "image": IMAGE,
            "provider": provider,
            "routes": [route],
            "result_path": str(output / "result.json"),
        }
        (output / "payload.json").write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n")
        runner = r'''
import json, sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
from mark2.acceptance import accept
from mark2.bootstrap import preview, apply
from mark2.dispatch import codex_provider
from mark2.orchestration import run_serial
from mark2.resources import resource_hash
from mark2.runtime import Runtime
from mark2.state import Store
from mark2.tools import Gateway
from mark2.util import digest

payload = json.loads(Path(sys.argv[2]).read_text())
root = Path(payload["project"])
tx = preview(root)
apply(root, tx["transaction_id"], tx["expected_hash"])
store = Store(root)
runtime = Runtime(store)
objective = "Omit empty split labels, strip nonempty labels and preserve their order."
criteria = [{"id": "AC-01", "statement": "Empty/whitespace input and repeated delimiters omit empty labels; nonempty labels are stripped in original order."}]
started = runtime.start(objective, criteria, paths=["labels.py"], size="S", risk="low")
task = started["task_id"]
base = started["base_snapshot"]
OLD = Path(root / "labels.py").read_text()
NEW = """def split_labels(value):\n    return [label for part in value.split(",") if (label := part.strip())]\n"""
method = {"schema": "verification-method/v1", "id": "V-labels", "criterion_id": "AC-01", "behavior_under_test": objective,
          "method_kind": "behavior", "oracle_source": {"kind": "user_requirement", "ref": "task:AC-01", "hash": digest(objective.encode())},
          "required_inputs": ["labels.py", "test_labels.py"], "fixture_or_environment": "four independent explicit input/output regression cases",
          "expected_observation": "Four cases pass with exact list expectations",
          "counterexample_or_negative_control": "Same approved test command fails on original split implementation before patch",
          "coverage_limits": ["String inputs and comma delimiter only"], "independence_level": "requirement_based",
          "snapshot_ref": base, "result_receipt_refs": []}
check = {"id": "C-labels", "argv": ["python", "-m", "unittest", "discover", "-s", ".", "-p", "test_labels.py", "-v"],
         "cwd": ".", "timeout_seconds": 30, "expected_exit_code": 0, "method_refs": ["V-labels"],
         "required_inputs": ["labels.py", "test_labels.py"],
         "environment": {"kind": "docker", "image": payload["image"]},
         "expectations": [{"kind": "test_count_min", "path": None, "value": "4"}, {"kind": "file_equals", "path": "labels.py", "value": NEW}]}
plan = {"schema": "change-plan/v2", "project_id": store.project_id, "task_id": task,
        "original_request_hash": started["brief"]["original_request_hash"], "steering_version": 0, "base_snapshot": base,
        "decision_ref": store.artifact({"schema": "decision/v1", "question": "How should empty stripped labels be handled?",
            "considered_options": [{"id": "filter-empty", "benefits": ["Satisfies the explicit input/output table"], "downside": ["String inputs only"], "assumptions": ["Public signature is unchanged"]}],
            "choice": "filter-empty", "rationale": "Filter empty stripped labels and preserve the order of nonempty labels.",
            "invariants": ["Preserve public signature", "Preserve nonempty label order"], "allowed_local_choices": ["Private helper names"], "unresolved_decisions": []}),
        "resource_hash": resource_hash(), "policy_version": "gateway/v1", "size": "S", "risk": "low",
        "scope": ["labels.py"], "required_writes": ["labels.py"], "criteria": criteria, "methods": [method],
        "tasks": [{"id": "labels-fix", "role": "implementer", "objective": objective, "ownership": ["labels.py"], "dependencies": [], "checks": ["C-labels"]}],
        "checks": [check], "unresolved_decisions": [], "rollback": "Restore original labels.py using a separately authorized exact plan"}
pin = runtime.submit_plan(plan)["plan_hash"]
runtime.authorize(task, pin, source="Mark 2 M1 live qualification: one real small ChatGPT subscription task through the standalone wheel", execution_mode="docker")
before = Gateway(store, task).perform("labels-negative", "test_executor", "verification", "tests.run", {"check_id": "C-labels"})
if before["details"]["verification"]["passed"] is not False:
    raise SystemExit("negative control unexpectedly passed")
provider = codex_provider(payload["provider"])
if not provider.observation_context_qualified():
    raise SystemExit("account-source qualification did not match this installed transport")
routes = payload["routes"]
result = run_serial(store, task, routes, provider_factory=lambda route: provider, operation_key="m1-live", max_items=1, max_turns=4, max_attempts=2)
if result.get("status") == "ACCEPTED":
    Path(payload["result_path"]).write_text(json.dumps(result, sort_keys=True, indent=2) + "\n")
    raise SystemExit(0)
if result.get("stage") != "AWAITING_ALIGNMENT":
    Path(payload["result_path"]).write_text(json.dumps(result, sort_keys=True, indent=2, default=str) + "\n")
    raise SystemExit("live serial run did not reach alignment: " + str(result.get("stage") or result.get("status")))
from mark2.orchestration import ready_work
view = ready_work(store, task)
receipt = view["checks"]["C-labels"]["receipt"]
alignment = {"schema": "alignment/v1", "original_request_hash": started["brief"]["original_request_hash"], "steering_version": 0,
             "criterion_results": [{"id": "AC-01", "status": "satisfied", "evidence_refs": [receipt]}], "verdict": "PASS"}
accepted = accept(store, task, alignment=alignment)
accepted["negative_control"] = before["receipt"]
accepted["wheel"] = "installed"
Path(payload["result_path"]).write_text(json.dumps(accepted, sort_keys=True, indent=2) + "\n")
if accepted.get("status") != "ACCEPTED" or accepted.get("provider_live_certified") is not True:
    raise SystemExit("live task did not reach certified ACCEPTED")
'''
        _run([python, "-I", "-c", runner, str(site), str(output / "payload.json")], cwd=str(project))
    print(json.dumps({"status": "LIVE_TASK_RECORDED", "result": str(output / "result.json"), "recorded_at": datetime.now(timezone.utc).isoformat()}, sort_keys=True))


if __name__ == "__main__":
    main()
