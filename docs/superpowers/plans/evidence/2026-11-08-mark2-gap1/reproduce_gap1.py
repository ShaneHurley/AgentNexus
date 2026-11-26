"""Offline reproductions; real local checks, isolated disposable projects only."""
import json
from pathlib import Path
import sys
import tempfile

ROOT = Path(__file__).resolve().parent
sys.path[:0] = [str(ROOT / 'src'), str(ROOT)]
from mark2.bootstrap import preview, apply
from mark2.controller import run, make_compact_plan, create_alignment, _format_result
from mark2.runtime import Runtime
from mark2.state import Store
from mark2.tools import Gateway
from mark2.acceptance import accept
from mark2.resources import validate_resources
from mark2.util import digest
from tests.test_compact_controller import TrackingWorker
from tests.test_dispatch import route


def project(name, initial):
    root = Path(tempfile.mkdtemp(prefix='gap1-project-', dir='/private/tmp'))
    (root / name).write_text(initial)
    tx = preview(root)
    apply(root, tx['transaction_id'], tx['expected_hash'])
    policy = root / '.mark2/policies.json'
    value = json.loads(policy.read_text())
    value['allow_local_checks'] = True
    policy.write_text(json.dumps(value))
    return root


def manual_case(name, initial, wrong, criterion):
    root = project(name, initial)
    store = Store(root)
    runtime = Runtime(store)
    started = runtime.start(criterion, [{'id': 'AC-01', 'statement': criterion}], paths=[name], size='S', risk='low')
    plan = make_compact_plan(store, started, paths=[name])
    pin = runtime.submit_plan(plan)['plan_hash']
    runtime.authorize(started['task_id'], pin, source='offline audit of acceptance', execution_mode='local')
    gateway = Gateway(store, started['task_id'])
    gateway.perform('write-bad', 'implementer', 'W-1', 'patch.apply', {'path': name, 'before_hash': digest(initial.encode()), 'content': wrong})
    checked = gateway.perform('check-bad', 'test_executor', 'verification', 'tests.run', {'check_id': 'C-01'})
    runtime.complete_item(started['task_id'], 'W-1')
    report = accept(store, started['task_id'], alignment=create_alignment(store, started['task_id']))
    formatted = _format_result(store, started['task_id'], result=report)
    return {'case': name, 'criterion': criterion, 'actual': (root / name).read_text(), 'argv': plan['checks'][0]['argv'],
            'check_passed': checked['details']['verification']['passed'], 'status': report['status'],
            'accepted': formatted['completion_state']['accepted'], 'provider_live_certified': report['provider_live_certified'], 'project': str(root)}


result = {'resources': validate_resources(), 'manual_cases': [
    manual_case('value.txt', 'old\n', 'WRONG\n', 'value.txt contains exactly new newline'),
    manual_case('calc.py', 'def add(a, b):\n    return a - b\n', 'def add(a, b):\n    return 999\n', 'calc.add(2, 3) equals 5'),
]}
for auto_align in (True, False):
    root = project('value.txt', 'old\n')
    worker = TrackingWorker(root, {'value.txt': 'WRONG\n'})
    report = run(Store(root), 'Change value.txt to new', ['value.txt contains exactly new newline'],
                 paths=['value.txt'], authority_source='offline audit of controller', execution_mode='local',
                 routes=[route('implementer', risk='low', effort='low')], provider_factory=lambda _: worker, auto_align=auto_align)
    result[f'controller_auto_align_{auto_align}'] = {'actual': (root/'value.txt').read_text(),
        'status': report['status'], 'accepted': report['completion_state']['accepted'], 'stage': report['stage'],
        'next_action': report['next_action'], 'provider_calls': len(worker.calls), 'project': str(root)}
(ROOT / 'reproduction-results.json').write_text(json.dumps(result, indent=2)+'\n')
print(json.dumps(result, indent=2))
