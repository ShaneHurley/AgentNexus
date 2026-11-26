"""Build review input from the actual task baseline and final source bytes."""
from __future__ import annotations
from .inputs import task_inventory,snapshot_hash,scope_info

import difflib
import json

from .authority import Authority
from .contracts import validate
from .errors import require
from .project import changes, inventory
from .util import canonical, confined, digest


def review_packet(store, task_id, *, max_bytes=48000, contract='review-judgment/v1', allow_expired=False):
    require(contract in {'review-judgment/v1','code-review/v2'},'REVIEW_CONTRACT','Unsupported reviewer judgment contract')
    _, body, plan, _ = Authority(store, task_id).records(allow_expired=allow_expired)
    from .decisions import frozen_decision
    decision = frozen_decision(store, plan)
    current = task_inventory(store,body,full_inventory=inventory)
    require(current == body["current_inventory"], "WORKSPACE_STALE", "Review inputs changed outside recorded operations")
    changed = changes(body["base_inventory"], current)
    require(set(changed) <= set(plan["scope"]), "REVIEW_SCOPE", "Review contains unapproved changes")
    from .policy import restrictions, denied
    policy = restrictions(store, expected_hash=body["project_policy_hash"])
    parts = []
    for name in changed:
        require(name in body.get("baseline_contents", {}), "REVIEW_BASELINE", "Original content is unavailable for actual-diff review")
        ref = body["baseline_contents"][name]
        before = store.read_artifact(ref).decode("utf-8") if ref else ""
        require(not denied(name, policy), "PROJECT_DENIED", "Decisive review input is project-denied")
        path = confined(store.root, name)
        after = path.read_text() if path.exists() else ""
        parts.extend(difflib.unified_diff(before.splitlines(keepends=True), after.splitlines(keepends=True), fromfile="before/" + name, tofile="after/" + name))
    diff = "".join(parts)
    diff_ref = store.artifact(diff.encode())
    sources = []
    for name in sorted(set(plan["scope"]) | {p for check in plan["checks"] for p in check["required_inputs"]}):
        require(not denied(name, policy), "PROJECT_DENIED", "Decisive review input is project-denied")
        path = confined(store.root, name)
        if not path.exists():
            sources.append({"path": name, "hash": None, "content": None})
        else:
            require(path.is_file() and path.stat().st_size <= max_bytes, "REVIEW_CONTEXT_OVERFLOW", "Decisive source exceeds review context; split task")
            data = path.read_bytes()
            sources.append({"path": name, "hash": store.artifact(data), "content": data.decode("utf-8")})
    authors = sorted(set(body.get("author_context_ids", [])) | ({body["author_context_id"]} if body.get("author_context_id") else set()))
    from .evidence import check_states
    checks = check_states(store,task_id,body,plan)
    check_inputs=[]
    for key,state in checks.items():
        receipt=json.loads(store.read_artifact(state['receipt'])) if state['receipt'] else None
        verification=json.loads(store.read_artifact(receipt['details_ref']))['verification'] if receipt else None
        check_inputs.append({'id':key,'status':state['status'],'receipt_ref':state['receipt'],'receipt':receipt,'verification':verification})
    value = {"input_scope":scope_info(store,body),"decision_ref": plan["decision_ref"], "frozen_decision": decision, "author_contexts_hash": digest(authors), "plan_hash": body["plan_hash"], "snapshot": snapshot_hash(store,body,current), "original_baseline": snapshot_hash(store,body,body["base_inventory"]),
             "changed_paths": changed, "diff_ref": diff_ref, "actual_diff": diff, "source_refs": [s["hash"] for s in sources if s["hash"]],
             "decisive_sources": sources, "criteria": plan["criteria"], "methods": plan["methods"], 'judgment_contract':contract,
             'checks':check_inputs,
             "review_instruction": "Inspect actual_diff, decisive_sources and current check receipts before author claims. Cite diff_ref and supplied source/check references. Return only the admitted judgment contract; runtime owns provenance."}
    require(len(canonical(value).encode()) <= max_bytes, "REVIEW_CONTEXT_OVERFLOW", "Split task; actual diff and decisive source cannot fit the independent review packet")
    return value


def author_contexts(body):
    return sorted(set(body.get('author_context_ids',[])) | ({body['author_context_id']} if body.get('author_context_id') else set()))


def validate_judgment(judgment, packet, *, context_id, supplied, contract):
    validate(judgment,contract)
    require(packet['judgment_contract']==contract,'REVIEW_PROVENANCE','Judgment contract differs from the admitted packet')
    if contract == 'code-review/v2':
        require(judgment['reviewer_id']==context_id and judgment['author_id']==supplied['author_context_id'] and
                judgment['snapshot']==supplied['snapshot'] and judgment['plan_hash']==supplied['plan_hash'] and judgment['independent'] is True,
                'REVIEW_PROVENANCE','Legacy reviewer identities and runtime bindings must still match exactly')
    allowed = {packet['diff_ref'],*packet['source_refs']}
    if contract == 'review-judgment/v1':allowed.update(row['receipt_ref'] for row in packet['checks'] if row['receipt_ref'])
    require(packet['diff_ref'] in judgment['evidence_refs'] and set(judgment['evidence_refs']) <= allowed,
            'REVIEW_PROVENANCE','Judgment must cite the actual admitted diff and only its source/check evidence')


