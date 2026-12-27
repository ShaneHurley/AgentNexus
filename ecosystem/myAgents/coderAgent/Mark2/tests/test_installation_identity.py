"""Tests asserting installation identity and explicit launcher selection."""
from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys
import pytest

from mark2.resources import validate_resources, validate_runtime


def resolve_or_build_launcher(tmp_path: Path) -> Path:
    """Resolve an existing launcher or build a fresh isolated installation in clean checkouts."""
    env_dir = os.environ.get("MARK2_INSTALLATION_DIR")
    if env_dir:
        cand = Path(env_dir) / "venv/bin/mark2"
        if cand.is_file() and os.access(cand, os.X_OK):
            return cand

    root = Path(__file__).resolve().parents[1]
    active_ptr = root / "dist/active_installation"
    if active_ptr.is_file():
        ptr_val = active_ptr.read_text(encoding="utf-8").strip()
        cand = (root / "dist" / ptr_val / "venv/bin/mark2").resolve() if not Path(ptr_val).is_absolute() else (Path(ptr_val) / "venv/bin/mark2").resolve()
        if cand.is_file() and os.access(cand, os.X_OK):
            return cand

    for cand_name in ("g04-g05-20261108", "g06-g02-v2-20261108", "g06-g02-20261108", "gap1-gap2-20261108"):
        cand = root / f"dist/{cand_name}/venv/bin/mark2"
        if cand.is_file() and os.access(cand, os.X_OK):
            return cand

    # Clean-checkout fallback: build a fresh isolated test installation
    clean_install = tmp_path / "mark2test_test_install"
    subprocess.run([
        sys.executable, str(root / "scripts/build_release.py"),
        "--internal", "--install-dir", str(clean_install),
        "--output", str(tmp_path / "artifacts")
    ], check=True, capture_output=True)
    return clean_install / "venv/bin/mark2"


def test_subprocess_launcher_reports_mark2test_and_runtime_hash(tmp_path):
    """Launcher executes and reports mark2test and valid runtime hash."""
    root = Path(__file__).resolve().parents[1]
    launcher = resolve_or_build_launcher(tmp_path)
    assert launcher.is_file(), f"New installation launcher missing at {launcher}"

    # Test 'validate' command
    proc = subprocess.run([str(launcher), "validate"], capture_output=True, text=True, check=True)
    val_out = json.loads(proc.stdout)
    assert val_out["status"] == "VALID"
    assert ("mark2test" in val_out["installation_path"] or root.name in val_out["installation_path"] or str(launcher.parents[1]) in val_out["installation_path"])
    assert ("mark2test" in val_out["source_root"] or root.name in val_out["source_root"] or str(launcher.parents[1]) in val_out["source_root"])
    assert "mark 2" not in val_out["source_root"]
    assert "mark 2" not in val_out["installation_path"]
    assert val_out["runtime_hash"] == validate_runtime()
    assert val_out["assets"] == 111

    # Test 'doctor' command
    proc_doc = subprocess.run([str(launcher), "doctor"], capture_output=True, text=True, check=True)
    doc_out = json.loads(proc_doc.stdout)
    assert ("mark2test" in doc_out["installation_path"] or root.name in doc_out["installation_path"] or str(launcher.parents[1]) in doc_out["installation_path"])
    assert ("mark2test" in doc_out["source_root"] or root.name in doc_out["source_root"] or str(launcher.parents[1]) in doc_out["source_root"])
    assert "mark 2" not in doc_out["source_root"]
    assert "mark 2" not in doc_out["installation_path"]
    assert doc_out["runtime_hash"] == validate_runtime()
    assert doc_out["resources"]["assets"] == 111


