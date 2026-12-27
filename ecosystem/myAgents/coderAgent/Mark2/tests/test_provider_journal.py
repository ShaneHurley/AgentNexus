"""Deterministic local subprocesses only. No real provider or remote outcome lookup."""
import json
from pathlib import Path
import threading
import time

import pytest

from mark2.cli import main
from mark2.dispatch import invoke_role
from mark2.errors import Mark2Error
from mark2.provider_journal import evidence, latest, InvocationJournal
from mark2.providers.base import ProviderError
from mark2.recovery import reconcile_provider
from mark2.util import digest

from .conftest import authorized
from .test_codex_transport import pinned
from .test_dispatch import worker_packet
from .test_provider_lifecycle import selected_route, observation

VERSION = "codex-cli 0.164.0-alpha.11.1"
KEY = "provider:journal-fixture"


@pytest.fixture(autouse=True)
def isolate_lock(tmp_path, monkeypatch):
    monkeypatch.setattr("mark2.providers.codex_subscription._dispatch_state_directory", lambda:tmp_path/"dispatch-state")


def setup(project, tmp_path, mode="partial", *, tool=False, handoff=False, judgment=False):
    marker = tmp_path/"processes.jsonl"
    body = '''import sys,json,time,os
if sys.argv[1:]==['--version']: print(VERSION)
elif sys.argv[1:]==['login','status']: print('Logged in using ChatGPT')
else:
    with open(MARKER,'a') as stream: stream.write(json.dumps({'cwd':os.getcwd()})+'\\n')
    payload=json.loads(sys.stdin.read()); ctx=payload['input_packet']
    def emit(value): print(json.dumps(value),flush=True)
    if MODE=='silent': time.sleep(20)
    else:
        emit({'type':'thread.started','thread_id':'thread-1'})
        emit({'type':'turn.started','thread_id':'other-thread' if MODE=='mismatch' else 'thread-1','turn_id':'turn-1'})
        emit({'type':'item.completed','item':{'type':'reasoning','text':'NEVER_RETAIN_REASONING_BODY'}})
        print('Authorization: Bearer NEVER_RETAIN_CREDENTIAL_VALUE',file=sys.stderr,flush=True)
        if MODE=='partial': time.sleep(20)
        elif MODE=='malformed': print('{private malformed body',flush=True)
        elif MODE=='failure': raise SystemExit(7)
        elif MODE=='overflow': print('x'*12000,flush=True)
        else:
            output={'schema':'worker-result/v1','task_id':ctx['task_id'],'status':'PARTIAL','base_snapshot':ctx['snapshot'],
                    'result_snapshot':ctx['snapshot'],'changed_paths':[],'diff_ref':None,'criterion_results':[],
                    'tool_receipts':[],'checks':[],'deviations':[],'unknowns':['verification not performed'],
                    'usage':{'tokens':None,'cash_usd':None},'next_action':'Inspect this proposal'}
            if ctx['output_contract']=='worker-result/v2':
                p=ctx['input']['packet']
                output.update(schema='worker-result/v2',status='READY_FOR_VERIFICATION',changed_paths=['value.txt'],
                              **{k:p[k] for k in ('project_id','run_id','work_item_id','plan_hash','authorization_ref')})
                output['criterion_results']=[{'id':c['id'],'status':'pending_verification','evidence_refs':[]} for c in p['acceptance_criteria']]
            if ctx['output_contract']=='implementation-judgment/v1':
                p=ctx['input']['packet']
                output={'schema':'implementation-judgment/v1','status':'READY_FOR_VERIFICATION','changed_paths':['value.txt'],
                        'criterion_results':[{'id':c['id'],'status':'pending_verification'} for c in p['acceptance_criteria']],
                        'unresolved_issues':[],'next_action':'Coordinator verifies'}
            if MODE=='judgment_issues': output['unresolved_issues']=['Unfinished implementation']
            if MODE=='schema': output={'invalid_role_output':True}
            if MODE=='sensitive': output['api_key']='NEVER_RETAIN_RESPONSE_CREDENTIAL'
            if MODE=='json_reasoning':
                emit({'type':'item.completed','item':{'type':'agent_message','text':json.dumps({'reasoning':'NEVER_RETAIN_JSON_REASONING'})}})
            if MODE=='nested': output['criterion_results']=[{'id':'AC-01','status':'satisfied','evidence_refs':[],'reasoning':'NEVER_RETAIN_NESTED_REASONING'}]
            calls=[{'name':'patch.apply','arguments_json':json.dumps({'path':'value.txt','before_hash':BEFORE,'content':'RECOVERED_TOOL_MUST_NOT_EXECUTE\\n'}),'call_id':'call-1'}] if TOOL else []
            emit({'type':'item.completed','item':{'type':'agent_message','text':json.dumps({'version':'anx_codex_role_v2','output_json':None if TOOL else json.dumps(output),'tool_calls':calls})}})
            emit({'type':'turn.completed','thread_id':'thread-1','turn_id':'turn-1','usage':{'input_tokens':4,'output_tokens':5}})
            if MODE in ('terminal_hang','mismatch'): time.sleep(20)
'''
    prefix = "VERSION="+repr(VERSION)+"\nMODE="+repr(mode)+"\nMARKER="+repr(str(marker))+"\nTOOL="+repr(tool)+"\nBEFORE="+repr(digest(b"old\n"))+"\n"
    provider = pinned(tmp_path, prefix+body)
    provider.expected_version = VERSION
    provider.reasoning_effort = "low"
    provider.timeout = 1.5
    provider.observe = lambda project_id, route, refresh=False:observation(project_id, provider.configuration(), route)
    store, runtime, started, plan = authorized(project)
    route = selected_route(); route["model"] = provider.model
    if handoff:
        from .conftest import write_new
        from mark2.orchestration import build_packet
        plan['tasks'][0]['checks']=['C-01'];pin=runtime.submit_plan(plan)['plan_hash']
        runtime.authorize(started['task_id'],pin,source='offline v2 journal fixture',execution_mode='local')
        write_new(store,started)
        packet=build_packet(store,started['task_id'],'W-1',[route])['packet']
        if not judgment:packet.update(schema='worker-task/v4',return_schema='worker-result/v2')
    else:packet = worker_packet(store, started, plan, route)
    packet["route_pin"].update(provider=provider.name, requested_model=provider.model, capability_manifest_hash=digest(route))
    return store, runtime, started, route, packet, provider, marker


