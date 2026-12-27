"""The installed Codex project hook policy for direct repository maintenance."""
import json
from pathlib import Path


ROOT = (Path(__file__).resolve().parents[3] / "AgentNexus")


def test_codex_hooks_leave_repository_maintenance_to_codex_permissions():
    hooks = json.loads((ROOT / ".codex/hooks.json").read_text())["hooks"]
    assert "PreToolUse" not in hooks
    assert set(hooks) == {"SubagentStart", "Stop"}
    for event in ("SubagentStart", "Stop"):
        assert len(hooks[event]) == 1


def test_unused_repair_operator_identity_is_not_an_authority():
    policy = json.loads((ROOT / "core/agents/ide/policy/write-allowlist-agents.json").read_text())
    assert policy["agents"] == []


def test_retained_codex_subagent_hook_only_injects_context():
    import subprocess
    import sys
    hook=ROOT/'.codex/hooks/enforce-agent-authority.py'
    result=subprocess.run([sys.executable,str(hook)],input=json.dumps({'hook_event_name':'SubagentStart','agent_type':'unknown'}),
                          capture_output=True,text=True,check=True,cwd=ROOT)
    output=json.loads(result.stdout)
    assert set(output)=={'hookSpecificOutput'}
    assert output['hookSpecificOutput']['hookEventName']=='SubagentStart'
    assert 'grants no authority' in output['hookSpecificOutput']['additionalContext'] or 'read-only' in output['hookSpecificOutput']['additionalContext']


def test_hook_inventory_does_not_claim_loaded_session_state():
    from agent_core.readiness import hook_inventory
    report=hook_inventory(ROOT)
    assert report['active_session_verified'] is False
    source=next(item for item in report['sources'] if item['path']==str(ROOT/'.codex/hooks.json'))
    assert source['events']==['Stop','SubagentStart']
