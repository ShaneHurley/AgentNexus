"""Typed test observations. Librarian never runs a command, so nothing here proves a test ran.

Four separate statements are kept apart: the source bytes match (verification), the inputs have
not changed (inputs current), what a runner reported (outcome), and who stands behind that report
(assurance).
"""
from datetime import datetime
import getpass
import json
import os
import re
import shlex
import stat
import time

from .common import Error, digest, packed, require, uid, utc, valid_text

OUTCOMES = ("passed", "failed", "skipped", "not_run", "error", "unknown")
COUNTS = ("collected", "executed", "passed", "failed", "errors", "skipped")
REQUIRED = {"outcome", "exit_code", "runner", "started", "ended", *COUNTS}
OPTIONAL = {"argv", "log_sha256", "attested", "suite", "execution_id", "selection", "configuration",
            "environment"}
SKEW_SECONDS = 30
MAX_LOG = 16 * 1024**2
HASH = re.compile(r"[a-f0-9]{64}\Z")
_ENV_ASSIGN = re.compile(r"[A-Za-z_][A-Za-z0-9_]*=.*\Z")
_BENIGN_ZERO_RE = re.compile(
    r"\b(?:0|zero|no|without)\s+(?:failures?|failed|errors?|failing)\b"
    r"|\b(?:failures?|failed|errors?)\s*[:=]\s*0\b",
    re.IGNORECASE,
)
_FAILURE_SIGNAL_RE = re.compile(
    r"\b(?:fail|failed|failing|failure|failures|error|errors|traceback)\b"
    r"|\b[a-z_][a-z0-9_]*(?:error|exception)\b"
    r"|\b(?:assertionerror|segfault|segmentation\s+fault|sigsegv|sigabrt|aborted|coredump)\b"
    r"|(?:^|\s)(?:panic|fatal|exception)\s*:",
    re.IGNORECASE | re.MULTILINE,
)
_FLAGS_WITH_VALUE = {"-k", "-m", "-c", "-o", "-W", "--rootdir", "--junitxml", "--maxfail", "-n", "-p"}


def is_failing_text(text):
    """Conservative failure/traceback detector for unstructured text and logs (R10).

    Benign zero-count phrases (e.g. '0 failures', 'no errors') are stripped before checking,
    so a log containing BOTH 'FAILURES'/traceback AND a harmless '0 failures' line still
    returns True, while '0 failures' alone returns False.
    """
    if text is None:
        return False
    cleaned = _BENIGN_ZERO_RE.sub(" ", str(text))
    return bool(_FAILURE_SIGNAL_RE.search(cleaned))


def text_outcome(text):
    """Conservative outcome for unstructured text: never returns 'passed' (R10)."""
    return "failed" if is_failing_text(text) else "unknown"


def timestamp(value):
    require(isinstance(value, str) and len(value) <= 64, "INVALID", "Invalid run time")
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        raise Error("INVALID", "Run times must be ISO 8601") from None
    require(parsed.tzinfo is not None, "INVALID", "Run times need a time zone")
    return parsed.timestamp()


def _read_log_bytes(path):
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, "rb") as stream:
            require(stat.S_ISREG(os.fstat(stream.fileno()).st_mode), "INVALID", "The log must be a regular file")
            raw = stream.read(MAX_LOG + 1)
    except OSError:
        raise Error("INVALID", "Cannot read the run log") from None
    require(len(raw) <= MAX_LOG, "INVALID", "The run log exceeds its limit")
    return raw


def log_digest(path):
    return digest(_read_log_bytes(path))


def report_conflicts(report, log_text=None):
    """Return internal conflict reasons between outcome, exit_code, counts, and log text (R09/R10)."""
    conflicts = []
    outcome = report["outcome"]
    exit_code = report["exit_code"]
    collected = report["collected"]
    executed = report["executed"]
    passed = report["passed"]
    failed = report["failed"]
    errors = report["errors"]
    skipped = report["skipped"]
    if outcome == "passed" and exit_code != 0:
        conflicts.append("outcome_exit_code_conflict")
    if outcome == "passed" and (failed > 0 or errors > 0):
        conflicts.append("outcome_counts_conflict")
    if outcome in ("failed", "error") and exit_code == 0 and failed == 0 and errors == 0:
        conflicts.append("claimed_failure_with_zero_counts")
    if executed != passed + failed + errors or collected != executed + skipped:
        conflicts.append("count_arithmetic_conflict")
    if log_text is not None and is_failing_text(log_text) and outcome in ("passed", "skipped", "not_run"):
        conflicts.append("log_failure_signal_conflict")
    return conflicts


