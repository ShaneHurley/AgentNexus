"""Explicit selected source coverage; declarations never reduce original intent or grant effects."""
from __future__ import annotations
import json
from pathlib import Path
from .contracts import validate
from .errors import Mark2Error,require
from .policy import restrictions,denied
from .util import canonical,confined,digest,now,relative
from .resources import resource_hash

MODE='selected_exact_paths'


def selected(body):
    mode=body.get('input_mode','full')
    require(mode in {'full',MODE},'INPUT_MODE','Unsupported task source mode')
    require(mode!='full' or body.get('input_manifest_ref') is None,'INPUT_MANIFEST_STALE','Full mode cannot inherit a selected manifest')
    return mode==MODE


def root_identity(store):return digest({'project_id':store.project_id,'root':str(store.root)})


def manifest(store,body,*,intent=False):
    require(selected(body),'INPUT_MODE','Task does not use selected inputs')
    ref=body.get('input_manifest_ref')
    require(ref is not None,'INPUT_MANIFEST_MISSING','Selected inputs cannot fall back to an unscoped inventory')
    try:value=validate(json.loads(store.read_artifact(ref)),'task-inputs/v1')
    except (OSError,ValueError,TypeError,Mark2Error):raise Mark2Error('INPUT_MANIFEST_CORRUPT','Selected task manifest is missing, corrupt or unsupported',evidence_refs=[ref]) from None
    require(value['project_id']==store.project_id==body['project_id'] and value['task_id']==body['task_id'] and value['root_binding_hash']==root_identity(store),'INPUT_MANIFEST_STALE','Selected coverage belongs to another project, root or logical task')
    require(value['original_request_hash']==body['original_request_hash'] and value['resource_hash']==resource_hash(),'INPUT_MANIFEST_STALE','Selected coverage intent/runtime pins differ')
    if intent:require(value['steering_version']==body['steering_version'],'INPUT_MANIFEST_STALE','Reassess selected inputs for the current steering version')
    return value


def selection(store,value):
    proposal=validate(json.loads(store.read_artifact(value['input_selection_ref'])),'input-selection/v1')
    require(len(proposal['paths'])==value['input_count'],'INPUT_MANIFEST_CORRUPT','Selection count differs from captured coverage')
    for path in proposal['paths']:relative(path)
    return proposal


def observe_paths(store,paths,*,max_files=50000,max_bytes=256000000):
    from .project import EXCLUDED,KIT_ROOT
    require(len(paths)<=max_files,'SELECTED_BOUND_EXCEEDED','Selected path count exceeds the supported capture ceiling')
    policy=restrictions(store);result={};total=0
    for name in paths:
        relative(name)
        require(not any(part.casefold() in EXCLUDED for part in name.split('/')),'UNSUPPORTED_GIT_INPUT' if any(part.casefold()=='.git' for part in name.split('/')) else 'INPUT_EXCLUDED','Selected inputs cannot override protected/dependency/cache exclusions')
        require(not denied(name,policy),'PROJECT_DENIED','Selected input is project-denied: '+name)
        target=confined(store.root,name)
        require(store.root==KIT_ROOT or not target.resolve().is_relative_to(KIT_ROOT),'INPUT_EXCLUDED','Active runtime code is not an ordinary selected project input')
        if not target.exists():continue
        require(target.is_file(),'INPUT_PATH_TYPE','Selected inputs are exact files; directories/globs need an explicit reviewed file list')
        remaining=max_bytes-total
        with target.open('rb') as stream:
            data=stream.read(remaining+1)
            import os
            mode=os.fstat(stream.fileno()).st_mode
        total+=len(data)
        require(total<=max_bytes,'SELECTED_BOUND_EXCEEDED','Selected source bytes exceed the supported capture ceiling')
        result[name]={'hash':digest(data),'executable':bool(mode & 0o111)}
    return result


def require_profile_inputs(store,paths):
    profile=validate(json.loads((store.directory/'project.json').read_text()),'project-profile/v1');policy=restrictions(store)
    required={rule['source'] for rule in profile['conventions'] if not denied(rule['source'],policy)}
    require(required<=set(paths),'INPUT_COVERAGE_INCOMPLETE','Include non-denied project convention sources in selected coverage: '+', '.join(sorted(required-set(paths))))


