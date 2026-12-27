"""Regression tests for Gap 1: unsupported completion claims."""
from __future__ import annotations

import copy
import json
import sys
import pytest
from mark2.state import Store
from mark2.runtime import Runtime
from mark2.controller import run, make_compact_plan, create_alignment, _format_result
from mark2.tools import Gateway
from mark2.acceptance import accept
from mark2.alignment import alignment_packet, validate_alignment
from mark2.errors import Mark2Error
from mark2.util import digest
from tests.test_compact_controller import TrackingWorker
from tests.test_dispatch import route
from tests.gap1_helpers import exact_bundle, unittest_bundle


def test_manual_wrong_text_cannot_reach_accepted(project):
    store = Store(project)
    runtime = Runtime(store)
    criterion = "value.txt contains exactly new newline"
    started = runtime.start(criterion, [{'id': 'AC-01', 'statement': criterion}], paths=['value.txt'], size='S', risk='low')
    bundle = exact_bundle('value.txt', 'new\n')
    plan = make_compact_plan(store, started, paths=['value.txt'], verification=bundle)
    pin = runtime.submit_plan(plan)['plan_hash']
    runtime.authorize(started['task_id'], pin, source='offline audit of acceptance', execution_mode='local')
    gateway = Gateway(store, started['task_id'])
    gateway.perform('write-bad', 'implementer', 'W-1', 'patch.apply', {
        'path': 'value.txt',
        'before_hash': digest(b'old\n'),
        'content': 'WRONG\n',
    })
    checked = gateway.perform('check-bad', 'test_executor', 'verification', 'tests.run', {'check_id': 'C-01'})
    assert checked['details']['verification']['passed'] is False

    # 1. Attempting to complete the item fails WORK_ITEM_CHECK because the check failed
    with pytest.raises(Mark2Error) as exc_complete:
        runtime.complete_item(started['task_id'], 'W-1')
    assert exc_complete.value.code == 'WORK_ITEM_CHECK'

    # 2. Attempting accept with generated BLOCKED draft fails
    blocked_draft = create_alignment(store, started['task_id'])
    with pytest.raises(Mark2Error) as exc_blocked:
        accept(store, started['task_id'], alignment=blocked_draft)
    assert exc_blocked.value.code in {'WORK_ITEM_INCOMPLETE', 'ALIGNMENT_FAILED', 'CHECK_FAILED'}

    # 3. Even if a caller attempts an artificial PASS judgment citing the failed check:
    info = alignment_packet(store, started['task_id'], allow_expired=True)
    packet = info['packet']
    forged_pass = {
        'schema': 'alignment/v2',
        'packet_ref': info['packet_ref'],
        'original_request_hash': packet['original_request_hash'],
        'steering_version': packet['steering_version'],
        'verdict': 'PASS',
        'unresolved_issues': [],
        'criterion_results': [{
            'id': 'AC-01',
            'status': 'satisfied',
            'evidence': [{'receipt_ref': checked['receipt'], 'observation_indexes': [0]}],
            'rationale': 'Claimed satisfaction despite wrong text.',
            'source_refs': [packet['diff_ref']],
            'limitations': [],
        }],
    }
    with pytest.raises(Mark2Error) as exc_check:
        accept(store, started['task_id'], alignment=forged_pass)
    assert exc_check.value.code in {'WORK_ITEM_INCOMPLETE', 'CHECK_FAILED'}
    assert store.task(started['task_id'])['status'] != 'ACCEPTED'


