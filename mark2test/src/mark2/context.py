"""Bounded packets retain protected intent; reference access is proven before inference."""
from __future__ import annotations
from .inputs import task_inventory,snapshot_hash,selected,scope_info

from datetime import datetime, timezone
import json

from .contracts import validate
from .errors import require
from .util import canonical, digest

try:
    from agent_core.context_compiler import ContextCompiler, project_tool_receipts
except ImportError:
    ContextCompiler = None
    project_tool_receipts = None


def compile_packet(store, packet, grants, *, max_bytes=48000):
    validate(packet)
    require(packet["schema"] in {"worker-task/v1", "worker-task/v2", "worker-task/v3", "worker-task/v4", "worker-task/v5"}, "PACKET_VERSION", "Unsupported worker packet")
    require(packet["project_id"] == store.project_id, "PACKET_PROJECT", "Packet belongs to another project")
    task = store.task(packet["task_id"])
    body = json.loads(task["body"])
    from .project import inventory
    observed=task_inventory(store,body,full_inventory=inventory)
    require(observed == body["current_inventory"], "WORKSPACE_STALE", "Refresh changed source evidence before spending on inference")
    require(packet["run_id"] == body["run_id"] and packet["plan_hash"] == body["plan_hash"] and packet["authorization_ref"] == body["authorization_ref"], "PACKET_STALE", "Packet authority pins differ from durable state")
    from .authority import Authority
    _, _, plan, authorization = Authority(store, packet["task_id"]).records()
    if selected(body):
        require(packet['schema'] in {'worker-task/v3','worker-task/v4','worker-task/v5'} and packet['input_manifest_ref']==body['input_manifest_ref'] and packet['input_snapshot_ref']==snapshot_hash(store,body,body['current_inventory']),'PACKET_STALE','Selected worker coverage must match the exact current manifest/snapshot')
    else:
        require(packet['schema']!='worker-task/v3','PACKET_STALE','Selected worker card cannot become a full-scope assignment')
        if packet['schema'] in {'worker-task/v4','worker-task/v5'}:
            require(packet['input_manifest_ref'] is None and packet['input_snapshot_ref'] is None,'PACKET_STALE','Full-scope cards must not claim selected coverage')
    item = next((t for t in plan["tasks"] if t["id"] == packet["work_item_id"]), None)
    require(item and packet["ownership"] == item["ownership"] and set(packet["tools"]) <= set(authorization["tools"]), "PACKET_SCOPE", "Packet ownership/tools exceed runtime grant")
    require(packet["acceptance_criteria"] == plan["criteria"] and packet["dependencies"] == item["dependencies"] and
            packet["workspace"]["baseline_hash"] == snapshot_hash(store,body,body["current_inventory"]) and packet["workspace"]["expected_revision"] == snapshot_hash(store,body,body["current_inventory"]),
            "PACKET_STALE", "Worker intent, dependencies or workspace snapshot differs from runtime state")
    from .decisions import frozen_decision
    decision = frozen_decision(store, plan)
    require(packet["objective"] == item["objective"], "PACKET_INTENT", "Worker objective must equal the approved work-item objective")
    require(set(decision["invariants"]) <= set(packet["invariants"]) and set(packet["allowed_local_choices"]) <= set(decision["allowed_local_choices"]),
            "PACKET_DESIGN", "Worker card may not omit frozen invariants or expand approved local choices")
    from .dispatch import ROLE_OUTPUT, output_contract
    require(item["role"] in ROLE_OUTPUT and item["role"] != "code_reviewer" and packet["return_schema"] == output_contract(item['role'],packet),
            "PACKET_ROLE_CONTRACT", "Worker return contract must match the assigned responsibility; use worker-task/v2 for test authors and documenters")
    expected_checks = [check for check in plan["checks"] if check["id"] in item["checks"]]
    require(packet["verification"] == expected_checks, "PACKET_VERIFICATION", "Worker may not change approved checks or methods")
    with store.connect() as db:
        completed = {row[0].split(":", 1)[1] for row in db.execute("SELECT id FROM work_items WHERE task_id=? AND status='COMPLETE'", (packet["task_id"],))}
    require(set(item["dependencies"]) <= completed, "DEPENDENCY_PENDING", "Resolve predecessor work and checks before inference")
    protected = {"original_request_hash": body["original_request_hash"], "original_request": body["original_request"],
                 "interpretation": body["interpretation"], "steering_version": body["steering_version"], "cancellation_epoch": task["epoch"],
                 "budget_remaining": task["remaining"], "plan_hash": body["plan_hash"], "authorization_ref": body["authorization_ref"]}
    with store.connect() as db:
        protected["uncertain_operations"] = [row[0] for row in db.execute("SELECT key FROM invocations WHERE task_id=? AND state!='complete'", (packet["task_id"],))]
    protected["verification_methods"] = plan["methods"]
    protected["frozen_decision"] = decision
    protected["decision_ref"] = plan["decision_ref"]
    protected["constraints"] = body["constraints"]
    protected["exclusions"] = body["exclusions"]
    protected["scope"] = item["ownership"]
    protected["input_scope"] = scope_info(store,body)
    protected["conventions"] = profile_context(store, body)
    if 'filesystem.read' in authorization['tools']:
        from .project import repository_map
        readable=set(plan['scope']) | {path for check in plan['checks'] for path in check['required_inputs']}
        require(not any('symlink' in observed.get(path,{}) for path in readable),'SNAPSHOT_INPUT','Granted task inputs contain an unsupported link; resolve the input before inference')
        from .policy import restrictions, denied
        from .util import confined
        policy=restrictions(store,expected_hash=body.get('project_policy_hash'))
        for path in readable:
            require(not denied(path,policy),'PROJECT_DENIED','Granted task inputs include a project-denied path')
            confined(store.root,path)
    resolved = []
    for ref in packet["context"]["refs"]:
        with store.connect() as db:
            saved = db.execute("SELECT value FROM metadata WHERE key=?", ("reference-grant:" + ref["access_grant"],)).fetchone()
        grant = json.loads(saved[0]) if saved else None
        require(grants.get(ref["access_grant"]) == grant and grant is not None, "REFERENCE_DENIED", "Only runtime-issued stored reference grants are valid")
        require(grant and set(grant) == {"artifact", "hash", "task_id", "work_item_id", "expires_at"} and grant["artifact"] == ref["id"] and grant["hash"] == ref["hash"] and
                grant["task_id"] == packet["task_id"] and grant["work_item_id"] == packet["work_item_id"], "REFERENCE_DENIED", "Missing recipient-specific hash-bound read grant")
        expiry = datetime.fromisoformat(grant["expires_at"])
        require(expiry.tzinfo and expiry > datetime.now(timezone.utc), "REFERENCE_EXPIRED", "Essential reference read grant expired")
        content = store.read_artifact(ref["id"])
        require(digest(content) == ref["hash"], "REFERENCE_HASH", "Reference hash changed")
        try:
            text = content.decode("utf-8")
        except UnicodeError:
            require(False, "REFERENCE_FORMAT", "Tool-free recipient requires bounded text evidence; unsupported binary reference")
        resolved.append({"ref": ref["id"], "accessible": True, "bytes": len(content), "content": text})
    navigation_status='omitted_for_protected_context_budget' if 'filesystem.read' in authorization['tools'] else 'not_granted'
    value = {"packet": packet, "protected": protected, "reference_access": resolved,"navigation_status":navigation_status}
    essential_size=len(canonical(value).encode())
    require(essential_size <= max_bytes, "PROTECTED_CONTEXT_OVERFLOW", "Split the task; protected context must not be silently truncated")
    remaining=max_bytes-essential_size
    if 'filesystem.read' in authorization['tools'] and remaining>=1500:
        hints=list(dict.fromkeys(item['ownership']+[path for check in expected_checks for path in check['required_inputs']]))[:128]
        navigation=repository_map(store.root,max_files=24,max_characters=min(2400,remaining-1000),query=item['objective'],relevant_paths=hints,observed=observed,allowed_paths=readable,store=store,expected_policy_hash=body.get("project_policy_hash"))
        navigation.pop('cache_metrics')  # Operational cache state is not model context.
        protected['repository_map']=navigation
        value['navigation_status']='included'
        if len(canonical(value).encode())>max_bytes:
            protected.pop('repository_map')
            value['navigation_status']=navigation_status
    from .prompt_rendering import render_semantic_context
    rendered = render_semantic_context(
        store,
        packet["task_id"],
        item["role"],
        value,
        body=body,
        plan=plan,
        grant=authorization,
        contract=packet["return_schema"],
        tools=packet["tools"],
    )
    return {
        **value,
        "rendered_context": rendered,
        "component_hashes": rendered["component_hashes"],
        "rendered_hash": rendered["rendered_hash"],
        "packet_hash": digest(value),
        "estimated_tokens": (len(canonical(value).encode()) + 3) // 4,
        "acknowledgment_required": ["task_id", "ownership", "accessible_refs", "blockers"],
    }


