"""Explicit copied-root identity replacement with a recoverable private archive."""
from __future__ import annotations

import json
import os
from pathlib import Path
import uuid

from . import __version__
from .bootstrap import _transactions
from .errors import require
from .project import ensure_private, root_path
from .resources import resource_hash
from .util import atomic_write, canonical, confined, digest

PRIVATE = {'local.json', 'artifacts', 'cache', 'exports'}


def _files(root, *, exclude=None):
    """Pin regular private bytes; copied state is never opened or migrated."""
    directory = confined(root, '.mark2', private=True)
    result = {}
    total = 0
    for parent, dirs, files in os.walk(directory, followlinks=False):
        base = Path(parent)
        for name in list(dirs):
            path = base/name
            require(not path.is_symlink(), 'REBIND_PATH', 'Private state cannot contain symlink directories')
            if exclude and path == exclude:
                dirs.remove(name)
        for name in sorted(files):
            path = base/name
            relative = path.relative_to(directory).as_posix()
            top = relative.split('/', 1)[0]
            if relative == 'cache/rebind.control.lock':
                continue
            if top not in PRIVATE and not top.startswith('state.sqlite3'):
                continue
            require(not path.is_symlink() and path.is_file() and path.stat().st_nlink == 1, 'REBIND_PATH', 'Private state must contain independent regular files')
            require(len(result) < 50000 and path.stat().st_size <= 256_000_000, 'REBIND_BOUND', 'Private archive exceeds the bounded rebind transaction')
            total += path.stat().st_size
            require(total <= 256_000_000, 'REBIND_BOUND', 'Private archive exceeds byte allowance')
            result[relative] = digest(path.read_bytes())
    return result


def preview(root):
    root = root_path(root)
    ensure_private(root)
    path = confined(root, '.mark2/local.json', private=True)
    old = json.loads(path.read_text())
    require(old.get('schema') == 'local-binding/v1' and old.get('root') != str(root), 'REBIND_UNNEEDED', 'Rebind is only for a copied/moved identity; ordinary initialization preserves its UUID')
    uuid.UUID(old['project_id'])
    new = {**old, 'project_id': str(uuid.uuid4()), 'root': str(root), 'installation_id': str(uuid.uuid4()),
           'kit_version': __version__, 'resource_hash': resource_hash()}
    new.pop('installation_ref', None)
    body = {'schema': 'rebind-transaction/v1', 'root': str(root), 'resource_hash': resource_hash(), 'old_binding': old,
            'new_binding': new, 'files': _files(root), 'effects': 'Archive copied private state; create empty local authority; preserve project conventions and host instructions'}
    key = digest(body)
    atomic_write(_transactions()/(key[7:]+'.json'), canonical(body))
    return {'transaction_id': key[7:], 'expected_hash': key, 'transaction': body,
            'next_action': 'mark2 rebind --project '+json.dumps(str(root))+' --apply-transaction '+key[7:]+' --expected-hash '+key}