def test_manual_wrong_arithmetic_cannot_reach_accepted(project):
    (project / 'test_calc.py').write_text(
        "import unittest\nfrom calc import add\n\n"
        "class CalcTest(unittest.TestCase):\n"
        "    def test_positive(self): self.assertEqual(add(2, 3), 5)\n"
        "    def test_negative(self): self.assertEqual(add(-2, 3), 1)\n"
        "    def test_zero(self): self.assertEqual(add(0, 0), 0)\n"
    )
    initial = "def add(a, b):\n    return a - b\n"
    wrong = "def add(a, b):\n    return 999\n"
    (project / 'calc.py').write_text(initial)

    store = Store(project)
    runtime = Runtime(store)
    criterion = "calc.add passes unittest test_calc"
    started = runtime.start(criterion, [{'id': 'AC-01', 'statement': criterion}], paths=['calc.py'], size='S', risk='low')
    bundle = unittest_bundle('test_calc', test_count_min=3, required_inputs=['calc.py', 'test_calc.py'])
    plan = make_compact_plan(store, started, paths=['calc.py'], verification=bundle)
    pin = runtime.submit_plan(plan)['plan_hash']
    runtime.authorize(started['task_id'], pin, source='offline audit of acceptance', execution_mode='local')
    gateway = Gateway(store, started['task_id'])
    gateway.perform('write-bad', 'implementer', 'W-1', 'patch.apply', {
        'path': 'calc.py',
        'before_hash': digest(initial.encode()),
        'content': wrong,
    })
    checked = gateway.perform('check-bad', 'test_executor', 'verification', 'tests.run', {'check_id': 'C-01'})
    assert checked['details']['verification']['passed'] is False

    with pytest.raises(Mark2Error) as exc_complete:
        runtime.complete_item(started['task_id'], 'W-1')
    assert exc_complete.value.code == 'WORK_ITEM_CHECK'

    with pytest.raises(Mark2Error) as exc:
        accept(store, started['task_id'], alignment=create_alignment(store, started['task_id']))
    assert exc.value.code in {'WORK_ITEM_INCOMPLETE', 'ALIGNMENT_FAILED', 'CHECK_FAILED'}
    assert store.task(started['task_id'])['status'] != 'ACCEPTED'


def test_real_local_no_provider_exact_acceptance(project):
    """Genuine local acceptance with no provider: reaches ACCEPTED, provider_live_certified false."""
    store = Store(project)
    runtime = Runtime(store)
    criterion = "value.txt contains exactly new newline"
    started = runtime.start(criterion, [{'id': 'AC-01', 'statement': criterion}], paths=['value.txt'], size='S', risk='low')
    bundle = exact_bundle('value.txt', 'new\n')
    plan = make_compact_plan(store, started, paths=['value.txt'], verification=bundle)
    pin = runtime.submit_plan(plan)['plan_hash']
    runtime.authorize(started['task_id'], pin, source='test operator local execution', execution_mode='local')

    gateway = Gateway(store, started['task_id'])
    gateway.perform('write-good', 'implementer', 'W-1', 'patch.apply', {
        'path': 'value.txt',
        'before_hash': digest(b'old\n'),
        'content': 'new\n',
    })
    checked = gateway.perform('check-good', 'test_executor', 'verification', 'tests.run', {'check_id': 'C-01'})
    assert checked['details']['verification']['passed'] is True
    runtime.complete_item(started['task_id'], 'W-1')

    # Construct genuine explicit v2 alignment from actual packet
    info = alignment_packet(store, started['task_id'], allow_expired=True)
    packet = info['packet']
    align = {
        'schema': 'alignment/v2',
        'packet_ref': info['packet_ref'],
        'original_request_hash': packet['original_request_hash'],
        'steering_version': packet['steering_version'],
        'verdict': 'PASS',
        'unresolved_issues': [],
        'criterion_results': [{
            'id': 'AC-01',
            'status': 'satisfied',
            'evidence': [{'receipt_ref': checked['receipt'], 'observation_indexes': [0]}],
            'rationale': 'Explicit local check observation 0 verified value.txt has exact requested new content.',
            'source_refs': [packet['diff_ref']],
            'limitations': [],
        }],
    }
    report = accept(store, started['task_id'], alignment=align)

    assert report['status'] == 'ACCEPTED'
    assert report['provider_live_certified'] is False
    assert report['evidence_tier'] == 'OFFLINE_VERIFIED_LOCAL_UNISOLATED'
    formatted = _format_result(store, started['task_id'], result=report)
    assert formatted['completion_state']['accepted'] is True
    assert (project / 'value.txt').read_text() == 'new\n'


