"""Reusable test helpers for Mark 2 Gap 1 verification and acceptance tests."""
from __future__ import annotations

import sys
from mark2.util import digest


def exact_bundle(
    path: str = 'value.txt',
    expected: str = 'new\n',
    criterion_id: str = 'AC-01',
    check_id: str = 'C-01',
    method_id: str = 'V-01',
) -> dict:
    expected_bytes = expected.encode('utf-8')
    method = {
        'id': method_id,
        'criterion_id': criterion_id,
        'behavior_under_test': 'exact requested content',
        'method_kind': 'exact_text',
        'oracle_source': {
            'kind': 'user_requirement',
            'ref': f'task:{criterion_id}',
            'hash': digest(expected_bytes),
        },
        'required_inputs': [path],
        'fixture_or_environment': 'disposable snapshot',
        'expected_observation': expected,
        'counterexample_or_negative_control': 'mismatched contents fail exact-text assertion',
        'coverage_limits': ['exact requested content only'],
        'independence_level': 'requirement_based',
    }
    check = {
        'id': check_id,
        'argv': [sys.executable, '-B', '-c', 'pass'],
        'cwd': '.',
        'timeout_seconds': 10,
        'expected_exit_code': 0,
        'method_refs': [method_id],
        'required_inputs': [path],
        'environment': {'kind': 'local', 'image': None},
        'expectations': [
            {'kind': 'file_equals', 'path': path, 'value': expected},
        ],
    }
    return {
        'schema': 'compact-verification/v1',
        'checks': [check],
        'methods': [method],
    }


def unittest_bundle(
    test_module: str = 'test_calc',
    test_count_min: int = 3,
    criterion_id: str = 'AC-01',
    check_id: str = 'C-01',
    method_id: str = 'V-01',
    required_inputs: list[str] | None = None,
) -> dict:
    req_inputs = required_inputs or ['calc.py', f'{test_module}.py']
    method = {
        'id': method_id,
        'criterion_id': criterion_id,
        'behavior_under_test': 'unittest suite behavior',
        'method_kind': 'behavior',
        'oracle_source': {
            'kind': 'user_requirement',
            'ref': f'task:{criterion_id}',
            'hash': digest(f'{test_module}:{test_count_min}'.encode('utf-8')),
        },
        'required_inputs': req_inputs,
        'fixture_or_environment': 'unittest runner',
        'expected_observation': f'{test_count_min} tests pass',
        'counterexample_or_negative_control': 'defective implementation fails unittest assertions',
        'coverage_limits': ['named test cases only'],
        'independence_level': 'requirement_based',
    }
    check = {
        'id': check_id,
        'argv': [sys.executable, '-B', '-m', 'unittest', '-q', test_module],
        'cwd': '.',
        'timeout_seconds': 10,
        'expected_exit_code': 0,
        'method_refs': [method_id],
        'required_inputs': req_inputs,
        'environment': {'kind': 'local', 'image': None},
        'expectations': [
            {'kind': 'test_count_min', 'path': None, 'value': str(test_count_min)},
        ],
    }
    return {
        'schema': 'compact-verification/v1',
        'checks': [check],
        'methods': [method],
    }


def assert_no_execution(store, task_id: str) -> None:
    with store.connect() as db:
        auths = db.execute("SELECT COUNT(*) FROM authorizations WHERE task_id=?", (task_id,)).fetchone()[0]
        receipts = db.execute("SELECT COUNT(*) FROM tool_receipts WHERE task_id=?", (task_id,)).fetchone()[0]
        invocations = db.execute("SELECT COUNT(*) FROM invocations WHERE task_id=?", (task_id,)).fetchone()[0]
    assert auths == 0, f"Expected 0 authorizations for task {task_id}, found {auths}"
    assert receipts == 0, f"Expected 0 tool receipts for task {task_id}, found {receipts}"
    assert invocations == 0, f"Expected 0 invocations for task {task_id}, found {invocations}"
