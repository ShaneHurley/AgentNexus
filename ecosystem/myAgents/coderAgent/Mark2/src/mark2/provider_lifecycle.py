"""Durable provider assessment and fresh, same-route continuation eligibility."""
from __future__ import annotations
from .inputs import task_inventory,snapshot_hash

from datetime import datetime, timezone
import json

from .contracts import validate
from .errors import Mark2Error, require
from .providers.account_status import identity, transport_pin
from .routing import select_task_route
from .util import canonical, digest


def binding_key(route, effort, role):
    return digest({'route':route['id'],'provider':route['provider'],'model':route['model'],'effort':effort,'role':role})


def validate_observation(store, observation, config, route):
    validate(observation,'provider-observation/v1')
    require(observation['project_id'] == store.project_id and observation['route_pin']['transport_hash'] == transport_pin(config) and
            observation['route_pin']['route_manifest_hash'] == digest(route) and observation['route_pin']['model'] == config['model'] and
            observation['route_pin']['effort'] == config['reasoning_effort'], 'OBSERVATION_PIN', 'Metadata is not bound to this exact project/transport/route')
    expected = digest({'route':observation['route_pin'],'auth':identity(observation['auth']),'source_context':observation['source_context']})
    require(observation['identity_pin'] == expected, 'OBSERVATION_PIN', 'Stable observed identity does not match its sanitized fields')
    now = datetime.now(timezone.utc)
    try:
        observed = datetime.fromisoformat(observation['observed_at']);until = datetime.fromisoformat(observation['valid_until'])
        require(observed.tzinfo is not None and until.tzinfo is not None and 0 <= (now-observed).total_seconds() <= 120 and 0 < (until-now).total_seconds() <= 120,
                'OBSERVATION_EXPIRED','Refresh account/usage metadata before provider admission or resume')
    except (ValueError,TypeError):
        require(False,'OBSERVATION_TIME','Malformed metadata freshness interval')
    require(len({window['id'] for window in observation['quota_windows']}) == len(observation['quota_windows']), 'QUOTA_UNKNOWN', 'Duplicate limiting-window identities')


def _same_identity(store, previous, observation):
    require(observation['auth']['authentication_method'] != 'none','AUTH_INTERACTIVE_REQUIRED','Restore the supported CLI sign-in, then retry the same checkpoint',required_action='finish codex login interactively; no account is replaced or inferred')
    if observation['auth']['authentication_method'] == 'chatgpt':
        require(observation['auth']['opaque_account_id'] is not None,'ACCOUNT_UNKNOWN','Refresh account-associated usage identity before continuing this task')
    if previous['identity_pin'] == observation['identity_pin']:
        return
    old = validate(json.loads(store.read_artifact(previous['observation_ref'])),'provider-observation/v1')
    # No code was sent under a missing account. Supported sign-in can establish
    # that first identity; a known/admitted identity requires explicit reassessment.
    require(not previous['admitted'] and old['auth']['opaque_account_id'] is None and
            old['route_pin'] == observation['route_pin'] and old['source_context'] == observation['source_context'],
            'AUTH_CHANGED','Account, billing, auth context or route changed; explicitly reassess the exact task provider before resuming',
            evidence_refs=[previous['observation_ref']])


def _eligible(store, observation, previous=None):
    require(observation['auth']['authentication_method'] == 'chatgpt' and observation['auth']['billing_route'] == 'subscription',
            'AUTH_INTERACTIVE_REQUIRED' if observation['auth']['authentication_method'] == 'none' else 'BILLING_ROUTE',
            'The qualified subscription account is unavailable',required_action='preserve the checkpoint; finish supported codex login if needed, then resume with refreshed metadata')
    require(observation['auth']['opaque_account_id'] is not None,'ACCOUNT_UNKNOWN','Account-associated usage identity is unavailable; do not infer it from paths or email alone')
    limited_window = 'account:ordinary_usage' if observation.get('ordinary_usage_allowed') is False else next((w['id'] for w in observation.get('quota_windows', []) if w.get('status') == 'limited'), None)
    require(observation['ordinary_usage_allowed'] is True,'QUOTA_LIMITED' if observation['ordinary_usage_allowed'] is False else 'QUOTA_UNKNOWN',
            'Backend permission for ordinary included usage is required; percentages and reset times cannot replace it', quota_window=limited_window or 'account:ordinary_usage')
    if previous:
        old = validate(json.loads(store.read_artifact(previous['observation_ref'])),'provider-observation/v1')
        tracked = set(previous.get('required_window_ids', tracked_windows(old)))
        require(tracked <= {window['id'] for window in observation['quota_windows']},'QUOTA_UNKNOWN','A previously applicable limiting window disappeared; a full reassessment is required')
    require(observation['quota_windows'] and all(window['status'] == 'available' for window in observation['quota_windows']),
            'QUOTA_LIMITED' if any(window['status'] == 'limited' for window in observation['quota_windows']) else 'QUOTA_UNKNOWN',
            'Every applicable rolling, individual and spend-control limit must be available; a reset timestamp does not resume a task', quota_window=limited_window or 'codex:primary')