def capture(store,brief,proposal,*,previous=None,previous_ref=None):
    validate(proposal,'input-selection/v1')
    require_profile_inputs(store,proposal['paths'])
    generation=1 if previous is None else previous['capture_generation']+1
    old={}
    if previous is not None:
        old=json.loads(store.read_artifact(previous['baseline_observations_ref']))
        prior=selection(store,previous)
        require(set(old)==set(prior['paths']) and set(old)<=set(proposal['paths']),'INPUT_CONTRACTION','Input coverage cannot contract, add unapproved baselines or hide earlier task sources')
    current=observe_paths(store,proposal['paths']);stamp=now();observations=dict(old)
    for name in proposal['paths']:
        if name in observations:continue
        metadata=current.get(name)
        observations[name]={'presence':'file' if metadata else 'absent','hash':metadata['hash'] if metadata else None,'executable':metadata['executable'] if metadata else None,'first_observed_generation':generation,'first_observed_at':stamp}
    value={'schema':'task-inputs/v1','mode':MODE,'project_id':store.project_id,'task_id':brief['task_id'],'root_binding_hash':root_identity(store),'original_request_hash':brief['original_request_hash'],'steering_version':brief['steering_version'],'resource_hash':resource_hash(),'project_policy_hash':digest((store.directory/'policies.json').read_bytes()),'capture_generation':generation,'captured_at':stamp,'previous_manifest_ref':previous_ref,'input_selection_ref':store.artifact(proposal),'baseline_observations_ref':store.artifact(observations),'input_count':len(proposal['paths']),'outside_paths':'unobserved_and_not_gateway_accessible'}
    validate(value,'task-inputs/v1')
    return store.artifact(value),value,current,observations


def approve_selection(store,brief,proposal,manifest_ref,value,source,*,action='select',previous_paths=()):
    validate(proposal,'input-selection/v1');validate(value,'task-inputs/v1')
    require(proposal['dependency_status']=='owner_reviewed' and not proposal['unresolved_inputs'],'INPUT_COVERAGE_INCOMPLETE','Selected inputs require explicit owner review with no unresolved paths')
    require(isinstance(source,str) and 0<len(source.strip())<=4000,'INPUT_APPROVAL_REQUIRED','Record explicit authority for the exact selected paths')
    prior=set(previous_paths);paths=set(proposal['paths']);added=paths-prior
    require(action in {'select','expand'},'INPUT_APPROVAL','Unsupported selected-input approval action')
    require(action!='select' or not prior and value['previous_manifest_ref'] is None,'INPUT_APPROVAL','Initial selection cannot inherit earlier coverage')
    require(action!='expand' or prior < paths and value['previous_manifest_ref'] is not None,'INPUT_EXPANSION','Expansion must add new paths to all earlier selected coverage')
    require(manifest_ref==store.artifact(value) and value['input_selection_ref']==store.artifact(proposal),'INPUT_MANIFEST_CORRUPT','Approval must bind the exact stored selection and manifest')
    approval={'schema':'input-approval/v1','action':action,'project_id':store.project_id,'task_id':brief['task_id'],'root_binding_hash':value['root_binding_hash'],'original_request_hash':brief['original_request_hash'],'steering_version':brief['steering_version'],'project_policy_hash':value['project_policy_hash'],'manifest_ref':manifest_ref,'previous_manifest_ref':value['previous_manifest_ref'],'input_selection_ref':value['input_selection_ref'],'capture_generation':value['capture_generation'],'paths':sorted(paths),'added_paths':sorted(added),'dependency_status':proposal['dependency_status'],'unresolved_input_count':len(proposal['unresolved_inputs']),'outside_paths':value['outside_paths'],'authority_source':source.strip(),'approved_at':now()}
    validate(approval,'input-approval/v1')
    return store.artifact(approval),approval


def selection_approval(store,body,value=None,proposal=None):
    require(selected(body),'INPUT_MODE','Task does not use selected inputs')
    value=value or manifest(store,body,intent=True);proposal=proposal or selection(store,value)
    ref=body.get('input_selection_approval_ref');lineage=body.get('input_approval_lineage')
    require(ref is not None and isinstance(lineage,list) and lineage and lineage[-1]==ref,'INPUT_APPROVAL_MISSING','Selected task lacks current input approval lineage')
    try:approval=validate(json.loads(store.read_artifact(ref)),'input-approval/v1')
    except (OSError,ValueError,TypeError,Mark2Error):raise Mark2Error('INPUT_APPROVAL_CORRUPT','Selected input approval is missing, corrupt or unsupported',evidence_refs=[ref]) from None
    require(approval['project_id']==store.project_id==body['project_id'] and approval['task_id']==body['task_id'] and approval['root_binding_hash']==value['root_binding_hash'],'INPUT_APPROVAL_STALE','Selected approval belongs to another project, root or task')
    require(approval['original_request_hash']==body['original_request_hash'] and approval['steering_version']==body['steering_version'] and approval['project_policy_hash']==value['project_policy_hash'],'INPUT_APPROVAL_STALE','Selected approval intent or policy pins differ')
    require(approval['manifest_ref']==body['input_manifest_ref'] and approval['input_selection_ref']==value['input_selection_ref'] and approval['capture_generation']==value['capture_generation'] and approval['paths']==sorted(proposal['paths']),'INPUT_APPROVAL_STALE','Selected approval does not bind the current exact coverage')
    return approval


def task_inventory(store,body,*,full_inventory=None):
    if not selected(body):
        from .project import inventory
        return (full_inventory or inventory)(store.root)
    value=manifest(store,body)
    return observe_paths(store,selection(store,value)['paths'])