def dispatch(values):
    store, _, started, route, packet, provider, _ = values
    return invoke_role(store, started["task_id"], "implementer", packet, [route], provider=provider, route_id=route["id"], operation_key="journal-fixture")


def assert_unknown(values):
    store, _, started, _, _, _, marker = values
    assert store.task(started["task_id"])["status"] == "UNCERTAIN"
    with store.connect() as db:
        assert db.execute("SELECT state FROM invocations WHERE key=?", (KEY,)).fetchone()[0] == "uncertain"
        assert db.execute("SELECT status FROM budget_reservations WHERE operation_key=?", (KEY,)).fetchone()[0] == "uncertain"
    before = marker.read_text() if marker.exists() else ""
    with pytest.raises(Mark2Error):dispatch(values)
    assert (marker.read_text() if marker.exists() else "") == before


@pytest.mark.parametrize("mode", ["silent", "partial", "malformed", "failure", "overflow", "schema", "mismatch", "sensitive", "json_reasoning", "nested"])
def test_interrupted_or_invalid_output_is_durable_private_and_never_replayed(project, tmp_path, monkeypatch, mode):
    values = setup(project, tmp_path, mode)
    if mode == "overflow":monkeypatch.setattr("mark2.providers.codex_subscription.MAX_OUTPUT_BYTES", 4096)
    with pytest.raises(ProviderError) as caught: dispatch(values)
    assert caught.value.remote_acceptance == ("accepted" if mode in {"schema", "sensitive", "nested"} else "unknown") and caught.value.journal_ref
    assert_unknown(values)
    store, _, started, _, _, _, marker = values
    summary = evidence(store, started["task_id"], KEY)
    assert summary["closed"] and summary["process"]["spawned"]
    assert summary["binding"]["installation_ref"] == json.loads(store.task(started["task_id"])["body"])["installation_ref"]
    assert summary["binding"]["configuration_ref"] and summary["binding"]["request_hash"]
    for path in (store.directory/"artifacts").iterdir():
        data = path.read_bytes()
        assert b"NEVER_RETAIN_REASONING_BODY" not in data and b"NEVER_RETAIN_CREDENTIAL_VALUE" not in data
        assert b"NEVER_RETAIN_RESPONSE_CREDENTIAL" not in data
        assert b"NEVER_RETAIN_JSON_REASONING" not in data and b"NEVER_RETAIN_NESTED_REASONING" not in data
        assert path.stat().st_mode & 0o077 == 0
    if marker.exists():assert all(not Path(json.loads(line)["cwd"]).exists() for line in marker.read_text().splitlines())
    with pytest.raises((Mark2Error, ProviderError)):
        reconcile_provider(store, started["task_id"], KEY, source="fixture:offline-recovery")
    assert_unknown(values)


