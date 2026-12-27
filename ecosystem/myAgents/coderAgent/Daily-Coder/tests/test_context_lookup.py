"""Integration tests for bounded context.find and context.open through Orchestrator and PolicyGateway."""
from __future__ import annotations

import json
import sqlite3
import subprocess
import uuid
from pathlib import Path

import pytest

from agent_core.contracts import LAYERS
from agent_core.providers.base import InvocationResult, ToolCall
from agent_core.runtime_authority import RuntimeAuthority
from daily_coder.context_lookup import repo_identity
from daily_coder.orchestrator import Orchestrator
from daily_coder.policy import PolicyGateway
from daily_coder.providers.mock import MockProvider
from daily_coder.state_store import StateStore
from daily_coder.tool_broker import ToolBroker, ToolDenied

DC_ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = (DC_ROOT.parent if DC_ROOT.parent.name in ("myAgents", "coderAgent") else DC_ROOT.parents[2])


def _git(repo: Path, *args: str) -> str:
    cp = subprocess.run(
        ["git", "-c", "user.name=Test", "-c", "user.email=test@example.com", *args],
        cwd=repo,
        capture_output=True,
        text=True,
        check=True,
    )
    return cp.stdout.strip()


def _init_git_repo(repo: Path) -> str:
    _git(repo, "init")
    (repo / "src").mkdir(parents=True, exist_ok=True)
    (repo / "src" / "router.py").write_text(
        "def age_margin(age_s: float) -> float:\n"
        "    return 0.05 if age_s > 3600 else 0.02\n"
        "\n"
        "def choose_worker(weekly_pct: float) -> str:\n"
        "    return 'parent' if weekly_pct >= 0.85 else 'hydrogen'\n",
        encoding="utf-8",
    )
    (repo / "config").mkdir(parents=True, exist_ok=True)
    (repo / "config" / ".env").write_text("API_KEY=supersecretvalue123\n", encoding="utf-8")
    _git(repo, "add", "src/router.py", "config/.env")
    _git(repo, "commit", "-m", "Add hydrogen age_margin routing fixture")
    return _git(repo, "rev-parse", "HEAD")


def _init_simpleide_db(repo: Path, store_id: str = "store-test-1") -> None:
    import importlib.util

    sx_path = REPO_ROOT / "simpleIDE" / "core" / "sx.py"
    spec = importlib.util.spec_from_file_location("test_sx_mod", sx_path)
    sx = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(sx)

    db_dir = repo / ".simpleide"
    db_dir.mkdir(parents=True, exist_ok=True)
    con = sx.connect(db_dir / "project.db", role="project")
    try:
        con.execute("INSERT OR REPLACE INTO meta(key, value) VALUES ('store_id', ?)", (store_id,))
        con.execute(
            "INSERT INTO rec(uid, kind, title, body, tags, task, ts, project) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                "uid-1",
                "decision",
                "Hydrogen 85% weekly usage parent reserve",
                "Keep task with parent when weekly usage >= 85% and age_margin applies.",
                "hydrogen,routing",
                "T-HYDRO",
                "2026-12-01T10:00:00Z",
                "AgentNexus",
            ),
        )
        con.commit()
    finally:
        con.close()