def _capture(store, provider, route, *, refresh=False):
    require(getattr(provider,'name',None) == 'codex_cli' and callable(getattr(provider,'observe',None)) and callable(getattr(provider,'configuration',None)),
            'PROVIDER_OBSERVATION_REQUIRED','A real provider must expose the qualified account/usage observation boundary')
    config = provider.configuration()
    observation = provider.observe(store.project_id,route,refresh=refresh)
    validate_observation(store,observation,config,route)
    return config,observation,store.artifact(observation)


def assess_before_dispatch(store, task_id, provider, route, role, effort):
    """Called under workspace/task leases; failed eligibility creates no remote admission."""
    if getattr(provider, 'simulated', False) or getattr(provider, 'offline', False) or getattr(provider, 'name', None) in {'mock', 'fake'}:
        return None
    require(callable(getattr(provider,'observation_context_qualified',None)) and provider.observation_context_qualified(),
            'INFERENCE_CONTEXT_UNQUALIFIED','Metadata and inference account-source equivalence is not qualified for this exact transport; account observations cannot authorize its external inference')
    task = store.task(task_id);body = json.loads(task['body'])
    key = binding_key(route,effort,role)
    bindings = body.setdefault('provider_bindings',{})
    previous = bindings.get(key)
    config,observation,ref = _capture(store,provider,route)
    if previous:_same_identity(store,previous,observation)
    related = _check_task_identity(store,bindings,key,config,observation,task_id=task_id)
    required = set(related) | set(previous.get('required_window_ids',[]) if previous else [])
    memory = _remember_windows(store,task_id,key,observation,ref,required,epoch=task['epoch'])
    value = {'role':role,'effort':effort,'route_ref':store.artifact(route),'configuration_ref':store.artifact(config),
             'identity_pin':observation['identity_pin'],'observation_ref':ref,'admitted':bool(previous and previous['admitted']),
             'required_window_ids':memory['required_window_ids']}
    # Preserve the old window set until eligibility has been checked. Unknown or
    # missing fields must never erase the last known limiting evidence.
    try:
        _eligible(store,observation,{**value,'required_window_ids':memory['required_window_ids']})
    except Mark2Error as error:
        error.evidence_refs.append(ref)
        bindings[key] = value
        _save_assessment(store,task,body,key,ref)
        raise
    bindings[key] = value
    _save_assessment(store,task,body,key,ref)
    return {'key':key,'value':value,'observation_ref':ref}


def _save_assessment(store, task, body, key, ref):
    require(len(body['provider_bindings']) <= 16,'PROVIDER_BOUND','Too many distinct provider assessments; consolidate qualified routes')
    with store.transaction() as db:
        db.execute('UPDATE tasks SET body=?,revision=revision+1 WHERE id=? AND revision=? AND epoch=?',
                   (canonical(body),task['id'],task['revision'],task['epoch']))
        require(db.execute('SELECT changes()').fetchone()[0] == 1,'STATE_RACE','Task changed during account/usage assessment')
        store.event(db,task['id'],'provider_observed',binding_key=key,observation_ref=ref,external_dispatch=False)


def checkpoint_pins(store, body):
    bindings = body.get('provider_bindings',{})
    require(isinstance(bindings,dict) and len(bindings) <= 16,'PROVIDER_BOUND','Malformed saved provider assessments')
    return (store.artifact(bindings),digest({key:value['identity_pin'] for key,value in bindings.items()})) if bindings else (None,None)


def _unobserved_real_calls(store, task_id):
    with store.connect() as db:
        rows = db.execute("SELECT result FROM invocations WHERE task_id=? AND key LIKE 'provider:%'", (task_id,)).fetchall()
    for row in rows:
        if row[0] is None:
            return True
        try:
            data = json.loads(row[0])
        except Exception:
            return True
        if data.get('simulated', False) or data.get('offline', False):
            continue
        if data.get('route_ref'):
            try:
                r_obj = json.loads(store.read_artifact(data['route_ref']))
                if r_obj.get('provider') in {'mock', 'fake'}:
                    continue
            except Exception:
                pass
        return True
    return False


