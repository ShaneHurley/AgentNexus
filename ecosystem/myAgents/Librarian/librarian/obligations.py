"""Failures to be dealt with. A report nobody can verify may claim to fix one, never close it."""
import getpass
import json

from .common import Error, fingerprint, packed, require, uid, utc, valid_text
from .observations import is_failing_text, text_outcome
from .store import advance, transaction

UNRESOLVED = ("open", "resolution_claimed", "waived")


def _has_column(db, table, column):
    return column in {row[1] for row in db.execute(f"PRAGMA table_info({table})")}


def _obligation_version(db, row):
    if "version" in row.keys() and row["version"] is not None:
        return int(row["version"])
    count = db.execute("SELECT count(*) FROM resolution_events WHERE obligation=?", (row["id"],)).fetchone()[0]
    return 1 + count


def suite_of(report, command):
    """(suite identity, flags). A command string alone never identifies a suite for a claim."""
    if report and report.get("suite"):
        return report["suite"], []
    return "unidentified:" + fingerprint([command])[:12], ["unidentified_suite"]


def _unresolved(db, project, suite, environment):
    return db.execute("""SELECT * FROM obligations WHERE project=? AND suite=? AND environment=?
      AND state IN ('open','resolution_claimed','waived')""", (project, suite, environment)).fetchone()


def _event(db, obligation, kind, generation, reason, execution=None, expected=None, expected_version=None):
    if _has_column(db, "resolution_events", "expected_version"):
        db.execute("INSERT INTO resolution_events VALUES(?,?,?,?,?,?,?,?,?,?)",
                   (uid(), obligation, kind, execution, reason, getpass.getuser(), expected,
                    generation, utc(), expected_version))
    else:
        db.execute("INSERT INTO resolution_events VALUES(?,?,?,?,?,?,?,?,?)",
                   (uid(), obligation, kind, execution, reason, getpass.getuser(), expected, generation, utc()))


def _merged(left, right):
    """None means the whole suite."""
    if left is None or right is None:
        return None
    return sorted(set(json.loads(left)) | set(json.loads(right)))


def _update_obligation(db, row, *, state, generation, expected_version=None, selection=None,
                       failed_count=None, failed_ended=None, update_failure_fields=False):
    cur_ver = _obligation_version(db, row) if expected_version is None else expected_version
    has_ver = _has_column(db, "obligations", "version")
    sets = ["state=?", "g=?"]
    params = [state, generation]
    if update_failure_fields:
        sets.extend(["selection=?", "failed_count=?", "failed_ended=?"])
        params.extend([selection, failed_count, failed_ended])
    if has_ver:
        sets.append("version=version+1")
    where = "id=? AND state=?"
    params.extend([row["id"], row["state"]])
    if has_ver:
        where += " AND version=?"
        params.append(cur_ver)
    cur = db.execute(f"UPDATE obligations SET {','.join(sets)} WHERE {where}", params)
    require(cur.rowcount == 1, "CONFLICT", "The obligation changed concurrently")
    return cur_ver + 1