@pytest.mark.parametrize("tool", [False, True])
@pytest.mark.parametrize("stop", ["none", "cancel"])
def test_terminal_response_then_hang_can_be_reconciled_only_explicitly_and_quarantined(project, tmp_path, tool, stop):
    values = setup(project, tmp_path, "terminal_hang", tool=tool)
    with pytest.raises(ProviderError):dispatch(values)
    assert_unknown(values)
    store, runtime, started, _, _, _, marker = values
    remaining = store.task(started["task_id"])["remaining"]
    if stop == "cancel":runtime.cancel(started["task_id"])
    # Evidence-only path; neither process execution nor gateway writes can run.
    processes = marker.read_text()
    result = reconcile_provider(store, started["task_id"], KEY, source="fixture:exact terminal proof")
    assert result["status"] == "RECOVERED_RESPONSE_ONLY" and not result["tools_executed"] and not result["budget_refunded"]
    assert result["task_status"] == ("CANCELLED" if stop == "cancel" else "CHECKPOINTED")
    assert store.task(started["task_id"])["remaining"] == remaining
    assert (project/"value.txt").read_text() == "old\n" and marker.read_text() == processes
    recovered = json.loads(store.read_artifact(result["recovered_response_ref"]))
    assert bool(recovered["tool_calls"]) is tool
    with store.connect() as db:
        assert db.execute("SELECT status,amount FROM budget_reservations WHERE operation_key=?", (KEY,)).fetchone()["status"] == "settled"
        assert db.execute("SELECT amount FROM budget_reservations WHERE operation_key=?", (KEY,)).fetchone()[0] == 1
        assert db.execute("SELECT count(*) FROM tool_receipts").fetchone()[0] == 0
        assert db.execute("SELECT count(*) FROM events WHERE json_extract(body,'$.event')='outcome_unknown'").fetchone()[0] == 1
    with pytest.raises(Mark2Error) as blocked:dispatch(values)
    assert blocked.value.code == "PROVIDER_RESULT_QUARANTINED"
    assert reconcile_provider(store, started["task_id"], KEY, source="fixture:idempotent") ["already_reconciled"]


def test_cancellation_keeps_local_and_remote_outcomes_separate(project, tmp_path):
    values = setup(project, tmp_path, "partial")
    errors = []
    def run():
        try:dispatch(values)
        except BaseException as error:errors.append(error)
    thread = threading.Thread(target=run);thread.start()
    provider = values[5]
    try:
        end = time.monotonic()+10
        while KEY not in provider._active and thread.is_alive() and time.monotonic()<end:time.sleep(.01)
        assert KEY in provider._active
        assert provider.cancel(KEY) == "local_terminated_remote_unknown"
        thread.join(10)
        assert not thread.is_alive() and errors and errors[0].remote_acceptance == "unknown"
        summary = evidence(values[0], values[2]["task_id"], KEY)
        assert summary["process"]["local_termination_requested"]
        assert summary["remote_observation"] == "unknown"
        assert_unknown(values)
    finally:
        provider.cancel(KEY);thread.join(10)