def refresh_for_resume(store, task_id, body, *, bindings_ref=None, refresh=False, resolver=None):
    bindings = body.get('provider_bindings',{})
    if not bindings:
        require(not _unobserved_real_calls(store,task_id),'PROVIDER_PIN_MISSING','Historical real provider work lacks durable account/route pins; explicitly reassess it before continuation')
        require(bindings_ref is None,'CHECKPOINT_STALE','Checkpoint provider pins no longer match task state')
        return {}
    if bindings_ref is not None:
        require(bindings == json.loads(store.read_artifact(bindings_ref)),'CHECKPOINT_STALE','Saved provider assessments differ from this checkpoint')
    result = {}
    for key,previous in bindings.items():
        route = json.loads(store.read_artifact(previous['route_ref']))
        config = json.loads(store.read_artifact(previous['configuration_ref']))
        require(key == binding_key(route,previous['effort'],previous['role']),'PROVIDER_PIN_MISSING','Saved provider binding key changed')
        select_task_route(store,body,[route],role=previous['role'],size=body['route']['size'],risk=body['route']['risk'],effort=previous['effort'],context_tokens=0)
        if resolver is None:
            from .providers.account_status import MetadataProvider
            provider = MetadataProvider(config)
        else:provider = resolver(config)
        epoch = store.task(task_id)['epoch']
        _,observation,ref = _capture(store,provider,route,refresh=refresh)
        _same_identity(store,previous,observation)
        related = _check_task_identity(store,bindings,key,config,observation,task_id=task_id)
        memory = _remember_windows(store,task_id,key,observation,ref,set(previous.get('required_window_ids',[])) | set(related),epoch=epoch)
        try:_eligible(store,observation,{**previous,'required_window_ids':memory['required_window_ids']})
        except Mark2Error as error:
            error.evidence_refs.append(ref)
            raise
        result[key] = {**previous,'identity_pin':observation['identity_pin'],'observation_ref':ref}
        result[key]['required_window_ids'] = memory['required_window_ids']
    return result


def tracked_windows(observation):
    return sorted(window['id'] for window in observation['quota_windows'] if window['id'].endswith((':primary',':secondary',':individual',':spend_control')))


