"""Applicable methods and actual observations, never exit-code-only acceptance."""
from __future__ import annotations

import re

from .errors import require
from .util import confined


def observe(check, result, directory):
    stdout = result["stdout"].decode("utf-8", errors="replace")
    stderr = result["stderr"].decode("utf-8", errors="replace")
    observations = []
    for expectation in check["expectations"]:
        kind, value, name = expectation["kind"], expectation["value"], expectation["path"]
        if kind == "stdout_contains":
            passed = value in stdout
        elif kind == "stderr_absent":
            passed = value not in stderr
        elif kind == "file_equals":
            path = confined(directory, name)
            passed = path.is_file() and path.read_text() == value
        elif kind == "file_absent":
            passed = not confined(directory, name).exists()
        elif kind == "test_count_min":
            # Supported pytest/unittest summaries; other runners require an adapter.
            counts = [int(n) for n in re.findall(r"(?:^|\s)(\d+) passed\b", stdout)]
            counts += [int(n) for n in re.findall(r"Ran (\d+) tests?", stdout + stderr)]
            passed = bool(counts) and max(counts) >= int(value) > 0
        else:
            passed = False
        observations.append({"expectation": expectation, "passed": passed})
    text = stdout + stderr
    empty = bool(re.search(r"no tests ran|collected 0 items|Ran 0 tests", text))
    # Required test runs with skipped/xfail results need more specific separate checks.
    incomplete = bool(re.search(r"\b\d+ (?:skipped|xfailed|xpassed)\b|skipped=\d+|expected failures=\d+", text))
    test_command = any("pytest" in arg or "unittest" in arg for arg in check["argv"])
    if test_command:
        require(any(e["kind"] == "test_count_min" for e in check["expectations"]), "TEST_COLLECTION", "Required test command needs an actual executed-case count")
    passed = result["outcome"] == "final" and not result["truncated"] and result["exit_code"] == check["expected_exit_code"] and bool(observations) and all(item["passed"] for item in observations) and not empty and not (test_command and incomplete)
    return {"passed": passed, "observations": observations, "empty": empty, "incomplete": incomplete,
            "applicability_basis": "owner-approved criterion/method/command/expectations; runtime cannot infer arbitrary test semantics"}