def test_missing_selected_installation_gives_corrective_error(tmp_path):
    """Bridge gives exact corrective error when selected installation does not exist."""
    try:
        from ide_bridge.mark2 import execute
    except ImportError:
        nexus_root = Path(__file__).resolve().parents[2]
        if nexus_root.name == "coderAgent":
            nexus_root = nexus_root.parents[1] / "AgentNexus"
        sys.path.insert(0, str(nexus_root / "core/agents/shared/agent-core"))
        sys.path.insert(0, str(nexus_root / "core/agents/ide/bridge"))
        from ide_bridge.mark2 import execute

    class Args:
        arguments = ["--", "doctor"]
        cwd = str(tmp_path)

    nonexistent_dir = tmp_path / "nonexistent-installation"
    old_env = os.environ.get("MARK2_INSTALLATION_DIR")
    try:
        os.environ["MARK2_INSTALLATION_DIR"] = str(nonexistent_dir)
        with pytest.raises(ValueError) as exc:
            execute(Args())
        assert f"Selected Mark 2 installation directory not found at '{nonexistent_dir}'" in str(exc.value)
        assert "MARK2_INSTALLATION_DIR" in str(exc.value)
    finally:
        if old_env is not None:
            os.environ["MARK2_INSTALLATION_DIR"] = old_env
        else:
            os.environ.pop("MARK2_INSTALLATION_DIR", None)


def test_empty_selected_installation_directory_reports_missing_launcher(tmp_path):
    """Bridge gives corrective error when selected installation exists but has no launcher."""
    try:
        from ide_bridge.mark2 import execute
    except ImportError:
        nexus_root = Path(__file__).resolve().parents[2]
        if nexus_root.name == "coderAgent":
            nexus_root = nexus_root.parents[1] / "AgentNexus"
        sys.path.insert(0, str(nexus_root / "core/agents/shared/agent-core"))
        sys.path.insert(0, str(nexus_root / "core/agents/ide/bridge"))
        from ide_bridge.mark2 import execute

    class Args:
        arguments = ["--", "doctor"]
        cwd = str(tmp_path)

    empty_dir = tmp_path / "empty-install"
    empty_dir.mkdir()
    old_env = os.environ.get("MARK2_INSTALLATION_DIR")
    try:
        os.environ["MARK2_INSTALLATION_DIR"] = str(empty_dir)
        with pytest.raises(ValueError) as exc:
            execute(Args())
        assert f"Selected Mark 2 installation at '{empty_dir}' is missing an executable launcher" in str(exc.value)
        assert "MARK2_INSTALLATION_DIR" in str(exc.value)
    finally:
        if old_env is not None:
            os.environ["MARK2_INSTALLATION_DIR"] = old_env
        else:
            os.environ.pop("MARK2_INSTALLATION_DIR", None)


def test_bridge_ignores_mark2_on_path_and_uses_selected_installation(tmp_path):
    """Bridge completely ignores mark2 on PATH and uses selected mark2test installation."""
    import shutil
    try:
        from ide_bridge.mark2 import execute
    except ImportError:
        nexus_root = Path(__file__).resolve().parents[2]
        if nexus_root.name == "coderAgent":
            nexus_root = nexus_root.parents[1] / "AgentNexus"
        sys.path.insert(0, str(nexus_root / "core/agents/shared/agent-core"))
        sys.path.insert(0, str(nexus_root / "core/agents/ide/bridge"))
        from ide_bridge.mark2 import execute

    # Create fake executable mark2 on PATH
    fake_bin = tmp_path / "fake_bin"
    fake_bin.mkdir()
    fake_mark2 = fake_bin / "mark2"
    sentinel = tmp_path / "fake_called.txt"
    fake_mark2.write_text(f"#!/bin/sh\necho FAKE > {sentinel}\nexit 88\n")
    fake_mark2.chmod(0o755)

    old_path = os.environ.get("PATH", "")
    old_env = os.environ.get("MARK2_INSTALLATION_DIR")
    try:
        os.environ["PATH"] = f"{fake_bin}:{old_path}"
        os.environ.pop("MARK2_INSTALLATION_DIR", None)
        assert shutil.which("mark2") == str(fake_mark2)

        class Args:
            arguments = ["--", "doctor"]
            cwd = str(tmp_path)

        code = execute(Args())
        assert code == 0
        assert not sentinel.exists(), "Fake mark2 from PATH was invoked!"
    finally:
        os.environ["PATH"] = old_path
        if old_env is not None:
            os.environ["MARK2_INSTALLATION_DIR"] = old_env