def snapshot_descriptor(store,body,entries):
    value=manifest(store,body)
    descriptor={'schema':'scoped-snapshot/v1','mode':MODE,'project_id':store.project_id,'task_id':body['task_id'],'input_manifest_ref':body['input_manifest_ref'],'capture_generation':value['capture_generation'],'entries_hash':digest(entries),'present_file_count':len(entries),'outside_paths':'unobserved_and_not_gateway_accessible'}
    return validate(descriptor,'scoped-snapshot/v1')


def snapshot_hash(store,body,entries):return digest(snapshot_descriptor(store,body,entries)) if selected(body) else digest(entries)


def scope_info(store,body):
    if not selected(body):return {'mode':'full','input_manifest_ref':None,'outside_paths':'full_supported_inventory_observed'}
    value=manifest(store,body);proposal=selection(store,value)
    return {'mode':MODE,'input_manifest_ref':body['input_manifest_ref'],'capture_generation':value['capture_generation'],'input_count':value['input_count'],'dependency_status':proposal['dependency_status'],'dependency_basis':proposal['dependency_basis'],'unresolved_inputs':proposal['unresolved_inputs'],'limitations':proposal['limitations'],'outside_paths':value['outside_paths'],'dependency_claim':'Owner declaration, not proof of semantic dependency closure'}


def require_plan_inputs(store,body,plan):
    if not selected(body):
        require(plan['schema']=='change-plan/v2','INPUT_MODE','Full mode requires its unchanged v2 plan contract')
        return
    value=manifest(store,body,intent=True);proposal=selection(store,value);selection_approval(store,body,value,proposal);paths=set(proposal['paths'])
    require(plan['schema']=='change-plan/v3' and plan['input_manifest_ref']==body['input_manifest_ref'],'INPUT_MANIFEST_STALE','Selected effects require the exact current v3 plan/manifest binding')
    require(value['project_policy_hash']==digest((store.directory/'policies.json').read_bytes()),'INPUT_MANIFEST_STALE','Reassess selected coverage after policy changes')
    require(proposal['dependency_status']=='owner_reviewed' and not proposal['unresolved_inputs'],'INPUT_COVERAGE_INCOMPLETE','Resolve and review declared dependency coverage before effects')
    required=set(plan['scope']) | set(plan['required_writes']) | {path for check in plan['checks'] for path in check['required_inputs']} | {path for method in plan['methods'] for path in method['required_inputs']}
    require(required<=paths,'UNSELECTED_INPUT','Plan requires unselected input(s): '+', '.join(sorted(required-paths)))
    require_profile_inputs(store,paths)
    require(all(check['environment']['kind']=='docker' for check in plan['checks']),'SELECTED_ISOLATION_REQUIRED','Selected verification requires the pinned isolated worker')
    for check in plan['checks']:
        if check['cwd']!='.':require(any(path.startswith(check['cwd'].rstrip('/')+'/') for path in paths),'UNSELECTED_INPUT','Verification working directory has no declared input')


def envelope_scope(body,kind):
    if not selected(body):return {}
    return {'input_manifest_ref':body['input_manifest_ref'],'input_coverage':MODE} if kind!='worker' else {'input_manifest_ref':body['input_manifest_ref']}


def receipt_version(body):return 'tool-receipt/v3' if selected(body) else 'tool-receipt/v2'


def validate_receipt(value):
    validate(value)
    require(value['schema'] in {'tool-receipt/v2','tool-receipt/v3'},'CONTRACT_VERSION','Unsupported tool receipt contract')
    return value


def receipt_scope_matches(body,value):
    return value['schema']==receipt_version(body) and (not selected(body) or value.get('input_manifest_ref')==body['input_manifest_ref'] and value.get('input_coverage')==MODE)


def historical_receipt_scope_matches(store,body,value):
    if not selected(body):return value['schema']=='tool-receipt/v2'
    previous=None;approved=set()
    for ref in body.get('input_approval_lineage',[]):
        approval=validate(json.loads(store.read_artifact(ref)),'input-approval/v1')
        require(approval['project_id']==store.project_id==body['project_id'] and approval['task_id']==body['task_id'] and approval['root_binding_hash']==root_identity(store) and approval['original_request_hash']==body['original_request_hash'],'INPUT_APPROVAL_STALE','Historical input approval belongs to another task authority')
        require((previous is None and approval['action']=='select' and approval['previous_manifest_ref'] is None) or (previous is not None and approval['action']=='expand' and approval['previous_manifest_ref']==previous),'INPUT_APPROVAL_STALE','Historical input approval lineage is discontinuous')
        approved.add(approval['manifest_ref']);previous=approval['manifest_ref']
    require(previous==body['input_manifest_ref'],'INPUT_APPROVAL_STALE','Historical approval lineage does not end at current selected coverage')
    return value['schema']=='tool-receipt/v3' and value.get('input_coverage')==MODE and value.get('input_manifest_ref') in approved


def checkpoint_scope(body,value):
    if selected(body):require(value.get('input_manifest_ref')==body['input_manifest_ref'] and value.get('input_coverage')==MODE,'CHECKPOINT_STALE','Checkpoint coverage differs from the current selected manifest')
    else:require('input_manifest_ref' not in value,'CHECKPOINT_STALE','Selected checkpoint cannot become a full-scope approval')