def bind_review(store, task, body, record, operation_key, packet):
    """Raw judgment stays untouched; this separate artifact is runtime-owned."""
    authors=author_contexts(body)
    require(record['context_id'] not in authors and record['context_id'] != body.get('author_context_id','host-native-unobserved'),
            'REVIEW_PROVENANCE','Reviewer context overlaps an author context')
    bound={'schema':'bound-review/v1','project_id':store.project_id,'task_id':task['id'],'run_id':body['run_id'],
           'operation_key':operation_key,'reviewer_context_id':record['context_id'],'author_context_ids':authors,
           'author_contexts_hash':digest(authors),'plan_hash':body['plan_hash'],'snapshot':packet['snapshot'],
           'review_packet_ref':record['review_packet_ref'],'judgment_ref':record['judgment_ref'],'response_ref':record['output_ref'],
           'invocation_ref':store.artifact(record),'admission_request_ref':record['input_ref'],'installation_ref':body['installation_ref'],
           'authorization_ref':body['authorization_ref'],'provider_journal_ref':record['provider_journal_ref'],
           'cancellation_epoch':task['epoch'],'judgment_contract':packet['judgment_contract']}
    validate(bound,'bound-review/v1')
    return bound,store.artifact(bound)


def verify_bound_review(store, task_id, bound, *, allow_expired=False, require_nonsimulated=True):
    """An artifact hash or copied approval is not an invocation provenance proof."""
    validate(bound,'bound-review/v1')
    task,body,_,_=Authority(store,task_id).records(allow_expired=allow_expired)
    authors=author_contexts(body)
    require(bound['project_id']==store.project_id and bound['task_id']==task_id and bound['run_id']==body['run_id'] and
            bound['plan_hash']==body['plan_hash'] and bound['authorization_ref']==body['authorization_ref'] and
            bound['installation_ref']==body['installation_ref'] and bound['cancellation_epoch']==task['epoch'] and
            bound['author_context_ids']==authors and bound['author_contexts_hash']==digest(authors) and
            bound['reviewer_context_id'] not in authors and bound['reviewer_context_id'] != body.get('author_context_id','host-native-unobserved'),
            'REVIEW_PROVENANCE','Bound review has stale or non-independent runtime provenance')
    expected=review_packet(store,task_id,contract=bound['judgment_contract'],allow_expired=allow_expired)
    require(bound['review_packet_ref']==digest(expected) and bound['snapshot']==expected['snapshot'] and
            store.read_artifact(bound['review_packet_ref'])==canonical(expected).encode(),
            'REVIEW_PROVENANCE','Review did not see the actual current source/diff/check packet')
    with store.connect() as db:
        row=db.execute('SELECT * FROM invocations WHERE key=? AND task_id=?',(bound['operation_key'],task_id)).fetchone()
        events=[json.loads(r[0]) for r in db.execute('SELECT body FROM events WHERE task_id=? ORDER BY seq',(task_id,))]
    require(row is not None and row['state']=='complete' and row['result'] and row['epoch']==bound['cancellation_epoch'],
            'REVIEW_PROVENANCE','Bound review lacks the exact completed admitted invocation')
    record=json.loads(row['result']);unbound={k:v for k,v in record.items() if k!='bound_review_ref'}
    require(not record.get('status') and record.get('role')=='code_reviewer' and record.get('bound_review_ref')==digest(bound) and
            (not require_nonsimulated or record.get('simulated') is False) and record.get('context_id')==bound['reviewer_context_id'] and
            record.get('review_packet_ref')==bound['review_packet_ref'] and record.get('judgment_ref')==bound['judgment_ref'] and
            record.get('output_ref')==bound['response_ref'] and record.get('input_ref')==bound['admission_request_ref'] and
            record.get('provider_journal_ref')==bound['provider_journal_ref'] and store.read_artifact(bound['invocation_ref'])==canonical(unbound).encode(),
            'REVIEW_PROVENANCE','Bound review differs from its actual successful invocation evidence')
    supplied=json.loads(store.read_artifact(bound['admission_request_ref']));judgment=json.loads(store.read_artifact(bound['judgment_ref']))
    response=json.loads(store.read_artifact(bound['response_ref']));route=json.loads(store.read_artifact(record['route_ref']))
    require(supplied['input']==expected and supplied['context_id']==record['context_id'] and supplied['task_id']==task_id and
            supplied['plan_hash']==body['plan_hash'] and supplied['snapshot']==bound['snapshot'] and
            record['output']==judgment and record['output_hash']==digest(judgment) and response=={'output':judgment,'tool_calls':[]} and
            not record['tool_calls'] and row['args_hash']==digest({'role':'code_reviewer','input':supplied,'route':route}) and
            any(e['event']=='operation_admitted' and e['key']==bound['operation_key'] and e.get('request_ref')==bound['admission_request_ref'] and e['epoch']==bound['cancellation_epoch'] for e in events) and
            any(e['event']=='provider_result' and e.get('operation_key')==bound['operation_key'] and e.get('bound_review_ref')==digest(bound) and e.get('invocation_ref')==bound['invocation_ref'] for e in events),
            'REVIEW_PROVENANCE','Review response/admission/event proof is missing or inconsistent')
    validate_judgment(judgment,expected,context_id=record['context_id'],supplied=supplied,contract=bound['judgment_contract'])
    return judgment


def resolve_review(store,task_id,review):
    if review.get('schema')=='code-review/v2':
        # Explicit legacy ingress can resolve only an already runtime-bound call.
        with store.connect() as db:rows=db.execute("SELECT result FROM invocations WHERE task_id=? AND state='complete' AND key LIKE 'provider:%'",(task_id,)).fetchall()
        matching=[json.loads(row[0]) for row in rows if row[0] and json.loads(row[0]).get('output_hash')==digest(review) and json.loads(row[0]).get('bound_review_ref')]
        require(matching,'REVIEW_PROVENANCE','Imported legacy approval has no runtime-bound invocation')
        review=json.loads(store.read_artifact(matching[-1]['bound_review_ref']))
    return review,verify_bound_review(store,task_id,review)
