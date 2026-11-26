"""Readiness/v4 representation, immutable oracle inputs and offline actual transport."""
import copy
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess

import pytest
from .test_readiness_fixture_v2 import ROOT, ASSETS, revision, run_oracle


def decoder():
    spec = importlib.util.spec_from_file_location('v4_decoder', ASSETS/'v4/case_decoder.py')
    value = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(value)
    return value


def test_complete_literal_data_equivalence_and_explicit_annotations():
    data = json.loads((ASSETS/'v4/evaluation_cases.json').read_text())
    before = copy.deepcopy(data)
    decoded = decoder().decode(data)
    assert decoded == json.loads((ASSETS/'v2/evaluation_cases.json').read_text()) == json.loads((ASSETS/'v3/evaluation_cases.json').read_text())
    assert len(decoded['cases']) == 38 and data == before
    for row, case in zip(data['cases'], decoded['cases']):
        assert row['id'] == case['id'] and row['requirement_basis'] == case['requirement_basis']
    decoded['cases'][0]['game']['away'] = 'mutation'
    assert data == before and decoder().decode(data) != decoded
    f = revision().load_revision('readiness/v4')
    old = revision().load_revision('readiness/v2')
    assert f['SPEC'] == old['SPEC'] and f['files']['legacy_oracle_test.py'] == old['files']['legacy_oracle_test.py']
    for name in ('ambiguities.json','defective_readiness.py','reference_readiness.py','reference_render.py','reviewer_challenges.json'):
        assert (ASSETS/'v4'/name).read_bytes() == (ASSETS/'v3'/name).read_bytes()


def test_literal_removal_distinguishes_absence_and_null_without_aliasing():
    d = decoder(); base = {'value': 1, 'nested': [2]}
    assert d.apply_delta(base, {}) == base
    assert d.apply_delta(base, {'set': {'value': None}}) == {'value': None, 'nested': [2]}
    assert d.apply_delta(base, {'remove': ['value']}) == {'nested': [2]}
    changed = d.apply_delta(base, {}); changed['nested'].append(3)
    assert base['nested'] == [2]
    data = json.loads((ASSETS/'v4/evaluation_cases.json').read_text())
    data['cases'] = [data['cases'][0]]
    row = data['cases'][0]
    row['game'] = {'remove': ['input_time']}
    row['expected'] = {'set': {'quote_id': None}}
    row['quotes'] = [{'remove': ['home_price']}, {'set': {'home_price': None}}]
    value = d.decode(data)['cases'][0]
    assert 'input_time' not in value['game'] and value['expected']['quote_id'] is None
    assert 'home_price' not in value['quotes'][0] and value['quotes'][1]['home_price'] is None


@pytest.mark.parametrize('delta', [{'unknown': 1}, {'remove':['absent']}, {'remove':['x','x']}, {'remove':['x'],'set':{'x':None}}, {'set':None}, {'remove':[None]}])
def test_invalid_delta_rejected(delta):
    with pytest.raises(ValueError): decoder().apply_delta({'x':1}, delta)


def test_unknown_contract_defaults_and_duplicate_identity_rejected():
    d=decoder(); data=json.loads((ASSETS/'v4/evaluation_cases.json').read_text())
    for mutate in (lambda x:x.update(schema='unknown'), lambda x:x['defaults'].update(unrecognized={}), lambda x:x['cases'].append(copy.deepcopy(x['cases'][0])), lambda x:x['cases'][0].update(unknown_reference='q')):
        bad=copy.deepcopy(data);mutate(bad)
        with pytest.raises(ValueError): d.decode(bad)


def test_v4_freeze_protects_decoder_and_encoded_data_and_never_exposes_keys(tmp_path):
    r=revision(); f=r.load_revision('readiness/v4'); frozen=r.freeze(f,tmp_path/'freeze.json')
    assert frozen['schema']=='readiness-fixture-freeze/v4'
    inputs=set(r.seed_contents(f))
    assert len(inputs)==7 and {'case_decoder.py','readiness_cases.json'} <= inputs
    assert all(set(c['required_inputs'])==inputs for c in frozen['checks'])
    assert set(frozen['file_hashes'])==set(f['files'])
    assert not any('reference' in x or 'challenge' in x or 'defective' in x for x in inputs)
    assets=tmp_path/'assets';shutil.copytree(ASSETS,assets)
    for name in ('evaluation_cases.json','case_decoder.py'):
        path=assets/'v4'/name;original=path.read_bytes();path.write_bytes(original+b' ')
        with pytest.raises(ValueError,match='asset changed'):r.load_revision('readiness/v4',assets)
        path.write_bytes(original)


def test_v4_owner_oracle_and_exact_defective_regression(tmp_path):
    r=revision(); f=r.load_revision('readiness/v4')
    for name, implementation in [('correct','reference_readiness.py'),('defect','defective_readiness.py')]:
        folder=tmp_path/name;folder.mkdir()
        for p,text in r.seed_contents(f).items():(folder/p).write_text(text)
        (folder/'readiness.py').write_bytes((ASSETS/'v4'/implementation).read_bytes())
        (folder/'render.py').write_bytes((ASSETS/'v4/reference_render.py').read_bytes())
        result=run_oracle(folder, None if name=='correct' else ['oracle_test.StrengthenedReadinessOracle.test_regression_conflict_missing_price','-v'])
        assert result.returncode==(0 if name=='correct' else 1),result.stderr
        assert ('Ran 51 tests' in result.stderr) if name=='correct' else ('missing_price' in result.stderr and 'ERROR' not in result.stderr)