def record(db, *, generation, project, command, environment, report, result, outcome_id,
           execution_id=None, disputed=False, dispute_reasons=(), failing_override=False):
    """Apply one observation. Returns (obligation id or None, claimed, flags)."""
    suite, flags = suite_of(report, command)
    deselected = bool(report and report.get("collected") is not None and report.get("executed") is not None
                      and report["collected"] > report["executed"] + (report.get("skipped") or 0))
    partial = bool(report and (report.get("skipped", 0) > 0 or report.get("result") == "skipped" or deselected))
    if partial:
        flags = [*flags, "partial_test_run"]
    is_disputed = bool(disputed or (report and report.get("disputed")))
    if is_disputed and "disputed_observation" not in flags:
        flags = [*flags, "disputed_observation"]
    failing = failing_override or (report["result"] in ("failed", "error") if report else is_failing_text(result))
    selection = packed(sorted(set(report["selection"]))) if report and report.get("selection") else None
    held = _unresolved(db, project, suite, environment)
    has_ver = _has_column(db, "obligations", "version")

    if failing:
        ended = report["ended_at"] if report else None
        count = report["collected"] if report else None
        if not held:
            identifier = uid()
            init_ver = 2 if is_disputed else 1
            if has_ver:
                db.execute("INSERT INTO obligations VALUES(?,?,?,?,?,?,?,'open',?,?,?,?)",
                           (identifier, project, suite, environment, selection, count, ended,
                            outcome_id, generation, utc(), init_ver))
            else:
                db.execute("INSERT INTO obligations VALUES(?,?,?,?,?,?,?,'open',?,?,?)",
                           (identifier, project, suite, environment, selection, count, ended,
                            outcome_id, generation, utc()))
            if is_disputed:
                detail = ", ".join(dispute_reasons) if dispute_reasons else "conflicting observation"
                _event(db, identifier, "dispute", generation, f"Disputed failure observation: {detail}",
                       execution_id, "open", 1)
            return identifier, False, flags
        cur_ver = _obligation_version(db, held)
        merged = _merged(held["selection"], selection)
        ended = None if ended is None or held["failed_ended"] is None else max(ended, held["failed_ended"])
        counts = [value for value in (count, held["failed_count"]) if value is not None]
        kind = "reopening" if held["state"] != "open" else ("dispute" if is_disputed else "failure")
        reason = "A newer failure was recorded" if kind == "reopening" else "Another failure occurrence was recorded"
        if is_disputed and dispute_reasons:
            reason = f"{reason} (disputed: {', '.join(dispute_reasons)})"
        _event(db, held["id"], kind, generation, reason, execution_id, held["state"], cur_ver)
        _update_obligation(
            db, held, state="open", generation=generation, expected_version=cur_ver,
            selection=None if merged is None else packed(merged),
            failed_count=max(counts, default=None), failed_ended=ended,
            update_failure_fields=True,
        )
        return held["id"], False, flags

    if is_disputed:
        detail = ", ".join(dispute_reasons) if dispute_reasons else "conflicting observation"
        if held:
            cur_ver = _obligation_version(db, held)
            target_state = "open" if held["state"] != "open" else held["state"]
            kind = "reopening" if held["state"] != "open" else "dispute"
            _event(db, held["id"], kind, generation, f"Conflicting or disputed report: {detail}",
                   execution_id, held["state"], cur_ver)
            _update_obligation(db, held, state=target_state, generation=generation, expected_version=cur_ver)
            return held["id"], False, flags
        identifier = uid()
        if has_ver:
            db.execute("INSERT INTO obligations VALUES(?,?,?,?,?,?,?,'open',?,?,?,2)",
                       (identifier, project, suite, environment, selection,
                        report["collected"] if report else None,
                        report["ended_at"] if report else None, outcome_id, generation, utc()))
        else:
            db.execute("INSERT INTO obligations VALUES(?,?,?,?,?,?,?,'open',?,?,?)",
                       (identifier, project, suite, environment, selection,
                        report["collected"] if report else None,
                        report["ended_at"] if report else None, outcome_id, generation, utc()))
        _event(db, identifier, "dispute", generation, f"Conflicting or disputed report: {detail}",
               execution_id, "open", 1)
        return identifier, False, flags

    if not report or report["result"] != "passed":
        out = report["result"] if report else text_outcome(result)
        if out in ("unknown", "not_run", "skipped") and f"outcome_{out}" not in flags:
            flags = [*flags, f"outcome_{out}"]
        return (held["id"] if held else None), False, flags

    if not held:
        return None, False, flags

    # A self-reported or disputed pass never discharges an obligation with unresolved disputes.
    has_dispute = bool(db.execute(
        "SELECT 1 FROM resolution_events WHERE obligation=? AND kind='dispute' LIMIT 1",
        (held["id"],),
    ).fetchone())
    if has_dispute:
        flags = [*flags, "disputed_observation"]
        return held["id"], False, flags

    failed = None if held["selection"] is None else set(json.loads(held["selection"]))
    passed = None if selection is None else set(json.loads(selection))
    covers = passed is None or (failed is not None and failed <= passed)
    executed = report.get("executed") or 0
    if failed is None and passed is None and (held["failed_count"] or 0) > executed:
        covers = False
    if failed is not None and passed is None and len(failed) > executed:
        covers = False
    if executed == 0:
        covers = False
    claimable = (report.get("suite") and not partial and covers and report.get("inputs_predate_run") is True
                 and held["failed_ended"] is not None and report["started_at"] > held["failed_ended"])
    if not claimable:
        return held["id"], False, flags
    if held["state"] == "open":
        cur_ver = _obligation_version(db, held)
        _event(db, held["id"], "claim", generation, "A matching manual pass was reported",
               execution_id, held["state"], cur_ver)
        _update_obligation(db, held, state="resolution_claimed", generation=generation, expected_version=cur_ver)
        return held["id"], True, flags
    return held["id"], False, flags


