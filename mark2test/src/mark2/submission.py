"""Runtime-owned implementation provenance; raw model judgment stays immutable.

Legacy worker-result contracts never enter this path. Recovered responses stay
quarantined: only a normally completed admitted invocation can submit work.
"""
from __future__ import annotations
import json
import time
from .authority import Authority
from .contracts import validate
from .errors import require
from .inputs import snapshot_hash, task_inventory, validate_receipt, receipt_scope_matches
from .project import inventory
from .util import canonical, digest


def evidence(store, task_id, judgment, packet, *, supplied, recovery=False):
    validate(judgment, 'implementation-judgment/v1')
    validate(packet, 'worker-task/v5')
    task, body, plan, grant = Authority(store, task_id).records(allow_expired=recovery)
    if not recovery:
        from .state import is_durable_execution, active_budget_remaining
        is_durable = is_durable_execution(task, body, grant)
        deadline_ok = (active_budget_remaining(task, body) > 0) if is_durable else (task['deadline'] > time.time())
        require(task['status'] in {'READY_TO_BUILD','EXECUTING','VERIFYING','REVIEWING','REPAIR'} and
                not body.get('cancel_requested') and deadline_ok,
                'TASK_INELIGIBLE', 'Stopped or cancelled work cannot submit implementation')
        require(task['revision'] == supplied['admitted_revision'], 'STATE_RACE', 'Task revision changed during the admitted implementation invocation')
    valid_auths = set(body.get('authorization_lineage', [grant['id']])) | {grant['id']}
    require(packet['project_id'] == store.project_id and packet['task_id'] == task_id and
            packet['run_id'] == body['run_id'] and packet['plan_hash'] == body['plan_hash'] and
            packet['authorization_ref'] in valid_auths and supplied['task_id'] == task_id and
            supplied['project_id'] == store.project_id and supplied['plan_hash'] == body['plan_hash'] and
            supplied['output_contract'] == 'implementation-judgment/v1',
            'SUBMISSION_BINDING', 'Submission needs the actual admitted assignment and current authority')
    item = next((i for i in plan['tasks'] if i['id'] == packet['work_item_id']), None)
    require(item and item['role'] == 'implementer' and packet['ownership'] == item['ownership'] and
            item['checks'] and packet['verification'] == [c for c in plan['checks'] if c['id'] in item['checks']],
            'SUBMISSION_BINDING', 'Exact ownership and assigned coordinator checks are required')
    snapshot = snapshot_hash(store, body, body['current_inventory'])
    require(task_inventory(store, body, full_inventory=inventory) == body['current_inventory'],
            'SUBMISSION_SNAPSHOT', 'Repository inventory must match durable task inventory')
    if not recovery:
        require(supplied['snapshot'] == packet['workspace']['baseline_hash'] == packet['workspace']['expected_revision'] == snapshot,
                'SUBMISSION_SNAPSHOT', 'Admitted source and actual current source must agree')
    else:
        require(supplied['snapshot'] == packet['workspace']['baseline_hash'] == packet['workspace']['expected_revision'],
                'SUBMISSION_SNAPSHOT', 'Admitted source and assignment baseline must agree')
    from .inputs import selected
    expected_selected_snapshot = snapshot if not recovery else packet['workspace']['baseline_hash']
    require((not selected(body) and packet['input_manifest_ref'] is None and packet['input_snapshot_ref'] is None) or
            (selected(body) and packet['input_manifest_ref'] == body['input_manifest_ref'] and packet['input_snapshot_ref'] == expected_selected_snapshot),
            'SUBMISSION_BINDING', 'Selected coverage must match the exact admitted manifest and snapshot')
    require(judgment['status'] == 'READY_FOR_VERIFICATION' and not judgment['unresolved_issues'] and
            len(judgment['criterion_results']) == len(plan['criteria']) and
            {r['id'] for r in judgment['criterion_results']} == {r['id'] for r in plan['criteria']} and
            all(r['status'] == 'pending_verification' for r in judgment['criterion_results']),
            'SUBMISSION_CRITERIA', 'Only finished implementation with pending verification and no unresolved issues is ready')
    with store.connect() as db:
        rows = db.execute('SELECT hash,body FROM tool_receipts WHERE task_id=? ORDER BY rowid', (task_id,)).fetchall()
        ops = {r['key']: dict(r) for r in db.execute('SELECT * FROM invocations WHERE task_id=?', (task_id,))}
        events = [json.loads(r[0]) for r in db.execute('SELECT body FROM events WHERE task_id=? ORDER BY seq', (task_id,))]
    chain, latest, cursor = [], {}, plan['base_snapshot']
    for row in rows:
        receipt = validate_receipt(json.loads(row['body']))
        require(store.read_artifact(row['hash']) == canonical(receipt).encode(), 'RECEIPT_CORRUPT', 'Gateway receipt differs from immutable evidence')
        if receipt['plan_hash'] != body['plan_hash']:
            continue
        op = ops.get(receipt['operation_key'])
        event = next((e for e in events if e['event'] == 'operation_admitted' and e.get('key') == receipt['operation_key']), None)
        require(op and event and event.get('request_ref') and op['state'] == 'complete' and op['epoch'] == task['epoch'] and
                json.loads(op['result']).get('receipt') == row['hash'] and receipt['arguments_hash'] == op['args_hash'] and
                receipt_scope_matches(body, receipt) and receipt['project_id'] == store.project_id and
                receipt['task_id'] == task_id and receipt['run_id'] == body['run_id'] and receipt['outcome'] == 'final' and
                receipt['base_snapshot'] == cursor,
                'SUBMISSION_RECEIPTS', 'Submission needs an intact completed Gateway snapshot chain')
        request = json.loads(store.read_artifact(event['request_ref']))
        require(digest(request) == op['args_hash'] and request['plan_hash'] == body['plan_hash'] and
                request['role'] == receipt['role'] and request['work_item_id'] == receipt['work_item_id'] and
                request['tool'] == receipt['tool'] and request.get('expected_snapshot', cursor) == cursor,
                'SUBMISSION_RECEIPTS', 'Receipt must bind its exact admitted Gateway request')
        cursor = receipt['result_snapshot']; chain.append(row['hash'])
        if receipt['tool'] == 'patch.apply':
            details = json.loads(store.read_artifact(receipt['details_ref']))
            require(request['arguments']['path'] == details['path'] and
                    (request['arguments']['content'] is None and details['after_hash'] is None or
                     isinstance(request['arguments']['content'], str) and digest(request['arguments']['content'].encode()) == details['after_hash']),
                    'SUBMISSION_RECEIPTS', 'Patch evidence must match the exact requested source bytes')
            latest[details['path']] = (row['hash'], receipt, details)
    require(cursor == snapshot, 'SUBMISSION_RECEIPTS', 'Gateway chain must reach the admitted final source snapshot')
    written = {p: ref for p, (ref, rec, d) in latest.items() if rec['role'] == 'implementer' and
               rec['work_item_id'] == item['id'] and rec['authorization_ref'] == grant['id'] and rec['exit_code'] == 0 and
               not rec['truncated'] and d['after_hash'] == body['current_inventory'].get(p, {}).get('hash')}
    reported = set(judgment['changed_paths']); required = set(item['ownership']) & set(plan['required_writes'])
    require(required <= reported <= set(item['ownership']) and reported <= written.keys(),
            'SUBMISSION_WRITES', 'Reported required owned writes need matching current Gateway evidence')
    return {'snapshot': snapshot, 'write_receipts': [written[p] for p in sorted(reported)], 'receipt_chain_refs': chain}


