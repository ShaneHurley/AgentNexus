"""Data-only readiness-case-data/v1 decoder. No inference or executable directives.

Each delta replaces literal fields via set, then removes named fields. A missing
set preserves the default; set:{field:null} is a literal null; remove makes it absent.
Conflicting/unknown directives and removal of absent keys are rejected. Inputs
and shared defaults are never mutated. Case IDs and requirement text are explicit.
"""
from copy import deepcopy


def apply_delta(default, delta):
    if not isinstance(default, dict) or not isinstance(delta, dict) or set(delta) - {'set', 'remove'}:
        raise ValueError('Expected literal object default and set/remove delta')
    changes, removed = delta.get('set', {}), delta.get('remove', [])
    if (not isinstance(changes, dict) or not isinstance(removed, list)
            or any(not isinstance(k, str) for k in removed)
            or len(set(removed)) != len(removed) or set(changes) & set(removed)
            or any(k not in default for k in removed)):
        raise ValueError('Invalid/conflicting literal replacement or removal')
    value = deepcopy(default)
    value.update(deepcopy(changes))
    for key in removed:
        del value[key]
    return value


def decode(data):
    if (not isinstance(data, dict) or set(data) != {'schema', 'metadata', 'defaults', 'cases'}
            or data['schema'] != 'readiness-case-data/v1'):
        raise ValueError('Unknown encoded case contract')
    defaults = data['defaults']
    if (not isinstance(defaults, dict) or set(defaults) != {'game', 'quote', 'expected', 'case'}
            or any(not isinstance(v, dict) for v in defaults.values())
            or not isinstance(data['metadata'], dict) or 'cases' in data['metadata']
            or not isinstance(data['cases'], list)):
        raise ValueError('Invalid shared literal defaults/metadata/cases')
    reserved = {'id', 'requirement_basis', 'game', 'expected', 'quotes', 'append_quotes'}
    if set(defaults['case']) & (reserved - {'append_quotes'}) or defaults['case'].get('append_quotes') != []:
        raise ValueError('Case defaults must leave identity and nested objects explicit')
    result = deepcopy(data['metadata'])
    result['cases'] = []
    ids = set()
    for row in data['cases']:
        if (not isinstance(row, dict) or set(row) - (reserved | {'set', 'remove'})
                or not {'id', 'requirement_basis', 'quotes'} <= set(row)
                or not isinstance(row['id'], str) or row['id'] in ids
                or not isinstance(row['requirement_basis'], list)
                or any(not isinstance(x, str) for x in row['requirement_basis'])
                or not isinstance(row['quotes'], list) or not isinstance(row.get('append_quotes', []), list)):
            raise ValueError('Invalid explicit case identity/requirements/quotes')
        ids.add(row['id'])
        delta = {k: row[k] for k in ('set', 'remove') if k in row}
        value = apply_delta(defaults['case'], delta)
        if set(delta.get('set', {})) & reserved or set(delta.get('remove', [])) & reserved:
            raise ValueError('Nested fields use their explicit literal deltas')
        value.update(id=row['id'], requirement_basis=deepcopy(row['requirement_basis']))
        for field in ('game', 'expected'):
            value[field] = apply_delta(defaults[field], row.get(field, {}))
        for field in ('quotes', 'append_quotes'):
            value[field] = [apply_delta(defaults['quote'], q) for q in row.get(field, [])]
        result['cases'].append(value)
    return result
