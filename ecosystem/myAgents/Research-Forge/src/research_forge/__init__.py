"""Research Forge Wave 0 package."""

import sys
from pathlib import Path

__version__ = "0.1.0-wave0"

# Defensive bootstrap: ensure agent_core can be imported even if not pip-installed
try:
    import agent_core  # noqa: F401
except ImportError:
    _curr = Path(__file__).resolve().parent
    for _parent in _curr.parents:
        _repo = _parent / "AgentNexus"
        _workspace = (_parent / "myAgents")
        if _curr.is_relative_to(_workspace) and (_repo / ".ai-agents-layout").is_file():
            _parent = _repo
        _hub = _parent / "core/agents" if (_parent / "core/agents").is_dir() else _parent / "agents"
        _cand = _hub / "shared" / "agent-core"
        if _cand.is_dir():
            sys.path.insert(0, str(_cand))
            break
        _cand_alt = _parent / "shared" / "agent-core"
        if _cand_alt.is_dir():
            sys.path.insert(0, str(_cand_alt))
            break