def bind(store, task, body, record, operation_key, packet, supplied):
    proof = evidence(store, task['id'], record['output'], packet, supplied=supplied)
    value = {'schema':'bound-submission/v1', **proof, 'project_id':store.project_id, 'task_id':task['id'],
             'run_id':body['run_id'], 'work_item_id':packet['work_item_id'], 'operation_key':operation_key,
             'context_id':record['context_id'], 'plan_hash':body['plan_hash'], 'authorization_ref':body['authorization_ref'],
             'installation_ref':body['installation_ref'], 'cancellation_epoch':task['epoch'],
             'admitted_revision':supplied['admitted_revision'], 'packet_ref':store.artifact(packet),
             'admission_request_ref':record['input_ref'], 'output_ref':store.artifact(record['output']),
             'response_ref':record['output_ref'], 'invocation_ref':store.artifact(record),
             'provider_journal_ref':record['provider_journal_ref']}
    validate(value, 'bound-submission/v1')
    return store.artifact(value), value


def verify(store, task_id, reference, *, allow_expired=False):
    value = json.loads(store.read_artifact(reference)); validate(value, 'bound-submission/v1')
    task, body, _, _ = Authority(store, task_id).records(allow_expired=allow_expired)
    if not allow_expired:
        from .state import is_durable_execution, active_budget_remaining
        with store.connect() as db:
            a_row = db.execute("SELECT body FROM authorizations WHERE id=? AND task_id=?", (body["authorization_ref"], task_id)).fetchone()
        grant_obj = json.loads(a_row[0]) if a_row else None
        is_durable = is_durable_execution(task, body, grant_obj)
        deadline_ok = (active_budget_remaining(task, body) > 0) if is_durable else (task['deadline'] > time.time())
        require(task['status'] in {'READY_TO_BUILD','EXECUTING','VERIFYING','REVIEWING','REPAIR'} and deadline_ok,
                'TASK_INELIGIBLE', 'Resume eligible work within deadline before adopting a submission')
    valid_auths = set(body.get('authorization_lineage', [body['authorization_ref']])) | {body['authorization_ref']}
    require(value['task_id'] == task_id and value['project_id'] == store.project_id and value['run_id'] == body['run_id'] and
            value['plan_hash'] == body['plan_hash'] and value['authorization_ref'] in valid_auths and
            value['installation_ref'] == body['installation_ref'] and value['cancellation_epoch'] == task['epoch'] and
            not body.get('cancel_requested') and task['revision'] > value['admitted_revision'],
            'SUBMISSION_BINDING', 'Saved submission authority, installation, epoch or revision is stale')
    with store.connect() as db:
        auth_row = db.execute("SELECT body FROM authorizations WHERE id=? AND task_id=?", (value['authorization_ref'], task_id)).fetchone()
    require(auth_row is not None, 'SUBMISSION_BINDING', 'Bound submission authorization does not exist for this task')
    orig_auth = json.loads(auth_row[0])
    require(orig_auth['plan_hash'] == body['plan_hash'] and orig_auth['project_id'] == store.project_id and not orig_auth['revoked'],
            'SUBMISSION_BINDING', 'Bound submission authorization plan mismatch or revoked')
    with store.connect() as db:
        op = db.execute('SELECT * FROM invocations WHERE key=? AND task_id=?', (value['operation_key'], task_id)).fetchone()
        events = [json.loads(r[0]) for r in db.execute('SELECT body FROM events WHERE task_id=? ORDER BY seq', (task_id,))]
    require(op and op['state'] == 'complete' and op['epoch'] == task['epoch'] and op['result'], 'SUBMISSION_BINDING', 'Submission lacks a completed exact invocation')
    record = json.loads(op['result']); unbound = {k:v for k,v in record.items() if k != 'handoff_ref'}
    require(not record.get('status') and record.get('role') == 'implementer' and not record.get('tool_calls') and
            record.get('handoff_ref') == reference and store.read_artifact(value['invocation_ref']) == canonical(unbound).encode(),
            'SUBMISSION_BINDING', 'Imported, recovered or rejected results cannot establish submission')
    supplied = json.loads(store.read_artifact(value['admission_request_ref']))
    packet = json.loads(store.read_artifact(value['packet_ref'])); output = json.loads(store.read_artifact(value['output_ref']))
    route = json.loads(store.read_artifact(record['route_ref']))
    require(record['context_id'] == value['context_id'] == supplied['context_id'] and record['input_ref'] == value['admission_request_ref'] and
            record['output'] == output and record['output_hash'] == digest(output) and record['output_ref'] == value['response_ref'] and
            record['provider_journal_ref'] == value['provider_journal_ref'] and supplied['admitted_revision'] == value['admitted_revision'] and
            supplied['input']['packet'] == packet and supplied['snapshot'] == value['snapshot'] and
            store.read_artifact(value['response_ref']) == canonical({'output':output,'tool_calls':[]}).encode() and
            op['args_hash'] == digest({'role':'implementer','input':supplied,'route':route}) and
            any(e['event']=='operation_admitted' and e.get('key')==op['key'] and e.get('request_ref')==value['admission_request_ref'] and e['epoch']==task['epoch'] for e in events) and
            any(e['event']=='provider_result' and e.get('operation_key')==op['key'] and e.get('handoff_ref')==reference and e.get('invocation_ref')==value['invocation_ref'] for e in events),
            'SUBMISSION_BINDING', 'Submission response/admission/commit evidence is missing or inconsistent')
    proof = evidence(store, task_id, output, packet, supplied=supplied, recovery=True)
    chain = value['receipt_chain_refs']
    snapshot_ok = (proof['snapshot'] == value['snapshot']) if len(proof['receipt_chain_refs']) == len(chain) else True
    require(snapshot_ok and proof['write_receipts'] == value['write_receipts'] and proof['receipt_chain_refs'][:len(chain)] == chain,
            'SUBMISSION_BINDING', 'Saved submission source or write evidence changed')
    for ref in proof['receipt_chain_refs'][len(chain):]:
        rec = json.loads(store.read_artifact(ref))
        if rec.get('tool') == 'patch.apply':
            details = json.loads(store.read_artifact(rec['details_ref']))
            require(details.get('path') not in packet['ownership'], 'SUBMISSION_BINDING', 'A later write invalidates the submitted source evidence')
    return value, output
