"""Resolve frozen design evidence before any assigned implementation or review."""
from __future__ import annotations

import json

from .contracts import validate
from .errors import require
from .util import canonical


def frozen_decision(store, plan):
    value = validate(json.loads(store.read_artifact(plan['decision_ref'])))
    require(value['schema'] in {'decision/v1','decision/v2'},'DECISION_VERSION','Unsupported frozen decision contract')
    options = [option['id'] for option in value['considered_options']]
    require(options and len(set(options)) == len(options) and value['choice'] in options,
            'DECISION_CHOICE','Frozen choice must identify exactly one considered option')
    require(not value['unresolved_decisions'],'DESIGN_UNRESOLVED','Resolve consequential design questions before implementation')
    require(plan['size'] not in {'M','L','XL'} and plan['risk'] != 'high' or value['invariants'],
            'DECISION_INCOMPLETE','Complex/high-risk work needs explicit frozen invariants')
    require(len(canonical(value).encode()) <= 16000,'DECISION_CONTEXT_OVERFLOW','Split the decision brief; essential design cannot be silently omitted')
    if value['schema']=='decision/v2':
        require(not value['probe_refs'] or not plan['required_writes'],'PROBE_SCOPE','Dedicated measurement plans cannot require original-source mutations; submit a separate implementation plan')
        from .probes import validate_probe
        from .util import digest
        checks={check['id']:check for check in plan['checks']}
        identities=[]
        for ref in value['probe_refs']:
            probe=validate(json.loads(store.read_artifact(ref)),'probe/v2')
            validate_probe(probe)
            require(probe['check_id'] in checks and probe['check_hash']==digest(checks[probe['check_id']]) and probe['snapshot_ref']==plan['base_snapshot'],
                    'PROBE_APPROVAL','Frozen experiment must reference this plan exact check/base snapshot')
            identities.append(probe['probe_id'])
        require(len(set(identities))==len(identities),'PROBE_CONFLICT','One exact definition per experiment identity')
    return value