def derived_outcome(report, log_text=None):
    """What the numbers and log support. Any failure or traceback signal beats a claimed pass."""
    log_failing = log_text is not None and is_failing_text(log_text)
    if (report["failed"] or report["errors"] or report["exit_code"] != 0
            or report["outcome"] in ("failed", "error") or log_failing):
        return "error" if report["errors"] or report["outcome"] == "error" else "failed"
    if (report["executed"] != report["passed"] + report["failed"] + report["errors"]
            or report["collected"] != report["executed"] + report["skipped"]):
        return "unknown"
    if not report["executed"]:
        return "skipped" if report["skipped"] else "not_run"
    return "passed" if report["outcome"] == "passed" else "unknown"


def _parse_env_string(value):
    if isinstance(value, dict):
        return {str(k): str(v) for k, v in value.items()}
    if isinstance(value, str):
        pairs = {}
        try:
            for token in shlex.split(value):
                if _ENV_ASSIGN.fullmatch(token):
                    k, v = token.split("=", 1)
                    pairs[k] = v
        except ValueError:
            return {}
        return pairs
    return {}


def _explicit_targets(words):
    """Extract explicit file or node-id targets from command arguments."""
    targets = []
    skip_next = False
    for token in words[1:]:
        if skip_next:
            skip_next = False
            continue
        if token in _FLAGS_WITH_VALUE:
            skip_next = True
            continue
        if token.startswith("-"):
            continue
        if "::" in token or token.endswith(".py") or "/" in token:
            targets.append(token)
    return targets


def _selection_matches_targets(targets, selection):
    if not targets or not selection:
        return True
    target_files = {t.split("::", 1)[0] for t in targets}
    for item in selection:
        item_file = item.split("::", 1)[0]
        if item in targets or item_file in target_files:
            continue
        if any(item_file.startswith(t.rstrip("/") + "/") for t in target_files):
            continue
        return False
    return True


def command_matches(command, argv, *, runner=None, environment=None, report_environment=None,
                    selection=None, expected_selection=None):
    """Verify executable, complete argument vector, exact ordering, environment, and selection (R08)."""
    if not isinstance(command, str) or not command.strip():
        return False
    if not isinstance(argv, (list, tuple)) or not argv or not all(isinstance(item, str) for item in argv):
        return False
    try:
        words = shlex.split(command)
    except ValueError:
        return False
    if not words:
        return False

    # Separate leading KEY=VAL environment assignments in command.
    cmd_env = []
    idx = 0
    while idx < len(words) and _ENV_ASSIGN.fullmatch(words[idx]):
        cmd_env.append(words[idx])
        idx += 1
    cmd_words = words[idx:]
    if not cmd_words:
        return False

    argv_list = list(argv)
    if cmd_env:
        if argv_list[0].rsplit("/", 1)[-1] == "env":
            # Verify `env KEY=VAL ... <cmd_words>` carries every leading assignment.
            argv_env = []
            aidx = 1
            while aidx < len(argv_list) and _ENV_ASSIGN.fullmatch(argv_list[aidx]):
                argv_env.append(argv_list[aidx])
                aidx += 1
            if set(cmd_env) > set(argv_env):
                return False
            argv_cmd = argv_list[aidx:]
        else:
            env_map = _parse_env_string(report_environment)
            expected_env = dict(pair.split("=", 1) for pair in cmd_env)
            if not all(env_map.get(k) == v for k, v in expected_env.items()):
                return False
            argv_cmd = argv_list
    else:
        argv_cmd = argv_list

    if not argv_cmd:
        return False

    # Verify executable and complete ordered argument vector.
    expected_exe = cmd_words[0]
    actual_exe = argv_cmd[0]
    if "/" in expected_exe:
        if actual_exe != expected_exe:
            return False
    elif actual_exe.rsplit("/", 1)[-1] != expected_exe:
        return False
    if argv_cmd[1:] != cmd_words[1:]:
        return False

    # Verify runner matches executable (or `python -m <runner>`).
    if runner is not None:
        if not isinstance(runner, str) or not runner:
            return False
        exe_base = actual_exe.rsplit("/", 1)[-1]
        runner_base = runner.rsplit("/", 1)[-1]
        if "/" in runner and runner != actual_exe:
            return False
        python_mod = (exe_base.startswith("python") and len(argv_cmd) >= 3
                      and argv_cmd[1] == "-m" and argv_cmd[2].split(".")[0] == runner_base)
        if runner_base != exe_base and not python_mod:
            return False

    # Verify environment consistency when both sides provide one.
    if environment is not None and report_environment is not None:
        if isinstance(report_environment, dict):
            if "name" in report_environment and report_environment["name"] != environment:
                return False
        elif report_environment != environment:
            return False

    # Verify selection when expected_selection or explicit command targets are provided.
    if expected_selection is not None:
        if selection is None or sorted(set(selection)) != sorted(set(expected_selection)):
            return False
    if selection is not None and not _selection_matches_targets(_explicit_targets(cmd_words), selection):
        return False

    return True