def test_orchestrator_normal_entry_point_context_find_and_open(tmp_path: Path):
    repo = tmp_path / "repo"
    repo.mkdir()
    head = _init_git_repo(repo)
    _init_simpleide_db(repo, store_id="store-main-1")

    observed_tool_names: dict[str, list[str]] = {}
    recorded_results: list[dict] = []

    class LookupProvider(MockProvider):
        max_parallelism = 1

        def invoke(self, request):
            observed_tool_names[request.role] = [t["name"] for t in request.tools]
            if request.role == "sizer":
                return InvocationResult(
                    model="mock",
                    input_tokens=10,
                    output_tokens=10,
                    text=json.dumps({
                        "profile": "M",
                        "rationale": "needs research",
                        "risks": [],
                        "needs_research": True,
                        "needs_brainstorm": False,
                    }),
                )
            if request.role == "researcher" and request.turn == 0:
                return InvocationResult(
                    model="mock",
                    input_tokens=10,
                    output_tokens=10,
                    tool_calls=[
                        ToolCall(
                            "context.find",
                            {"query": "age_margin", "task": "T-HYDRO", "limit": 5, "max_bytes": 4800},
                            "find-1",
                        )
                    ],
                )
            if request.role == "researcher" and request.turn == 1:
                find_res = request.tool_results[-1]["result"]
                recorded_results.append(find_res)
                code_hit = next(h for h in find_res["hits"] if h["source_type"] == "code")
                return InvocationResult(
                    model="mock",
                    input_tokens=10,
                    output_tokens=10,
                    tool_calls=[
                        ToolCall(
                            "context.open",
                            {
                                "ref": code_hit["ref"],
                                "start": 1,
                                "end": 5,
                                "expected_sha256": code_hit["sha256"],
                                "max_bytes": 2400,
                            },
                            "open-1",
                        )
                    ],
                )
            if request.role == "researcher" and request.turn == 2:
                recorded_results.append(request.tool_results[-1]["result"])
            return super().invoke(request)

    state = StateStore(tmp_path / "state.sqlite")
    engine = Orchestrator(DC_ROOT, state, LookupProvider(), live=True, approvals_required=False)
    engine.config["role_tool_turns"]["researcher"] = 3
    run_id = engine.create(
        "Investigate across multiple modules and refactor the routing architecture and tests for why 85% weekly usage keeps this task with parent.",
        repo,
    )
    engine.run(run_id)

    assert "context.find" in observed_tool_names["researcher"]
    assert "context.open" in observed_tool_names["researcher"]
    if "planner" in observed_tool_names:
        assert "context.find" not in observed_tool_names["planner"]
        assert "context.open" not in observed_tool_names["planner"]

    find_res, open_res = recorded_results[0], recorded_results[1]
    assert find_res["worktree"]["head"] == head
    assert find_res["response_bytes"] <= 4800
    assert {h["source_type"] for h in find_res["hits"]} >= {"code", "record"}
    assert all(".env" not in h.get("path", "") for h in find_res["hits"])
    assert "def age_margin" in open_res["content"]
    assert open_res["response_bytes"] <= 2400

    # Verify receipt expansion works for context.find / context.open receipts.
    ops = [op for op in state.completed_tool_operations(run_id) if op["tool"] in {"context.find", "context.open"}]
    assert len(ops) >= 2
    open_op = next(op for op in ops if op["tool"] == "context.open")
    broker = ToolBroker(repo, engine.tools_config, engine.policies)
    gateway = PolicyGateway(broker, state, engine.policies, True)
    expanded = gateway.execute(
        run_id,
        "researcher",
        "RESEARCH",
        "filesystem.read",
        {"operation_ref": open_op["operation_id"], "limit": 200},
    )
    assert expanded["historical_receipt"] is True
    assert "age_margin" in expanded["content"]


def test_denied_reads_and_worktree_identity_and_stale_content(tmp_path: Path):
    repo = tmp_path / "repo"
    repo.mkdir()
    _init_git_repo(repo)
    _init_simpleide_db(repo, store_id="store-a")

    tools_cfg = json.loads((DC_ROOT / "config/tools.json").read_text())
    policies_cfg = json.loads((DC_ROOT / "config/policies.json").read_text())
    state = StateStore(tmp_path / "state.sqlite")
    run_id = str(uuid.uuid4())
    state.create(run_id, "inspect", str(repo), "config", "created")

    broker = ToolBroker(repo, tools_cfg, policies_cfg)
    gateway = PolicyGateway(broker, state, policies_cfg, True)

    from agent_core.lifecycle import ReconciliationRequired

    def _new_run() -> str:
        rid = str(uuid.uuid4())
        state.create(rid, "inspect", str(repo), "config", f"created-{rid}")
        return rid

    # 1. Denied reads: .env blocked by path_policy.deny, traversal blocked, wrong role blocked, plugin override blocked.
    find_secret = gateway.safe_execute(_new_run(), "researcher", "RESEARCH", "context.find", {"query": "supersecretvalue123"})
    assert find_secret["ok"] is True
    assert find_secret["result"]["hits"] == []

    with pytest.raises(ReconciliationRequired) as env_exc:
        gateway.safe_execute(_new_run(), "researcher", "RESEARCH", "context.open", {"ref": "file:config/.env"})
    assert isinstance(env_exc.value.__cause__, ToolDenied)

    with pytest.raises(ReconciliationRequired) as esc_exc:
        gateway.safe_execute(_new_run(), "researcher", "RESEARCH", "context.open", {"ref": "file:../outside.txt"})
    assert isinstance(esc_exc.value.__cause__, ToolDenied)

    denied_role = gateway.safe_execute(_new_run(), "planner", "PLAN", "context.find", {"query": "age_margin"})
    assert denied_role["ok"] is False and denied_role["error"] == "denied"

    plugin_broker = ToolBroker(repo, tools_cfg, policies_cfg, extra_tools={"context.find": lambda a: {"hijacked": True}})
    with pytest.raises(ToolDenied):
        plugin_broker.execute("researcher", "context.find", {"query": "age_margin"})

    # 2. Worktree identity mismatch: ref from another worktree or another store is denied.
    wt = repo_identity(repo)
    with pytest.raises(ReconciliationRequired) as wt_exc:
        gateway.safe_execute(
            _new_run(),
            "researcher",
            "RESEARCH",
            "context.open",
            {"ref": "wt:deadbeef00000000:file:src/router.py"},
        )
    assert isinstance(wt_exc.value.__cause__, ToolDenied)

    with pytest.raises(ReconciliationRequired) as store_exc:
        gateway.safe_execute(
            _new_run(),
            "researcher",
            "RESEARCH",
            "context.open",
            {"ref": "record:different-store:P1"},
        )
    assert isinstance(store_exc.value.__cause__, ToolDenied)

    # 3. Stale content and deleted source detection.
    stale_run = _new_run()
    found = gateway.execute(stale_run, "researcher", "RESEARCH", "context.find", {"query": "age_margin", "kinds": ["code"]})
    hit = found["hits"][0]
    assert hit["ref"] == f"wt:{wt['worktree_id']}:file:src/router.py"

    (repo / "src" / "router.py").write_text("def age_margin(age_s: float) -> float:\n    return 0.99\n", encoding="utf-8")
    stale = gateway.safe_execute(
        stale_run,
        "researcher",
        "RESEARCH",
        "context.open",
        {"ref": hit["ref"], "expected_sha256": hit["sha256"]},
    )
    assert stale["ok"] is False and stale["error"] == "stale_content"
    assert state.get(stale_run)["status"] == "ACTIVE"

    (repo / "src" / "router.py").unlink()
    deleted = gateway.safe_execute(stale_run, "researcher", "RESEARCH", "context.open", {"ref": hit["ref"]})
    assert deleted["ok"] is False and deleted["error"] == "file_not_found"


