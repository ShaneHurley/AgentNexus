"""Live local Docker worker smoke test; no model call or network access."""
import json
import subprocess
from pathlib import Path

import pytest
from agent_core.isolation import DockerRunner


POLICY = Path(__file__).resolve().parents[1] / "config/policies.json"


def test_pinned_worker_runs_hello_world_in_isolation(tmp_path):
    probe = subprocess.run(["docker", "info", "--format", "{{.ServerVersion}}"],
                           capture_output=True, text=True, timeout=10)
    if probe.returncode:
        pytest.fail("Docker daemon unavailable; required worker verification cannot pass")
    image = json.loads(POLICY.read_text())["execution_policy"]["image"]
    assert image == "sha256:aa3514ea094be44019bdec994034592e12f4a56ff0f909fded16f4be35ef7d80"
    (tmp_path / "hello_world.py").write_text('print("Hello, World!")\n')
    result = DockerRunner(image, tmp_path).run(["python3", "hello_world.py"], timeout=20)
    assert result["returncode"] == 0, result
    assert result["stdout"] == "Hello, World!\n"
    assert result["stderr"] == ""