def parse_report(report, log=None, *, command=None, environment=None, expected_selection=None):
    require(isinstance(report, dict) and REQUIRED <= report.keys() <= REQUIRED | OPTIONAL,
            "INVALID", "Run report fields are incomplete or unknown")
    require(report["outcome"] in OUTCOMES, "INVALID", "Unknown run outcome")
    require(type(report["exit_code"]) is int and -255 <= report["exit_code"] <= 255, "INVALID", "Invalid exit code")
    for name in COUNTS:
        require(type(report[name]) is int and 0 <= report[name] <= 10**9, "INVALID", "Invalid test count")
    require(valid_text(report["runner"], 200), "INVALID", "Invalid runner")
    argv = report.get("argv", [])
    require(isinstance(argv, list) and len(argv) <= 100 and all(valid_text(a, 2000) for a in argv),
            "INVALID", "Invalid argument list")
    started, ended = timestamp(report["started"]), timestamp(report["ended"])
    require(started <= ended <= time.time() + SKEW_SECONDS,
            "INVALID", "Run times are out of order or in the future")
    for name, limit in (("suite", 200), ("execution_id", 200), ("configuration", 1000)):
        require(report.get(name) is None or valid_text(report[name], limit), "INVALID", "Invalid " + name)
    report_env = report.get("environment")
    if report_env is not None:
        if isinstance(report_env, dict):
            require(len(report_env) <= 50 and all(valid_text(k, 100) and valid_text(v, 500)
                                                  for k, v in report_env.items()),
                    "INVALID", "Invalid environment")
        else:
            require(valid_text(report_env, 1000), "INVALID", "Invalid environment")
    require(not str(report.get("suite", "")).startswith("unidentified:"), "INVALID", "Reserved suite id")
    selection = report.get("selection")
    require(selection is None or (isinstance(selection, list) and 0 < len(selection) <= 2000
                                  and all(valid_text(item, 500) for item in selection)),
            "INVALID", "Invalid test selection")
    require(type(report.get("attested", False)) is bool, "INVALID", "attested must be true or false")
    claimed = report.get("log_sha256")
    require(claimed is None or (isinstance(claimed, str) and HASH.fullmatch(claimed)), "INVALID", "Invalid log hash")
    raw_log = _read_log_bytes(log) if log is not None else None
    measured = digest(raw_log) if raw_log is not None else None
    require(measured is None or claimed is None or measured == claimed, "INVALID", "The log does not match the report")
    log_text = raw_log.decode("utf-8", errors="replace") if raw_log is not None else None
    if command is not None:
        require(command_matches(command, argv, runner=report["runner"], environment=environment,
                                report_environment=report_env, selection=selection,
                                expected_selection=expected_selection),
                "INVALID", "The reported arguments, runner, environment, or selection do not match the command")
    conflicts = report_conflicts(report, log_text=log_text)
    result = derived_outcome(report, log_text=log_text)
    stored = dict(report, argv=argv, log_sha256=measured or claimed, started_at=started, ended_at=ended,
                  result=result)
    if conflicts:
        stored["disputed"] = True
        stored["conflict_reasons"] = conflicts
    if measured is None:
        stored["assurance"] = "operator_asserted"
    else:
        stored["assurance"] = "local_operator_asserted" if report.get("attested") else "artifact_verified"
    return stored


def has_failure_signal(report=None, result=None, log=None):
    """True when any structured or unstructured field in a possibly malformed claim signals failure (R08)."""
    if is_failing_text(result):
        return True
    if isinstance(report, dict):
        if report.get("outcome") in ("failed", "error"):
            return True
        if isinstance(report.get("exit_code"), int) and report["exit_code"] != 0:
            return True
        if isinstance(report.get("failed"), int) and report["failed"] > 0:
            return True
        if isinstance(report.get("errors"), int) and report["errors"] > 0:
            return True
    if log is not None:
        try:
            raw = _read_log_bytes(log)
        except Error:
            return False
        if is_failing_text(raw.decode("utf-8", errors="replace")):
            return True
    return False


