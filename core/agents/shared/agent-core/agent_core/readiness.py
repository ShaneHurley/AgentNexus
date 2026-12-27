"""Readiness uses the execution adapter's effective budget manager."""
from __future__ import annotations
import datetime
import hashlib
import json
from pathlib import Path

def check_execution_pins(supervisor, row):
    snapshot, registry = supervisor._current(row)
    return supervisor.store.check_pin(row['run_id'], snapshot, registry)

def approved_for_resume(state, run_id):
    row=state.get(run_id)
    return bool(row.get('plan_hash') and state.approval_state(run_id,'plan',row['plan_hash'])=='approved')


def budget_readiness(engine, row, profile=None, *, existing=False):
    manager=engine.budget
    profile=profile or (engine.state.get(row['run_id']).get('profile') if existing else None) or 'M'
    spent=engine.state.spend(datetime.date.today().isoformat())
    used=manager._used(row['run_id']) if existing else {'tokens':0,'calls':0}
    cap=manager._cap(profile)
    daily_limit=manager.limits.get('max_tokens_per_day')
    token_limit=manager.usable_tokens(profile)
    remaining=max(0,token_limit-used['tokens'])
    daily_remaining=None if daily_limit is None else max(0,daily_limit-spent['tokens'])
    return {'mode':row['snapshot'].get('budget_policy','bounded'), 'profile':profile,
            'supervisor_tokens':row['limit_tokens'], 'usable_tokens':token_limit,
            'profile_tokens':cap['total_tokens'], 'reserve_fraction':manager._thresholds()['reserve_fraction'],
            'max_calls':cap['max_calls'], 'calls_remaining':max(0,cap['max_calls']-used['calls']),
            'tokens_used_and_reserved':used['tokens'], 'remaining_tokens':remaining,
            'daily_token_limit':daily_limit, 'daily_tokens_spent':spent['tokens'],
            'daily_tokens_remaining':daily_remaining,
            'next_call_reservation':None, 'next_call_status':'unknown_until_role_packet_built',
            'max_tool_rounds':engine.config.get('max_tool_turns',6),
            'role_tool_rounds':engine.config.get('role_tool_turns',{}),
            'max_repair_cycles':engine.config.get('acceptance',{}).get('max_repair_cycles',2),
            'ready_for_reservation':bool(remaining and used['calls']<cap['max_calls'] and (daily_remaining is None or daily_remaining>0))}

def hook_inventory(repository):
    """Only metadata is exposed; active-session configuration is never inferred."""
    records=[]
    home=Path.home()/'.codex'
    for path in (Path(repository)/'.codex/hooks.json',home/'hooks.json',
                 Path(repository)/'.codex/config.toml',home/'config.toml'):
        if not path.is_file(): continue
        try:
            raw=path.read_bytes()
            if path.suffix=='.json': data=json.loads(raw)
            else:
                try: import tomllib
                except ImportError: import tomli as tomllib
                data=tomllib.loads(raw.decode())
            hooks=data.get('hooks',{})
            records.append({'path':str(path),'sha256':hashlib.sha256(raw).hexdigest(),
                            'events':sorted(key for key in hooks if key and key[0].isupper()) if isinstance(hooks,dict) else [],'inspection':'ok'})
        except (ValueError,OSError,ImportError) as exc:
            records.append({'path':str(path),'inspection':'failed','error':type(exc).__name__})
    return {'sources':records,'active_session_verified':False,
            'limitations':['Plugin and managed hook sources may also apply; on-disk inventory does not prove loaded session state.']}