def reassess(store, task_id, old_key, route, provider, *, source, refresh=False, resolver=None):
    """One human reassessment refreshes every saved responsibility atomically."""
    from datetime import timedelta
    import time
    import uuid
    from .authority import Authority
    from .project import inventory
    from .providers.account_status import MetadataProvider
    require(isinstance(source,str) and source.strip() and len(source) <= 4000,'REASSESS_AUTHORITY','Current human provider reassessment is required')
    with store.control(task_id):
        task,body,plan,old_grant = Authority(store,task_id).records(allow_expired=True)
        require(task['status'] in {'CHECKPOINTED','PAUSED'} and not body.get('cancel_requested'),'REASSESS_INELIGIBLE','Only a settled preserved task may change its provider assessment')
        require(task['remaining'] > 0,'BUDGET_EXHAUSTED','Renew the explicit operation allowance before provider reassessment')
        with store.connect() as db:
            pending = db.execute("SELECT 1 FROM invocations WHERE task_id=? AND state!='complete'",(task_id,)).fetchone()
            exposure = db.execute("SELECT 1 FROM budget_reservations WHERE task_id=? AND status='uncertain'",(task_id,)).fetchone()
        require(not pending and not exposure,'RECONCILIATION_REQUIRED','Resolve unknown remote effects before reassessing an account or route')
        require(task_inventory(store,body,full_inventory=inventory) == body['current_inventory'],'WORKSPACE_STALE','Provider reassessment cannot silently adopt source changes')
        bindings = body.get('provider_bindings',{})
        previous = bindings.get(old_key)
        require(previous,'PROVIDER_PIN_MISSING','Select one existing provider assessment as the task reassessment entry point')
        effort = body['route']['effort_intent'] if previous['role'] == 'code_reviewer' else 'medium' if body['route']['risk'] == 'high' else 'low'
        require(getattr(provider,'reasoning_effort',None) == effort,'ROUTE_PIN','Reassessment must preserve the responsibility effort required by the task')
        select_task_route(store,body,[route],role=previous['role'],size=plan['size'],risk=plan['risk'],effort=effort,context_tokens=0)
        config,observation,ref = _capture(store,provider,route,refresh=refresh)
        require(observation['auth']['authentication_method'] == 'chatgpt' and observation['auth']['billing_route'] == 'subscription' and observation['auth']['opaque_account_id'],
                'AUTH_INTERACTIVE_REQUIRED','Reassessment needs a known subscription account; no API fallback is authorized')
        key = binding_key(route,effort,previous['role'])
        require(key == old_key or key not in bindings,'PROVIDER_CONFLICT','Reassessment conflicts with another preserved responsibility')
        old_ref = store.artifact(bindings)
        updated = {}
        evidence = {}
        for saved_key,saved in bindings.items():
            if saved_key == old_key:
                current_config,current_route,current_observation,current_ref = config,route,observation,ref
                current_key = key
            else:
                current_route = json.loads(store.read_artifact(saved['route_ref']))
                current_config = json.loads(store.read_artifact(saved['configuration_ref']))
                # The explicit task transport choice applies across roles; their
                # models, catalogs and required effort remain individually pinned.
                for field in ('executable','expected_version','expected_executable_sha256'):
                    current_config[field] = config[field]
                other_provider = resolver(current_config) if resolver else MetadataProvider(current_config)
                select_task_route(store,body,[current_route],role=saved['role'],size=plan['size'],risk=plan['risk'],effort=saved['effort'],context_tokens=0)
                _,current_observation,current_ref = _capture(store,other_provider,current_route,refresh=refresh)
                require(identity(current_observation['auth']) == identity(observation['auth']) and current_observation['source_context'] == observation['source_context'],
                        'AUTH_CHANGED','All reassessed responsibilities must observe the same subscription account/source context')
                current_key = saved_key
            old_observation = validate(json.loads(store.read_artifact(saved['observation_ref'])),'provider-observation/v1')
            required = set(tracked_windows(current_observation))
            if identity(old_observation['auth']) == identity(current_observation['auth']):
                memory = _window_memory(store,task_id,saved_key)
                required |= set(saved.get('required_window_ids',tracked_windows(old_observation)))
                if memory:required |= set(memory['required_window_ids'])
            value = {'role':saved['role'],'effort':current_config['reasoning_effort'],'route_ref':store.artifact(current_route),'configuration_ref':store.artifact(current_config),
                     'identity_pin':current_observation['identity_pin'],'observation_ref':current_ref,'admitted':False,'required_window_ids':sorted(required)}
            updated[current_key] = value
            evidence[current_key] = {'identity_pin':value['identity_pin'],'required_window_ids':value['required_window_ids'],'observation_ref':current_ref}
        body['provider_bindings'] = updated
        from .state import is_durable_execution, active_budget_remaining
        is_durable = is_durable_execution(task, body, old_grant)
        max_sec = max(1, int(active_budget_remaining(task, body))) if is_durable else max(1, int(task['deadline'] - time.time()))
        grant = {**old_grant,'id':str(uuid.uuid4()),'source':source,'expires_at':(datetime.now(timezone.utc)+timedelta(hours=8)).isoformat(),
                 'max_operations':task['remaining'],'max_seconds':max_sec}
        validate(grant, grant.get('schema', 'authorization/v1'))
        body['authorization_ref'] = grant['id']
        body['authorization_lineage'] = sorted(set(body.get('authorization_lineage',[old_grant['id']])) | {old_grant['id'],grant['id']})
        with store.transaction() as db:
            db.execute('INSERT INTO authorizations VALUES(?,?,?)',(grant['id'],task_id,canonical(grant)))
            db.execute('UPDATE tasks SET body=?,revision=revision+1 WHERE id=? AND revision=? AND epoch=?',(canonical(body),task_id,task['revision'],task['epoch']))
            require(db.execute('SELECT changes()').fetchone()[0] == 1,'STATE_RACE','Task changed during provider reassessment')
            for current_key,memory in evidence.items():
                db.execute('INSERT OR REPLACE INTO metadata VALUES(?,?)',('provider-windows:'+task_id+':'+current_key,canonical(memory)))
            store.event(db,task_id,'provider_reassessed',prior_bindings_ref=old_ref,new_binding_key=key,observation_refs=[value['observation_ref'] for value in updated.values()],
                        prior_authorization=old_grant['id'],authorization=grant['id'],source=source,allowance_changed=False,scope_changed=False)
    from .continuation import checkpoint
    saved = checkpoint(store,task_id,'continue the preserved task after explicit provider reassessment')
    return {**saved,'task_id':task_id,'binding_key':key,'authorization_ref':grant['id'],'responsibilities_reassessed':len(updated),
            'allowance_changed':False,'scope_changed':False,'billing_route':'subscription'}