def _safe_text(value, limit, fallback="malformed"):
    if isinstance(value, str) and valid_text(value, limit):
        return value
    cleaned = "".join(ch for ch in str(value or fallback) if ch >= " " or ch in "\n\r\t")[:limit]
    return cleaned or fallback


def preserve_malformed_failure(ws, document, revision, command, environment, result, *,
                             report=None, log=None, reason="malformed_claim"):
    """Persist failure evidence when a malformed/mismatched observation claim carries failure signals (R08)."""
    from . import obligations
    from .scope import project_key
    from .store import advance, current, transaction

    if not has_failure_signal(report=report, result=result, log=log):
        return None
    with ws.writer(), ws.database() as db, transaction(db, write=True):
        base = current(db)
        row = db.execute(
            "SELECT path FROM visible_members WHERE g=? AND doc=? AND rev=? AND status='indexed'",
            (base, document, revision),
        ).fetchone()
        if not row:
            return None
        project = project_key(db, row["path"], base) or ""
        generation = advance(db, ws, "observed-malformed-failure", copy=True)
        event_id = uid()
        cmd_text = _safe_text(command, 2000, "unknown-command")
        env_text = _safe_text(environment, 1000, "unknown-environment")
        res_text = _safe_text(result, 1000, "malformed-failure")
        payload = {
            "malformed_claim": True,
            "claim_rejected": True,
            "rejection_reason": reason,
            "result": "error" if (isinstance(report, dict) and (report.get("outcome") == "error"
                                  or (isinstance(report.get("errors"), int) and report["errors"] > 0)))
                      else "failed",
            "disputed": True,
            "conflict_reasons": [reason],
            "raw_report": report if isinstance(report, dict) else None,
        }
        if isinstance(report, dict) and isinstance(report.get("suite"), str) and not report["suite"].startswith("unidentified:"):
            if valid_text(report["suite"], 200):
                payload["suite"] = report["suite"]
        db.execute(
            """INSERT INTO outcomes(id,rev,command,environment,result,actor,g,created,
               input_digest,input_scope,report) VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
            (event_id, revision, cmd_text, env_text, res_text, getpass.getuser(), generation, utc(),
             None, packed({"dependencies": None, "project": project or None}), packed(payload)),
        )
        obligation_report = None
        if "suite" in payload:
            obligation_report = {
                "suite": payload["suite"],
                "result": payload["result"],
                "ended_at": None,
                "collected": (report["collected"] if isinstance(report, dict)
                              and type(report.get("collected")) is int
                              and 0 <= report["collected"] <= 10**9 else None),
                "selection": (report["selection"] if isinstance(report, dict)
                              and isinstance(report.get("selection"), list)
                              and all(valid_text(item, 500) for item in report["selection"]) else None),
            }
        obligation_id, _, flags = obligations.record(
            db, generation=generation, project=project, command=cmd_text, environment=env_text,
            report=obligation_report, result=res_text, outcome_id=event_id,
            execution_id=(report.get("execution_id") if isinstance(report, dict)
                          and valid_text(report.get("execution_id"), 200) else None),
            disputed=True, dispute_reasons=(reason,), failing_override=True,
        )
        return {"preserved": True, "outcome_id": event_id, "obligation_id": obligation_id,
                "generation": generation, "flags": flags}


def validate_observation(ws, document, revision, command, environment, result,
                         report=None, log=None, *, expected_selection=None):
    """Validate structured report and command/argv; preserve failure evidence before raising INVALID (R08)."""
    if report is None:
        return None
    try:
        return parse_report(report, log, command=command, environment=environment,
                            expected_selection=expected_selection)
    except Error as error:
        if error.code == "INVALID":
            preserve_malformed_failure(
                ws, document, revision, command, environment, result,
                report=report, log=log, reason=str(error),
            )
        raise


def has_execution_occurrences_table(db):
    return bool(db.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='execution_occurrences'"
    ).fetchone())


def compare_execution_facts(existing_row, stored, report_digest, existing_report=None):
    """Compare a new report against an existing execution with the same execution_id (R09)."""
    if existing_row is None:
        return {"duplicate": False, "conflicting": False, "reasons": []}
    if existing_row["report_digest"] == report_digest:
        return {"duplicate": True, "conflicting": False, "reasons": []}
    reasons = []
    if existing_row["result"] != stored["result"]:
        reasons.append("outcome_conflict")
    if existing_row["log_sha256"] != stored.get("log_sha256"):
        reasons.append("log_conflict")
    if existing_row["environment"] != stored.get("environment", existing_row["environment"]):
        reasons.append("environment_conflict")
    existing_sel = json.loads(existing_row["selection"]) if existing_row["selection"] else None
    new_sel = sorted(set(stored["selection"])) if stored.get("selection") else None
    if existing_sel != new_sel:
        reasons.append("selection_conflict")
    if existing_report:
        if existing_report.get("exit_code") != stored.get("exit_code"):
            reasons.append("exit_code_conflict")
        if any(existing_report.get(c) != stored.get(c) for c in COUNTS):
            reasons.append("counts_conflict")
    if not reasons:
        reasons.append("report_digest_conflict")
    return {"duplicate": True, "conflicting": True, "reasons": reasons}


def record_execution_occurrence(db, *, project, execution_id, suite, environment, selection,
                                report_digest, input_digest, log_sha256, started, ended,
                                result, outcome_id, generation, is_duplicate=False,
                                is_disputed=False, dispute_reasons=()):
    """Record every execution occurrence (including duplicate execution_ids) when schema 7 table exists."""
    if not has_execution_occurrences_table(db):
        return None
    occ_id = uid()
    db.execute(
        """INSERT INTO execution_occurrences(
             id, project, execution_id, suite, environment, selection, report_digest,
             input_digest, log_sha256, started, ended, ingested, result, outcome, g,
             is_duplicate, is_disputed, dispute_reasons)
           VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (occ_id, project, execution_id, suite, environment,
         packed(sorted(set(selection))) if selection else None,
         report_digest, input_digest, log_sha256, started, ended, time.time(),
         result, outcome_id, generation, int(bool(is_duplicate)), int(bool(is_disputed)),
         packed(list(dispute_reasons)) if dispute_reasons else None),
    )
    return occ_id


