"""Disposable offline readiness probes. No production code or real task state edits."""
from pathlib import Path
import hashlib
import importlib.util
import json
import os
import runpy
import shutil
import subprocess
import sys
import tempfile

REPO = Path(__file__).resolve().parents[5]
SOURCE = REPO / "mark2test"
sys.path[:0] = [str(SOURCE / "src"), str(SOURCE)]

from mark2.controller import run, continue_task
from mark2.resources import validate_resources
from mark2.state import Store
from tests.conftest import prepared, project as project_fixture
from tests.gap1_helpers import exact_bundle
from tests.test_controller_continue import make_project, make_two_item_bundle
from tests.test_compact_controller import TrackingWorker
from tests.test_dispatch import route


def cli(project, *args):
    env = {**os.environ, "PYTHONPATH": str(SOURCE / "src"), "PYTHONDONTWRITEBYTECODE": "1"}
    proc = subprocess.run(
        [sys.executable, "-B", "-m", "mark2", *args, "--project", str(project), "--json"],
        cwd=project, env=env, capture_output=True, text=True, timeout=30,
    )
    assert proc.returncode == 0, (proc.returncode, proc.stdout, proc.stderr)
    return json.loads(proc.stdout)


identity_before = validate_resources()
paths = sorted((SOURCE / "src").rglob("*.py")) + [
    REPO / "agents/ide/bridge/ide_bridge/mark2.py",
    REPO / ".github/workflows/mark2.yml",
    SOURCE / "tests/test_installation_identity.py",
    SOURCE / "tests/test_controller_continue.py",
]
hashes = {str(p.relative_to(REPO)): hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}
results = []
with tempfile.TemporaryDirectory(prefix="mark2-code-audit-", dir="/private/tmp") as td:
    tmp = Path(td)
    root = tmp / "policy"; root.mkdir(); make_project(root)
    bundle = tmp / "verification.json"
    bundle.write_text(json.dumps(exact_bundle("part1.txt", "done\n")))
    result = cli(root, "run", "--objective", "Update part1.txt", "--criterion",
                 "part1.txt contains done newline", "--path", "part1.txt",
                 "--verification-file", str(bundle), "--execution-mode", "local",
                 "--closeout-policy", "strict_execution_window")
    body = json.loads(Store(root).task(result["task_id"])["body"])
    results.append({"gap": "G06", "probe": "actual_cli_closeout_policy",
                    "requested": "strict_execution_window", "persisted": body.get("closeout_policy"),
                    "defect_reproduced": body.get("closeout_policy") != "strict_execution_window"})

    root = tmp / "continuation"; root.mkdir(); make_project(root)
    store = Store(root)
    worker = TrackingWorker(root, {"part1.txt": "part 1 done\n", "part2.txt": "part 2 done\n"})
    routes = [route("implementer", risk="low", effort="low")]
    first = run(store, "Update two parts", ["part1 updated", "part2 updated"],
                paths=["part1.txt", "part2.txt"], verification=make_two_item_bundle(),
                authority_source="disposable audit fixture", execution_mode="local", routes=routes,
                provider_factory=lambda _: worker, max_items=1, operation_key="audit-original-key")
    resumed = cli(root, "continue", "--task", first["task_id"], "--execution-mode", "local")
    results.append({"gap": "G02", "probe": "task_only_subprocess_continue",
                    "initial_status": first["status"], "returned_status": resumed["status"],
                    "returned_stage": resumed["stage"], "next_action": resumed["next_action"],
                    "part2_unchanged": (root / "part2.txt").read_text() == "part 2 old\n"})
    continued = continue_task(Store(root), first["task_id"], execution_mode="local", routes=routes,
                              provider_factory=lambda _: worker)
    with store.connect() as db:
        keys = [row[0] for row in db.execute("SELECT key FROM metadata WHERE key LIKE ?",
                                            ("serial-run:" + first["task_id"] + ":%",))]
    results.append({"gap": "G02", "probe": "custom_operation_identity_not_restored",
                    "serial_flow_count": len(keys),
                    "original_key_retained": any(key.endswith(":audit-original-key") for key in keys),
                    "default_key_created": any(":serial-" in key for key in keys),
                    "stage_after_resupplying_provider": continued["stage"],
                    "total_worker_calls": len(worker.calls),
                    "note": "Completed item was not replayed; missing saved configuration/operation identity is the finding."})

    parent = tmp / "host-plan"; parent.mkdir()
    root = project_fixture.__wrapped__(parent)
    store, runtime, started, plan = prepared(root)
    planfile = tmp / "bound-plan.json"; planfile.write_text(json.dumps(plan))
    planned = cli(root, "run", "--objective", "Replace old with new while preserving unrelated files",
                  "--criterion", "value.txt contains exactly new newline", "--path", "value.txt",
                  "--plan-file", str(planfile), "--execution-mode", "local")
    returned_body = json.loads(store.task(planned["task_id"])["body"])
    original_body = json.loads(store.task(started["task_id"])["body"])
    results.append({"gap": "G06", "probe": "actual_cli_supplied_bound_plan",
                    "returned_task_differs_from_plan_task": planned["task_id"] != plan["task_id"],
                    "returned_task_has_plan": bool(returned_body.get("plan_hash")),
                    "original_task_has_plan": bool(original_body.get("plan_hash")),
                    "returned_status": planned["status"], "returned_stage": planned["stage"],
                    "next_action": planned["next_action"]})

    spec = importlib.util.spec_from_file_location("audit_bridge", REPO / "agents/ide/bridge/ide_bridge/mark2.py")
    bridge = importlib.util.module_from_spec(spec); spec.loader.exec_module(bridge)
    install = tmp / "selected-install"; install.mkdir()
    (install / "installation.json").write_text(json.dumps({"resources": {"source_root": str(SOURCE / "src")}}))
    accepted = True
    try:
        bridge._validate_launcher([sys.executable, "-c", "import sys; sys.exit(23)"], install)
    except ValueError:
        accepted = False
    results.append({"gap": "G04", "probe": "failed_validation_metadata_fallback",
                    "validator_exit_code": 23, "gate_accepted": accepted})

    copy = tmp / "clean-copy/mark2test/tests/test_installation_identity.py"
    copy.parent.mkdir(parents=True)
    shutil.copyfile(SOURCE / "tests/test_installation_identity.py", copy)
    case = runpy.run_path(str(copy))["test_subprocess_launcher_reports_mark2test_and_runtime_hash"]
    error = None
    try:
        case()
    except AssertionError as exc:
        error = str(exc).replace(td, "<disposable>")
    results.append({"gap": "G05", "probe": "identity_test_without_dist", "error": error,
                    "scope": "Exact test function with absent dist; not a full CI reproduction."})

identity_after = validate_resources()
assert identity_before == identity_after, "Source identity changed during probes"
assert all(hashlib.sha256((REPO / name).read_bytes()).hexdigest() == value for name, value in hashes.items())
report = {"identity": identity_after, "source_files_unchanged": True, "file_hashes": hashes,
          "live_provider_calls": 0, "probes": results}
Path(__file__).with_name("probe-results.json").write_text(json.dumps(report, indent=2) + "\n")
print(json.dumps({key: value for key, value in report.items() if key != "file_hashes"}, indent=2))