@pytest.mark.parametrize("phase", ["initial", "spawn", "close"])
def test_evidence_persistence_failure_is_explicit_and_cannot_settle_a_reservation(project, tmp_path, monkeypatch, phase):
    values = setup(project, tmp_path, "normal")
    store = values[0]; actual = store.artifact
    def fail(value):
        if isinstance(value, dict) and value.get("schema") == "provider-journal/v1":
            if phase == "initial" or phase == "spawn" and value["process"]["spawned"] or phase == "close" and value["closed"]:
                raise OSError("private evidence storage failed")
        return actual(value)
    monkeypatch.setattr(store, "artifact", fail)
    with pytest.raises(ProviderError) as caught:dispatch(values)
    assert caught.value.evidence_persistence_error
    assert_unknown(values)
    monkeypatch.setattr(store, "artifact", actual)
    with pytest.raises(Mark2Error) as blocked:reconcile_provider(store, values[2]["task_id"], KEY, source="fixture:cannot infer outcome")
    assert blocked.value.code == "PROVIDER_EVIDENCE_INCOMPLETE"
    if phase == "initial":assert not values[-1].exists()


@pytest.mark.parametrize("field", ["task_id", "operation_key", "request_hash", "installation_ref", "configuration_ref", "epoch"])
def test_reconciliation_rejects_mismatched_exact_bindings(project, tmp_path, field):
    values = setup(project, tmp_path, "terminal_hang")
    with pytest.raises(ProviderError):dispatch(values)
    store, _, started, _, _, _, _ = values
    _, journal = latest(store, started["task_id"], KEY)
    journal["binding"][field] = 99 if field == "epoch" else "sha256:"+"0"*64
    with store.transaction() as db:
        store.event(db, started["task_id"], "provider_journal", operation_key=KEY, journal_ref=store.artifact(journal))
    with pytest.raises(Mark2Error):reconcile_provider(store, started["task_id"], KEY, source="fixture:mismatch")
    assert_unknown(values)


def test_journal_is_durable_before_temporary_cleanup_and_cli_exposes_evidence(project, tmp_path, monkeypatch, capsys):
    values = setup(project, tmp_path, "terminal_hang")
    actual = InvocationJournal.process_finished
    def observe(self, process, **kwargs):
        actual(self, process, **kwargs)
        assert self.store.read_artifact(self.ref)
        assert Path(json.loads(values[-1].read_text().splitlines()[0])["cwd"]).is_dir()
    monkeypatch.setattr(InvocationJournal, "process_finished", observe)
    with pytest.raises(ProviderError):dispatch(values)
    store, _, started, _, _, _, _ = values
    args = ["--project", str(project), "--task", started["task_id"], "--operation-key", KEY]
    assert main(["provider-evidence", *args]) == 0
    assert json.loads(capsys.readouterr().out)["remote_observation"] == "terminal_completion_observed"
    assert main(["reconcile-provider", *args, "--source", "fixture:explicit CLI proof"]) == 0
    assert json.loads(capsys.readouterr().out)["status"] == "RECOVERED_RESPONSE_ONLY"


def test_missing_legacy_evidence_does_not_change_the_unknown_outcome(project, tmp_path):
    values = setup(project, tmp_path, "silent")
    values[5].journal_supported = False  # Simulate the preserved pre-journal transport.
    with pytest.raises(ProviderError):dispatch(values)
    store, _, started, _, _, _, _ = values
    before = store.task(started["task_id"])
    with store.connect() as db:
        old = [tuple(row) for row in db.execute("SELECT * FROM invocations")]
        reservations = [tuple(row) for row in db.execute("SELECT * FROM budget_reservations")]
    with pytest.raises(Mark2Error) as caught:reconcile_provider(store, started["task_id"], KEY, source="fixture:no invented outcome")
    assert caught.value.code == "PROVIDER_EVIDENCE_MISSING" and store.task(started["task_id"]) == before
    with store.connect() as db:
        assert old == [tuple(row) for row in db.execute("SELECT * FROM invocations")]
        assert reservations == [tuple(row) for row in db.execute("SELECT * FROM budget_reservations")]


