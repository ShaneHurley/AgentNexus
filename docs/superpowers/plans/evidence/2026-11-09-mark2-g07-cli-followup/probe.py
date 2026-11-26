"""Compare direct API and installed CLI preflight; disposable, offline, no authority."""
import json
import os
from pathlib import Path
import subprocess
import tempfile

from mark2.controller import run
from mark2.resources import validate_resources
from mark2.state import Store
from tests.test_g06_g02_acceptance import make_proj, make_offline_route_and_config
from tests.test_controller_continue import make_two_item_bundle


def task_count(store):
    with store.connect() as db:
        return db.execute("SELECT COUNT(*) FROM tasks").fetchone()[0]


def main():
    repo = Path(__file__).resolve().parents[5]
    launcher = repo / "mark2test/dist/g07-g09-v2-20261109/venv/bin/mark2"
    output = {"identity": validate_resources(), "installed_launcher": str(launcher)}
    with tempfile.TemporaryDirectory(prefix="mark2-g07-cli-audit-") as temp:
        base = Path(temp).resolve()
        routes, configs = make_offline_route_and_config(base / "config")
        data = json.loads(configs.read_text())
        data["mock-route"]["model"] = "wrong-model"
        configs.write_text(json.dumps(data))
        verification = base / "verification.json"
        verification.write_text(json.dumps(make_two_item_bundle()))

        api_store = Store(make_proj(base / "api-project"))
        api_before = task_count(api_store)
        api_result = run(
            api_store, "Update two parts", ["part 1 done", "part 2 done"],
            paths=["part1.txt", "part2.txt"], verification_file=verification,
            routes_file=routes, provider_configs=configs, execution_mode="local",
        )
        output["direct_api"] = {
            "status": api_result.get("status"), "stage": api_result.get("stage"),
            "error_code": api_result.get("error", {}).get("code"),
            "tasks_before": api_before, "tasks_after": task_count(api_store),
        }

        cli_store = Store(make_proj(base / "cli-project"))
        cli_before = task_count(cli_store)
        env = dict(os.environ)
        env.pop("PYTHONPATH", None)
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        command = [
            str(launcher), "run", "--project", str(cli_store.root),
            "--objective", "Update two parts", "--criterion", "part 1 done",
            "--criterion", "part 2 done", "--path", "part1.txt", "--path", "part2.txt",
            "--verification-file", str(verification), "--routes-file", str(routes),
            "--provider-configs", str(configs), "--execution-mode", "local", "--json",
        ]
        proc = subprocess.run(command, cwd=base, env=env, capture_output=True, text=True, timeout=30)
        cli_result = json.loads(proc.stdout)
        output["installed_cli"] = {
            "returncode": proc.returncode, "status": cli_result.get("status"),
            "stage": cli_result.get("stage"), "error_code": cli_result.get("error", {}).get("code"),
            "task_id": cli_result.get("task_id"),
            "tasks_before": cli_before, "tasks_after": task_count(cli_store),
        }
    print(json.dumps(output, indent=2))


if __name__ == "__main__":
    main()
