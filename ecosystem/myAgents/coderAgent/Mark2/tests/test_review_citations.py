"""Offline citation regression from Candidate-4; never replay its rejected call."""
import copy
import json
from pathlib import Path

import pytest

from mark2.errors import Mark2Error
from mark2.review import review_packet, validate_judgment, verify_bound_review
from mark2.util import digest
from .test_review_provenance import reviewer_fixture, invoke, isolate_dispatch_lock


@pytest.fixture
def retained_review():
    return json.loads((Path(__file__).parent / 'fixtures/candidate4-review-citation.json').read_text())


def validate_retained(case):
    validate_judgment(case['judgment'], case['packet'], context_id='offline-regression',
                      supplied={}, contract='review-judgment/v1')


def test_candidate4_judgment_can_cite_its_exact_frozen_decision(retained_review):
    # The retained bytes are regression inputs, not a new approval of the old task.
    assert retained_review['origin']['status'] == 'REJECTED_RESULT'
    assert digest(retained_review['judgment']) == 'sha256:8401afd974c380b88172237e39d12fee088044f55789afe030902bdc52137116'
    validate_retained(retained_review)


@pytest.mark.parametrize('kind', ['diff', 'source', 'receipt', 'decision'])
def test_v1_accepts_only_actual_packet_citation_categories(retained_review, kind):
    packet = retained_review['packet']
    ref = {'diff': packet['diff_ref'], 'source': packet['source_refs'][0],
           'receipt': packet['checks'][0]['receipt_ref'], 'decision': packet['decision_ref']}[kind]
    retained_review['judgment']['evidence_refs'] = list(dict.fromkeys([packet['diff_ref'], ref]))
    validate_retained(retained_review)


@pytest.mark.parametrize('kind', ['decision_only', 'no_refs', 'unrelated', 'plan', 'snapshot',
                                  'original_baseline', 'details', 'stdout', 'poisoned_allowlist'])
def test_v1_rejects_missing_diff_and_non_citable_packet_hashes(retained_review, kind):
    packet = retained_review['packet']
    if kind == 'decision_only':
        refs = [packet['decision_ref']]
    elif kind == 'no_refs':
        refs = []
    else:
        ref = {'unrelated': 'sha256:' + 'f' * 64, 'plan': packet['plan_hash'],
               'snapshot': packet['snapshot'], 'original_baseline': packet['original_baseline'],
               'details': packet['checks'][0]['receipt']['details_ref'],
               'stdout': packet['checks'][0]['receipt']['output_refs'][0],
               'poisoned_allowlist': 'sha256:' + 'e' * 64}[kind]
        refs = [packet['diff_ref'], ref]
        if kind == 'poisoned_allowlist':
            packet['allowed_evidence_refs'] = refs
    retained_review['judgment']['evidence_refs'] = refs
    with pytest.raises(Mark2Error) as error:
        validate_retained(retained_review)
    assert error.value.code == 'REVIEW_PROVENANCE'


def test_current_packet_advertises_exact_citations_consumed_by_reviewer(project, tmp_path):
    values = reviewer_fixture(project, tmp_path, 'advertised')
    store, _, started, _, _, _, _ = values
    packet = review_packet(store, started['task_id'])
    expected = sorted({packet['diff_ref'], packet['decision_ref'], *packet['source_refs'],
                       packet['checks'][0]['receipt_ref']})
    assert packet['required_evidence_refs'] == [packet['diff_ref']]
    assert packet['allowed_evidence_refs'] == expected
    result = invoke(values)
    assert result['output']['evidence_refs'] == expected
    assert verify_bound_review(store, started['task_id'], result['bound_review']) == result['output']


def test_decision_citation_binds_raw_judgment_without_changing_it(project, tmp_path):
    values = reviewer_fixture(project, tmp_path, 'decision')
    result = invoke(values)
    store, _, started, _, _, _, _ = values
    packet = json.loads(store.read_artifact(result['record']['review_packet_ref']))
    assert result['output']['evidence_refs'] == [packet['diff_ref'], packet['decision_ref']]
    assert json.loads(store.read_artifact(result['record']['judgment_ref'])) == result['output']
    assert verify_bound_review(store, started['task_id'], result['bound_review']) == result['output']


@pytest.mark.parametrize('mode', ['decision', 'receipt'])
def test_legacy_still_rejects_decision_and_check_citations(project, tmp_path, mode):
    values = reviewer_fixture(project, tmp_path, mode)
    packet = review_packet(values[0], values[2]['task_id'], contract='code-review/v2')
    assert 'allowed_evidence_refs' not in packet and 'required_evidence_refs' not in packet
    with pytest.raises(Mark2Error) as error:
        invoke(values, legacy=True)
    assert error.value.code == 'REVIEW_PROVENANCE' and error.value.rejected_result


def test_legacy_still_accepts_actual_source_citations(retained_review):
    packet = copy.deepcopy(retained_review['packet'])
    packet['judgment_contract'] = 'code-review/v2'
    supplied = {'author_context_id': 'author', 'snapshot': packet['snapshot'], 'plan_hash': packet['plan_hash']}
    judgment = {'schema': 'code-review/v2', 'verdict': 'APPROVE', 'findings': [],
                'reviewer_id': 'reviewer', 'author_id': 'author', 'independent': True,
                'snapshot': packet['snapshot'], 'plan_hash': packet['plan_hash'],
                'evidence_refs': [packet['diff_ref'], *packet['source_refs']]}
    validate_judgment(judgment, packet, context_id='reviewer', supplied=supplied, contract='code-review/v2')