def test_metadata_capture_is_bounded_even_for_reasoning_event_spam(project, tmp_path, monkeypatch):
    values = setup(project, tmp_path, "terminal_hang")
    with pytest.raises(ProviderError):dispatch(values)
    store, _, started, _, _, _, _ = values
    _, original = latest(store, started["task_id"], KEY)
    monkeypatch.setattr("mark2.provider_journal.MAX_EVENTS", 4)
    binding = {**original["binding"], "operation_key":"provider:bounded-capture-fixture"}
    journal = InvocationJournal(store, binding)
    for _ in range(7):journal.feed("stdout", b'{"type":"item.completed","item":{"type":"reasoning","text":"NEVER_RETAIN_REASONING_BODY"}}\n')
    journal.finish()
    assert len(journal.data["events"]) == len(journal.data["protocol"]) == 4 and journal.data["capture_invalid"]


def test_v2_terminal_handoff_after_hang_recovers_only_to_quarantine(project,tmp_path):
    from datetime import datetime,timedelta,timezone
    values=setup(project,tmp_path,mode='terminal_hang',handoff=True)
    store,_,started,_,_,_,marker=values
    with pytest.raises(ProviderError):dispatch(values)
    journal=evidence(store,started['task_id'],KEY)
    assert journal['closed'] and journal['remote_observation']=='terminal_completion_observed'
    # Recovery may audit expired authority, but cannot grant an effect or completion.
    with store.transaction() as db:
        row=db.execute('SELECT body FROM tasks WHERE id=?',(started['task_id'],)).fetchone();body=json.loads(row[0])
        a=db.execute('SELECT body FROM authorizations WHERE id=?',(body['authorization_ref'],)).fetchone();grant=json.loads(a[0])
        grant['expires_at']=(datetime.now(timezone.utc)-timedelta(seconds=1)).isoformat()
        db.execute('UPDATE authorizations SET body=? WHERE id=?',(json.dumps(grant),grant['id']))
    before=marker.read_text()
    recovered=reconcile_provider(store,started['task_id'],KEY,source='human:offline exact terminal proof')
    assert recovered['status']=='RECOVERED_RESPONSE_ONLY' and not recovered['tools_executed']
    response=json.loads(store.read_artifact(recovered['recovered_response_ref']))
    assert response['output']['schema']=='worker-result/v2' and response['output']['status']=='READY_FOR_VERIFICATION'
    with store.connect() as db:
        assert db.execute('SELECT status FROM work_items').fetchone()[0]!='COMPLETE'
        assert not db.execute("SELECT 1 FROM events WHERE json_extract(body,'$.event')='implementation_submitted'").fetchone()
    assert marker.read_text()==before and (project/'value.txt').read_text()=='new\n'


def test_new_terminal_judgment_recovery_stays_quarantined(project,tmp_path):
    from mark2.handoff import latest_submission
    values=setup(project,tmp_path,mode='terminal_hang',handoff=True,judgment=True)
    store,_,started,_,packet,_,marker=values
    with pytest.raises(ProviderError):dispatch(values)
    before=marker.read_bytes()
    recovered=reconcile_provider(store,started['task_id'],KEY,source='human:offline fresh deterministic journal only')
    assert recovered['status']=='RECOVERED_RESPONSE_ONLY' and not recovered['tools_executed']
    assert json.loads(store.read_artifact(recovered['recovered_response_ref']))['output']['schema']=='implementation-judgment/v1'
    with pytest.raises(Mark2Error):latest_submission(store,started['task_id'],'W-1',packet['plan_hash'])
    with store.connect() as db:
        assert not db.execute("SELECT 1 FROM events WHERE json_extract(body,'$.event')='implementation_submitted'").fetchone()
        assert db.execute('SELECT status FROM work_items').fetchone()[0]!='COMPLETE'
    assert marker.read_bytes()==before


