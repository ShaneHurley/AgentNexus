"""Project restrictions shared by direct and indirect source access."""
from __future__ import annotations
import json
import unicodedata
from .errors import Mark2Error, require
from .util import confined, digest, relative


def restrictions(store, *, expected_hash=None):
    raw = confined(store.root,'.mark2/policies.json',private=True).read_bytes()
    require(expected_hash is None or digest(raw) == expected_hash,'POLICY_STALE','Project restrictions changed; reassess the task')
    value = json.loads(raw)
    require(isinstance(value,dict) and set(value) == {'schema','deny_paths','allow_local_checks'} and value['schema'] == 'project-policy/v1' and
            isinstance(value['deny_paths'],list) and all(isinstance(path,str) and path for path in value['deny_paths']) and type(value['allow_local_checks']) is bool,
            'POLICY_INVALID','Malformed project restrictions; no source access admitted')
    for prefix in value['deny_paths']:
        try:relative(prefix)
        except Mark2Error:require(False,'POLICY_INVALID','Deny prefixes must be normalized repository-relative paths')
    return value


def denied(path, policy):
    # Conservative on every OS: case and canonical Unicode aliases cannot
    # weaken a restriction when the kit moves to a case-insensitive filesystem.
    normalized = unicodedata.normalize('NFC',path).casefold()
    prefixes = [unicodedata.normalize('NFC',prefix).casefold() for prefix in policy['deny_paths']]
    return any(normalized == prefix or normalized.startswith(prefix+'/') for prefix in prefixes)