def resolve(ws, identifier, kind, reason, expected_state=None, expected_version=None):
    """Operator decision bound to (obligation_id, expected_state, expected_version) in one transaction (R11)."""
    require(kind in ("waiver", "invalidation") and valid_text(reason, 2000) and valid_text(identifier, 64),
            "INVALID", "An obligation decision needs its id and a reason")
    require(expected_state in UNRESOLVED and type(expected_version) is int and expected_version >= 1,
            "INVALID", "Obligation disposition must specify valid expected_state and expected_version")
    state = "waived" if kind == "waiver" else "invalidated"
    with ws.writer(), ws.database() as db, transaction(db, write=True):
        row = db.execute("SELECT * FROM obligations WHERE id=?", (identifier,)).fetchone()
        require(row, "NOT_FOUND", "Unknown obligation")
        cur_ver = _obligation_version(db, row)
        require(row["state"] in UNRESOLVED and row["state"] != state, "CONFLICT",
                "The obligation is not in a state that allows this")
        require(row["state"] == expected_state and cur_ver == expected_version, "CONFLICT",
                "The obligation has changed. Read it again.")
        generation = advance(db, ws, "obligation-" + kind, copy=True)
        _event(db, identifier, kind, generation, reason, expected=row["state"], expected_version=cur_ver)
        new_ver = _update_obligation(db, row, state=state, generation=generation, expected_version=cur_ver)
        return {"obligation_id": identifier, "state": state, "version": new_ver, "generation": generation}


def _applicability(row, target_project):
    if row["project"] == "":
        return "unknown"
    if target_project is None:
        return "unknown" if row["suite"].startswith("unidentified:") else "relevant"
    if row["project"] == target_project:
        return "unknown" if row["suite"].startswith("unidentified:") else "relevant"
    return "unrelated"


def summary(db, project=None, shared=True):
    """The current risk summary: unresolved failures first, then recorded dispositions."""
    rows = db.execute("""SELECT * FROM obligations
      WHERE (? IS NULL OR project=? OR (? AND project=''))
      ORDER BY CASE state WHEN 'open' THEN 0 WHEN 'resolution_claimed' THEN 1
        WHEN 'waived' THEN 2 ELSE 3 END, opened DESC, id""", (project, project, shared)).fetchall()
    return [{"obligation_id": row["id"], "project": row["project"], "suite": row["suite"],
             "environment": row["environment"], "state": row["state"],
             "version": _obligation_version(db, row),
             "applicability": _applicability(row, project)} for row in rows]