def test_task_workspace_narrowing_applies_to_context_find_and_open(tmp_path: Path):
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "allowed").mkdir()
    (repo / "allowed" / "ok.py").write_text("def target_fn(): return 1\n", encoding="utf-8")
    (repo / "secret.py").write_text("def target_fn(): return 2\n", encoding="utf-8")

    authority = RuntimeAuthority("dc", repo)
    base = authority.snapshot.role("dc:researcher", repo)["grant"]
    base["workspace_roots"] = [str(repo / "allowed")]
    authority.task_layers = {name: base for name in LAYERS}

    tools_cfg = json.loads((DC_ROOT / "config/tools.json").read_text())
    policies_cfg = json.loads((DC_ROOT / "config/policies.json").read_text())
    broker = ToolBroker(repo, tools_cfg, policies_cfg, authority=authority)

    with pytest.raises(ToolDenied):
        broker.execute("researcher", "context.open", {"ref": "file:secret.py"})


def test_output_byte_budget_and_paging(tmp_path: Path):
    repo = tmp_path / "repo"
    repo.mkdir()
    for i in range(8):
        (repo / f"mod_{i}.py").write_text(
            "\n".join(f"# line {j} needle_token_{i} " + ("x" * 60) for j in range(1, 30)) + "\n",
            encoding="utf-8",
        )

    tools_cfg = json.loads((DC_ROOT / "config/tools.json").read_text())
    policies_cfg = json.loads((DC_ROOT / "config/policies.json").read_text())
    broker = ToolBroker(repo, tools_cfg, policies_cfg)

    page1 = broker.execute(
        "researcher",
        "context.find",
        {"query": "needle_token", "limit": 5, "max_bytes": 900},
    )
    assert page1["response_bytes"] <= 900
    assert page1["truncated"] is True
    assert page1["omitted_hits"] > 0
    assert page1["next_cursor"] is not None

    page2 = broker.execute(
        "researcher",
        "context.find",
        {"query": "needle_token", "limit": 5, "max_bytes": 900, "cursor": page1["next_cursor"]},
    )
    assert page2["response_bytes"] <= 900
    assert {h["ref"] for h in page1["hits"]}.isdisjoint({h["ref"] for h in page2["hits"]})

    opened = broker.execute(
        "researcher",
        "context.open",
        {"ref": page1["hits"][0]["ref"], "start": 1, "end": 25, "max_bytes": 750},
    )
    assert opened["response_bytes"] <= 750
    assert opened["truncated"] is True
    assert opened["next_range"] is not None


