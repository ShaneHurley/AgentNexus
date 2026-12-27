"""Supported CLI admission delegates authority and state fences to the runtime."""
import json

import pytest

from mark2.cli import main
from mark2.contracts import plan_hash
from mark2.inputs import manifest
from mark2.state import Store
from mark2.util import digest

from .conftest import write_new
from .test_selected_inputs import proposal, selected_authorized


def invoke(capsys, arguments, expected=0):
    assert main(arguments) == expected
    return json.loads(capsys.readouterr().out)


def selection_file(tmp_path, value):
    path = tmp_path / "selection Ω.json"
    path.write_text(json.dumps(value))
    return str(path)


def start_args(project):
    return ["start", "--project", str(project), "--objective", "Inspect exact selected inputs",
            "--criterion", "Retain exact coverage", "--path", "value.txt"]


def test_selected_cli_start_avoids_oversized_unselected_input_but_full_mode_still_fails(project, tmp_path, capsys):
    with (project / "large-unselected.bin").open("wb") as stream:
        stream.truncate(256_000_001)
    arguments = start_args(project)
    started = invoke(capsys, arguments + ["--input-selection-file", selection_file(tmp_path, proposal()),
                                       "--input-selection-source", "human:exact-initial-coverage"])
    store = Store(project)
    body = json.loads(store.task(started["task_id"])["body"])
    assert body["input_mode"] == "selected_exact_paths"
    assert set(body["base_inventory"]) == set(body["current_inventory"]) == {"value.txt"}
    approval = json.loads(store.read_artifact(started["input_selection_approval_ref"]))
    assert approval["authority_source"] == "human:exact-initial-coverage"
    assert approval["paths"] == ["value.txt"]
    assert "change-plan/v3" in started["next_action"]
    # --path alone still means routing metadata, including on the failure path.
    failed = invoke(capsys, arguments, 3)
    assert failed["error"]["code"] == "SNAPSHOT_BOUND"
    with store.connect() as db:
        assert db.execute("SELECT count(*) FROM tasks").fetchone()[0] == 1


@pytest.mark.parametrize("option,value", [("--input-selection-file", "missing.json"),
                                          ("--input-selection-source", "human:coverage")])
def test_start_requires_both_selection_options_before_reading_files_or_state(tmp_path, capsys, option, value):
    # No initialized project: the pair error must precede Store/file access.
    failed = invoke(capsys, start_args(tmp_path) + [option, value], 3)
    assert failed["error"]["code"] == "INPUT_SELECTION_OPTIONS"
    assert not (tmp_path / ".mark2").exists()


@pytest.mark.parametrize("case,code", [("contract", "CONTRACT_INVALID"), ("null", "CONTRACT_INVALID"),
                                       ("json", "INPUT_OR_STATE_ERROR"), ("denied", "PROJECT_DENIED"),
                                       ("route", "UNSELECTED_INPUT"), ("provisional", "INPUT_COVERAGE_INCOMPLETE"),
                                       ("blank-authority", "INPUT_APPROVAL_REQUIRED")])
def test_selected_cli_start_rejects_invalid_or_uncovered_inputs(project, tmp_path, capsys, case, code):
    value = {"schema": "input-selection/v1"} if case == "contract" else None if case == "null" else proposal()
    if case == "provisional":
        value["dependency_status"] = "provisional"
    if case == "denied":
        policy = project / ".mark2/policies.json"
        rules = json.loads(policy.read_text()); rules["deny_paths"] = ["value.txt"]
        policy.write_text(json.dumps(rules))
    file = selection_file(tmp_path, value)
    if case == "json":
        from pathlib import Path
        Path(file).write_text("{broken")
    arguments = start_args(project)
    if case == "route":
        arguments += ["--path", "unrelated.txt"]
    source = " " if case == "blank-authority" else "human:exact-coverage"
    failed = invoke(capsys, arguments + ["--input-selection-file", file, "--input-selection-source", source], 3)
    assert failed["error"]["code"] == code
    with Store(project).connect() as db:
        assert db.execute("SELECT count(*) FROM tasks").fetchone()[0] == 0


