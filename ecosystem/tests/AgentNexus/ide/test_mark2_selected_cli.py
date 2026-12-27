"""The bridge forwards selected admission through supported Mark 2 entry points."""
import argparse
import json
import os
from pathlib import Path
from unittest.mock import patch

import pytest

from ide_bridge.daily_coder import register


def bridge(arguments):
    parser = argparse.ArgumentParser()
    register(parser.add_subparsers(required=True))
    args = parser.parse_args(["daily-coder", "mark2", *arguments])
    return args.handler(args)


@pytest.mark.parametrize("command", [
    ["start", "--project", "/project", "--objective", "Inspect", "--criterion", "Exact inputs",
     "--path", "value.txt", "--input-selection-file", "/selection.json", "--input-selection-source", "human:coverage"],
    ["expand-inputs", "--project", "/project", "--task", "task-id", "--file", "/selection.json", "--source", "human:expansion"],
])
def test_bridge_forwards_exact_selected_cli_arguments_to_installed_command(tmp_path, command, monkeypatch):
    inst_dir = tmp_path / "mock_install"
    venv_bin = inst_dir / "venv/bin"
    venv_bin.mkdir(parents=True)
    launcher = venv_bin / "mark2"
    val_out = json.dumps({
        "status": "VALID",
        "resource_hash": "sha256:57446f4bfe12d383b7d1fb5c2335d2db3efc2626dabb9074d35fdb3ea509a112",
        "runtime_hash": "sha256:23a7ec119aed9dfe59bddaf8686d6ef375d3914efb831837412418fd9f281457",
        "assets": 111,
        "installation_path": str(inst_dir),
        "source_root": str(inst_dir / "site-packages/mark2"),
    })
    launcher.write_text(f"""#!/bin/sh
if [ "$1" = "validate" ]; then
    echo '{val_out}'
    exit 0
fi
exit 0
""")
    launcher.chmod(0o755)
    (inst_dir / "installation.json").write_text(json.dumps({
        "installation": {"launch_argv": [str(launcher)], "package": str(inst_dir / "site-packages/mark2")},
        "resources": {"assets": 111, "installation_path": str(inst_dir), "source_root": str(inst_dir / "site-packages/mark2")}
    }))
    monkeypatch.setenv("MARK2_INSTALLATION_DIR", str(inst_dir))

    with patch("ide_bridge.mark2.subprocess.run") as run:
        # validate call returns 0 with valid json; subsequent execution returns 0
        def fake_run(args, **kwargs):
            if args[1:] == ["validate"]:
                class Res:
                    returncode = 0
                    stdout = val_out
                    stderr = ""
                return Res()
            class Res2:
                returncode = 0
                stdout = '{"status": "OK"}'
                stderr = ""
            return Res2()
        run.side_effect = fake_run

        assert bridge(["--cwd", str(tmp_path), "--", *command]) == 0
        assert run.call_args.args[0] == [str(launcher), *command]
        assert run.call_args.kwargs["cwd"] == tmp_path.resolve()


def test_bridge_selected_commands_execute_outside_checkout(tmp_path, monkeypatch, capfd):
    project = tmp_path / "bridge project Ω"; project.mkdir()
    (project / "value.txt").write_text("old\n")
    (project / "dependency.txt").write_text("dependency\n")
    selection = tmp_path / "selection.json"
    proposal = {"schema": "input-selection/v1", "paths": ["value.txt"], "dependency_status": "owner_reviewed",
                "dependency_basis": "Operator reviewed disposable bridge fixture coverage", "unresolved_inputs": [],
                "limitations": ["Only declared fixture paths"], "outside_paths": "unobserved_and_not_gateway_accessible"}
    selection.write_text(json.dumps(proposal))
    monkeypatch.chdir(tmp_path)

    def invoke(*arguments):
        assert bridge(["--cwd", str(tmp_path), "--", *arguments]) == 0
        return json.loads(capfd.readouterr().out)

    transaction = invoke("init", "--project", str(project), "--host", "generic", "--preview")
    invoke("init", "--project", str(project), "--apply-transaction", transaction["transaction_id"], "--expected-hash", transaction["expected_hash"])
    started = invoke("start", "--project", str(project), "--objective", "Inspect selected bridge inputs", "--criterion", "Exact coverage",
                     "--path", "value.txt", "--input-selection-file", str(selection), "--input-selection-source", "human:bridge-coverage")
    assert started["input_manifest_ref"] and started["input_selection_approval_ref"]
    proposal["paths"].append("dependency.txt"); selection.write_text(json.dumps(proposal))
    expanded = invoke("expand-inputs", "--project", str(project), "--task", started["task_id"],
                      "--file", str(selection), "--source", "human:bridge-expansion")
    assert expanded["added_paths"] == ["dependency.txt"] and expanded["capture_generation"] == 2