def test_calc_unittest_defect_rejection_and_correction_acceptance(project):
    """Full cycle: test negative controls (subtraction, 999), preserve receipts, apply return a+b, and accept."""
    (project / 'test_calc.py').write_text(
        "import unittest\nfrom calc import add\n\n"
        "class CalcTest(unittest.TestCase):\n"
        "    def test_positive(self): self.assertEqual(add(2, 3), 5)\n"
        "    def test_negative(self): self.assertEqual(add(-2, 3), 1)\n"
        "    def test_zero(self): self.assertEqual(add(0, 0), 0)\n"
    )
    initial_sub = "def add(a, b):\n    return a - b\n"
    (project / 'calc.py').write_text(initial_sub)

    store = Store(project)
    runtime = Runtime(store)
    criterion = "calc.add passes unittest test_calc with 3 cases"
    started = runtime.start(criterion, [{'id': 'AC-01', 'statement': criterion}], paths=['calc.py'], size='S', risk='low')
    bundle = unittest_bundle('test_calc', test_count_min=3, required_inputs=['calc.py', 'test_calc.py'])
    plan = make_compact_plan(store, started, paths=['calc.py'], verification=bundle)
    pin = runtime.submit_plan(plan)['plan_hash']
    runtime.authorize(started['task_id'], pin, source='test operator calc verification', execution_mode='local')

    gateway = Gateway(store, started['task_id'])

    # 1. Defect 1: baseline subtraction fails
    sub_check = gateway.perform('check-sub', 'test_executor', 'verification', 'tests.run', {'check_id': 'C-01'})
    assert sub_check['details']['verification']['passed'] is False
    sub_receipt = sub_check['receipt']

    # 2. Defect 2: constant-999 defect fails
    gateway.perform('write-999', 'implementer', 'W-1', 'patch.apply', {
        'path': 'calc.py',
        'before_hash': digest(initial_sub.encode()),
        'content': "def add(a, b):\n    return 999\n",
    })
    nine_check = gateway.perform('check-999', 'test_executor', 'verification', 'tests.run', {'check_id': 'C-01'})
    assert nine_check['details']['verification']['passed'] is False
    nine_receipt = nine_check['receipt']

    # Both negative receipts are preserved in the artifact store
    assert store.read_artifact(sub_receipt) is not None
    assert store.read_artifact(nine_receipt) is not None

    # Attempting to complete work item with 999 fails WORK_ITEM_CHECK
    with pytest.raises(Mark2Error) as exc_ci:
        runtime.complete_item(started['task_id'], 'W-1')
    assert exc_ci.value.code == 'WORK_ITEM_CHECK'

    # Attempting acceptance with 999 fails
    with pytest.raises(Mark2Error) as exc_defect:
        accept(store, started['task_id'], alignment=create_alignment(store, started['task_id']))
    assert exc_defect.value.code in {'WORK_ITEM_INCOMPLETE', 'ALIGNMENT_FAILED', 'CHECK_FAILED'}

    # 3. Correction: write return a + b
    gateway.perform('write-correct', 'implementer', 'W-1', 'patch.apply', {
        'path': 'calc.py',
        'before_hash': digest("def add(a, b):\n    return 999\n".encode()),
        'content': "def add(a, b):\n    return a + b\n",
    })
    correct_check = gateway.perform('check-correct', 'test_executor', 'verification', 'tests.run', {'check_id': 'C-01'})
    assert correct_check['details']['verification']['passed'] is True
    runtime.complete_item(started['task_id'], 'W-1')

    # Explicit v2 alignment citing the passing receipt
    info = alignment_packet(store, started['task_id'], allow_expired=True)
    packet = info['packet']
    align = {
        'schema': 'alignment/v2',
        'packet_ref': info['packet_ref'],
        'original_request_hash': packet['original_request_hash'],
        'steering_version': packet['steering_version'],
        'verdict': 'PASS',
        'unresolved_issues': [],
        'criterion_results': [{
            'id': 'AC-01',
            'status': 'satisfied',
            'evidence': [{'receipt_ref': correct_check['receipt'], 'observation_indexes': [0]}],
            'rationale': 'All 3 unittest cases passed for add(a, b).',
            'source_refs': [packet['diff_ref']],
            'limitations': [],
        }],
    }
    report = accept(store, started['task_id'], alignment=align)
    assert report['status'] == 'ACCEPTED'
    assert report['provider_live_certified'] is False
    assert (project / 'calc.py').read_text() == "def add(a, b):\n    return a + b\n"