def test_bridge_refuses_launcher_outside_mark2test(tmp_path):
    """Bridge refuses to run if selected launcher source_root points outside mark2test."""
    try:
        from ide_bridge.mark2 import execute
    except ImportError:
        nexus_root = Path(__file__).resolve().parents[2]
        if nexus_root.name == "coderAgent":
            nexus_root = nexus_root.parents[1] / "AgentNexus"
        sys.path.insert(0, str(nexus_root / "core/agents/shared/agent-core"))
        sys.path.insert(0, str(nexus_root / "core/agents/ide/bridge"))
        from ide_bridge.mark2 import execute

    root = Path(__file__).resolve().parents[1]
    candidate_5 = root / "dist/daily-blocker-repair-20261105/candidate-5"
    if candidate_5.exists():
        target_dir = candidate_5
    else:
        # Synthesize a candidate pointing outside mark2test for clean checkout reproduction
        target_dir = tmp_path / "synthetic_outside_candidate"
        v_bin = target_dir / "venv/bin"
        v_bin.mkdir(parents=True)
        l_bin = v_bin / "mark2"
        l_bin.write_text("""#!/bin/sh
cat << 'EOF'
{"assets": 106, "status": "VALID", "resource_hash": "sha256:2a40832b9ef29a108b85a9e92524ed71ed3905a0f46ba2bb12177324bf64da0f", "runtime_hash": "sha256:c3a6173807fb49e0644facc5c83c40fd958f85ff752010271dac08232f1053f9", "source_root": "/Users/shurley/Documents/AgentNexus/mark 2/src", "installation_path": "/tmp"}
EOF
exit 0
""")
        l_bin.chmod(0o755)
        (target_dir / "installation.json").write_text(json.dumps({
            "installation": {"launch_argv": [str(l_bin)], "package": "/Users/shurley/Documents/AgentNexus/mark 2/src"}
        }))

    old_env = os.environ.get("MARK2_INSTALLATION_DIR")
    try:
        os.environ["MARK2_INSTALLATION_DIR"] = str(target_dir)

        class Args:
            arguments = ["--", "doctor"]
            cwd = str(tmp_path)

        with pytest.raises(ValueError) as exc:
            execute(Args())
        assert "Refusing to execute" in str(exc.value)
        assert "source_root must be inside mark2test" in str(exc.value)
    finally:
        if old_env is not None:
            os.environ["MARK2_INSTALLATION_DIR"] = old_env
        else:
            os.environ.pop("MARK2_INSTALLATION_DIR", None)


