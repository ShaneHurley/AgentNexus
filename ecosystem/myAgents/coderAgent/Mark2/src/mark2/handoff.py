"""An implementation submission is evidence for verification, never completion."""
from __future__ import annotations

import json
import time

from .authority import Authority
from .contracts import validate
from .errors import require
from .inputs import snapshot_hash, task_inventory, validate_receipt, receipt_scope_matches
from .project import inventory
from .util import digest, canonical


def validate_bindings(output, packet, body):
    valid_auths = set(body.get('authorization_lineage', [body['authorization_ref']])) | {body['authorization_ref']}
    require(all(output[key] == packet[key] for key in
                ('project_id', 'task_id', 'run_id', 'work_item_id', 'plan_hash', 'authorization_ref')) and
            output['plan_hash'] == body['plan_hash'] and output['authorization_ref'] in valid_auths,
            'WORKER_HANDOFF_BINDING', 'Submission must bind the exact assignment, task, plan and grant')


def validate_handoff(store, task_id, output, packet, *, expected_snapshot=None, recovery=False):
    validate(output, 'worker-result/v2')
    validate(packet, 'worker-task/v4')
    task, body, plan, grant = Authority(store, task_id).records(allow_expired=recovery)
    if not recovery:
        from .state import is_durable_execution, active_budget_remaining
        is_durable = is_durable_execution(task, body, grant)
        deadline_ok = (active_budget_remaining(task, body) > 0) if is_durable else (task['deadline'] > time.time())
        require(task['status'] in {'READY_TO_BUILD','EXECUTING','VERIFYING','REVIEWING','REPAIR'} and
                not body.get('cancel_requested') and deadline_ok,
                'TASK_INELIGIBLE', 'Resume eligible work within its deadline before submitting or completing implementation')
    validate_bindings(output, packet, body)
    require(output['task_id'] == task_id and output['project_id'] == store.project_id and output['run_id'] == body['run_id'],
            'WORKER_HANDOFF_BINDING', 'Submission belongs to another project/task/run')
    item = next((item for item in plan['tasks'] if item['id'] == output['work_item_id']), None)
    require(item and item['role'] == 'implementer' and packet['ownership'] == item['ownership'] and
            packet['return_schema'] == 'worker-result/v2' and packet['schema'] == 'worker-task/v4',
            'WORKER_HANDOFF_BINDING', 'Only the exact versioned implementation assignment can submit a handoff')
    require(item['checks'] and packet['verification'] == [check for check in plan['checks'] if check['id'] in item['checks']],
            'WORKER_HANDOFF_CHECKS', 'A handoff requires explicitly assigned approved checks before work-item completion')
    snapshot = snapshot_hash(store, body, body['current_inventory'])
    require(task_inventory(store, body, full_inventory=inventory) == body['current_inventory'] and
            output['base_snapshot'] == output['result_snapshot'] == snapshot and
            (expected_snapshot is None or expected_snapshot == snapshot),
            'WORKER_HANDOFF_SNAPSHOT', 'Submission must describe the admitted current source snapshot')
    criteria = output['criterion_results']
    require(output['status'] == 'READY_FOR_VERIFICATION' and not output['checks'] and
            len(criteria) == len(plan['criteria']) and {row['id'] for row in criteria} == {row['id'] for row in plan['criteria']} and
            all(row['status'] == 'pending_verification' for row in criteria),
            'WORKER_HANDOFF_CRITERIA', 'Submission reports every criterion as pending coordinator verification, with no check claims')
    with store.connect() as db:
        rows = db.execute("SELECT hash,body FROM tool_receipts WHERE task_id=? AND json_extract(body,'$.tool')='patch.apply' ORDER BY rowid", (task_id,)).fetchall()
    latest = {}
    for row in rows:
        receipt = validate_receipt(json.loads(row['body']))
        require(store.read_artifact(row['hash']) == canonical(receipt).encode(),
                'RECEIPT_CORRUPT', 'Gateway write evidence differs from its immutable receipt')
        details = json.loads(store.read_artifact(receipt['details_ref']))
        latest[details['path']] = (row['hash'], receipt, details)
    written = {}
    for path, (ref, receipt, details) in latest.items():
        if (receipt_scope_matches(body,receipt) and receipt['role'] == 'implementer' and receipt['work_item_id'] == item['id'] and
                receipt['plan_hash'] == body['plan_hash'] and receipt['authorization_ref'] == grant['id'] and
                receipt['outcome'] == 'final' and receipt['exit_code'] == 0 and not receipt['truncated'] and
                details['after_hash'] == body['current_inventory'].get(path, {}).get('hash')):
            store.read_artifact(ref)
            written[path] = ref
    reported = set(output['changed_paths'])
    required = set(item['ownership']) & set(plan['required_writes'])
    require(required <= reported <= set(item['ownership']) and reported <= written.keys(),
            'WORKER_HANDOFF_WRITES', 'Required owned writes and reported changes need successful current gateway evidence')
    # Model receipt strings are not authority. The handoff carries the DB-backed
    # receipt identities that actually establish its writes.
    return {'snapshot': snapshot, 'write_receipts': [written[path] for path in sorted(reported)]}


