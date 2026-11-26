#!/usr/bin/env python3
"""Build/load wheel and source zip outside Nexus using isolated interpreter paths."""
import json
from pathlib import Path
import subprocess
import shutil
import os
import sys
import tempfile
import zipfile

root = Path(__file__).resolve().parents[1]
with tempfile.TemporaryDirectory(prefix="mark2-distribution-Ω ") as folder:
    temporary = Path(folder)
    output = temporary / "artifacts"
    subprocess.run([sys.executable, str(root / "scripts/build_release.py"), "--internal", "--output", str(output)], check=True)
    wheels = list(output.glob("*.whl"))
    assert len(wheels) == 1
    with zipfile.ZipFile(wheels[0]) as contents:
        assert not any("__pycache__" in name or name.endswith(".pyc") for name in contents.namelist())
    site = temporary / "site"
    subprocess.run([sys.executable, "-m", "pip", "install", "--no-index", "--no-deps", "--target", str(site), str(wheels[0])], check=True, cwd=temporary)
    code = """
import sys,json,subprocess
from pathlib import Path
sys.path.insert(0,sys.argv[1])
import mark2
from mark2.resources import validate_resources
from mark2.bootstrap import preview,apply
from mark2.state import Store
from mark2.runtime import Runtime
assert Path(mark2.__file__).is_relative_to(Path(sys.argv[1]))
assert not any(name.startswith(('agent_core','daily_coder','research_forge','agent_dashboard')) for name in sys.modules)
target=Path(sys.argv[2]); target.mkdir()
(target/'navigation.py').write_text(chr(10).join('def fixture_'+str(index)+'(value): return value+1' for index in range(800)))
transaction=preview(target)
apply(target,transaction['transaction_id'],transaction['expected_hash'])
store=Store(target)
task=Runtime(store).start('Inspect isolated installed package',[{'id':'AC-1','statement':'No Nexus imports'}],request_type='question')
assert Store(target).task(task['task_id'])['status']=='READY'
from mark2.budgeting import assess
budget=assess(store,task['task_id'])
assert budget['scope_status']=='unplanned' and budget['elapsed_estimate_seconds']['likely'] is None
assert budget['observed_phase_totals_seconds']['intake_preparation']>=0
from mark2.project import repository_map
cold=repository_map(target,store=store,max_files=1,relevant_paths=['navigation.py'])
warm=repository_map(target,store=store,max_files=1,relevant_paths=['navigation.py'])
disabled=repository_map(target,store=store,max_files=1,relevant_paths=['navigation.py'],use_cache=False)
assert cold['entries']==warm['entries']==disabled['entries']
assert cold['source_hash']==warm['source_hash']==disabled['source_hash']
assert cold['cache_metrics']['parser_invocations']==1 and warm['cache_metrics']['parser_invocations']==0
assert warm['cache_metrics']['parser_cache_hits']==1 and disabled['cache_metrics']['parser_invocations']==1
console=Path(sys.argv[1])/'bin/mark2'
assert console.is_file(), 'Installed wheel must provide its console entry point'
launcher=[sys.executable,'-I','-c',"import sys,runpy;sys.path.insert(0,sys.argv.pop(1));runpy.run_path(sys.argv.pop(1),run_name='__main__')",sys.argv[1],str(console)]
def cli(*arguments,expected=0):
    result=subprocess.run([*launcher,*arguments],cwd=target.parent,capture_output=True,text=True)
    assert result.returncode==expected, (result.returncode,result.stdout,result.stderr)
    return json.loads(result.stdout)
selected_target=target.parent/'selected wheel project Ω';selected_target.mkdir()
(selected_target/'value.txt').write_text('old'+chr(10))
(selected_target/'dependency.txt').write_text('dependency'+chr(10))
transaction=cli('init','--project',str(selected_target),'--host','generic','--preview')
cli('init','--project',str(selected_target),'--apply-transaction',transaction['transaction_id'],'--expected-hash',transaction['expected_hash'])
with (selected_target/'unselected-large.bin').open('wb') as stream:stream.truncate(256_000_001)
proposal={'schema':'input-selection/v1','paths':['value.txt'],'dependency_status':'owner_reviewed','dependency_basis':'Exact disposable wheel fixture coverage reviewed by operator','unresolved_inputs':[],'limitations':['Fixture coverage only; no semantic dependency closure claim'],'outside_paths':'unobserved_and_not_gateway_accessible'}
selection_path=target.parent/'wheel selection.json';selection_path.write_text(json.dumps(proposal))
arguments=['start','--project',str(selected_target),'--objective','Inspect selected wheel fixture','--criterion','Retain exact input coverage','--path','value.txt']
started=cli(*arguments,'--input-selection-file',str(selection_path),'--input-selection-source','human:wheel-initial-coverage')
assert cli(*arguments,expected=3)['error']['code']=='SNAPSHOT_BOUND'
proposal['paths'].append('dependency.txt');selection_path.write_text(json.dumps(proposal))
expanded=cli('expand-inputs','--project',str(selected_target),'--task',started['task_id'],'--file',str(selection_path),'--source','human:wheel-expanded-coverage')
assert expanded['added_paths']==['dependency.txt'] and expanded['capture_generation']==2
selected_store=Store(selected_target);body=json.loads(selected_store.task(started['task_id'])['body'])
assert set(body['current_inventory'])=={'value.txt','dependency.txt'}
approval=json.loads(selected_store.read_artifact(expanded['input_selection_approval_ref']))
assert approval['authority_source']=='human:wheel-expanded-coverage'
candidate_fixture=target.parent/'wheel candidate fixture'
assert cli('candidate-init','--project',str(candidate_fixture),'--source','human:wheel-offline-fixture')['candidate_only'] is True
for command in ('candidate-authorize','candidate-report','candidate-promote','qualify-context','provider-evidence','reconcile-provider'):
    help_result=subprocess.run([*launcher,command,'--help'],cwd=target.parent,capture_output=True,text=True)
    assert help_result.returncode==0 and '--project' in help_result.stdout
print(json.dumps({'status':'WHEEL_SELECTED_CLI_VERIFIED','entry_point':str(console),'outside_checkout':True,'full_inventory_error':'SNAPSHOT_BOUND','capture_generation':expanded['capture_generation'],'model_calls':0}))
print(json.dumps({'status':'PARSER_CACHE_EQUIVALENCE_VERIFIED','cold_parse_calls':1,'warm_parse_calls':0,'disabled_parse_calls':1,'cold_seconds':cold['cache_metrics']['elapsed_seconds'],'warm_seconds':warm['cache_metrics']['elapsed_seconds'],'disabled_seconds':disabled['cache_metrics']['elapsed_seconds'],'scope':'800 generated function definitions; parsing/navigation only, no accepted-outcome performance qualification','model_calls':0,'executed_project_code':False}))
print(json.dumps({'status':'WHEEL_VERIFIED','project_id':store.project_id,**validate_resources()}))
"""
    subprocess.run([sys.executable, "-I", "-c", code, str(site), str(temporary / "unrelated project Ω")], check=True, cwd=temporary)
    # Exercise installed journal/recovery behavior with an isolated fake process,
    # not merely parser help. Copy only fixture sources; never import Nexus code.
    journal_tests = temporary / "journal_regressions"
    journal_tests.mkdir()
    for name in ("__init__.py", "conftest.py", "test_provider_journal.py", "test_codex_transport.py", "test_dispatch.py", "test_provider_lifecycle.py", "test_orchestration.py", "test_selected_inputs.py", "test_candidates.py", "test_verification_handoff.py", "test_installations_legacy.py", "test_review_provenance.py", "test_submission_provenance.py"):
        shutil.copyfile(root / "tests" / name, journal_tests / name)
    journal_code = "import sys,pytest;from pathlib import Path;sys.path.insert(0,sys.argv[1]);sys.path.insert(1,sys.argv[2]);import mark2;assert Path(mark2.__file__).is_relative_to(Path(sys.argv[1]));raise SystemExit(pytest.main(['-q','-p','no:cacheprovider','--import-mode=importlib',sys.argv[3]]))"
    subprocess.run([sys.executable, "-I", "-c", journal_code, str(site), str(temporary), str(journal_tests / "test_provider_journal.py") + "::test_journal_is_durable_before_temporary_cleanup_and_cli_exposes_evidence"], check=True, cwd=temporary)
    subprocess.run([sys.executable, "-I", "-B", "-c", journal_code, str(site), str(temporary), str(journal_tests / "test_verification_handoff.py")], check=True, cwd=temporary)
    subprocess.run([sys.executable, "-I", "-B", "-c", journal_code, str(site), str(temporary), str(journal_tests / "test_submission_provenance.py")], check=True, cwd=temporary)
    subprocess.run([sys.executable, "-I", "-B", "-c", journal_code, str(site), str(temporary), str(journal_tests / "test_provider_journal.py") + "::test_new_terminal_judgment_recovery_stays_quarantined"], check=True, cwd=temporary)
    print(json.dumps({"status":"WHEEL_HANDOFF_OFFLINE_VERIFIED","live_inference":False,"source_checkout_on_import_path":False,"docker_requested":bool(os.environ.get("MARK2_DOCKER_IMAGE"))}))
    subprocess.run([sys.executable, "-I", "-B", "-c", journal_code, str(site), str(temporary), str(journal_tests / "test_provider_journal.py") + "::test_v2_terminal_handoff_after_hang_recovers_only_to_quarantine"], check=True, cwd=temporary)
    subprocess.run([sys.executable, "-I", "-B", "-c", journal_code, str(site), str(temporary), str(journal_tests / "test_installations_legacy.py")], check=True, cwd=temporary)
    subprocess.run([sys.executable, "-I", "-B", "-c", journal_code, str(site), str(temporary), str(journal_tests / "test_review_provenance.py")], check=True, cwd=temporary)
    print(json.dumps({"status":"WHEEL_REVIEW_PROVENANCE_OFFLINE_VERIFIED","live_inference":False,"source_checkout_on_import_path":False}))
    smoke = temporary / "smoke_change.py"
    shutil.copyfile(root / "scripts/smoke_change.py", smoke)
    smoke_code = "import sys,runpy; sys.path.insert(0,sys.argv[1]); script=sys.argv[2]; sys.argv=[script,*sys.argv[3:]]; runpy.run_path(script,run_name='__main__')"
    for name in ("wheel behavior α", "wheel behavior β"):
        smoke_args = ["--project", str(temporary / name)]
        if os.environ.get("MARK2_DOCKER_IMAGE"):
            smoke_args.extend(["--image", os.environ["MARK2_DOCKER_IMAGE"]])
        subprocess.run([sys.executable, "-I", "-c", smoke_code, str(site), str(smoke), *smoke_args], check=True, cwd=temporary)
    if os.environ.get("MARK2_DOCKER_IMAGE"):
        probe_smoke = temporary / "smoke_probe.py"
        shutil.copyfile(root / "scripts/smoke_probe.py", probe_smoke)
        subprocess.run([sys.executable, "-I", "-c", smoke_code, str(site), str(probe_smoke), "--project", str(temporary / "wheel probe γ"), "--image", os.environ["MARK2_DOCKER_IMAGE"]], check=True, cwd=temporary)
    archive = next(output.glob("*.zip"))
    with zipfile.ZipFile(archive) as source:
        names = source.namelist()
        assert all(not any(part in name.split("/") for part in (".mark2", "planning", ".venv", "__pycache__")) for name in names)
        source.extractall(temporary / "archive")
    kit = temporary / "archive" / root.name
    # The fixture lives in the internal source kit, independently of runtime wheel resources.
    # Freeze and validate it outside checkout without loading providers or qualification state.
    freeze_output = temporary / "readiness-v4-freeze"
    subprocess.run([sys.executable, "-I", "-B", str(kit / "scripts/run_candidate_readiness.py"),
                    "--fixture-revision", "readiness/v4", "--output", str(freeze_output), "--freeze-only"], check=True, cwd=temporary)
    fixture_evidence = temporary / "readiness-v4-offline.json"
    subprocess.run([sys.executable, "-I", "-B", str(kit / "scripts/validate_readiness_fixture.py"),
                    "--fixture-revision", "readiness/v4", "--output", str(fixture_evidence)], check=True, cwd=temporary)
    checked_fixture = json.loads(fixture_evidence.read_text())
    assert checked_fixture["passed"] and checked_fixture["live_inference"] is False and checked_fixture["reviewer_executed"] is False
    print(json.dumps({"status":"ARCHIVE_READINESS_V4_ORACLE_OFFLINE_VERIFIED", "owner_tests":51, "live_inference":False, "held_out":False}))
    transport_report = temporary / "readiness-v4-transport.json"
    transport_bundle = temporary / "offline-transport-installation"
    transport_bundle.mkdir()
    transport_code = "import sys,json,runpy;from pathlib import Path;sys.path.insert(0,sys.argv.pop(1));from mark2.installations import current_installation;bundle=Path(sys.argv.pop(1));(bundle/'installation.json').write_text(json.dumps({'installation':current_installation()}));script=sys.argv.pop(1);sys.argv=[script,'--bundle',str(bundle),*sys.argv[1:]];runpy.run_path(script,run_name='__main__')"
    measured = subprocess.run([sys.executable, "-I", "-B", "-c", transport_code, str(site), str(transport_bundle), str(kit / "scripts/check_readiness_transport.py"),
                              "--fixture-revision", "readiness/v4", "--workspace", str(temporary / "archive-transport-workspaces"), "--output", str(transport_report)], cwd=temporary)
    transport = json.loads(transport_report.read_text())
    assert measured.returncode == 0 and transport['passed'] is True and transport['live_inference'] is False
    assert transport['results'][0]['error']['code'] == 'WORKER_CONTEXT_OVERFLOW'
    assert transport['results'][1]['subsequent_call_received_all_bytes'] is True
    assert transport['results'][1]['error']['code'] == 'REVIEW_CONTEXT_OVERFLOW'
    assert transport['results'][2]['reviewer_invoked'] is True and transport['results'][2]['error'] is None
    assert 0 < transport['results'][2]['reviewer_packet_bytes'] <= 48000
    print(json.dumps({'status':'ARCHIVE_V4_ALL_TRANSPORT_LANES_VERIFIED_OFFLINE','live_inference':False,'review_packet_bytes':transport['results'][2]['reviewer_packet_bytes'],'review_packet_margin':transport['results'][2]['reviewer_packet_margin']}))
    subprocess.run([sys.executable, "-I", "-S", "-B", str(kit / "bootstrap.py"), "inspect", "--project", str(temporary / "unrelated project Ω"), "--json"], check=True, cwd=temporary, stdout=subprocess.DEVNULL)
    print(json.dumps({"status": "DISTRIBUTION_VERIFIED", "wheel": wheels[0].name, "archive_files": len(names), "source_checkout_on_import_path": False}))