def ingest_observation(db, ws, *, generation, project, revision, command, environment,
                       result, stored, report_digest, tested, dependencies):
    """Persist one observation, tracking duplicate/conflicting execution_ids and disputes (R09/R10)."""
    from . import obligations

    owner = project or ""
    execution_id = stored.get("execution_id") if stored else None
    repeated = None
    existing_report = None
    if stored and execution_id:
        repeated = db.execute(
            "SELECT * FROM executions WHERE project=? AND execution_id=?", (owner, execution_id)
        ).fetchone()
        if repeated:
            prev_out = db.execute("SELECT report FROM outcomes WHERE id=?", (repeated["outcome"],)).fetchone()
            if prev_out and prev_out["report"]:
                existing_report = json.loads(prev_out["report"])
    if stored and not repeated:
        repeated = db.execute(
            "SELECT * FROM executions WHERE project=? AND report_digest=?", (owner, report_digest)
        ).fetchone()
        if repeated:
            prev_out = db.execute("SELECT report FROM outcomes WHERE id=?", (repeated["outcome"],)).fetchone()
            if prev_out and prev_out["report"]:
                existing_report = json.loads(prev_out["report"])

    cmp_info = (compare_execution_facts(repeated, stored, report_digest, existing_report)
                if stored else {"duplicate": False, "conflicting": False, "reasons": []})
    internal_conflicts = list(stored.get("conflict_reasons", [])) if stored else []
    conflicting = cmp_info["conflicting"]
    dispute_reasons = list(dict.fromkeys([*cmp_info["reasons"], *internal_conflicts]))
    is_disputed = bool(conflicting or internal_conflicts)

    # Exact idempotent replay (identical report_digest, not internally disputed) returns existing receipt.
    if repeated and not conflicting and not internal_conflicts:
        return {
            "observation_id": repeated["outcome"],
            "generation": repeated["g"],
            "duplicate": True,
            "conflicting_report": False,
            "disputed": False,
            "execution_id": repeated["execution_id"],
            "obligation_id": None,
            "claimed": False,
            "flags": [],
            "verification": "verified" if repeated["input_digest"] else "incomplete",
            "assurance": stored["assurance"],
            "outcome": repeated["result"],
        }

    event_id = uid()
    if stored:
        stored_copy = dict(stored)
        if is_disputed:
            stored_copy["disputed"] = True
            stored_copy["conflict_reasons"] = dispute_reasons
        if conflicting:
            stored_copy["duplicate_execution_id"] = True
        report_json = packed(stored_copy)
    else:
        report_json = None

    db.execute(
        """INSERT INTO outcomes(id,rev,command,environment,result,actor,g,created,
           input_digest,input_scope,report) VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
        (event_id, revision, command, environment, result, getpass.getuser(), generation, utc(),
         tested, packed({"dependencies": dependencies, "project": project}), report_json),
    )

    if stored:
        effective_exec_id = execution_id or event_id
        suite_name = obligations.suite_of(stored, command)[0]
        selection = stored.get("selection")
        if not repeated:
            db.execute(
                "INSERT INTO executions VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (owner, effective_exec_id, suite_name, environment,
                 packed(sorted(set(selection))) if selection else None, report_digest, tested,
                 stored["log_sha256"], stored["started_at"], stored["ended_at"], time.time(),
                 stored["result"], event_id, generation),
            )
        record_execution_occurrence(
            db, project=owner, execution_id=effective_exec_id, suite=suite_name,
            environment=environment, selection=selection, report_digest=report_digest,
            input_digest=tested, log_sha256=stored["log_sha256"],
            started=stored["started_at"], ended=stored["ended_at"],
            result=stored["result"], outcome_id=event_id, generation=generation,
            is_duplicate=bool(repeated), is_disputed=is_disputed, dispute_reasons=dispute_reasons,
        )
    else:
        effective_exec_id = None

    obligation_id, claimed, flags = obligations.record(
        db, generation=generation, project=owner, command=command, environment=environment,
        report=stored, result=result, outcome_id=event_id, execution_id=effective_exec_id,
        disputed=is_disputed, dispute_reasons=dispute_reasons,
    )
    if stored:
        outcome_val = stored["result"]
    else:
        outcome_val = text_outcome(result)
    return {
        "observation_id": event_id,
        "generation": generation,
        "duplicate": bool(repeated),
        "conflicting_report": conflicting,
        "disputed": is_disputed,
        "dispute_reasons": dispute_reasons,
        "execution_id": effective_exec_id,
        "obligation_id": obligation_id,
        "claimed": claimed,
        "flags": flags,
        "verification": "verified" if tested else "incomplete",
        **({"checked": "dependency_set_verified"} if tested else {}),
        "assurance": stored["assurance"] if stored else "operator_asserted",
        "outcome": outcome_val,
    }


def list_disputed_executions(db, project=None):
    """Return all disputed execution occurrences across schema 6 (outcomes) and schema 7 (execution_occurrences)."""
    results = []
    seen_outcomes = set()
    if has_execution_occurrences_table(db):
        rows = db.execute(
            """SELECT * FROM execution_occurrences
               WHERE (? IS NULL OR project=?) AND (is_disputed=1 OR is_duplicate=1)
               ORDER BY g, id""",
            (project, project),
        ).fetchall()
        for row in rows:
            seen_outcomes.add(row["outcome"])
            results.append({
                "occurrence_id": row["id"],
                "project": row["project"],
                "execution_id": row["execution_id"],
                "suite": row["suite"],
                "environment": row["environment"],
                "result": row["result"],
                "outcome_id": row["outcome"],
                "generation": row["g"],
                "is_duplicate": bool(row["is_duplicate"]),
                "is_disputed": bool(row["is_disputed"]),
                "dispute_reasons": json.loads(row["dispute_reasons"]) if row["dispute_reasons"] else [],
            })
    # Also scan outcomes for schema 6 compatibility or malformed claims recorded directly.
    for row in db.execute("SELECT * FROM outcomes WHERE report IS NOT NULL ORDER BY g, id"):
        if row["id"] in seen_outcomes:
            continue
        rep = json.loads(row["report"])
        if not (rep.get("disputed") or rep.get("duplicate_execution_id") or rep.get("malformed_claim")):
            continue
        scope_data = json.loads(row["input_scope"]) if row["input_scope"] else {}
        row_proj = scope_data.get("project") or ""
        if project is not None and row_proj != project:
            continue
        results.append({
            "occurrence_id": row["id"],
            "project": row_proj,
            "execution_id": rep.get("execution_id"),
            "suite": rep.get("suite"),
            "environment": row["environment"],
            "result": rep.get("result", "unknown"),
            "outcome_id": row["id"],
            "generation": row["g"],
            "is_duplicate": bool(rep.get("duplicate_execution_id")),
            "is_disputed": bool(rep.get("disputed")),
            "dispute_reasons": rep.get("conflict_reasons", []),
        })
    return results