def test_continue_candidate_5_task_under_new_installation_fails_with_task_installation_error(tmp_path):
    """Continuing a task created under candidate-5 using the new installation rejects with TASK_INSTALLATION naming original installation."""
    from mark2.bootstrap import preview, apply
    from mark2.controller import run, continue_task
    from mark2.errors import Mark2Error
    from mark2.installations import selected_installation
    from mark2.state import Store
    from mark2.util import canonical
    from tests.test_compact_controller import TrackingWorker
    from tests.test_dispatch import route

    proj = tmp_path / "project"
    proj.mkdir()
    (proj / "part1.txt").write_text("old\n")
    tx = preview(proj)
    apply(proj, tx["transaction_id"], tx["expected_hash"])
    policy = proj / ".mark2/policies.json"
    val = json.loads(policy.read_text())
    val["allow_local_checks"] = True
    policy.write_text(json.dumps(val))

    store = Store(proj)
    worker = TrackingWorker(proj, {"part1.txt": "part 1 done\n", "part2.txt": "part 2 done\n"})
    routes = [route("implementer", risk="low", effort="low")]
    from tests.test_controller_continue import make_two_item_bundle
    v_bundle = make_two_item_bundle()

    first_res = run(
        store,
        "Update two parts sequentially",
        ["part1 is updated", "part2 is updated"],
        paths=["part1.txt", "part2.txt"],
        size="S",
        risk="low",
        authority_source="human:operator",
        execution_mode="local",
        verification=v_bundle,
        routes=routes,
        provider_factory=lambda _: worker,
        max_items=1,
    )
    task_id = first_res["task_id"]

    root = Path(__file__).resolve().parents[1]
    candidate_5 = root / "dist/daily-blocker-repair-20261105/candidate-5"
    if candidate_5.exists():
        cand5_data = json.loads((candidate_5 / "installation.json").read_text())
        cand5_inst = cand5_data["installation"]
    else:
        # Synthesize historical installation metadata if candidate-5 directory is absent
        cand5_inst = {
            "schema": "installation/v1",
            "package": "/Users/shurley/Documents/AgentNexus/mark 2/dist/daily-blocker-repair-20261105/candidate-5/venv/lib/python3.10/site-packages/mark2",
            "package_version": "0.1.0",
            "resource_hash": "sha256:2a40832b9ef29a108b85a9e92524ed71ed3905a0f46ba2bb12177324bf64da0f",
            "runtime_hash": "sha256:c3a6173807fb49e0644facc5c83c40fd958f85ff752010271dac08232f1053f9",
            "state_compatibility": {
                "schema": "state-compatibility/v1",
                "read_versions": [1],
                "write_version": 1,
                "migrations": ["identity-v1"],
            },
            "launch_argv": [
                "/Users/shurley/Documents/AgentNexus/mark 2/dist/daily-blocker-repair-20261105/candidate-5/venv/bin/python",
                "-I",
                "-c",
                "import sys;sys.path.insert(0,sys.argv.pop(1));from mark2.cli import main;raise SystemExit(main())",
                "/Users/shurley/Documents/AgentNexus/mark 2/dist/daily-blocker-repair-20261105/candidate-5/venv/lib/python3.10/site-packages",
            ],
        }

    cand5_ref = store.artifact(cand5_inst)

    # Update task body to reference candidate-5 installation
    with store.transaction() as db:
        t_row = db.execute("SELECT body FROM tasks WHERE id=?", (task_id,)).fetchone()
        t_body = json.loads(t_row[0])
        t_body["installation_ref"] = cand5_ref
        db.execute("UPDATE tasks SET body=? WHERE id=?", (canonical(t_body), task_id))

    # 1. Calling continue_task rejects with TASK_INSTALLATION naming the original installation and launcher
    with pytest.raises(Mark2Error) as exc_info:
        continue_task(
            store,
            task_id,
            execution_mode="local",
            routes=routes,
            provider_factory=lambda _: worker,
        )
    assert exc_info.value.code == "TASK_INSTALLATION"
    err_msg = str(exc_info.value)
    assert task_id in err_msg
    assert "candidate-5" in err_msg or cand5_inst["package"] in err_msg
    assert "mark2 installation --task" in err_msg
    assert cand5_inst["launch_argv"][0] in err_msg

    # 2. selected_installation returns candidate-5 launcher metadata
    selected = selected_installation(store, task_id)
    assert selected["package"] == cand5_inst["package"]
    assert selected["runtime_hash"] == cand5_inst["runtime_hash"]
    assert selected["launch_argv"] == cand5_inst["launch_argv"]

    # 3. CLI execution also rejects with TASK_INSTALLATION
    cmd = [
        sys.executable, "-B", "-m", "mark2",
        "continue",
        "--project", str(proj),
        "--task", task_id,
        "--execution-mode", "local",
        "--json",
    ]
    env = {**dict(os.environ), "PYTHONPATH": str(root / "src"), "PYTHONDONTWRITEBYTECODE": "1"}
    proc = subprocess.run(cmd, capture_output=True, text=True, env=env)
    assert proc.returncode != 0
    cli_out = json.loads(proc.stdout)
    err = cli_out.get("error", cli_out)
    assert err["code"] == "TASK_INSTALLATION"
    assert task_id in err["message"]
    assert "candidate-5" in err["message"] or cand5_inst["package"] in err["message"]
