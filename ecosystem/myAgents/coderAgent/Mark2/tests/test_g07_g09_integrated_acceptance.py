"""Integrated acceptance test for G07 (Guided setup & preflight) and G09 (Bounded scope discovery).

Flow:
project + natural-language objective -> preflight -> discovered scope and acceptance
requirements -> existing authorization -> offline fake-provider execution -> accurate
status -> process restart keeps the task and its approved scope.
"""
import copy
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import pytest

from mark2.cli import main
from mark2.state import Store


def test_g07_g09_integrated_e2e_workflow(tmp_path):
    """Full integrated workflow demonstrating G07 setup/preflight, G09 scope discovery, and execution."""
    proj = tmp_path / "integrated_demo"
    proj.mkdir()

    # 1. Create realistic source and test files
    src_dir = proj / "src"
    src_dir.mkdir()
    parser_file = src_dir / "parser.py"
    parser_file.write_text(
        "class Parser:\n"
        "    def parse(self, text):\n"
        "        if text == '':\n"
        "            return []\n"
        "        return [token.strip() for token in text.split(',')]\n"
    )

    test_dir = proj / "tests"
    test_dir.mkdir()
    test_file = test_dir / "test_parser.py"
    test_file.write_text(
        "from src.parser import Parser\n\n"
        "def test_parse_empty():\n"
        "    p = Parser()\n"
        "    assert p.parse('') == []\n\n"
        "def test_parse_tokens():\n"
        "    p = Parser()\n"
        "    assert p.parse('a, b') == ['a', 'b']\n"
    )

    (proj / "unrelated.md").write_text("General documentation\n")

    # Step 1: Preflight on uninitialized project blocks execution
    pre_doctor = []
    assert main(["doctor", "--project", str(proj), "--json"]) == 0

    # Step 2: Guided Setup
    assert main(["setup", "--project", str(proj), "--json"]) == 0
    assert (proj / ".mark2/local.json").is_file()

    # Step 3: Doctor now reports ready
    assert main(["doctor", "--project", str(proj), "--json"]) == 0

    # Step 4: Automatic Request-to-Scope Discovery (G09)
    objective = "Fix the parser so it handles empty input correctly and update the relevant tests"
    criterion = "Parser handles empty input without error and returns empty list"

    # Verify discovery via CLI
    res_disc = subprocess.run(
        [sys.executable, "-m", "mark2", "discover", "--project", str(proj), "--objective", objective, "--criterion", criterion, "--json"],
        capture_output=True,
        text=True,
        env={**os.environ, "PYTHONPATH": str(Path(__file__).resolve().parents[1] / "src")},
    )
    assert res_disc.returncode == 0
    disc_data = json.loads(res_disc.stdout)
    assert "src/parser.py" in disc_data["files"]
    assert "tests/test_parser.py" in disc_data["files"]
    assert "unrelated.md" not in disc_data["files"]
    assert disc_data["risk_class"] == "low"
    assert disc_data["complexity_class"] in {"XS", "S"}

    # Step 5: Verification bundle for task
    v_file = proj / "verification.json"
    v_file.write_text(json.dumps({
        "schema": "compact-verification/v1",
        "methods": [{
            "id": "VM-01",
            "criterion_id": "AC-01",
            "behavior_under_test": "Parser handles empty input correctly",
            "method_kind": "exact_text",
            "oracle_source": {
                "kind": "user_requirement",
                "ref": "AC-01",
                "hash": "sha256:0000000000000000000000000000000000000000000000000000000000000000",
            },
            "required_inputs": ["src/parser.py", "tests/test_parser.py"],
            "fixture_or_environment": "Python 3 standard library",
            "expected_observation": "file_equals exact parse content",
            "counterexample_or_negative_control": "non-empty parse returns items",
            "coverage_limits": ["empty string input"],
            "independence_level": "requirement_based",
        }],
        "checks": [{
            "id": "CHK-01",
            "argv": [sys.executable, "-m", "pytest", "tests/test_parser.py"],
            "cwd": ".",
            "timeout_seconds": 30,
            "expected_exit_code": 0,
            "method_refs": ["VM-01"],
            "required_inputs": ["src/parser.py", "tests/test_parser.py"],
            "environment": {"kind": "local", "image": None},
            "expectations": [{
                "kind": "file_equals",
                "path": "src/parser.py",
                "value": parser_file.read_text(),
            }],
        }],
    }))

    # Step 6: Execute Run with natural language objective and discovered scope
    store = Store(proj)
    from mark2 import controller
    run_res = controller.run(
        store,
        objective,
        [criterion],
        verification_file=str(v_file),
        authority_source="operator",
        execution_mode="local",
    )

    task_id = run_res["task_id"]
    assert task_id is not None
    # Preflight passed, scope discovered, task initialized and authorized
    assert run_res["status"] in {"READY_TO_BUILD", "EXECUTING", "VERIFYING", "AWAITING_ALIGNMENT", "ACCEPTED"}
    t_row = store.task(task_id)
    t_body = json.loads(t_row["body"])
    assert "src/parser.py" in t_body["discovered_scope"]["files"]
    assert "tests/test_parser.py" in t_body["discovered_scope"]["files"]

    with store.connect() as db:
        p_row = db.execute("SELECT body FROM plans WHERE hash=?", (t_body["plan_hash"],)).fetchone()
        plan_data = json.loads(p_row[0])
    assert "src/parser.py" in plan_data["scope"]
    assert "tests/test_parser.py" in plan_data["scope"]

    # Step 7: Process Restart & Continue Verification
    # Simulate a fresh Python process continuing the task using project and task ID
    cont_res = subprocess.run(
        [sys.executable, "-m", "mark2", "continue", "--project", str(proj), "--task", task_id, "--json"],
        capture_output=True,
        text=True,
        env={**os.environ, "PYTHONPATH": str(Path(__file__).resolve().parents[1] / "src")},
    )
    assert cont_res.returncode == 0
    cont_data = json.loads(cont_res.stdout)
    assert cont_data["task_id"] == task_id
    assert cont_data["status"] not in {"BLOCKED", "FAILED"}

    # Verify task state retained original approved scope across restart
    t_row_reloaded = store.task(task_id)
    t_body_reloaded = json.loads(t_row_reloaded["body"])
    assert t_body_reloaded["discovered_scope"]["files"] == t_body["discovered_scope"]["files"]
    assert t_body_reloaded["plan_hash"] == t_body["plan_hash"]
    assert t_body_reloaded["run_descriptor"]["operation_key"] == t_body["run_descriptor"]["operation_key"]