def test_completed_invalid_new_judgment_is_rejected_consumed_not_replayed(project,tmp_path):
    values=setup(project,tmp_path,mode='judgment_issues',handoff=True,judgment=True)
    store,_,started,_,_,_,marker=values
    with pytest.raises(Mark2Error) as caught:dispatch(values)
    assert caught.value.code=='SUBMISSION_CRITERIA' and caught.value.rejected_result
    with store.connect() as db:
        row=db.execute('SELECT state,result FROM invocations WHERE key=?',(KEY,)).fetchone();record=json.loads(row['result'])
        assert row['state']=='complete' and record['status']=='REJECTED_RESULT' and record['operation_refunded'] is False
        assert record['output']['schema']=='implementation-judgment/v1'
        assert record['output']['unresolved_issues']==['Unfinished implementation']
        assert db.execute('SELECT status FROM budget_reservations WHERE operation_key=?',(KEY,)).fetchone()[0]=='settled'
        assert not db.execute("SELECT 1 FROM events WHERE json_extract(body,'$.event')='implementation_submitted'").fetchone()
    assert len(marker.read_text().splitlines())==1 and store.task(started['task_id'])['status']=='CHECKPOINTED'


def test_bound_submission_persistence_failure_stays_uncertain(project,tmp_path,monkeypatch):
    values=setup(project,tmp_path,mode='complete',handoff=True,judgment=True)
    store,_,started,_,_,_,marker=values;original=store.artifact
    def fail(value):
        if isinstance(value,dict) and value.get('schema')=='bound-submission/v1':raise OSError('deterministic bound persistence failure')
        return original(value)
    monkeypatch.setattr(store,'artifact',fail)
    with pytest.raises(OSError):dispatch(values)
    with store.connect() as db:
        row=db.execute('SELECT state,result FROM invocations WHERE key=?',(KEY,)).fetchone()
        assert row['state']=='uncertain' and json.loads(row['result'])['evidence_persistence_error']=='OSError'
        assert db.execute('SELECT status FROM budget_reservations WHERE operation_key=?',(KEY,)).fetchone()[0]=='uncertain'
        assert not db.execute("SELECT 1 FROM events WHERE json_extract(body,'$.event')='implementation_submitted'").fetchone()
    assert len(marker.read_text().splitlines())==1


def test_popen_oserror_before_spawn_travels_through_dispatch_as_rejected(project, tmp_path, monkeypatch):
    import subprocess
    values = setup(project, tmp_path, mode="complete")
    store, _, started, route, packet, provider, marker = values
    real_popen = subprocess.Popen
    def fail_popen(cmd, *args, **kwargs):
        if any("output.schema.json" in str(arg) for arg in cmd):
            raise FileNotFoundError(2, "No such file or directory: /secret/path/to/binary")
        return real_popen(cmd, *args, **kwargs)
    monkeypatch.setattr("subprocess.Popen", fail_popen)
    initial_remaining = store.task(started["task_id"])["remaining"]
    with pytest.raises(ProviderError) as caught:
        dispatch(values)
    assert caught.value.category == "transport"
    assert caught.value.remote_acceptance == "rejected"
    assert caught.value.retryable is False
    assert caught.value.diagnostics["process_started"] is False
    assert caught.value.diagnostics["remote_acceptance_possible"] is False
    assert "/secret/path" not in str(caught.value)

    assert not marker.exists()
    assert store.task(started["task_id"])["status"] == "READY_TO_BUILD"
    assert store.task(started["task_id"])["remaining"] == initial_remaining - 1

    with store.connect() as db:
        inv = db.execute("SELECT state, result FROM invocations WHERE key=?", (KEY,)).fetchone()
        assert inv["state"] == "complete"
        record = json.loads(inv["result"])
        assert record["status"] == "REJECTED_BEFORE_REMOTE_ACCEPTANCE"
        assert record["category"] == "transport"
        assert record["provider_journal_ref"] == caught.value.journal_ref

        res = db.execute("SELECT status FROM budget_reservations WHERE operation_key=?", (KEY,)).fetchone()
        assert res[0] == "settled"

        event = db.execute("SELECT body FROM events WHERE task_id=? AND json_extract(body,'$.event')='provider_rejected'", (started["task_id"],)).fetchone()
        assert event is not None
        assert json.loads(event[0])["operation_key"] == KEY

    with pytest.raises(Mark2Error) as replay_err:
        dispatch(values)
    assert replay_err.value.code == "PROVIDER_RESULT_REJECTED"

    _, j = latest(store, started["task_id"], KEY)
    assert j["process"]["spawned"] is False
    assert j["closed"] is True
    assert j["failure"]["remote_acceptance"] == "rejected"
    assert j["failure"]["category"] == "transport"

