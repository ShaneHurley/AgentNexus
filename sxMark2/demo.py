"""Exercise the pilot across independent processes and print the observed trace."""
import json
import subprocess
import sys
import tempfile
from pathlib import Path

from routing import PROFILES, choose


def demonstrate():
    with tempfile.TemporaryDirectory(prefix="sxmark2-") as directory:
        cli = [sys.executable, str(Path(__file__).with_name("pilot.py")), str(Path(directory) / "pilot.sqlite")]

        def invoke(*argv):
            return json.loads(subprocess.check_output(cli + list(argv), text=True))

        first = invoke("start")  # check_output waits for process exit.
        initial = invoke("status")
        invoke("work", "locate")
        invoke("work", "edit")
        before_join = invoke("status")
        invoke("work", "verify")
        invoke("work", "inventory", "--drop-notify")
        before_recovery = invoke("status")
        recovered = invoke("tick")
        assert recovered["resumed"] == invoke("tick")["state"] == "COMPLETE"
        summary = invoke("resume")
        repeated_resume = invoke("resume")
        final = invoke("status")
        assert initial["state"] == "WAITING" and first["master"] == "exiting"
        assert before_join["nodes"]["verify"] == "ready" and before_join["nodes"]["inventory"] == "ready"
        assert before_recovery["state"] == "WAITING" and recovered["state"] == "WAKE_READY"
        assert summary == repeated_resume and summary["state"] == "COMPLETE"
        kinds = [event["kind"] for event in final["events"]]
        assert kinds.count("wake_ready") == kinds.count("master_resumed") == 1
        return {"evidence_kind": "offline_deterministic_process_test", "provider_calls": 0,
                "initial": initial, "before_join": before_join["nodes"],
                "before_timer": before_recovery["state"], "timer_handoff": recovered,
                "final": summary, "events": final["events"],
                "profile_comparison_synthetic": [choose(p, 10, 9) for p in PROFILES]}


if __name__ == "__main__":
    print(json.dumps(demonstrate(), indent=2))