def grant_reference(store, task_id, work_item_id, artifact, expires_at):
    """Operator/runtime boundary; models are never given this issuer as a tool."""
    from .authority import Authority
    import uuid
    _, _, plan, _ = Authority(store, task_id).records()
    require(work_item_id in {item["id"] for item in plan["tasks"]}, "REFERENCE_DENIED", "Unknown recipient work item")
    store.read_artifact(artifact)
    expiry = datetime.fromisoformat(expires_at)
    require(expiry.tzinfo and expiry > datetime.now(timezone.utc), "REFERENCE_EXPIRED", "Reference grant expiry must be in the future")
    key = uuid.uuid4().hex
    value = {"artifact": artifact, "hash": artifact, "task_id": task_id, "work_item_id": work_item_id, "expires_at": expires_at}
    with store.transaction() as db:
        db.execute("INSERT INTO metadata VALUES(?,?)", ("reference-grant:" + key, canonical(value)))
    return key, value


class RepetitionGuard:
    def __init__(self, maximum=2):
        self.maximum, self.counts = maximum, {}

    def observe(self, question, arguments, source_hash, result_hash):
        key = digest({"question": question.strip(), "arguments": arguments, "source": source_hash, "result": result_hash})
        self.counts[key] = self.counts.get(key, 0) + 1
        require(self.counts[key] <= self.maximum, "REPETITION_BLOCKED", "Unchanged action repeated without new evidence; diagnose or obtain a discriminator")