def test_cli_expansion_preserves_prior_evidence_and_invalidates_old_plan(project, tmp_path, capsys):
    store, _, started, plan, grant = selected_authorized(project)
    receipt = write_new(store, started)
    before = store.task(started["task_id"]); prior = json.loads(before["body"])
    old_manifest = manifest(store, prior, intent=True)
    old_observations = json.loads(store.read_artifact(old_manifest["baseline_observations_ref"]))
    result = invoke(capsys, ["expand-inputs", "--project", str(project), "--task", started["task_id"],
                            "--file", selection_file(tmp_path, proposal(("value.txt", "unrelated.txt"))),
                            "--source", "human:added-dependency"])
    after = store.task(started["task_id"]); body = json.loads(after["body"])
    current_manifest = manifest(store, body, intent=True)
    observations = json.loads(store.read_artifact(current_manifest["baseline_observations_ref"]))
    approval = json.loads(store.read_artifact(result["input_selection_approval_ref"]))
    assert result["added_paths"] == ["unrelated.txt"] and result["capture_generation"] == 2
    assert {path: observations[path] for path in old_observations} == old_observations
    assert body["base_inventory"]["value.txt"] == prior["base_inventory"]["value.txt"]
    assert body["current_inventory"]["value.txt"]["hash"] == digest(b"new\n")
    assert set(body["current_inventory"]) == {"value.txt", "unrelated.txt"}
    assert approval["authority_source"] == "human:added-dependency"
    assert approval["previous_manifest_ref"] == prior["input_manifest_ref"]
    assert body["input_approval_lineage"] == prior["input_approval_lineage"] + [result["input_selection_approval_ref"]]
    assert body["authorization_lineage"] == [grant["id"]]
    assert body["baseline_contents"] == prior["baseline_contents"] and store.read_artifact(receipt["receipt"])
    assert body["plan_hash"] is None and body["authorization_ref"] is None and after["status"] == "READY"
    assert (after["remaining"], after["deadline"], after["epoch"]) == (before["remaining"], before["deadline"], before["epoch"])
    old_plan = tmp_path / "old-plan.json"; old_plan.write_text(json.dumps(plan))
    assert invoke(capsys, ["plan", "--project", str(project), "--file", str(old_plan)], 3)["error"]["code"] == "INPUT_MANIFEST_STALE"
    assert invoke(capsys, ["authorize", "--project", str(project), "--task", started["task_id"],
                           "--plan-hash", plan_hash(plan), "--source", "human:old-authority"], 3)["error"]["code"] == "PLAN_STALE"


@pytest.mark.parametrize("state,code", [("cancelled", "INPUT_EXPANSION_INELIGIBLE"),
                                       ("checkpoint", "INPUT_EXPANSION_INELIGIBLE"),
                                       ("pending", "RECONCILIATION_REQUIRED"),
                                       ("uncertain", "INPUT_EXPANSION_INELIGIBLE")])
def test_cli_expansion_cannot_bypass_unsafe_runtime_states(project, tmp_path, capsys, state, code):
    store, _, started, _, _ = selected_authorized(project)
    task_id = started["task_id"]
    if state == "cancelled":
        invoke(capsys, ["cancel", "--project", str(project), "--task", task_id])
    elif state == "checkpoint":
        invoke(capsys, ["checkpoint", "--project", str(project), "--task", task_id, "--next-action", "Review coverage"])
    else:
        task = store.task(task_id); body = json.loads(task["body"])
        owner = "cli-expansion-fence"; fence = store.acquire(task_id, owner)
        try:
            store.admit(task_id, "pending-effect", digest({"effect": "pending"}), owner, fence, task["epoch"],
                        expected_plan_hash=body["plan_hash"], expected_authorization=body["authorization_ref"])
        finally:
            store.release(task_id, owner, fence)
        if state == "uncertain":
            store.uncertain(task_id, "pending-effect")
    before = store.task(task_id)
    failed = invoke(capsys, ["expand-inputs", "--project", str(project), "--task", task_id,
                            "--file", selection_file(tmp_path, proposal(("value.txt", "unrelated.txt"))),
                            "--source", "human:expansion"], 3)
    assert failed["error"]["code"] == code and store.task(task_id) == before
    if state == "uncertain":
        with store.connect() as db:
            assert db.execute("SELECT status FROM budget_reservations WHERE operation_key='pending-effect'").fetchone()[0] == "uncertain"


def test_cli_help_exposes_selection_and_expansion(capsys):
    for command, terms in [("start", ["--input-selection-file", "--input-selection-source", "--path", "unobserved"]),
                           ("expand-inputs", ["--task", "--file", "--source", "baselines", "dependency closure"])]:
        with pytest.raises(SystemExit) as exit:
            main([command, "--help"])
        assert exit.value.code == 0
        help_text = capsys.readouterr().out
        assert all(term in help_text for term in terms)