def test_plan_admission_rejects_weak_and_forged_checks(project):
    """Print-OK, compile-only, and forged test-count output via python -c are blocked at admission."""
    store = Store(project)
    runtime = Runtime(store)

    # 1. Print-OK only
    started1 = runtime.start("print-ok task", [{'id': 'AC-01', 'statement': 'must print ok'}], paths=['value.txt'])
    bad_bundle1 = {
        'schema': 'compact-verification/v1',
        'checks': [{
            'id': 'C-01', 'argv': [sys.executable, '-c', "print('OK')"], 'cwd': '.', 'timeout_seconds': 5,
            'expected_exit_code': 0, 'method_refs': ['V-01'], 'required_inputs': ['value.txt'],
            'environment': {'kind': 'local', 'image': None},
            'expectations': [{'kind': 'stdout_contains', 'path': None, 'value': 'OK'}],
        }],
        'methods': [{
            'id': 'V-01', 'criterion_id': 'AC-01', 'behavior_under_test': 'print', 'method_kind': 'exact_text',
            'oracle_source': {'kind': 'user_requirement', 'ref': 'task:AC-01', 'hash': digest(b'OK')},
            'required_inputs': ['value.txt'], 'fixture_or_environment': 'stdout',
            'expected_observation': 'OK', 'counterexample_or_negative_control': 'none',
            'coverage_limits': [], 'independence_level': 'requirement_based',
        }],
    }
    plan1 = make_compact_plan(store, started1, paths=['value.txt'], verification=bad_bundle1)
    with pytest.raises(Mark2Error) as exc1:
        runtime.submit_plan(plan1)
    assert exc1.value.code == 'VERIFICATION_REQUIRED'

    # 2. Compile-only (syntax)
    started2 = runtime.start("compile task", [{'id': 'AC-01', 'statement': 'must compile'}], paths=['calc.py'])
    bad_bundle2 = {
        'schema': 'compact-verification/v1',
        'checks': [{
            'id': 'C-01', 'argv': [sys.executable, '-m', 'py_compile', 'calc.py'], 'cwd': '.', 'timeout_seconds': 5,
            'expected_exit_code': 0, 'method_refs': ['V-01'], 'required_inputs': ['calc.py'],
            'environment': {'kind': 'local', 'image': None},
            'expectations': [{'kind': 'file_equals', 'path': 'calc.py', 'value': 'dummy'}],
        }],
        'methods': [{
            'id': 'V-01', 'criterion_id': 'AC-01', 'behavior_under_test': 'compile', 'method_kind': 'exact_text',
            'oracle_source': {'kind': 'user_requirement', 'ref': 'task:AC-01', 'hash': digest(b'compile')},
            'required_inputs': ['calc.py'], 'fixture_or_environment': 'syntax',
            'expected_observation': 'compiled', 'counterexample_or_negative_control': 'none',
            'coverage_limits': [], 'independence_level': 'requirement_based',
        }],
    }
    plan2 = make_compact_plan(store, started2, paths=['calc.py'], verification=bad_bundle2)
    with pytest.raises(Mark2Error) as exc2:
        runtime.submit_plan(plan2)
    assert exc2.value.code == 'VERIFICATION_REQUIRED'

    # 3. Forged test count via python -c
    started3 = runtime.start("fake count task", [{'id': 'AC-01', 'statement': 'fake 3 tests'}], paths=['calc.py'])
    bad_bundle3 = {
        'schema': 'compact-verification/v1',
        'checks': [{
            'id': 'C-01', 'argv': [sys.executable, '-c', "print('Ran 3 tests\nOK')"], 'cwd': '.', 'timeout_seconds': 5,
            'expected_exit_code': 0, 'method_refs': ['V-01'], 'required_inputs': ['calc.py'],
            'environment': {'kind': 'local', 'image': None},
            'expectations': [{'kind': 'test_count_min', 'path': None, 'value': '3'}],
        }],
        'methods': [{
            'id': 'V-01', 'criterion_id': 'AC-01', 'behavior_under_test': 'fake count', 'method_kind': 'behavior',
            'oracle_source': {'kind': 'user_requirement', 'ref': 'task:AC-01', 'hash': digest(b'fake')},
            'required_inputs': ['calc.py'], 'fixture_or_environment': 'fake',
            'expected_observation': 'Ran 3 tests', 'counterexample_or_negative_control': 'none',
            'coverage_limits': [], 'independence_level': 'requirement_based',
        }],
    }
    plan3 = make_compact_plan(store, started3, paths=['calc.py'], verification=bad_bundle3)
    with pytest.raises(Mark2Error) as exc3:
        runtime.submit_plan(plan3)
    assert exc3.value.code == 'VERIFICATION_REQUIRED'