@pytest.fixture(scope='module')
def installed_v4(tmp_path_factory):
    bundle=os.environ.get('MARK2_TRANSPORT_BUNDLE')
    if not bundle or not os.environ.get('MARK2_DOCKER_IMAGE'):
        pytest.skip('Exact installation and pinned Docker required')
    temp=tmp_path_factory.mktemp('v4-installed');report=temp/'report.json'
    p=subprocess.run([str(Path(bundle)/'venv/bin/python'),'-I','-B',str(ROOT/'scripts/check_readiness_transport.py'),'--fixture-revision','readiness/v4','--bundle',bundle,'--workspace',str(temp/'workspaces'),'--output',str(report)],capture_output=True,text=True,timeout=180)
    assert p.returncode==0,(p.stdout,p.stderr)
    return json.loads(report.read_text())


def test_complete_installed_v4_gate_and_negative_controls(installed_v4):
    e=installed_v4;r=revision();f=r.load_revision('readiness/v4')
    assert r.transport_gate_passes(e,f,e['installation'])
    old,compact,new=e['results']
    assert old['error']['code']=='WORKER_CONTEXT_OVERFLOW'
    assert compact['error']['code']=='REVIEW_CONTEXT_OVERFLOW'
    assert new['error'] is None and new['provider_calls']=={'test_author':4,'implementer':2,'code_reviewer':1}
    assert new['seed_operations']==8 and new['remaining_operations']==72
    assert new['representative_test_bytes']>=2048 and new['representative_additional_source_bytes']>=400
    assert new['reviewer_packet_bytes']<=48000 and new['reviewer_packet_margin']>0
    assert len(new['envelopes'])==8 and all(x['snapshot_bound'] and x['all_bytes_equal'] for x in new['envelopes'])
    assert set(s['path'] for s in new['reviewer_packet']['decisive_sources'])==set(r.seed_contents(f))
    assert e['live_inference'] is False and e['qualification_exported'] is False


@pytest.mark.parametrize('mutation', ['topflag','revision','decoder','data','receipt','negative','representative','context','manifest','script','boundhash','boundsnapshot','oldcontract'])
def test_live_gate_rejects_incomplete_or_tampered_details(installed_v4,mutation):
    e=copy.deepcopy(installed_v4); new=e['results'][2]
    if mutation=='topflag':e['passed']=False
    if mutation=='revision':e['fixture_revision']='readiness/v3'
    if mutation=='decoder':new['reviewer_packet']['decisive_sources']=[s for s in new['reviewer_packet']['decisive_sources'] if s['path']!='case_decoder.py']
    if mutation=='data':next(s for s in new['reviewer_packet']['decisive_sources'] if s['path']=='readiness_cases.json')['content']+=' '
    if mutation=='receipt':new['envelopes'][0]['receipt_ref']=new['envelopes'][1]['receipt_ref']
    if mutation=='negative':e['results'][1]['error']=None
    if mutation=='representative':new['representative_test_bytes']=227
    if mutation=='context':new['requests'][-1]['adapter_inclusive_with_output_reserve_estimate']=40001
    if mutation=='manifest':e['fixture_manifest_ref']='wrong'
    if mutation=='boundhash':new['bound_submission']['context_id']='altered'
    if mutation=='boundsnapshot':new['bound_submission']['snapshot']='sha256:'+'0'*64
    if mutation=='oldcontract':e['implementation_contract']='worker-result/v2'
    if mutation=='script':e['transport_script_sha256']='wrong'
    e['passed']=True if mutation!='topflag' else False
    assert revision().transport_gate_passes(e,revision().load_revision('readiness/v4'),e['installation']) is False


@pytest.mark.parametrize('asset', ['case_decoder.py','readiness_cases.json'])
def test_v4_whole_freeze_tamper_stops_before_project_or_provider(tmp_path, monkeypatch, asset):
    from .test_readiness_fixture_v2 import module
    import sys
    r=revision();path=tmp_path/'frozen-fixture.json'
    value=r.freeze(r.load_revision('readiness/v4'),path);expected=r.sha(path.read_bytes())
    value['files'][asset]+='\n# tampered\n'
    path.write_text(json.dumps(value))
    driver=module('v4_tampered_runner',ROOT/'scripts/candidate_readiness_fixture.py')
    initialized=[];monkeypatch.setattr(driver,'initialize',lambda *a,**k:initialized.append(True))
    monkeypatch.setattr(sys,'argv',['fixture',str(tmp_path/'bundle'),str(tmp_path),'human:OFFLINE',str(tmp_path/'config'),expected])
    with pytest.raises(AssertionError,match='Complete fixture freeze changed'):driver.main()
    assert initialized==[] and not (tmp_path/'project').exists()
