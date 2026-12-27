"""Version selection validates a SQLite backup; rollback never replaces authority."""
from __future__ import annotations

import json
from pathlib import Path
import sqlite3
import time
import uuid

from .bootstrap import _transactions
from .errors import require
from .installations import current_installation, inspect_installation, selected_installation
from .util import atomic_write, canonical, confined, digest


def _fingerprint(db):
    tables = [row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name") if row[0] != 'leases']
    # Names originate from SQLite, but must still be quoted as identifiers.
    return digest({name:[list(row) for row in db.execute('SELECT * FROM "'+name.replace('"','""')+'" ORDER BY rowid')] for name in tables})


def preview(store, installation):
    from .project import binding
    before_binding = binding(store.root)
    old = selected_installation(store)
    candidate = inspect_installation(installation)
    require(old['resource_hash'] != candidate['resource_hash'] or old['package'] != candidate['package'], 'UPGRADE_UNNEEDED', 'Selected installation already matches the candidate')
    old = {key:value for key,value in old.items() if key != 'installation_ref'}
    with store.connect() as db:
        version = db.execute('PRAGMA user_version').fetchone()[0]
        fingerprint = _fingerprint(db)
    require(version in old['state_compatibility']['read_versions'] and version in candidate['state_compatibility']['read_versions'] and version == candidate['state_compatibility']['write_version'], 'STATE_VERSION', 'A reviewed migration and compatible old/new readers are required')
    body = {'request_id':uuid.uuid4().hex, 'schema':'upgrade-transaction/v1', 'root':str(store.root), 'project_id':store.project_id, 'before_binding':before_binding,
            'old_installation':old, 'new_installation':candidate, 'state_schema':version, 'state_fingerprint':fingerprint,
            'migration':'identity-v1', 'authority_selection':'existing state.sqlite3; validated copy only; no restore',
            'active_tasks':'retain their saved installation; only new tasks use the selected default'}
    key = digest(body)
    atomic_write(_transactions()/(key[7:]+'.json'), canonical(body))
    return {'transaction_id':key[7:], 'expected_hash':key, 'transaction':body,
            'next_action':'mark2 upgrade --project '+json.dumps(str(store.root))+' --apply-transaction '+key[7:]+' --expected-hash '+key}


def _validate_backup(store, path, candidate, expected):
    from jsonschema import Draft202012Validator
    from referencing import Registry
    with store.connect() as source, sqlite3.connect(path) as copied:
        source.backup(copied)
        require(copied.execute('PRAGMA integrity_check').fetchone()[0] == 'ok' and copied.execute('PRAGMA user_version').fetchone()[0] == 1 and
                copied.execute("SELECT value FROM metadata WHERE key='project_id'").fetchone()[0] == store.project_id and _fingerprint(copied) == expected,
                'UPGRADE_STATE', 'Migrated copy failed integrity, identity, schema or exact historical preservation checks')
        for table in ('plans','authorizations','tool_receipts','history_facts','continuations'):
            for row in copied.execute('SELECT body FROM '+table):
                value = json.loads(row[0]);name,version = value['schema'].split('/')
                schema_path = confined(Path(candidate['package']), 'resources/schemas/'+name+'.'+version+'.json', private=True)
                require(schema_path.is_file(), 'UPGRADE_READER', 'Candidate lacks a persisted evidence contract')
                schema = json.loads(schema_path.read_text())
                require(not list(Draft202012Validator(schema, registry=Registry()).iter_errors(value)), 'UPGRADE_READER', 'Candidate cannot read preserved evidence')
    return digest(path.read_bytes())


def apply(store, transaction_id, expected_hash):
    require(len(transaction_id) == 64 and all(c in '0123456789abcdef' for c in transaction_id), 'SETUP_ID', 'Invalid upgrade transaction')
    plan_path = _transactions()/(transaction_id+'.json')
    durable_plan = confined(store.root, '.mark2/exports/upgrade-'+transaction_id+'/plan.json', private=True)
    if not plan_path.exists() and durable_plan.is_file():
        plan_path = durable_plan
    require(plan_path.is_file() and not plan_path.is_symlink(), 'SETUP_MISSING', 'Saved upgrade preview is unavailable')
    plan = json.loads(plan_path.read_text())
    require(plan.get('schema') == 'upgrade-transaction/v1' and digest(plan) == expected_hash == 'sha256:'+transaction_id and
            plan['root'] == str(store.root) and plan['project_id'] == store.project_id, 'SETUP_HASH', 'Upgrade transaction belongs to another identity or was changed')
    candidate = inspect_installation(plan['new_installation']['package'])
    require(candidate == plan['new_installation'], 'INSTALLATION_CHANGED', 'Candidate changed after preview')
    old = inspect_installation(plan['old_installation']['package'])
    require(old == plan['old_installation'], 'INSTALLATION_CHANGED', 'Preserved old installation changed after preview')
    with store.control('__installation__'):
        with store.connect() as db:
            active = db.execute("SELECT task_id FROM leases WHERE expires>? AND task_id NOT IN ('__workspace__','__installation__')", (time.time(),)).fetchall()
        require(not active, 'LEASE_BUSY', 'Stop current external execution before switching the default installation')
        binding_path = confined(store.root, '.mark2/local.json', private=True)
        binding = json.loads(binding_path.read_text())
        candidate_ref = store.artifact(candidate)
        old_ref = store.artifact(old)
        after = {**plan['before_binding'], 'resource_hash':candidate['resource_hash'], 'kit_version':candidate['package_version'], 'installation_ref':candidate_ref}
        folder = confined(store.root, '.mark2/exports/upgrade-'+transaction_id, private=True)
        folder.mkdir(parents=True, exist_ok=True, mode=0o700)
        atomic_write(folder/'plan.json', canonical(plan))
        journal_path = confined(store.root, '.mark2/exports/upgrade-'+transaction_id+'/transaction.json', private=True)
        if binding != after:
            require(binding == plan['before_binding'], 'SETUP_STALE', 'Selected installation changed after upgrade preview')
            with store.connect() as db:
                require(_fingerprint(db) == plan['state_fingerprint'], 'SETUP_STALE', 'Authority changed after preview; review a fresh state copy')
            backup = confined(store.root, '.mark2/exports/upgrade-'+transaction_id+'/candidate.sqlite3', private=True)
            if backup.exists():
                # Retain incomplete/old trials; never restore one over authority.
                backup.rename(backup.with_name('retained-'+uuid.uuid4().hex+'.sqlite3'))
            backup_hash = _validate_backup(store, backup, candidate, plan['state_fingerprint'])
            journal = {'transaction_hash':expected_hash, 'phase':'validated', 'backup_hash':backup_hash, 'old_installation_ref':old_ref, 'new_installation_ref':candidate_ref}
            atomic_write(journal_path, canonical(journal))
            atomic_write(binding_path, json.dumps(after, indent=2)+'\n')
        else:
            require(journal_path.is_file(), 'UPGRADE_RECOVERY', 'Selected installation lacks the reviewed state-copy journal')
            journal = json.loads(journal_path.read_text())
            require(journal['transaction_hash'] == expected_hash, 'UPGRADE_RECOVERY', 'Upgrade journal identity mismatch')
        with store.transaction() as db:
            existing = db.execute('SELECT value FROM metadata WHERE key=?', ('upgrade:'+transaction_id,)).fetchone()
            if not existing:
                db.execute('INSERT INTO metadata VALUES(?,?)', ('upgrade:'+transaction_id, expected_hash))
                store.event(db, '__project__', 'installation_selected', transaction=expected_hash, old_installation=old_ref, new_installation=candidate_ref, state_restored=False)
        journal['phase'] = 'selected'
        atomic_write(journal_path, canonical(journal))
        return {'status':'INSTALLATION_SELECTED', 'installation_ref':candidate_ref, 'resource_hash':candidate['resource_hash'], 'launch_argv':candidate['launch_argv'],
                'state_restored':False, 'preserved_installation_ref':old_ref, 'validated_copy':str(folder/'candidate.sqlite3'), 'active_tasks':'use their original installation command'}
