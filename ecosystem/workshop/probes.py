"""Fixed offline entry points, each running in its own Python process."""
import json
import sys
from pathlib import Path

sys.path.insert(0, "/runtimes")


def probe(name, query):
    if name == "mark3-size":
        from mark3lib.sizer import pre_size
        size, scout = pre_size(query)
        return dict(size=size, needs_scout=scout)
    if name == "daily-route":
        from daily_coder.router import size_request, phases_for, workflow_key
        result = size_request(query)
        result["phases"] = phases_for(workflow_key(result["profile"], result["trivial_signal"]))
        return result
    if name == "forge-plan":
        from research_forge.wave0.dry_run import plan_dry_run
        return plan_dry_run(Path("/sources"))
    raise ValueError("Unknown probe")


if __name__ == "__main__":
    print(json.dumps(probe(sys.argv[1], sys.argv[2])))