def assess_obligations(db, project=None, *, task_kind="release", shared=True):
    """Evaluate obligations, partial runs, and disputes for release vs repair decisions (R06)."""
    require(task_kind in ("release", "repair"), "INVALID", "task_kind must be 'release' or 'repair'")
    all_rows = db.execute(
        """SELECT * FROM obligations
           ORDER BY CASE state WHEN 'open' THEN 0 WHEN 'resolution_claimed' THEN 1
             WHEN 'waived' THEN 2 ELSE 3 END, opened DESC, id"""
    ).fetchall()
    relevant_failures, unrelated_failures, unknown_applicability, waived = [], [], [], []
    for row in all_rows:
        app = _applicability(row, project)
        has_dispute = bool(db.execute(
            "SELECT 1 FROM resolution_events WHERE obligation=? AND kind='dispute' LIMIT 1",
            (row["id"],),
        ).fetchone())
        entry = {
            "obligation_id": row["id"],
            "project": row["project"],
            "suite": row["suite"],
            "environment": row["environment"],
            "state": row["state"],
            "version": _obligation_version(db, row),
            "applicability": app,
            "disputed": has_dispute,
        }
        if row["state"] == "waived":
            if app != "unrelated":
                waived.append(entry)
            continue
        if row["state"] not in ("open", "resolution_claimed"):
            continue
        if app == "unrelated":
            unrelated_failures.append(entry)
        elif app == "unknown":
            if shared or row["project"] == project or project is None:
                unknown_applicability.append(entry)
            if row["project"] == project:
                relevant_failures.append(entry)
        else:
            relevant_failures.append(entry)

    # Surface partial runs and unknown outcomes from recent outcomes/executions in scope.
    partial_runs, unknown_outcomes = [], []
    seen_suites = set()
    for row in db.execute(
        """SELECT e.project, e.execution_id, e.suite, e.environment, e.result, e.g, o.report
           FROM executions e JOIN outcomes o ON o.id=e.outcome
           WHERE (? IS NULL OR e.project IN (?, ''))
           ORDER BY e.g DESC, e.execution_id LIMIT 200""", (project, project),
    ):
        key = (row["project"], row["suite"], row["environment"])
        if key in seen_suites:
            continue
        seen_suites.add(key)
        rep = json.loads(row["report"]) if row["report"] else {}
        if rep.get("skipped", 0) > 0 or row["result"] == "skipped":
            partial_runs.append({
                "project": row["project"], "suite": row["suite"], "environment": row["environment"],
                "execution_id": row["execution_id"], "skipped": rep.get("skipped", 0),
                "executed": rep.get("executed", 0), "collected": rep.get("collected", 0),
                "result": row["result"],
            })
        elif row["result"] in ("unknown", "not_run"):
            unknown_outcomes.append({
                "project": row["project"], "suite": row["suite"], "environment": row["environment"],
                "execution_id": row["execution_id"], "result": row["result"],
            })

    warnings = []
    if relevant_failures:
        warnings.append("relevant_test_failure")
    if unknown_applicability or unknown_outcomes:
        warnings.append("unknown_applicability")
    if partial_runs:
        warnings.append("partial_test_run")
    if waived:
        warnings.append("waived_test_failure")

    release_blocked = bool(relevant_failures or unknown_applicability)
    complete_validation = not (relevant_failures or unknown_applicability or partial_runs
                               or unknown_outcomes or waived)
    permitted = (task_kind == "repair") or not release_blocked
    if task_kind == "repair" and release_blocked:
        label = "repair_task_permitted_release_blocked"
    elif release_blocked:
        label = "release_blocked_by_failure"
    elif partial_runs or unknown_outcomes:
        label = "partial_or_unknown_validation"
    else:
        label = None

    return {
        "project": project,
        "task_kind": task_kind,
        "permitted": permitted,
        "release_blocked": release_blocked,
        "repair_permitted": True,
        "repair_label": label,
        "complete_validation": complete_validation,
        "relevant_failures": relevant_failures,
        "unrelated_failures": unrelated_failures,
        "unknown_applicability": unknown_applicability,
        "partial_runs": partial_runs,
        "unknown_outcomes": unknown_outcomes,
        "waived": waived,
        "warnings": warnings,
    }


def listing(db, ws, project=None):
    result = []
    has_exp_ver = _has_column(db, "resolution_events", "expected_version")
    cols = "kind,execution,reason,actor,expected_state,created" + (",expected_version" if has_exp_ver else "")
    for row in db.execute("""SELECT * FROM obligations WHERE (? IS NULL OR project=? OR project='')
      ORDER BY opened DESC, id""", (project, project)):
        entry = dict(row)
        entry["version"] = _obligation_version(db, row)
        entry["applicability"] = _applicability(row, project)
        entry["selection"] = None if row["selection"] is None else json.loads(row["selection"])
        entry["events"] = [dict(item) for item in db.execute(
            f"SELECT {cols} FROM resolution_events WHERE obligation=? ORDER BY g, created", (row["id"],))]
        result.append(entry)
    return {"obligations": result}
