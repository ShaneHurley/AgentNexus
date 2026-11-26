"""Offline IR-3 acceptance probe; writes only disposable temporary fixtures.

Run with the repository virtualenv Python and PYTHONDONTWRITEBYTECODE=1.
Uses the current mark2test implementation and its synthetic fixture provider.
Exits nonzero if any of the three targeted guarantees is violated.
"""
import json
from pathlib import Path
import sys
import tempfile
from unittest.mock import patch

REPOSITORY = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(REPOSITORY / "mark2test/src"), str(REPOSITORY / "mark2test")]

from tests.conftest import project, prepared
from tests.test_dispatch import Observer, route, worker_packet
from mark2.allowances import renew
from mark2.dispatch import invoke_role
from mark2.providers.base import ProviderError


def probe(mode):
    with tempfile.TemporaryDirectory(prefix="ir3-accounting-probe-") as directory:
        root = project.__wrapped__(Path(directory))
        store, runtime, started, plan = prepared(root)
        task_id = started["task_id"]
        pin = runtime.submit_plan(plan)["plan_hash"]
        options = {"execution_policy": "durable_active_budget"} if mode != "renewal" else {}
        grant = runtime.authorize(task_id, pin, source="offline synthetic probe",
                                  execution_mode="local", **options)
        if mode == "renewal":
            updated = renew(store, task_id, pin, source="offline synthetic continuation",
                            additional_operations=0, max_seconds=60)
            with store.connect() as db:
                new = json.loads(db.execute("SELECT body FROM authorizations WHERE id=?",
                                            (updated["authorization_ref"],)).fetchone()[0])
            old_policy = grant.get("execution_policy")
            new_policy = new.get("execution_policy")
            return {"case": mode, "old_policy": old_policy, "new_policy": new_policy,
                    "passed": old_policy != "durable_active_budget" and
                              new_policy in (None, "strict_execution_window")}

        selected = route("implementer")
        packet = worker_packet(store, started, plan, selected)
        tick = [100.0]
        before = json.loads(store.task(task_id)["body"])["active_seconds_consumed"]

        def output(request):
            tick[0] += 12.0
            if mode == "unknown":
                raise ProviderError("synthetic disconnect", remote_acceptance="unknown")
            return {"schema": "worker-result/v1", "task_id": task_id, "status": "PARTIAL",
                    "base_snapshot": started["base_snapshot"],
                    "result_snapshot": started["base_snapshot"], "changed_paths": [],
                    "diff_ref": None, "criterion_results": [], "tool_receipts": [],
                    "checks": [], "deviations": [], "unknowns": ["proposal only"],
                    "usage": {"tokens": None, "cash_usd": None},
                    "next_action": "Host submits exact gateway patch"}

        raised = False
        with patch("time.monotonic", side_effect=lambda: tick[0]):
            try:
                invoke_role(store, task_id, "implementer", packet, [selected],
                            provider=Observer(output), route_id=selected["id"], operation_key="audit")
            except ProviderError:
                if mode != "unknown":
                    raise
                raised = True
        task = store.task(task_id)
        consumed = json.loads(task["body"])["active_seconds_consumed"] - before
        # Unknown outcomes may conservatively charge more than observed elapsed time.
        time_ok = consumed == 12.0 if mode == "success" else consumed >= 12.0
        return {"case": mode, "synthetic_elapsed_seconds": 12.0,
                "recorded_consumed_seconds": consumed, "task_status": task["status"],
                "passed": time_ok and (mode != "unknown" or raised and task["status"] == "UNCERTAIN")}


if __name__ == "__main__":
    results = [probe(mode) for mode in ("success", "unknown", "renewal")]
    print(json.dumps({"live_provider_calls": 0, "results": results}, indent=2))
    sys.exit(0 if all(result["passed"] for result in results) else 1)
