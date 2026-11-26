"""Packaging equivalence and actual installed-runtime transport, all explicitly offline."""
import json
import os
from pathlib import Path
import subprocess

import pytest
from mark2.util import canonical
from .test_readiness_fixture_v2 import ROOT, ASSETS, revision, run_oracle


def test_v3_changes_only_case_serialization_and_packaging_metadata():
    r=revision();old=r.load_revision('readiness/v2');new=r.load_revision('readiness/v3')
    a=json.loads(old['files']['readiness_cases.json']);b=json.loads(new['files']['readiness_cases.json'])
    assert a==b and len(b['cases'])==38 and b['revision']=='readiness/v2'
    assert new['files']['readiness_cases.json']==json.dumps(a,ensure_ascii=False,sort_keys=True,separators=(',',':'))+'\n'
    assert new['files']['legacy_oracle_test.py']==old['files']['legacy_oracle_test.py']
    assert new['files']['oracle_test.py']==old['files']['oracle_test.py'] and new['SPEC']==old['SPEC']
    for p in (ASSETS/'v2').iterdir():
        if p.is_file() and p.name not in ('manifest.json','evaluation_cases.json'):
            assert (ASSETS/'v3'/p.name).read_bytes()==p.read_bytes()
    assert len(new['files']['readiness_cases.json'].encode())==34620
    assert len(old['files']['readiness_cases.json'].encode())==57679


def test_v3_reference_and_defect_use_unchanged_51_owner_tests(tmp_path):
    r=revision();fixture=r.load_revision('readiness/v3')
    for name,implementation,expected in [('correct','reference_readiness.py',0),('defect','defective_readiness.py',1)]:
        target=tmp_path/name;target.mkdir()
        for p,text in r.seed_contents(fixture).items():(target/p).write_text(text)
        (target/'readiness.py').write_bytes((ASSETS/'v3'/implementation).read_bytes())
        (target/'render.py').write_bytes((ASSETS/'v3/reference_render.py').read_bytes())
        result=run_oracle(target,None if expected==0 else ['oracle_test.StrengthenedReadinessOracle.test_regression_conflict_missing_price','-v'])
        assert result.returncode==expected,result.stderr
        if expected==0:assert 'Ran 51 tests' in result.stderr
        else:assert 'missing_price' in result.stderr and 'ERROR' not in result.stderr


def test_v3_freeze_and_tamper_rejection(tmp_path):
    import shutil
    r=revision();fixture=r.load_revision('readiness/v3');value=r.freeze(fixture,tmp_path/'freeze.json')
    assert value['schema']=='readiness-fixture-freeze/v3' and value['revision']=='readiness/v3'
    assets=tmp_path/'assets';shutil.copytree(ASSETS,assets)
    p=assets/'v3/evaluation_cases.json';p.write_text(p.read_text()+' ')
    with pytest.raises(ValueError,match='asset changed'):r.load_revision('readiness/v3',assets)


def test_failed_transport_gate_blocks_live_entrypoint_before_output(tmp_path):
    import sys
    bundle=tmp_path/'bundle';bundle.mkdir();(bundle/'installation.json').write_text(json.dumps({'installation':{}}))
    gate=tmp_path/'gate.json';gate.write_text(json.dumps({'passed':False,'live_inference':False,'fixture_manifest_ref':revision().load_revision('readiness/v4')['manifest_ref'],'installation':{}}))
    command=[sys.executable,'-I','-B',str(ROOT/'scripts/run_candidate_readiness.py'),'--fixture-revision','readiness/v4','--output',str(tmp_path/'must-not-exist'),'--execute','--bundle',str(bundle),'--configuration',str(tmp_path/'config'),'--source','human:OFFLINE-gate-rejection','--transport-evidence',str(gate)]
    result=subprocess.run(command,capture_output=True,text=True,timeout=15)
    assert result.returncode!=0 and 'transport gate must pass' in result.stderr
    assert not (tmp_path/'must-not-exist').exists()
    command[command.index('readiness/v4')]='readiness/v2'
    result=subprocess.run(command,capture_output=True,text=True,timeout=15)
    assert result.returncode!=0 and 'Historical v2/v3 packaging' in result.stderr


@pytest.fixture(scope='module')
def installed_transport(tmp_path_factory):
    bundle=os.environ.get('MARK2_TRANSPORT_BUNDLE')
    if not bundle or not os.environ.get('MARK2_DOCKER_IMAGE'):
        pytest.skip('Exact installed runtime bundle and pinned Docker lane required')
    temp=tmp_path_factory.mktemp('installed-v3-transport');evidence=temp/'report.json'
    command=[str(Path(bundle)/'venv/bin/python'),'-I','-B',str(ROOT/'scripts/check_readiness_transport.py'),'--fixture-revision','readiness/v3','--bundle',bundle,'--workspace',str(temp/'retained-workspaces'),'--output',str(evidence)]
    p=subprocess.run(command,capture_output=True,text=True,timeout=120)
    assert p.returncode in (0,3),(p.stdout,p.stderr)
    assert evidence.exists(),(p.stdout,p.stderr)
    return json.loads(evidence.read_text())


def test_actual_installed_worker_receives_full_accumulated_context(installed_transport):
    report=installed_transport;old,new=report['results']
    assert report['live_inference'] is False and report['parsed_case_data_equivalent'] is True
    assert old['error']['code']=='WORKER_CONTEXT_OVERFLOW' and old['provider_calls']=={'test_author':2}
    assert max(x['serialized_bytes'] for x in old['envelopes'])==65249
    assert new['subsequent_call_received_all_bytes'] is True
    assert len(new['envelopes'])==7 and len({e['receipt_ref'] for e in new['envelopes']})==7
    assert all(e['snapshot_bound'] and e['all_bytes_equal'] and e['serialized_bytes']<=48000 for e in new['envelopes'])
    assert {e['tool'] for e in new['envelopes']}=={'filesystem.read','patch.apply'}
    case=next(e for e in new['envelopes'] if e.get('path')=='readiness_cases.json')
    assert case['raw_bytes']==34620 and case['serialized_bytes']==39885 and case['margin']==8115
    assert all(x['output_reserve']==8192 and x['runtime_context_with_output_reserve_estimate']<=40000 and x['adapter_inclusive_with_output_reserve_estimate']<=40000 for x in new['requests'])
    assert new['required_check_results']=={'C-readiness':True,'C-known-regression':True}


def test_actual_reviewer_overflow_is_not_hidden_by_worker_success(installed_transport):
    report=installed_transport;new=report['results'][1]
    assert report['passed'] is False and report['qualification_exported'] is False
    assert new['error']['code']=='REVIEW_CONTEXT_OVERFLOW' and new['reviewer_invoked'] is False
    packet=new['reviewer_packet'];assert len(canonical(packet).encode())==new['reviewer_packet_bytes']>48000
    assert new['reviewer_packet_margin']==48000-new['reviewer_packet_bytes']<0
    assert len(canonical(packet['decisive_sources']).encode())>48000
    assert {s['path'] for s in packet['decisive_sources']}=={'readiness.py','render.py','test_readiness.py','legacy_oracle_test.py','oracle_test.py','readiness_cases.json'}
    assert all(s['content'] is not None for s in packet['decisive_sources'])
    assert all(c['status']=='passed' and c['receipt_ref'] for c in packet['checks'])


def test_top_level_pass_flag_cannot_hide_reviewer_failure(installed_transport):
    import copy
    report=copy.deepcopy(installed_transport)
    report['passed']=True
    assert revision().transport_gate_passes(report,revision().load_revision('readiness/v3'),report['installation']) is False