def test_substantive_alignment_adversarial_rejections(project):
    """Test adversarial alignment documents: uncovered criteria, swapped receipts, failed observation index, stale write."""
    store = Store(project)
    runtime = Runtime(store)
    criteria = [
        {'id': 'AC-01', 'statement': 'value.txt has new'},
        {'id': 'AC-02', 'statement': 'unrelated.txt is unchanged'},
    ]
    started = runtime.start("Two criteria task", criteria, paths=['value.txt'])
    bundle = {
        'schema': 'compact-verification/v1',
        'checks': [{
            'id': 'C-01', 'argv': [sys.executable, '-B', '-c', 'pass'], 'cwd': '.', 'timeout_seconds': 5,
            'expected_exit_code': 0, 'method_refs': ['V-01', 'V-02'], 'required_inputs': ['value.txt', 'unrelated.txt'],
            'environment': {'kind': 'local', 'image': None},
            'expectations': [
                {'kind': 'file_equals', 'path': 'value.txt', 'value': 'new\n'},
                {'kind': 'file_equals', 'path': 'unrelated.txt', 'value': 'preserve\n'},
            ],
        }],
        'methods': [
            {
                'id': 'V-01', 'criterion_id': 'AC-01', 'behavior_under_test': 'value', 'method_kind': 'exact_text',
                'oracle_source': {'kind': 'user_requirement', 'ref': 'task:AC-01', 'hash': digest(b'new\n')},
                'required_inputs': ['value.txt'], 'fixture_or_environment': 'snap',
                'expected_observation': 'new\n', 'counterexample_or_negative_control': 'mismatch',
                'coverage_limits': [], 'independence_level': 'requirement_based',
            },
            {
                'id': 'V-02', 'criterion_id': 'AC-02', 'behavior_under_test': 'unrelated', 'method_kind': 'exact_text',
                'oracle_source': {'kind': 'user_requirement', 'ref': 'task:AC-02', 'hash': digest(b'preserve\n')},
                'required_inputs': ['unrelated.txt'], 'fixture_or_environment': 'snap',
                'expected_observation': 'preserve\n', 'counterexample_or_negative_control': 'mismatch',
                'coverage_limits': [], 'independence_level': 'requirement_based',
            },
        ],
    }
    plan = make_compact_plan(store, started, paths=['value.txt'], verification=bundle)
    pin = runtime.submit_plan(plan)['plan_hash']
    runtime.authorize(started['task_id'], pin, source='test operator', execution_mode='local')

    gateway = Gateway(store, started['task_id'])
    gateway.perform('write-1', 'implementer', 'W-1', 'patch.apply', {
        'path': 'value.txt', 'before_hash': digest(b'old\n'), 'content': 'new\n',
    })
    checked = gateway.perform('check-1', 'test_executor', 'verification', 'tests.run', {'check_id': 'C-01'})
    assert checked['details']['verification']['passed'] is True
    runtime.complete_item(started['task_id'], 'W-1')

    info = alignment_packet(store, started['task_id'], allow_expired=True)
    packet = info['packet']
    diff_ref = packet['diff_ref']
    rec = checked['receipt']

    # 1. Two criteria with only one covered -> ALIGNMENT_FAILED
    align_one_covered = {
        'schema': 'alignment/v2',
        'packet_ref': info['packet_ref'],
        'original_request_hash': packet['original_request_hash'],
        'steering_version': packet['steering_version'],
        'verdict': 'PASS',
        'unresolved_issues': [],
        'criterion_results': [{
            'id': 'AC-01',
            'status': 'satisfied',
            'evidence': [{'receipt_ref': rec, 'observation_indexes': [0]}],
            'rationale': 'Only AC-01 provided',
            'source_refs': [diff_ref],
            'limitations': [],
        }],
    }
    with pytest.raises(Mark2Error) as exc_cov:
        validate_alignment(store, started['task_id'], align_one_covered, evidence={})
    assert exc_cov.value.code == 'ALIGNMENT_FAILED'

    # 2. Citing ineligible receipt (invented or wrong criterion) -> ALIGNMENT_EVIDENCE
    align_bad_rec = {
        'schema': 'alignment/v2',
        'packet_ref': info['packet_ref'],
        'original_request_hash': packet['original_request_hash'],
        'steering_version': packet['steering_version'],
        'verdict': 'PASS',
        'unresolved_issues': [],
        'criterion_results': [
            {
                'id': 'AC-01', 'status': 'satisfied',
                'evidence': [{'receipt_ref': rec, 'observation_indexes': [0]}],
                'rationale': 'AC-01 valid', 'source_refs': [diff_ref], 'limitations': [],
            },
            {
                'id': 'AC-02', 'status': 'satisfied',
                'evidence': [{'receipt_ref': digest(b'ineligible_receipt'), 'observation_indexes': [1]}],
                'rationale': 'AC-02 invalid rec', 'source_refs': [diff_ref], 'limitations': [],
            },
        ],
    }
    with pytest.raises(Mark2Error) as exc_rec:
        validate_alignment(store, started['task_id'], align_bad_rec, evidence={})
    assert exc_rec.value.code == 'ALIGNMENT_EVIDENCE'

    # 3. Citing an observation index that did not qualify or is out of range -> ALIGNMENT_EVIDENCE
    align_bad_idx = {
        'schema': 'alignment/v2',
        'packet_ref': info['packet_ref'],
        'original_request_hash': packet['original_request_hash'],
        'steering_version': packet['steering_version'],
        'verdict': 'PASS',
        'unresolved_issues': [],
        'criterion_results': [
            {
                'id': 'AC-01', 'status': 'satisfied',
                'evidence': [{'receipt_ref': rec, 'observation_indexes': [99]}],
                'rationale': 'AC-01 bad index', 'source_refs': [diff_ref], 'limitations': [],
            },
            {
                'id': 'AC-02', 'status': 'satisfied',
                'evidence': [{'receipt_ref': rec, 'observation_indexes': [1]}],
                'rationale': 'AC-02 valid', 'source_refs': [diff_ref], 'limitations': [],
            },
        ],
    }
    with pytest.raises(Mark2Error) as exc_idx:
        validate_alignment(store, started['task_id'], align_bad_idx, evidence={})
    assert exc_idx.value.code == 'ALIGNMENT_EVIDENCE'


