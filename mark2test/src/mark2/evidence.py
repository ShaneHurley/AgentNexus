"""Current-snapshot check evidence shared by dependency gates and orchestration."""
from __future__ import annotations
from .inputs import task_inventory,snapshot_hash,validate_receipt,receipt_scope_matches

import json

from .contracts import validate
from .errors import require
from .util import canonical, digest
from .verification import qualifying_observation_indexes


def check_states(store, task_id, body, plan):
    with store.connect() as db:
        grants = {row['id']:json.loads(row['body']) for row in db.execute('SELECT id,body FROM authorizations WHERE task_id=?',(task_id,))}
        rows = db.execute('SELECT hash,body FROM tool_receipts WHERE task_id=? ORDER BY rowid',(task_id,)).fetchall()
    current = snapshot_hash(store,body,body['current_inventory'])
    writes = [(json.loads(row['body']),row['hash']) for row in rows if json.loads(row['body'])['tool'] == 'patch.apply']
    latest_write = max((receipt['ended_at'] for receipt,_ in writes),default='')
    generation = digest([ref for _,ref in writes])
    result = {check['id']:{'status':'missing','receipt':None,'attempt_refs':[],'write_generation':generation} for check in plan['checks']}
    definitions = {check['id']:check for check in plan['checks']}
    passed = {}
    for row in rows:
        receipt = validate_receipt(json.loads(row['body']))
        if not receipt_scope_matches(body,receipt) or receipt['tool'] != 'tests.run' or receipt['plan_hash'] != body['plan_hash'] or receipt['base_snapshot'] != current:
            continue
        require(store.read_artifact(row['hash']) == canonical(receipt).encode(),'RECEIPT_CORRUPT','Check evidence differs from its immutable artifact')
        if receipt['started_at'] < latest_write:continue
        original = grants.get(receipt['authorization_ref'])
        if not original or original['revoked'] or original['project_id'] != store.project_id or original['task_id'] != task_id or original['plan_hash'] != body['plan_hash']:
            continue
        if original['scope'] != plan['scope'] or receipt['role'] not in original['roles'] or receipt['tool'] not in original['tools'] or receipt['started_at'] >= original['expires_at']:
            continue
        details = json.loads(store.read_artifact(receipt['details_ref']))
        if details.get('evidence_purpose') == 'probe':continue
        check_id = details.get('check_id')
        if check_id not in definitions:continue
        check = definitions[check_id]
        environment = 'docker:'+check['environment']['image'] if check['environment']['kind'] == 'docker' else 'local_unisolated'
        valid = (receipt['outcome'] == 'final' and not receipt['truncated'] and not receipt['simulated'] and
                 receipt['exit_code'] == check['expected_exit_code'] and receipt['result_snapshot'] == current and
                 receipt['argv'] == check['argv'] and receipt['cwd'] == check['cwd'] and receipt['environment'] == environment and
                 details.get('check_hash') == digest(check) and details.get('method_refs') == check['method_refs'] and
                 details.get('verification',{}).get('passed') is True)
        for ref in receipt['output_refs']:store.read_artifact(ref)
        state = result[check_id]
        state['attempt_refs'].append(row['hash'])
        passed[check_id] = passed.get(check_id,True) and valid
        state['status'] = 'passed' if passed[check_id] else 'failed'
        state['receipt'] = row['hash'] if passed[check_id] else None
    return result


def criterion_evidence(store, task_id: str, body: dict, plan: dict) -> dict[str, list[dict]]:
    """Build criterion-specific qualifying check observations for alignment and acceptance."""
    criteria = {item['id']: item for item in plan.get('criteria', [])}
    methods = {item['id']: item for item in plan.get('methods', [])}
    checks = {item['id']: item for item in plan.get('checks', [])}

    result = {crit_id: [] for crit_id in sorted(criteria)}
    states = check_states(store, task_id, body, plan)

    for check_id in sorted(checks):
        state = states.get(check_id)
        if not state or state.get('status') != 'passed' or not state.get('receipt'):
            continue
        check = checks[check_id]
        qualifying_indexes = qualifying_observation_indexes(check)
        if not qualifying_indexes:
            continue

        receipt_ref = state['receipt']
        receipt_bytes = store.read_artifact(receipt_ref)
        receipt = json.loads(receipt_bytes)
        details = json.loads(store.read_artifact(receipt['details_ref']))
        obs = details.get('verification', {}).get('observations', [])

        passed_qualifying = [
            idx for idx in qualifying_indexes
            if idx < len(obs) and obs[idx].get('passed') is True
        ]
        if not passed_qualifying:
            continue

        for method_id in check.get('method_refs', []):
            method = methods.get(method_id)
            if not method:
                continue
            crit_id = method.get('criterion_id')
            if crit_id not in result:
                continue
            if not any(e['check_id'] == check_id and e['receipt_ref'] == receipt_ref for e in result[crit_id]):
                result[crit_id].append({
                    'check_id': check_id,
                    'receipt_ref': receipt_ref,
                    'observation_indexes': sorted(passed_qualifying),
                })

    for crit_id in result:
        result[crit_id].sort(key=lambda x: x['check_id'])

    return result
