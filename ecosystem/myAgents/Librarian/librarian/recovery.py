"""Read evidence about interrupted moves and reconcile the durable journal."""
from .common import require
from .moves import assert_filing_disabled, event, final_publish, pair, persist_result, plan_record, reversed_item
from .store import transaction


def recover(ws, identifier):
    assert_filing_disabled(ws)
    with ws.writer(), ws.database() as db, ws.source() as source:
        row, body = plan_record(db, ws, identifier)
        state = row["state"]
        if state in ("committed", "rolled_back", "reconciled_partial", "rollback_pending"):
            return {"plan_id": identifier, "state": state,
                    "operations": dict(db.execute("SELECT seq,state FROM operations WHERE plan=?",
                                                  (identifier,)))}
        require(state in ("applying", "needs_recovery", "rolling_back", "rollback_conflict"),
                "CONFLICT", "Plan has no interrupted journal to recover")
        revert = state in ("rolling_back", "rollback_conflict")
        states = dict(db.execute("SELECT seq,state FROM operations WHERE plan=?", (identifier,)))
        conflict = []
        with transaction(db, write=True):
            for seq, item in enumerate(body["moves"]):
                if revert and states[seq] not in ("applied", "rollback-intent", "rolled_back"):
                    continue
                oriented = reversed_item(item) if revert else item
                observation = pair(source, oriented)
                if observation == ("absent", "matches"):
                    allowed = states[seq] in (("rollback-intent", "rolled_back") if revert
                                              else ("apply-intent", "applied"))
                    new_state = "rolled_back" if revert else "applied"
                elif observation == ("matches", "absent"):
                    allowed = states[seq] not in (("rolled_back",) if revert else ("applied",))
                    new_state = "applied" if revert else "unapplied"
                else:
                    allowed, new_state = False, None
                if not allowed:
                    conflict.append({"path": oriented["src"], "target": oriented["dst"],
                                     "source_observation": observation[0], "target_observation": observation[1]})
                else:
                    persist_result(db, identifier, seq, new_state, observation)
            if conflict:
                failure = "rollback_conflict" if revert else "needs_recovery"
                db.execute("UPDATE plans SET state=? WHERE id=?", (failure, identifier))
                event(db, identifier, "observations-conflict")
        if conflict:
            return {"plan_id": identifier, "state": failure, "conflicts": conflict}
        return final_publish(ws, db, identifier, body, "rollback" if revert else "apply", lambda *_: None)