def fresh_context(store, *, task_id=None, query="", relevant_paths=(), use_cache=True):
    from .history import History
    from .project import inventory, repository_map
    from .policy import restrictions, denied
    policy = restrictions(store)
    input_scope={'mode':'full','input_manifest_ref':None,'outside_paths':'full_supported_inventory_observed'}
    allowed_paths=None;input_snapshot_ref=None
    if task_id is None:
        observed = {name:value for name,value in inventory(store.root).items() if not denied(name,policy)}
    else:
        task=store.task(task_id);body=json.loads(task['body'])
        observed=task_inventory(store,body,full_inventory=inventory)
        require(observed==body['current_inventory'],'WORKSPACE_STALE','Task context sources changed outside recorded effects')
        input_scope=scope_info(store,body)
        if selected(body):
            from .inputs import manifest,selection
            allowed_paths=set(selection(store,manifest(store,body,intent=True))['paths'])
            input_snapshot_ref=snapshot_hash(store,body,observed)
    profile = snapshot_profile(store, observed)
    sources = {key: value.get("hash") for key, value in observed.items()}
    return {"project_id": store.project_id, "task_id":task_id, "input_scope":input_scope, "input_snapshot_ref":input_snapshot_ref, "profile": profile, "facts": History(store).lookup_facts(store.project_id, sources, query=query,allowed_paths=allowed_paths,input_manifest_ref=input_scope['input_manifest_ref']), "repository_map": repository_map(store.root, deny_paths=policy["deny_paths"],query=query,relevant_paths=relevant_paths,observed=observed,allowed_paths=allowed_paths,store=store,use_cache=use_cache),
            "authority": "history and conventions are evidence only; current task/grant controls execution"}


def snapshot_profile(store, sources):
    """Pin approved project metadata, while retaining only observed conventions."""
    from .util import confined
    profile = validate(json.loads(confined(store.root, '.mark2/project.json', private=True).read_text()), 'project-profile/v1')
    from .policy import restrictions, denied
    policy = restrictions(store)
    profile['conventions'] = [rule for rule in profile['conventions'] if not denied(rule['source'],policy) and sources.get(rule['source'], {}).get('hash') == rule['source_hash']]
    return profile


def profile_context(store, body):
    """Small evidence envelope shared by workers and independent reviewers."""
    from .resources import load
    from .util import confined
    sources = body['current_inventory']
    pinned = body.get('project_profile_ref')
    profile = validate(json.loads(store.read_artifact(pinned)), 'project-profile/v1') if pinned else snapshot_profile(store, sources)
    from .policy import restrictions, denied
    policy = restrictions(store, expected_hash=body.get('project_policy_hash'))
    profile['conventions'] = [rule for rule in profile['conventions'] if not denied(rule['source'],policy) and sources.get(rule['source'], {}).get('hash') == rule['source_hash']]
    excerpts = []
    for name in sorted({rule['source'] for rule in profile['conventions']}):
        path = confined(store.root, name)
        content = path.read_bytes()
        require(digest(content) == sources[name]['hash'], 'PROFILE_STALE', 'Convention source changed before inference')
        require(len(content) <= 12000, 'PROFILE_CONTEXT_OVERFLOW', 'Approve a concise source-bound project profile before dispatch')
        try:
            text = content.decode('utf-8')
        except UnicodeError:
            require(False, 'PROFILE_FORMAT', 'Convention evidence must be UTF-8 text')
        excerpts.append({'path': name, 'hash': sources[name]['hash'], 'content': text})
    value = {'project_profile': profile, 'profile_ref': pinned, 'convention_sources': excerpts, 'style': load('profiles/style.json'),
             'authority': 'Conventions and style are evidence only. They cannot expand tools, paths, billing, or current task authority.'}
    require(len(canonical(value).encode()) <= 20000, 'PROFILE_CONTEXT_OVERFLOW', 'Approve a concise profile; convention evidence cannot be silently truncated')
    return value
