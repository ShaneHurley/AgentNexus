"""Snapshot-bound checked work-item evidence; never partial-task acceptance."""
from __future__ import annotations
from .inputs import task_inventory,snapshot_hash,selected,envelope_scope,manifest
from .authority import Authority
from .contracts import validate
from .errors import require
from .evidence import check_states
from .planning import validate_plan
from .project import inventory
from .util import digest


def boundary(store,task_id,work_items):
    task,body,plan,_=Authority(store,task_id).records(allow_expired=True)
    require(isinstance(work_items,list) and len(work_items)<=128 and len(set(work_items))==len(work_items),'MILESTONE_BOUND','Use a bounded unique set of approved completed units')
    require(task_inventory(store,body,full_inventory=inventory)==body['current_inventory'],'WORKSPACE_STALE','Milestone evidence requires the recorded source snapshot')
    with store.connect() as db:
        complete={row[0].split(':',1)[1] for row in db.execute("SELECT id FROM work_items WHERE task_id=? AND status='COMPLETE'",(task_id,))}
    items={item['id']:item for item in plan['tasks']}
    require(set(work_items)<=set(items) & complete,'WORK_ITEM_INCOMPLETE','Only actually completed approved units can form a checked boundary')
    states=check_states(store,task_id,body,plan);checked=[];unchecked=[];evidence={}
    for identity in work_items:
        item=items[identity]
        if not item['checks'] or not all(states[key]['status']=='passed' for key in item['checks']):unchecked.append(identity);continue
        checked.append(identity)
        for check in plan['checks']:
            if check['id'] not in item['checks']:continue
            for method in plan['methods']:
                if method['id'] in check['method_refs']:evidence.setdefault(method['criterion_id'],set()).add(states[check['id']]['receipt'])
    status='CHECKED_WORK_ITEM_BOUNDARY' if work_items and not unchecked else 'PRESERVED_PARTIAL'
    remaining=[item['id'] for item in plan['tasks'] if item['id'] not in complete]
    gates=['final_scope_and_snapshot_checks','original_intent_alignment','deterministic_acceptance']
    if remaining:gates.insert(0,'remaining_approved_work_items')
    if validate_plan(plan)['required_independent_review']:gates.append('independent_review')
    value={'schema':'milestone/v2' if selected(body) else 'milestone/v1','project_id':store.project_id,'task_id':task_id,'plan_hash':body['plan_hash'],'snapshot':snapshot_hash(store,body,body['current_inventory']),
           'state_revision':task['revision'],'cancellation_epoch':task['epoch'],'status':status,'selected_work_items':work_items,'checked_work_items':checked,'unchecked_work_items':unchecked,
           'criterion_evidence':[{'criterion_id':key,'receipt_refs':sorted(refs)} for key,refs in sorted(evidence.items())],
           'remaining_work_items':remaining,'pending_final_criterion_ids':[item['id'] for item in plan['criteria']],'required_final_gates':gates,'overall_accepted':False,
           'evidence_scope':'Only the selected approved work-item checks on this snapshot. Topology alone does not prove a coherent feature or satisfy the full objective'}
    value.update(envelope_scope(body,'milestone'))
    if selected(body):
        value.update(input_generation=manifest(store,body)['capture_generation'],input_snapshot_ref=value['snapshot'],outside_paths='unobserved_and_not_gateway_accessible')
    validate(value,value['schema'])
    ref=store.artifact(value)
    with store.transaction() as db:store.event(db,task_id,'milestone_recorded',artifact=ref,status=status,remaining_items=remaining)
    return {**value,'artifact':ref}