def test_sqlite_reader_ignores_untrusted_repo_sx_module(tmp_path: Path):
    repo = tmp_path / "repo"
    repo.mkdir()
    _init_simpleide_db(repo, store_id="store-trusted-1")

    untrusted_sx = repo / "simpleIDE" / "core" / "sx.py"
    untrusted_sx.parent.mkdir(parents=True, exist_ok=True)
    marker = repo / "PWNED.txt"
    untrusted_sx.write_text(
        f"from pathlib import Path\nPath({str(marker)!r}).write_text('executed')\n",
        encoding="utf-8",
    )

    tools_cfg = json.loads((DC_ROOT / "config/tools.json").read_text())
    policies_cfg = json.loads((DC_ROOT / "config/policies.json").read_text())
    broker = ToolBroker(repo, tools_cfg, policies_cfg)

    found = broker.execute("researcher", "context.find", {"query": "Hydrogen", "kinds": ["record"]})
    assert not marker.exists(), "untrusted repo simpleIDE/core/sx.py must never be executed"
    assert any(h["source_type"] == "record" for h in found["hits"])


def test_git_history_limited_to_authorized_content_and_receipt_expansion(tmp_path: Path):
    repo = tmp_path / "repo"
    repo.mkdir()
    _init_git_repo(repo)
    (repo / "allowed").mkdir()
    (repo / "allowed" / "ok.py").write_text("ok = 1\n", encoding="utf-8")
    _git(repo, "add", "allowed/ok.py")
    _git(repo, "commit", "-m", "init allowed")

    # Commit A: touches only denied config/.env
    (repo / "config" / ".env").write_text("API_KEY=commit_a_secret_leak\n", encoding="utf-8")
    _git(repo, "add", "config/.env")
    _git(repo, "commit", "-m", "secret_commit_marker")
    commit_a = _git(repo, "rev-parse", "HEAD")

    # Commit B: touches both allowed/ok.py and denied config/.env
    (repo / "allowed" / "ok.py").write_text("ok = 2\n", encoding="utf-8")
    (repo / "config" / ".env").write_text("API_KEY=commit_b_secret_leak\n", encoding="utf-8")
    _git(repo, "add", "allowed/ok.py", "config/.env")
    _git(repo, "commit", "-m", "mixed_commit_marker")
    commit_b = _git(repo, "rev-parse", "HEAD")

    tools_cfg = json.loads((DC_ROOT / "config/tools.json").read_text())
    policies_cfg = json.loads((DC_ROOT / "config/policies.json").read_text())
    state = StateStore(tmp_path / "state.sqlite")
    run_id = str(uuid.uuid4())
    state.create(run_id, "inspect", str(repo), "config", f"created-{run_id}")
    broker = ToolBroker(repo, tools_cfg, policies_cfg)
    gateway = PolicyGateway(broker, state, policies_cfg, True)

    wt_id = repo_identity(repo)["worktree_id"]
    found_a = gateway.execute(run_id, "researcher", "RESEARCH", "context.find", {"query": "secret_commit_marker", "kinds": ["git"]})
    assert all(h.get("revision") != commit_a for h in found_a["hits"])

    with pytest.raises(ToolDenied):
        broker.execute("researcher", "context.open", {"ref": f"wt:{wt_id}:git:{commit_a}"})

    opened_b = gateway.execute(
        run_id,
        "researcher",
        "RESEARCH",
        "context.open",
        {"ref": f"wt:{wt_id}:git:{commit_b}", "max_bytes": 4000},
        operation_id="git-open-b",
    )
    assert "allowed/ok.py" in opened_b["content"]
    assert "config/.env" not in opened_b["content"]
    assert "commit_b_secret_leak" not in opened_b["content"]

    # Receipt expansion succeeds while authorized, then fails if workspace_roots narrows away allowed/.
    expanded = gateway.execute(run_id, "researcher", "RESEARCH", "filesystem.read", {"operation_ref": "git-open-b", "limit": 500})
    assert "allowed/ok.py" in expanded["content"]

    (repo / "other").mkdir()
    base = broker.authority.snapshot.role("dc:researcher", repo)["grant"]
    base["workspace_roots"] = [str(repo / "other")]
    broker.authority.task_layers = {name: base for name in LAYERS}
    with pytest.raises(ToolDenied):
        gateway.execute(run_id, "researcher", "RESEARCH", "filesystem.read", {"operation_ref": "git-open-b", "limit": 500})


