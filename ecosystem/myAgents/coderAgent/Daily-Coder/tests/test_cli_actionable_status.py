"""CLI must not propose approval or replay without a real pending gate."""
import json
import uuid

from daily_coder import cli
from daily_coder.state_store import StateStore


def test_invalid_run_id_and_missing_approval_are_actionable(tmp_path,monkeypatch,capsys):
    monkeypatch.setattr(cli,"runtime",lambda:tmp_path)
    assert cli.main(["status","missing-run"])==3
    assert json.loads(capsys.readouterr().out)["error"]=="run_not_found"
    run=str(uuid.uuid4())
    StateStore(tmp_path/"state.sqlite").create(run,"hello",str(tmp_path),"pin",run+":create")
    assert cli.main(["approve",run,"--kind","plan","--actor","test"])==3
    assert json.loads(capsys.readouterr().out)["error"]=="approval_unavailable"
    store=StateStore(tmp_path/"state.sqlite")
    store.set_status(run,"RECONCILIATION_REQUIRED")
    assert cli.main(["resume",run])==3
    assert json.loads(capsys.readouterr().out)["error"]=="reconciliation_required"