def apply(root, transaction_id, expected_hash):
    root = root_path(root)
    require(len(transaction_id) == 64 and all(c in '0123456789abcdef' for c in transaction_id), 'SETUP_ID', 'Invalid transaction ID')
    plan_path = _transactions()/(transaction_id+'.json')
    durable_plan = confined(root, '.mark2/exports/rebind-'+transaction_id+'/plan.json', private=True)
    if not plan_path.exists() and durable_plan.is_file():
        plan_path = durable_plan
    require(plan_path.is_file() and not plan_path.is_symlink(), 'SETUP_MISSING', 'Saved rebind preview is unavailable')
    plan = json.loads(plan_path.read_text())
    require(plan.get('schema') == 'rebind-transaction/v1' and digest(plan) == expected_hash == 'sha256:'+transaction_id, 'SETUP_HASH', 'Rebind transaction digest mismatch')
    require(plan['root'] == str(root) and plan['resource_hash'] == resource_hash(), 'SETUP_STALE', 'Rebind target/runtime changed')
    ensure_private(root)  # exclusions must be effective before writing the archive
    archive = confined(root, '.mark2/exports/rebind-'+transaction_id, private=True)
    # Different reviewed previews share one root lock. Never create a second
    # transaction archive while another identity move is in progress.
    lock = confined(root, '.mark2/cache/rebind.control.lock', private=True)
    lock.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    descriptor = os.open(lock, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    try:
        import fcntl
        try:
            fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            require(False, 'REBIND_BUSY', 'Another process is applying this identity transaction')
        exports = confined(root, '.mark2/exports', private=True)
        if exports.exists():
            for other in exports.glob('rebind-*/transaction.json'):
                confined(root, other.relative_to(root).as_posix(), private=True)
                previous = json.loads(other.read_text())
                require(previous.get('target_root') != str(root) or previous.get('phase') == 'complete' or previous.get('transaction_hash') == expected_hash,
                        'REBIND_IN_PROGRESS', 'Resume the existing identity transaction before applying a competing preview')
        return _apply(root, plan, expected_hash, transaction_id, archive)
    finally:
        os.close(descriptor)


def _apply(root, plan, expected_hash, transaction_id, archive):
    journal_path = confined(root, '.mark2/exports/rebind-'+transaction_id+'/transaction.json', private=True)
    if journal_path.exists():
        journal = json.loads(journal_path.read_text())
        require(journal.get('transaction_hash') == expected_hash, 'REBIND_JOURNAL', 'Rebind journal conflicts with the saved transaction')
        if journal.get('phase') == 'complete':
            local = json.loads(confined(root, '.mark2/local.json', private=True).read_text())
            require(local['project_id'] == plan['new_binding']['project_id'], 'REBIND_STALE', 'Another identity replaced the committed rebind')
            return {'status': 'REBOUND', 'project_id': local['project_id'], 'archive': str(archive), 'already_complete': True}
    else:
        require(_files(root, exclude=archive) == plan['files'], 'SETUP_STALE', 'Copied private state changed after preview')
        archive.mkdir(parents=True, exist_ok=True, mode=0o700)
        atomic_write(archive/'plan.json', canonical(plan))
        journal = {'transaction_hash': expected_hash, 'target_root': str(root), 'phase': 'archiving', 'new_project_id': plan['new_binding']['project_id']}
        atomic_write(journal_path, canonical(journal))
    # During recovery each original file is either in place or in its saved
    # archive path. Never overwrite either side of an interrupted move.
    for relative, expected in plan['files'].items():
        target = confined(root, '.mark2/'+relative, private=True)
        saved = confined(root, '.mark2/exports/rebind-'+transaction_id+'/old/'+relative, private=True)
        if saved.exists():
            require(digest(saved.read_bytes()) == expected, 'REBIND_ARCHIVE', 'Archived bytes changed; preserve both identities for inspection')
            continue
        require(target.is_file() and digest(target.read_bytes()) == expected, 'SETUP_STALE', 'Private state changed during rebind')
        saved.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        _move(target, saved)
    if journal['phase'] == 'archiving':
        # No old authority/artifact may remain outside the archive. Empty
        # directories are harmless and are retained with private permissions.
        require(not _files(root, exclude=archive), 'REBIND_CONFLICT', 'Unexpected private state appeared during rebind')
        journal['phase'] = 'archived'
        atomic_write(journal_path, canonical(journal))
    binding_path = confined(root, '.mark2/local.json', private=True)
    pending_binding = {**plan['new_binding'], 'rebind_pending':expected_hash}
    if binding_path.exists():
        require(json.loads(binding_path.read_text()) in (plan['new_binding'], pending_binding), 'REBIND_CONFLICT', 'Fresh binding differs from saved preview')
    else:
        atomic_write(binding_path, json.dumps(pending_binding, indent=2)+'\n')
    from .state import Store
    store = Store(root, _rebind_transaction=expected_hash)
    with store.transaction() as db:
        existing = db.execute("SELECT value FROM metadata WHERE key='rebind_transaction'").fetchone()
        if existing:
            require(existing[0] == expected_hash, 'REBIND_CONFLICT', 'Fresh authority has another rebind origin')
        else:
            require(not db.execute('SELECT 1 FROM tasks').fetchone() and not db.execute('SELECT 1 FROM history_facts').fetchone(), 'REBIND_CONFLICT', 'Fresh authority must not inherit tasks or history')
            db.execute("INSERT INTO metadata VALUES('rebind_transaction',?)", (expected_hash,))
            store.event(db, '__project__', 'identity_rebound', transaction=expected_hash, prior_project_id=plan['old_binding']['project_id'], archive=str(archive))
    atomic_write(binding_path, json.dumps(plan['new_binding'], indent=2)+'\n')
    journal['phase'] = 'complete'
    atomic_write(journal_path, canonical(journal))
    return {'status': 'REBOUND', 'project_id': store.project_id, 'archive': str(archive), 'imported_tasks': 0, 'imported_history': 0}


def _move(source, target):
    os.replace(source, target)
    if hasattr(os, 'O_DIRECTORY'):
        for directory in {source.parent, target.parent}:
            descriptor = os.open(directory, os.O_RDONLY | os.O_DIRECTORY)
            try:
                os.fsync(descriptor)
            finally:
                os.close(descriptor)