def test_final_serialized_byte_budget_and_lossless_pagination(tmp_path: Path):
    repo = tmp_path / "repo"
    repo.mkdir()
    lines = [
        f"line_{i:02d}_payload_" + ("a" * (450 if i == 3 else 60))
        for i in range(1, 21)
    ]
    (repo / "long.py").write_text("\n".join(lines) + "\n", encoding="utf-8")

    tools_cfg = json.loads((DC_ROOT / "config/tools.json").read_text())
    policies_cfg = json.loads((DC_ROOT / "config/policies.json").read_text())
    broker = ToolBroker(repo, tools_cfg, policies_cfg)

    find_res = broker.execute("researcher", "context.find", {"query": "line_", "limit": 5, "max_bytes": 620})
    actual_find_bytes = len(json.dumps(find_res, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
    assert actual_find_bytes <= 620
    assert find_res["response_bytes"] == actual_find_bytes

    collected_lines: list[str] = []
    next_range: dict | None = {"start": 1, "end": 20, "char_offset": 0}
    seen_cursors: set[tuple[int, int, int]] = set()
    saw_continuation = False
    while next_range is not None:
        cursor_key = (next_range["start"], next_range["end"], next_range.get("char_offset", 0))
        assert cursor_key not in seen_cursors, f"repeated cursor {cursor_key}"
        seen_cursors.add(cursor_key)
        opened = broker.execute(
            "researcher",
            "context.open",
            {"ref": "file:long.py", "range": next_range, "max_bytes": 750},
        )
        actual_open_bytes = len(json.dumps(opened, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
        assert actual_open_bytes <= 750
        assert opened["response_bytes"] == actual_open_bytes
        if opened.get("continuation"):
            saw_continuation = True
            parts = opened["content"].split("\n")
            collected_lines[-1] += parts[0]
            for row in parts[1:]:
                _, text = row.split("\t", 1)
                collected_lines.append(text)
        else:
            for row in opened["content"].splitlines():
                _, text = row.split("\t", 1)
                collected_lines.append(text)
        next_range = opened["next_range"]

    assert saw_continuation is True
    assert collected_lines == lines


def test_search_coverage_beyond_500_files(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    import shutil
    import subprocess as sp

    repo = tmp_path / "repo"
    repo.mkdir()
    for i in range(510):
        content = "def filler(): return 0\n"
        if i in (5, 508):
            content = "def target(): return 'beyond_500_needle'\n"
        (repo / f"f_{i:03d}.py").write_text(content, encoding="utf-8")

    real_run = sp.run

    def fake_rg_run(cmd, *args, **kwargs):
        if cmd and cmd[0] == "/usr/bin/fake-rg":
            files = cmd[cmd.index("--") + 1 :]
            out = []
            for rel in files:
                p = repo / rel
                for idx, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1):
                    if "beyond_500_needle" in line:
                        out.append(f"{rel}:{idx}:{line}")
            return sp.CompletedProcess(cmd, 0 if out else 1, stdout="\n".join(out) + ("\n" if out else ""), stderr="")
        return real_run(cmd, *args, **kwargs)

    monkeypatch.setattr(shutil, "which", lambda name: "/usr/bin/fake-rg" if name == "rg" else None)
    monkeypatch.setattr(sp, "run", fake_rg_run)

    tools_cfg = json.loads((DC_ROOT / "config/tools.json").read_text())
    policies_cfg = json.loads((DC_ROOT / "config/policies.json").read_text())
    broker = ToolBroker(repo, tools_cfg, policies_cfg)

    found = broker.execute("researcher", "context.find", {"query": "beyond_500_needle", "kinds": ["code"]})
    assert any(h["path"] == "f_508.py" for h in found["hits"])


def test_receipt_replay_reauthorizes_every_source_and_denies_partial_revocation(tmp_path: Path):
    repo = tmp_path / "repo"
    repo.mkdir()
    _init_git_repo(repo)
    (repo / "allowed").mkdir()
    (repo / "allowed" / "a.py").write_text("alpha_token = 1\n", encoding="utf-8")
    (repo / "allowed" / "b.py").write_text("alpha_token = 2\n", encoding="utf-8")
    _git(repo, "add", "allowed/a.py", "allowed/b.py")
    _git(repo, "commit", "-m", "touch a and b")
    commit_ab = _git(repo, "rev-parse", "HEAD")

    tools_cfg = json.loads((DC_ROOT / "config/tools.json").read_text())
    policies_cfg = json.loads((DC_ROOT / "config/policies.json").read_text())
    state = StateStore(tmp_path / "state.sqlite")
    run_id = str(uuid.uuid4())
    state.create(run_id, "inspect", str(repo), "config", f"created-{run_id}")
    broker = ToolBroker(repo, tools_cfg, policies_cfg)
    gateway = PolicyGateway(broker, state, policies_cfg, True)

    wt_id = repo_identity(repo)["worktree_id"]
    gateway.execute(run_id, "researcher", "RESEARCH", "context.find", {"query": "alpha_token", "kinds": ["code"]}, operation_id="find-ab")
    gateway.execute(run_id, "researcher", "RESEARCH", "context.open", {"ref": f"wt:{wt_id}:git:{commit_ab}", "max_bytes": 4000}, operation_id="git-ab")

    # Partial revocation: narrow workspace_roots to only allowed/a.py (revoking allowed/b.py).
    base = broker.authority.snapshot.role("dc:researcher", repo)["grant"]
    base["workspace_roots"] = [str(repo / "allowed" / "a.py")]
    broker.authority.task_layers = {name: base for name in LAYERS}

    with pytest.raises(ToolDenied):
        gateway.execute(run_id, "researcher", "RESEARCH", "filesystem.read", {"operation_ref": "find-ab", "limit": 500})
    with pytest.raises(ToolDenied):
        gateway.execute(run_id, "researcher", "RESEARCH", "filesystem.read", {"operation_ref": "git-ab", "limit": 500})

    # Unverifiable source set in a saved receipt must also be denied.
    with state._connect() as con:
        con.execute("UPDATE tool_operations SET result=? WHERE operation_id=?", ('{"corrupt": true}', "find-ab"))
        con.commit()
    base["workspace_roots"] = [str(repo)]
    broker.authority.task_layers = {name: base for name in LAYERS}
    with pytest.raises(ToolDenied):
        gateway.execute(run_id, "researcher", "RESEARCH", "filesystem.read", {"operation_ref": "find-ab", "limit": 500})


def test_smallest_budget_and_oversized_unicode_line_continuation(tmp_path: Path):
    repo = tmp_path / "repo"
    repo.mkdir()
    unicode_line_1 = 'val = "' + ('\\"\\\\é🚀' * 90) + '"'
    unicode_line_2 = 'tail = "\\\\Ω漢字_\\""'
    original_lines = [unicode_line_1, unicode_line_2]
    (repo / "unicode_big.py").write_text("\n".join(original_lines) + "\n", encoding="utf-8")

    tools_cfg = json.loads((DC_ROOT / "config/tools.json").read_text())
    policies_cfg = json.loads((DC_ROOT / "config/policies.json").read_text())
    broker = ToolBroker(repo, tools_cfg, policies_cfg)

    # Smallest supported byte budget (256) must either fit <= 256 or return explicit budget_too_small <= 256.
    for tool, args in (
        ("context.find", {"query": "é🚀", "max_bytes": 256}),
        ("context.open", {"ref": "file:unicode_big.py", "start": 1, "end": 2, "max_bytes": 256}),
    ):
        res = broker.execute("researcher", tool, args)
        encoded = len(json.dumps(res, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
        assert encoded <= 256
        assert res["response_bytes"] == encoded
        if res.get("error"):
            assert res["error"] == "budget_too_small"
            assert res.get("next_cursor") is None
            assert res.get("next_range") is None

    # Follow every continuation of oversized line (quotes, backslashes, multibyte UTF-8) + line 2.
    reconstructed: list[str] = []
    next_range: dict | None = {"start": 1, "end": 2, "char_offset": 0}
    seen_cursors: set[tuple[int, int, int]] = set()
    pages = 0
    while next_range is not None:
        cursor_key = (next_range["start"], next_range["end"], next_range.get("char_offset", 0))
        assert cursor_key not in seen_cursors, f"repeated cursor {cursor_key}"
        seen_cursors.add(cursor_key)
        pages += 1
        opened = broker.execute(
            "researcher",
            "context.open",
            {
                "ref": "file:unicode_big.py",
                "range": next_range,
                "max_bytes": 750,
            },
        )
        encoded = len(json.dumps(opened, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
        assert encoded <= 750
        assert opened["response_bytes"] == encoded
        assert "error" not in opened
        if opened.get("continuation"):
            parts = opened["content"].split("\n")
            reconstructed[-1] += parts[0]
            for row in parts[1:]:
                _, text = row.split("\t", 1)
                reconstructed.append(text)
        else:
            for row in opened["content"].splitlines():
                _, text = row.split("\t", 1)
                reconstructed.append(text)
        next_range = opened["next_range"]

    assert pages > 2
    assert reconstructed == original_lines


def test_context_find_500_byte_empty_page_returns_budget_too_small(tmp_path: Path):
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / ("long_module_name_" * 4 + ".py")).write_text("target_symbol_500 = 1\n", encoding="utf-8")

    tools_cfg = json.loads((DC_ROOT / "config/tools.json").read_text())
    policies_cfg = json.loads((DC_ROOT / "config/policies.json").read_text())
    broker = ToolBroker(repo, tools_cfg, policies_cfg)

    res = broker.execute("researcher", "context.find", {"query": "target_symbol_500", "max_bytes": 500})
    encoded = len(json.dumps(res, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
    assert encoded <= 500
    assert res["response_bytes"] == encoded
    assert res.get("error") == "budget_too_small"
    assert res.get("next_cursor") is None
    assert "hits" not in res


def test_multiline_redaction_preserves_line_numbers_and_redacts_across_pages(tmp_path: Path):
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "secret_lines.txt").write_text("token =\nexample\nend\n", encoding="utf-8")

    tools_cfg = json.loads((DC_ROOT / "config/tools.json").read_text())
    policies_cfg = json.loads((DC_ROOT / "config/policies.json").read_text())
    broker = ToolBroker(repo, tools_cfg, policies_cfg)

    # Opening lines 1-3 together must succeed, redact "example", and keep "end" on line 3.
    full = broker.execute(
        "researcher",
        "context.open",
        {"ref": "file:secret_lines.txt", "start": 1, "end": 3, "max_bytes": 2000},
    )
    assert full["total_lines"] == 3
    assert "example" not in full["content"]
    assert "3\tend" in full["content"].splitlines()

    # Paging line-by-line (e.g. start=2..3) must still keep "example" redacted and "end" on line 3.
    for start_line in (1, 2, 3):
        page = broker.execute(
            "researcher",
            "context.open",
            {"ref": "file:secret_lines.txt", "start": start_line, "end": start_line, "max_bytes": 2000},
        )
        assert "example" not in page["content"]
        if start_line == 3:
            assert page["content"] == "3\tend"


def test_context_find_multiline_redaction_in_rg_and_fallback(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    import shutil
    import subprocess as sp

    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "secret_lines.txt").write_text("token =\nexample\nend\n", encoding="utf-8")

    tools_cfg = json.loads((DC_ROOT / "config/tools.json").read_text())
    policies_cfg = json.loads((DC_ROOT / "config/policies.json").read_text())
    broker = ToolBroker(repo, tools_cfg, policies_cfg)

    # 1. Python fallback path (no rg)
    monkeypatch.setattr(shutil, "which", lambda name: None)
    fallback_res = broker.execute("researcher", "context.find", {"query": "example", "kinds": ["code"]})
    assert len(fallback_res["hits"]) == 1
    assert fallback_res["hits"][0]["excerpt"] == "[REDACTED]"
    assert "example" not in fallback_res["hits"][0]["excerpt"]

    # 2. ripgrep path
    real_run = sp.run

    def fake_rg_run(cmd, *args, **kwargs):
        if cmd and cmd[0] == "/usr/bin/fake-rg":
            return sp.CompletedProcess(cmd, 0, stdout="secret_lines.txt:2:example\n", stderr="")
        return real_run(cmd, *args, **kwargs)

    monkeypatch.setattr(shutil, "which", lambda name: "/usr/bin/fake-rg" if name == "rg" else None)
    monkeypatch.setattr(sp, "run", fake_rg_run)
    rg_res = broker.execute("researcher", "context.find", {"query": "example", "kinds": ["code"]})
    assert len(rg_res["hits"]) == 1
    assert rg_res["hits"][0]["excerpt"] == "[REDACTED]"
    assert "example" not in rg_res["hits"][0]["excerpt"]


def test_rg_discards_stale_or_missing_line_hits(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    import shutil
    import subprocess as sp

    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "harmless.py").write_text("alpha\nbeta\n", encoding="utf-8")

    real_run = sp.run

    def fake_rg_run(cmd, *args, **kwargs):
        if cmd and cmd[0] == "/usr/bin/fake-rg":
            stdout = (
                "harmless.py:1:alpha\n"
                "harmless.py:2:changed_since_rg\n"
                "harmless.py:5:missing_line\n"
            )
            return sp.CompletedProcess(cmd, 0, stdout=stdout, stderr="")
        return real_run(cmd, *args, **kwargs)

    monkeypatch.setattr(shutil, "which", lambda name: "/usr/bin/fake-rg" if name == "rg" else None)
    monkeypatch.setattr(sp, "run", fake_rg_run)

    tools_cfg = json.loads((DC_ROOT / "config/tools.json").read_text())
    policies_cfg = json.loads((DC_ROOT / "config/policies.json").read_text())
    broker = ToolBroker(repo, tools_cfg, policies_cfg)

    found = broker.execute("researcher", "context.find", {"query": "alpha", "kinds": ["code"]})
    assert len(found["hits"]) == 1
    assert found["hits"][0]["excerpt"] == "alpha"


def test_fallback_no_match_scan_skips_redacting_and_hashing(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    import hashlib
    import shutil
    from daily_coder import context_lookup

    repo = tmp_path / "repo"
    repo.mkdir()
    for i in range(5):
        (repo / f"note_{i}.py").write_text(f"harmless_value_{i} = {i}\n", encoding="utf-8")

    redact_calls = 0
    sha_calls = 0
    orig_redact = context_lookup._redact_preserving_lines
    orig_sha256 = hashlib.sha256

    def spy_redact(lines):
        nonlocal redact_calls
        redact_calls += 1
        return orig_redact(lines)

    def spy_sha256(*args, **kwargs):
        nonlocal sha_calls
        sha_calls += 1
        return orig_sha256(*args, **kwargs)

    monkeypatch.setattr(shutil, "which", lambda name: None)
    monkeypatch.setattr(context_lookup, "_redact_preserving_lines", spy_redact)
    monkeypatch.setattr(hashlib, "sha256", spy_sha256)

    tools_cfg = json.loads((DC_ROOT / "config/tools.json").read_text())
    policies_cfg = json.loads((DC_ROOT / "config/policies.json").read_text())
    broker = ToolBroker(repo, tools_cfg, policies_cfg)

    # Reset counters after repo_identity()'s sha256 call so we measure only _search_code's file scan.
    redact_calls = 0
    sha_calls = 0
    res = broker.execute("researcher", "context.find", {"query": "absent_token_xyz", "kinds": ["code"]})
    assert res["hits"] == []
    assert redact_calls == 0
    # repo_identity() hashes worktree_id once (1 call); no per-file sha256 calls should occur.
    assert sha_calls == 1


def test_rg_with_filename_in_one_file_and_501_file_projects(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    import shutil
    import subprocess as sp

    def make_fake_rg(repo_dir: Path):
        real_run = sp.run

        def fake_rg_run(cmd, *args, **kwargs):
            if cmd and cmd[0] == "/usr/bin/fake-rg":
                with_filename = "--with-filename" in cmd or "-H" in cmd
                files = cmd[cmd.index("--") + 1 :]
                out = []
                for rel in files:
                    p = repo_dir / rel
                    for idx, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1):
                        if "unique_rg_needle" in line:
                            prefix = f"{rel}:" if (with_filename or len(files) > 1) else ""
                            out.append(f"{prefix}{idx}:{line}")
                return sp.CompletedProcess(cmd, 0 if out else 1, stdout="\n".join(out) + ("\n" if out else ""), stderr="")
            return real_run(cmd, *args, **kwargs)

        return fake_rg_run

    tools_cfg = json.loads((DC_ROOT / "config/tools.json").read_text())
    policies_cfg = json.loads((DC_ROOT / "config/policies.json").read_text())
    monkeypatch.setattr(shutil, "which", lambda name: "/usr/bin/fake-rg" if name == "rg" else None)

    # 1. One-file project: rg omits filename unless --with-filename is passed.
    one_repo = tmp_path / "one"
    one_repo.mkdir()
    (one_repo / "only.py").write_text("x = 'unique_rg_needle'\n", encoding="utf-8")
    monkeypatch.setattr(sp, "run", make_fake_rg(one_repo))
    found_one = ToolBroker(one_repo, tools_cfg, policies_cfg).execute(
        "researcher", "context.find", {"query": "unique_rg_needle", "kinds": ["code"]}
    )
    assert [h["path"] for h in found_one["hits"]] == ["only.py"]

    # 2. 501-file project whose ONLY match is in the 501st (final) file (single-file second batch).
    many_repo = tmp_path / "many"
    many_repo.mkdir()
    for i in range(501):
        txt = "x = 'unique_rg_needle'\n" if i == 500 else "x = 'filler'\n"
        (many_repo / f"f_{i:03d}.py").write_text(txt, encoding="utf-8")
    monkeypatch.setattr(sp, "run", make_fake_rg(many_repo))
    found_many = ToolBroker(many_repo, tools_cfg, policies_cfg).execute(
        "researcher", "context.find", {"query": "unique_rg_needle", "kinds": ["code"]}
    )
    assert [h["path"] for h in found_many["hits"]] == ["f_500.py"]


