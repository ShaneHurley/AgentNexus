from argparse import Namespace
from unittest.mock import patch
from ide_bridge import research_forge


def test_mock_resume_maps_same_as_mock_run():
    args = Namespace(run_id="run-1", answer=[], live=False, cwd=".", mark_simulated=True)
    with patch.object(research_forge, "which", return_value="research-forge"), patch.object(research_forge, "run_command", return_value=0):
        assert research_forge.cmd_resume(args) == 1
        args.mark_simulated = False
        assert research_forge.cmd_resume(args) == 0
        args.live = True
        assert research_forge.cmd_resume(args) == 0


def test_supervised_bridge_delegates_run_and_resume_to_same_boundary():
    args = Namespace(supervisor_dir="/tmp/supervisor", dry_run=False)
    with patch("ide_bridge.supervised.execute", return_value=3) as execute:
        assert research_forge.cmd_run(args) == 3
        execute.assert_called_once_with(args, "research-forge")
        execute.reset_mock()
        assert research_forge.cmd_resume(args) == 3
        execute.assert_called_once_with(args, "research-forge", resume=True)


def test_real_supervised_rf_bridge_persists_shared_status(tmp_path, capsys):
    import json
    from agent_core.supervisor import Supervisor
    from ide_bridge.supervised import execute
    args = Namespace(supervisor_dir=str(tmp_path / "supervisor"),
                     cwd=str(tmp_path), session_id=None,
                     request=json.dumps({"topic": "bounded research"}), live=False,
                     mark_simulated=True)
    assert execute(args, "research-forge") == 3
    row = json.loads(capsys.readouterr().out)
    assert row["status"] == "WAITING_HUMAN"
    assert Supervisor(args.supervisor_dir).status(row["legacy_id"])["run_id"] == row["run_id"]


def test_supervised_live_resume_uses_persisted_live_pin(capsys):
    from ide_bridge.supervised import execute
    args=Namespace(supervisor_dir="/tmp/state",run_id="run",answer=[],live=False,mark_simulated=True)
    with patch("agent_core.supervisor.Supervisor") as service, patch("ide_bridge.cli.cmd_doctor",return_value=0) as doctor:
        service.return_value.status.return_value={"engine":"daily-coder","live":True}
        service.return_value.execute.return_value={"status":"COMPLETE","live":True}
        assert execute(args,"daily-coder",resume=True)==0
        assert doctor.call_count == 1
        assert doctor.call_args.args[0].supervisor_dir == "/tmp/state" or doctor.call_args.args[0].supervisor_dir == "/private/tmp/state"


def test_supervised_explicit_token_limit_reaches_supervisor(tmp_path):
    from ide_bridge.supervised import execute
    args = Namespace(supervisor_dir=str(tmp_path), session_id="session", repo=str(tmp_path),
                     cwd=str(tmp_path), request="bounded repair", live=True,
                     provider="codex_cli", limit_tokens=400000, mark_simulated=True)
    with patch("agent_core.supervisor.Supervisor") as service, patch("ide_bridge.cli.cmd_doctor",return_value=0):
        service.return_value.create_run.return_value = {"run_id": "run"}
        service.return_value.execute.return_value = {"status": "WAITING_HUMAN", "live": True}
        execute(args, "daily-coder")
        assert service.return_value.create_run.call_args.kwargs["limit_tokens"] == 400000


def test_supervised_invalid_limit_never_constructs_supervisor():
    import pytest
    from ide_bridge.supervised import execute
    for limit in (0, -1, True, "400000"):
        args = Namespace(limit_tokens=limit)
        with patch("agent_core.supervisor.Supervisor") as service:
            with pytest.raises(ValueError, match="positive integer"):
                execute(args, "daily-coder")
            service.assert_not_called()


def test_supervised_resume_cannot_change_token_limit():
    import pytest
    from ide_bridge.supervised import execute
    with patch("agent_core.supervisor.Supervisor") as service:
        with pytest.raises(ValueError, match="immutable"):
            execute(Namespace(limit_tokens=400000), "daily-coder", resume=True)
        service.assert_not_called()


def test_dc_run_parser_accepts_supervised_token_ceiling():
    import argparse
    from ide_bridge.daily_coder import register
    parser = argparse.ArgumentParser()
    register(parser.add_subparsers(dest="command", required=True))
    args = parser.parse_args(["daily-coder", "run", "--request", "repair",
                              "--supervisor-dir", "/tmp/state", "--limit-tokens", "400000"])
    assert args.limit_tokens == 400000


def test_native_dc_rejects_ignored_token_limit():
    import pytest
    from ide_bridge.daily_coder import cmd_run
    with pytest.raises(ValueError, match="requires --supervisor-dir"):
        cmd_run(Namespace(supervisor_dir=None, limit_tokens=400000))


def test_persisted_live_readiness_failure_blocks_resume_in_selected_store(tmp_path,capsys):
    from ide_bridge.supervised import execute
    import json
    args=Namespace(supervisor_dir=str(tmp_path/'selected'),run_id='live-saved',answer=[],live=False,mark_simulated=True)
    def blocked(preview):
        assert preview.supervisor_dir==str((tmp_path/'selected').resolve())
        assert preview.run=='live-saved'
        print(json.dumps({'live_readiness':{'ready':False,'blockers':['worker_not_ready']}}))
        return 3
    with patch('agent_core.supervisor.Supervisor') as service, patch('ide_bridge.cli.cmd_doctor',side_effect=blocked) as doctor:
        service.return_value.status.return_value={'engine':'daily-coder','live':True}
        assert execute(args,'daily-coder',resume=True)==3
        service.return_value.execute.assert_not_called()
        doctor.assert_called_once()
    assert json.loads(capsys.readouterr().out)['live'] is True


def test_persisted_mock_not_promoted_by_caller_live(tmp_path):
    from ide_bridge.supervised import execute
    args=Namespace(supervisor_dir=str(tmp_path),run_id='mock',answer=[],live=True,mark_simulated=True)
    with patch('agent_core.supervisor.Supervisor') as service, patch('ide_bridge.cli.cmd_doctor') as doctor:
        service.return_value.status.return_value={'engine':'daily-coder','live':False}
        service.return_value.execute.return_value={'status':'SIMULATED','live':False}
        execute(args,'daily-coder',resume=True)
        doctor.assert_not_called()


def test_missing_run_fails_before_readiness_or_execution(tmp_path):
    import pytest
    from ide_bridge.supervised import execute
    args=Namespace(supervisor_dir=str(tmp_path),run_id='missing',answer=[],live=False)
    with patch('agent_core.supervisor.Supervisor') as service, patch('ide_bridge.cli.cmd_doctor') as doctor:
        service.return_value.status.side_effect=KeyError('missing')
        with pytest.raises(KeyError):execute(args,'daily-coder',resume=True)
        doctor.assert_not_called();service.return_value.execute.assert_not_called()