def _window_memory(store, task_id, key):
    with store.connect() as db:
        row = db.execute('SELECT value FROM metadata WHERE key=?',('provider-windows:'+task_id+':'+key,)).fetchone()
    if not row:return None
    value = json.loads(row[0])
    require(set(value) == {'identity_pin','required_window_ids','observation_ref'} and isinstance(value['required_window_ids'],list) and
            len(value['required_window_ids']) <= 128 and all(isinstance(name,str) and len(name) <= 250 for name in value['required_window_ids']),
            'PROVIDER_PIN_MISSING','Malformed durable limiting-window memory')
    validate(json.loads(store.read_artifact(value['observation_ref'])),'provider-observation/v1')
    return value


def _remember_windows(store, task_id, key, observation, ref, required, *, epoch):
    old = _window_memory(store,task_id,key)
    if old and old['identity_pin'] == observation['identity_pin']:
        required = set(required) | set(old['required_window_ids'])
    required = sorted(set(required) | set(tracked_windows(observation)))
    require(len(required) <= 128,'PROVIDER_BOUND','Limiting-window memory exceeds its bounded contract')
    value = {'identity_pin':observation['identity_pin'],'required_window_ids':required,'observation_ref':ref}
    with store.transaction() as db:
        current = db.execute('SELECT epoch FROM tasks WHERE id=?',(task_id,)).fetchone()
        require(current and current['epoch'] == epoch,'STATE_RACE','Cancellation or scope stop changed while refreshing eligibility')
        db.execute('INSERT OR REPLACE INTO metadata VALUES(?,?)',('provider-windows:'+task_id+':'+key,canonical(value)))
        store.event(db,task_id,'provider_window_evidence',binding_key=key,observation_ref=ref,required_window_ids=required)
    return value


def _check_task_identity(store, bindings, key, config, observation, task_id=None):
    related = set()
    buckets = set(observation['route_pin']['quota_bucket_ids'])
    for other_key,other in bindings.items():
        if other_key == key:continue
        old = validate(json.loads(store.read_artifact(other['observation_ref'])),'provider-observation/v1')
        if old['auth']['opaque_account_id'] is None and not other['admitted']:continue
        require(identity(old['auth']) == identity(observation['auth']) and old['source_context'] == observation['source_context'],
                'AUTH_CHANGED','A new route or responsibility cannot change the task account/billing context without explicit reassessment')
        old_config = json.loads(store.read_artifact(other['configuration_ref']))
        require(all(old_config[field] == config[field] for field in ('executable','expected_version','expected_executable_sha256')),
                'AUTH_CHANGED','A new responsibility cannot silently switch the task CLI authentication transport')
        ids = set(other.get('required_window_ids',tracked_windows(old)))
        memory = _window_memory(store,task_id,other_key) if task_id else None
        if memory and memory['identity_pin'] == other['identity_pin']:ids |= set(memory['required_window_ids'])
        related |= {name for name in ids if name.rsplit(':',1)[0] in buckets}
    return sorted(related)


def pause_for_status(store, task_id, reason):
    """Commit the dispatch barrier before checkpoint artifact I/O can fail."""
    with store.transaction() as db:
        task = db.execute('SELECT body,status FROM tasks WHERE id=?',(task_id,)).fetchone()
        require(task is not None,'TASK_MISSING','Task disappeared before provider stop')
        if task['status'] in {'CANCELLED','UNCERTAIN','PAUSED','ACCEPTED','ANSWERED','SIMULATED','FAILED'}:return
        body = json.loads(task['body'])
        body['provider_pause_pending'] = reason
        db.execute("UPDATE tasks SET body=?,status='CHECKPOINTED',revision=revision+1 WHERE id=?",(canonical(body),task_id))
        store.event(db,task_id,'provider_dispatch_paused',reason=reason,checkpoint_pending=True)


def status_summary(store, task_id):
    body = json.loads(store.task(task_id)['body'])
    result = []
    for key,binding in body.get('provider_bindings',{}).items():
        memory = _window_memory(store,task_id,key)
        ref = memory['observation_ref'] if memory and memory['identity_pin'] == binding['identity_pin'] else binding['observation_ref']
        observation = validate(json.loads(store.read_artifact(ref)),'provider-observation/v1')
        result.append({'binding_key':key,'role':binding['role'],'effort':binding['effort'],'observation_ref':ref,
                       'identity_pin':binding['identity_pin'],'admitted':binding['admitted'],'eligibility_snapshot':observation['eligibility'],
                       'valid_until':observation['valid_until'],'blockers':observation['blockers'],
                       'required_window_count':len(memory['required_window_ids'] if memory else binding.get('required_window_ids',[])),
                       'possible_recheck_at':observation['possible_recheck_at'],'fresh_read_required_before_dispatch':True})
    return result