def prepare(store, task_id, output, packet):
    evidence = validate_handoff(store, task_id, output, packet)
    value = {**evidence, 'output_ref': store.artifact(output), 'packet_ref': store.artifact(packet)}
    return store.artifact(value), value


def persist(store, db, task_id, output, reference, value):
    """Caller holds admission leases; commit with the exact provider result."""
    if value.get('schema') == 'bound-submission/v1':
        output = value  # Only this runtime-built value supplies identities below.
    db.execute("UPDATE work_items SET status='READY_FOR_VERIFICATION' WHERE id=? AND task_id=? AND status!='COMPLETE'",
               (task_id + ':' + output['work_item_id'], task_id))
    store.event(db, task_id, 'implementation_submitted', work_item=output['work_item_id'], handoff_ref=reference,
                output_ref=value['output_ref'], plan_hash=output['plan_hash'], snapshot=value['snapshot'])


def latest_submission(store, task_id, work_item_id, plan_hash):
    """Only an actual terminal invocation can establish the v2 handoff path."""
    with store.connect() as db:
        rows = db.execute("SELECT key,state,result FROM invocations WHERE task_id=? AND key LIKE 'provider:%' ORDER BY rowid DESC", (task_id,)).fetchall()
        events = [json.loads(r[0]) for r in db.execute('SELECT body FROM events WHERE task_id=? ORDER BY seq',(task_id,))]
    for row in rows:
        record = json.loads(row['result']) if row['result'] else {}
        admission = next((e for e in events if e['event']=='operation_admitted' and e.get('key')==row['key']),None)
        ref = record.get('input_ref') or (admission or {}).get('request_ref')
        if not ref:
            require(record.get('role')!='implementer','WORKER_HANDOFF_REQUIRED','Implementation outcome lacks exact admission lineage')
            continue
        admitted = json.loads(store.read_artifact(ref))
        packet = admitted.get('input',{}).get('packet',{})
        if admitted.get('plan_hash') != plan_hash or packet.get('work_item_id') != work_item_id:
            continue
        require(row['state']=='complete' and not record.get('status'), 'WORKER_HANDOFF_REQUIRED',
                'A rejected, recovered or uncertain implementation cannot establish readiness')
        output = record.get('output') or {}
        if output.get('schema') == 'worker-result/v1':
            return None  # Original legacy completion semantics; never reuse an older handoff.
        require(output.get('schema') in {'worker-result/v2','implementation-judgment/v1'} and
                output.get('status') == 'READY_FOR_VERIFICATION' and record.get('handoff_ref'),
                'WORKER_HANDOFF_REQUIRED','Latest implementation is not a durable valid submission')
        return record['handoff_ref']
    return None


def validate_saved(store, task_id, reference, *, allow_expired=False):
    value = json.loads(store.read_artifact(reference))
    if value.get('schema') == 'bound-submission/v1':
        from .submission import verify
        value, output = verify(store,task_id,reference, allow_expired=allow_expired)
        require(latest_submission(store,task_id,value['work_item_id'],value['plan_hash']) == reference,
                'WORKER_HANDOFF_BINDING', 'A later result supersedes this exact submission')
        return value, output
    output = json.loads(store.read_artifact(value['output_ref']))
    packet = json.loads(store.read_artifact(value['packet_ref']))
    evidence = validate_handoff(store, task_id, output, packet)
    require(latest_submission(store,task_id,output['work_item_id'],output['plan_hash']) == reference,
            'WORKER_HANDOFF_BINDING', 'An earlier handoff cannot override a later terminal implementation result')
    require(value == {**evidence, 'output_ref': digest(output), 'packet_ref': digest(packet)},
            'WORKER_HANDOFF_BINDING', 'Saved handoff evidence differs from its exact source and gateway receipts')
    return value, output