def test_public_simulated_worker_not_accepted(project):
    worker_bad = TrackingWorker(project, {'value.txt': 'WRONG\n'})
    bundle = exact_bundle('value.txt', 'new\n')
    # Bad worker fails check
    with pytest.raises(Mark2Error) as exc:
        run(
            Store(project),
            'Change value.txt to new',
            ['value.txt contains exactly new newline'],
            paths=['value.txt'],
            verification=bundle,
            authority_source='offline audit of controller',
            execution_mode='local',
            routes=[route('implementer', risk='low', effort='low')],
            provider_factory=lambda _: worker_bad,
            auto_align=True,
        )
    assert exc.value.code == 'CHECK_FAILED'

    # Good worker reaches AWAITING_ALIGNMENT with auto_align=True (auto_align draft never creates PASS)
    worker_good = TrackingWorker(project, {'value.txt': 'new\n'})
    res_good = run(
        Store(project),
        'Change value.txt to new',
        ['value.txt contains exactly new newline'],
        paths=['value.txt'],
        verification=bundle,
        authority_source='offline audit of controller',
        execution_mode='local',
        routes=[route('implementer', risk='low', effort='low')],
        provider_factory=lambda _: worker_good,
        auto_align=True,
    )
    assert res_good['stage'] == 'AWAITING_ALIGNMENT'
    assert res_good['completion_state']['accepted'] is False

    # Author explicit alignment and close out; because worker is simulated, final outcome is SIMULATED, accepted is False
    from mark2.controller import continue_task
    info = alignment_packet(Store(project), res_good['task_id'], allow_expired=True)
    packet = info['packet']
    align = {
        'schema': 'alignment/v2',
        'packet_ref': info['packet_ref'],
        'original_request_hash': packet['original_request_hash'],
        'steering_version': packet['steering_version'],
        'verdict': 'PASS',
        'unresolved_issues': [],
        'criterion_results': [{
            'id': 'AC-01',
            'status': 'satisfied',
            'evidence': [{'receipt_ref': res_good['checks']['C-01']['receipt'], 'observation_indexes': [0]}],
            'rationale': 'Verified new content.',
            'source_refs': [packet['diff_ref']],
            'limitations': [],
        }],
    }
    final_res = continue_task(
        Store(project),
        res_good['task_id'],
        execution_mode='local',
        routes=[route('implementer', risk='low', effort='low')],
        provider_factory=lambda _: worker_good,
        alignment=align,
    )
    assert final_res['status'] == 'SIMULATED'
    assert final_res['completion_state']['accepted'] is False
    assert final_res['completion_state']['simulated'] is True
    assert 'certified' not in final_res['next_action'].lower()


def test_public_worker_auto_align_false_stops_awaiting_alignment(project):
    worker = TrackingWorker(project, {'value.txt': 'new\n'})
    bundle = exact_bundle('value.txt', 'new\n')
    result = run(
        Store(project),
        'Change value.txt to new',
        ['value.txt contains exactly new newline'],
        paths=['value.txt'],
        verification=bundle,
        authority_source='offline audit of controller',
        execution_mode='local',
        routes=[route('implementer', risk='low', effort='low')],
        provider_factory=lambda _: worker,
        auto_align=False,
    )

    assert result['stage'] == 'AWAITING_ALIGNMENT'
    assert result['completion_state']['accepted'] is False


def test_probe_exemption_plan_with_empty_required_writes_never_reaches_accepted(project):
    """A plan with required_writes: [] and only diagnostic checks must never reach ACCEPTED (fails with SCOPE_INCOMPLETE or earlier)."""
    from mark2.state import Store
    from mark2.runtime import Runtime
    from mark2.acceptance import accept
    from mark2.resources import resource_hash
    from mark2.tools import Gateway
    from mark2.errors import Mark2Error
    import sys

    store = Store(project)
    runtime = Runtime(store)
    started = runtime.start(
        "Measure diagnostic metric only",
        [{"id": "AC-01", "statement": "A metric was reported"}],
        paths=["value.txt"],
        size="S",
        risk="low",
    )
    task_id = started["task_id"]

    diag_check = {
        "id": "C-01",
        "argv": [sys.executable, "-c", "print('OK')"],
        "cwd": ".",
        "timeout_seconds": 10,
        "expected_exit_code": 0,
        "method_refs": ["V-01"],
        "required_inputs": ["value.txt"],
        "environment": {"kind": "local", "image": None},
        "expectations": [{"kind": "stdout_contains", "path": None, "value": "OK"}],
    }
    diag_method = {
        "schema": "verification-method/v1",
        "id": "V-01",
        "criterion_id": "AC-01",
        "behavior_under_test": "diagnostic check",
        "method_kind": "behavior",
        "oracle_source": {"kind": "user_requirement", "ref": "task:AC-01", "hash": digest(b"probe-oracle")},
        "required_inputs": ["value.txt"],
        "fixture_or_environment": "local",
        "expected_observation": "OK",
        "counterexample_or_negative_control": "empty fails",
        "coverage_limits": [],
        "independence_level": "requirement_based",
        "snapshot_ref": started["base_snapshot"],
        "result_receipt_refs": [],
    }
    decision = store.artifact({
        "schema": "decision/v2",
        "question": "Diagnostic measurement",
        "considered_options": [{"id": "probe", "benefits": ["b"], "downside": ["d"], "assumptions": ["a"]}],
        "choice": "probe",
        "rationale": "measure only",
        "invariants": ["none"],
        "allowed_local_choices": [],
        "unresolved_decisions": [],
        "probe_refs": [],
    })
    probe_plan = {
        "schema": "change-plan/v2",
        "project_id": store.project_id,
        "task_id": task_id,
        "original_request_hash": started["brief"]["original_request_hash"],
        "steering_version": 0,
        "base_snapshot": started["base_snapshot"],
        "decision_ref": decision,
        "resource_hash": resource_hash(),
        "policy_version": "gateway/v1",
        "size": "S",
        "risk": "low",
        "scope": ["value.txt"],
        "required_writes": [],  # Probe exemption: no code mutation
        "criteria": started["brief"]["criteria"],
        "methods": [diag_method],
        "tasks": [{"id": "W-1", "role": "implementer", "objective": "measure", "ownership": ["value.txt"], "dependencies": [], "checks": ["C-01"]}],
        "checks": [diag_check],
        "unresolved_decisions": [],
        "rollback": "git checkout .",
    }
    pin = runtime.submit_plan(probe_plan)["plan_hash"]
    runtime.authorize(task_id, pin, source="test authority", execution_mode="local")
    gw = Gateway(store, task_id)
    gw.perform("check-diag", "test_executor", "verification", "tests.run", {"check_id": "C-01"})
    runtime.complete_item(task_id, "W-1")

    # Now attempt acceptance: must never reach ACCEPTED, fails with SCOPE_INCOMPLETE (acceptance.py:59) or earlier
    with pytest.raises(Mark2Error) as exc:
        accept(store, task_id)
    assert exc.value.code in {"SCOPE_INCOMPLETE", "ACCEPTANCE_BLOCKED", "ALIGNMENT_REQUIRED", "VERIFICATION_REQUIRED"}
    assert store.task(task_id)["status"] != "ACCEPTED"
