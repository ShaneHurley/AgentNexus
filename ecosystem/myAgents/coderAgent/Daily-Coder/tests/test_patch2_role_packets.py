"""End-to-end regressions for Patch 2: researcher -> implementer role packets, stale fresh-read, held-out isolation, and metrics."""
from __future__ import annotations

import json
import subprocess
from pathlib import Path

from agent_core.providers.base import InvocationResult, TokenUsage, ToolCall
from daily_coder.orchestrator import Orchestrator
from daily_coder.providers.mock import MockProvider
from daily_coder.state_store import StateStore

DC_ROOT = Path(__file__).resolve().parents[1]


def _git(repo: Path, *args: str) -> str:
    cp = subprocess.run(
        ["git", "-c", "user.name=Test", "-c", "user.email=test@example.com", *args],
        cwd=repo,
        capture_output=True,
        text=True,
        check=True,
    )
    return cp.stdout.strip()


def _setup_repo(repo: Path) -> None:
    _git(repo, "init")
    (repo / "src").mkdir(parents=True, exist_ok=True)
    (repo / "tests" / "holdout").mkdir(parents=True, exist_ok=True)
    (repo / "src" / "router.py").write_text(
        "def age_margin(age_s: float) -> float:\n"
        "    return 0.05 if age_s > 3600 else 0.02\n",
        encoding="utf-8",
    )
    (repo / "tests" / "holdout" / "test_hidden.py").write_text(
        "from src.router import age_margin\n"
        "def test_hidden_age_margin():\n"
        "    assert age_margin(7200) == 0.04\n",
        encoding="utf-8",
    )
    _git(repo, "add", "src/router.py", "tests/holdout/test_hidden.py")
    _git(repo, "commit", "-m", "Add age_margin router and held-out test")


def _approve_plan(engine: Orchestrator, state: StateStore, run_id: str) -> None:
    row = state.get(run_id)
    assert row["plan_hash"]
    state.decide_approval(run_id, "plan", row["plan_hash"], "approved", "reviewer", "approved for test")


def test_implementer_receives_usable_evidence_without_repeating_search_and_isolates_holdout(tmp_path: Path, monkeypatch):
    repo = tmp_path / "repo"
    repo.mkdir()
    _setup_repo(repo)

    captured_implementer_packets: list[dict] = []
    implementer_tools_called: list[str] = []

    class Patch2Provider(MockProvider):
        max_parallelism = 1

        def invoke(self, request):
            if request.role == "researcher" and request.turn == 0:
                return InvocationResult(
                    model="mock",
                    input_tokens=20,
                    output_tokens=15,
                    tool_calls=[ToolCall("context.find", {"query": "age_margin", "kinds": ["code"], "limit": 5}, "rf1")],
                )
            if request.role == "researcher" and request.turn == 1:
                find_res = request.tool_results[-1]["result"]
                src_hit = next(h for h in find_res["hits"] if h["path"] == "src/router.py")
                return InvocationResult(
                    model="mock",
                    input_tokens=20,
                    output_tokens=15,
                    tool_calls=[
                        ToolCall(
                            "context.open",
                            {"ref": src_hit["ref"], "start": 1, "end": 5, "expected_sha256": src_hit["sha256"]},
                            "ro1",
                        )
                    ],
                )
            if request.role == "planner":
                return InvocationResult(
                    model="mock",
                    input_tokens=30,
                    output_tokens=20,
                    output={
                        "file_allowlist": ["src/router.py"],
                        "change_units": [],
                        "verification_commands": [],
                        "unresolved_questions": [],
                        "rollback": "git checkout -- src/router.py",
                    },
                )
            if request.role == "implementer":
                if request.turn == 0:
                    captured_implementer_packets.append(request.input_packet)
                    refs = request.input_packet["research_evidence"]["references"]
                    src_ref = next(r for r in refs if r["path"] == "src/router.py")
                    implementer_tools_called.append("filesystem.read(expand_receipt)")
                    return InvocationResult(
                        model="mock",
                        usage=TokenUsage(input_tokens=100, output_tokens=40, evidence_status="reported"),
                        tool_calls=[ToolCall("filesystem.read", src_ref["expand_receipt"]["arguments"], "imp1")],
                    )
                if request.turn == 1:
                    expanded = request.tool_results[-1]["result"]
                    saved_open = json.loads(expanded["content"])
                    implementer_tools_called.append("patch.apply")
                    return InvocationResult(
                        model="mock",
                        usage=TokenUsage(input_tokens=80, output_tokens=30, evidence_status="reported"),
                        tool_calls=[
                            ToolCall(
                                "patch.apply",
                                {
                                    "path": "src/router.py",
                                    "find": "return 0.05 if age_s > 3600 else 0.02",
                                    "replace": "return 0.04 if age_s > 3600 else 0.02",
                                    "expected_sha256": saved_open["sha256"],
                                },
                                "imp2",
                            )
                        ],
                    )
                return InvocationResult(
                    model="mock",
                    usage=TokenUsage(input_tokens=40, output_tokens=20, evidence_status="reported"),
                    output={
                        "changed_files": ["src/router.py"],
                        "commands": [],
                        "observations": ["Updated age_margin using researcher receipt"],
                    },
                )
            if request.role == "test_executor":
                return InvocationResult(
                    model="mock",
                    input_tokens=20,
                    output_tokens=15,
                    output={
                        "verdict": "pass",
                        "commands": [{"argv": ["python3", "src/router.py"], "returncode": 0}],
                        "evidence": ["Verified ok"],
                        "limitations": [],
                    },
                )
            return super().invoke(request)

    state = StateStore(tmp_path / "state.sqlite")
    engine = Orchestrator(DC_ROOT, state, Patch2Provider(), live=True, approvals_required=True)
    engine.config["role_tool_turns"]["researcher"] = 3
    engine.config["role_tool_turns"]["implementer"] = 3
    # Keep isolated test_executor offline by returning a clean test verdict from MockProvider.
    monkeypatch.setattr(engine, "_maybe_start_job", lambda run_id, packet, broker: None)

    run_id = engine.create(
        "Investigate across multiple modules and refactor the routing architecture and tests for age_margin.",
        repo,
        held_out_paths=["tests/holdout/**"],
    )
    paused = engine.run(run_id)
    assert paused["status"] == "WAITING_HUMAN"

    _approve_plan(engine, state, run_id)
    resumed = engine.run(run_id)
    assert resumed["status"] in {"COMPLETE", "FAILED"}

    assert len(captured_implementer_packets) == 1
    imp_pkt = captured_implementer_packets[0]
    # Pinned fields preserved.
    assert imp_pkt["ORIGINAL_REQUEST"]
    assert imp_pkt["file_allowlist"] == ["src/router.py"]
    assert imp_pkt["plan_hash"]
    assert imp_pkt["approval_hash"]

    # Held-out test isolation: holdout path must not appear in implementer's research_evidence.
    ev = imp_pkt["research_evidence"]
    assert all("holdout" not in (r.get("path") or "") for r in ev["references"])
    src_ref = next(r for r in ev["references"] if r["path"] == "src/router.py")
    assert src_ref["reason"]
    assert src_ref["stale"] is False
    assert "expand_receipt" in src_ref

    # Implementer did not repeat researcher's search.
    assert "filesystem.search" not in implementer_tools_called
    assert "return 0.04 if age_s > 3600 else 0.02" in (repo / "src" / "router.py").read_text(encoding="utf-8")

    metrics = engine.artifacts.load(run_id, "packet_metrics")
    assert metrics is not None
    assert metrics["packet_bytes"] > 0
    assert metrics["estimated_packet_tokens"] > 0
    assert metrics["references_supplied"] >= 1
    assert metrics["references_opened"] == 1
    assert metrics["duplicate_reads"] == 0
    assert metrics["follow_up_lookups"] == 0
    assert metrics["observed_usage"]["input_tokens"] == 220
    assert metrics["observed_usage"]["output_tokens"] == 90
    # Unknown usage fields must remain explicitly missing (None), never coerced to 0.
    assert metrics["observed_usage"]["cached_tokens"] is None
    assert metrics["observed_usage"]["reasoning_tokens"] is None
    assert metrics["observed_usage"]["cost_usd"] is None

    assert metrics["test_outcome"]["verdict"] == "pass"


def test_changed_file_requires_fresh_read_and_records_followup_and_unknown_usage(tmp_path: Path, monkeypatch):
    repo = tmp_path / "repo"
    repo.mkdir()
    _setup_repo(repo)
    (repo / "src" / "caller.py").write_text("from src.router import age_margin\n", encoding="utf-8")
    _git(repo, "add", "src/caller.py")
    _git(repo, "commit", "-m", "Add caller")

    captured_stale_ref: list[dict] = []

    class StaleFileProvider(MockProvider):
        max_parallelism = 1

        def invoke(self, request):
            if request.role == "researcher" and request.turn == 0:
                return InvocationResult(
                    model="mock",
                    input_tokens=20,
                    output_tokens=15,
                    tool_calls=[ToolCall("context.find", {"query": "age_margin", "kinds": ["code"], "limit": 5}, "rf1")],
                )
            if request.role == "researcher" and request.turn == 1:
                find_res = request.tool_results[-1]["result"]
                src_hit = next(h for h in find_res["hits"] if h["path"] == "src/router.py")
                return InvocationResult(
                    model="mock",
                    input_tokens=20,
                    output_tokens=15,
                    tool_calls=[
                        ToolCall(
                            "context.open",
                            {"ref": src_hit["ref"], "start": 1, "end": 5, "expected_sha256": src_hit["sha256"]},
                            "ro1",
                        )
                    ],
                )
            if request.role == "planner":
                return InvocationResult(
                    model="mock",
                    input_tokens=30,
                    output_tokens=20,
                    output={
                        "file_allowlist": ["src/router.py"],
                        "change_units": [],
                        "verification_commands": [],
                        "unresolved_questions": [],
                        "rollback": "git checkout -- src/router.py",
                    },
                )
            if request.role == "implementer":
                if request.turn == 0:
                    refs = request.input_packet["research_evidence"]["references"]
                    src_ref = next(r for r in refs if r["path"] == "src/router.py")
                    captured_stale_ref.append(src_ref)
                    # Stale ref requires fresh_read (filesystem.read) + one targeted follow-up search.
                    return InvocationResult(
                        model="mock",
                        input_tokens=50,
                        output_tokens=30,
                        tool_calls=[
                            ToolCall("filesystem.read", src_ref["fresh_read"]["arguments"], "fresh1"),
                            ToolCall("filesystem.search", {"query": "age_margin", "glob": "src/caller.py"}, "fu1"),
                        ],
                    )
                if request.turn == 1:
                    fresh = request.tool_results[0]["result"]
                    return InvocationResult(
                        model="mock",
                        input_tokens=40,
                        output_tokens=20,
                        tool_calls=[
                            ToolCall(
                                "patch.apply",
                                {
                                    "path": "src/router.py",
                                    "find": "return 0.06 if age_s > 3600 else 0.02",
                                    "replace": "return 0.04 if age_s > 3600 else 0.02",
                                    "expected_sha256": fresh["sha256"],
                                },
                                "patch1",
                            )
                        ],
                    )
                return InvocationResult(
                    model="mock",
                    input_tokens=30,
                    output_tokens=15,
                    output={
                        "changed_files": ["src/router.py"],
                        "commands": [],
                        "observations": ["Performed fresh read after stale digest"],
                    },
                )
            if request.role == "test_executor":
                return InvocationResult(
                    model="mock",
                    input_tokens=20,
                    output_tokens=15,
                    output={
                        "verdict": "pass",
                        "commands": [{"argv": ["python3", "src/router.py"], "returncode": 0}],
                        "evidence": ["Verified ok"],
                        "limitations": [],
                    },
                )
            return super().invoke(request)

    state = StateStore(tmp_path / "state.sqlite")
    engine = Orchestrator(DC_ROOT, state, StaleFileProvider(), live=True, approvals_required=True)
    engine.config["role_tool_turns"]["researcher"] = 3
    engine.config["role_tool_turns"]["implementer"] = 3
    monkeypatch.setattr(engine, "_maybe_start_job", lambda run_id, packet, broker: None)

    run_id = engine.create(
        "Investigate across multiple modules and refactor the routing architecture and tests for age_margin.",
        repo,
        held_out_paths=["tests/holdout/**"],
    )
    paused = engine.run(run_id)
    assert paused["status"] == "WAITING_HUMAN"

    # Mutate src/router.py after researcher ran and before implementer runs.
    (repo / "src" / "router.py").write_text(
        "def age_margin(age_s: float) -> float:\n"
        "    return 0.06 if age_s > 3600 else 0.02\n",
        encoding="utf-8",
    )

    _approve_plan(engine, state, run_id)
    engine.run(run_id)

    assert len(captured_stale_ref) == 1
    stale_ref = captured_stale_ref[0]
    assert stale_ref["stale"] is True
    assert stale_ref["requires_fresh_read"] is True
    assert "expand_receipt" not in stale_ref
    assert "fresh_read" in stale_ref
    assert "return 0.04 if age_s > 3600 else 0.02" in (repo / "src" / "router.py").read_text(encoding="utf-8")

    metrics = engine.artifacts.load(run_id, "packet_metrics")
    assert metrics["references_opened"] == 1
    assert metrics["follow_up_lookups"] == 1
    assert metrics["duplicate_reads"] == 0
    assert metrics["observed_usage"]["cached_tokens"] is None
    assert metrics["observed_usage"]["reasoning_tokens"] is None
    assert metrics["observed_usage"]["cost_usd"] is None


def test_configured_held_out_paths_outside_holdout_dir_are_isolated(tmp_path: Path, monkeypatch):
    repo = tmp_path / "repo"
    repo.mkdir()
    _setup_repo(repo)
    (repo / "tests" / "eval_suite").mkdir(parents=True, exist_ok=True)
    (repo / "tests" / "eval_suite" / "secret_case.py").write_text("SECRET_EVAL_TOKEN = 'eval-42'\n", encoding="utf-8")
    _git(repo, "add", "tests/eval_suite/secret_case.py")
    _git(repo, "commit", "-m", "Add eval_suite case")

    implementer_read_outcomes: list[dict] = []

    class EvalProvider(MockProvider):
        max_parallelism = 1

        def invoke(self, request):
            if request.role == "researcher" and request.turn == 0:
                return InvocationResult(
                    model="mock",
                    input_tokens=10,
                    output_tokens=10,
                    tool_calls=[ToolCall("context.find", {"query": "SECRET_EVAL_TOKEN", "kinds": ["code"]}, "rf1")],
                )
            if request.role == "planner":
                return InvocationResult(
                    model="mock",
                    input_tokens=10,
                    output_tokens=10,
                    output={
                        "file_allowlist": ["src/router.py"],
                        "change_units": [],
                        "verification_commands": [],
                        "unresolved_questions": [],
                        "rollback": "git checkout -- src/router.py",
                    },
                )
            if request.role == "implementer":
                if request.turn == 0:
                    ev_refs = (request.input_packet.get("research_evidence") or {}).get("references") or []
                    assert all("eval_suite" not in (r.get("path") or "") for r in ev_refs)
                    return InvocationResult(
                        model="mock",
                        input_tokens=10,
                        output_tokens=10,
                        tool_calls=[ToolCall("filesystem.read", {"path": "tests/eval_suite/secret_case.py"}, "imp_read")],
                    )
                if request.turn == 1:
                    implementer_read_outcomes.append(request.tool_results[-1])
                return InvocationResult(
                    model="mock",
                    input_tokens=10,
                    output_tokens=10,
                    output={"changed_files": [], "commands": [], "observations": ["checked"], "blocked": False},
                )
            return super().invoke(request)

    state = StateStore(tmp_path / "state.sqlite")
    engine = Orchestrator(DC_ROOT, state, EvalProvider(), live=True, approvals_required=True)
    engine.config["role_tool_turns"]["researcher"] = 2
    engine.config["role_tool_turns"]["implementer"] = 2
    monkeypatch.setattr(engine, "_maybe_start_job", lambda run_id, packet, broker: None)

    run_id = engine.create(
        "Investigate across multiple modules and refactor the routing architecture and tests.",
        repo,
        held_out_paths=["tests/eval_suite/**"],
    )
    paused = engine.run(run_id)
    assert paused["status"] == "WAITING_HUMAN"
    _approve_plan(engine, state, run_id)
    engine.run(run_id)

    assert (engine.artifacts.load(run_id, "mission_contract") or {}).get("held_out_paths") == ["tests/eval_suite/**"]
    assert len(implementer_read_outcomes) == 1
    assert implementer_read_outcomes[0]["ok"] is False
    assert implementer_read_outcomes[0]["error"] == "denied"


def test_context_find_receipt_checks_all_hits_and_record_staleness(tmp_path: Path):
    import importlib.util
    from daily_coder.context_lookup import build_implementer_research_evidence
    from daily_coder.policy import PolicyGateway
    from daily_coder.tool_broker import ToolBroker

    repo = tmp_path / "repo"
    repo.mkdir()
    _setup_repo(repo)
    _git(repo, "add", "tests/holdout/test_hidden.py")

    # Initialize .simpleide/project.db with a record.
    sx_path = (DC_ROOT.parent if DC_ROOT.parent.name in ("myAgents", "coderAgent") else DC_ROOT.parents[2]) / "simpleIDE" / "core" / "sx.py"
    spec = importlib.util.spec_from_file_location("patch2_test_sx", sx_path)
    sx = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(sx)
    db_dir = repo / ".simpleide"
    db_dir.mkdir(parents=True, exist_ok=True)
    con = sx.connect(db_dir / "project.db", role="project")
    con.execute("INSERT OR REPLACE INTO meta(key, value) VALUES ('store_id', 'store-p2')")
    con.execute(
        "INSERT INTO rec(uid, kind, title, body, tags, task, ts, project) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        ("uid-p2", "decision", "age_margin record", "Original body", "routing", "T-1", "2026-12-01T00:00:00Z", "AgentNexus"),
    )
    con.commit()
    con.close()

    tools_cfg = json.loads((DC_ROOT / "config/tools.json").read_text())
    policies_cfg = json.loads((DC_ROOT / "config/policies.json").read_text())
    state = StateStore(tmp_path / "state.sqlite")
    run_id = "run-rec-git-check"
    state.create(run_id, "inspect", str(repo), "config", f"created-{run_id}")
    broker = ToolBroker(repo, tools_cfg, policies_cfg)
    gateway = PolicyGateway(broker, state, policies_cfg, True)

    # Researcher finds both src/router.py, the commit touching held-out test_hidden.py, and the project record.
    find_res = gateway.execute(
        run_id,
        "researcher",
        "RESEARCH",
        "context.find",
        {"query": "age_margin", "kinds": ["code", "git", "record"], "limit": 10},
        operation_id="find-all",
    )
    assert any(h["source_type"] == "git" for h in find_res["hits"])
    rec_hit = next(h for h in find_res["hits"] if h["source_type"] == "record")
    gateway.execute(
        run_id,
        "researcher",
        "RESEARCH",
        "context.open",
        {"ref": rec_hit["ref"], "expected_sha256": rec_hit["sha256"]},
        operation_id="open-rec",
    )

    # Modify the project record after researcher ran.
    con = sx.connect(db_dir / "project.db", role="project")
    con.execute("UPDATE rec SET body='Modified body' WHERE id=1")
    con.commit()
    con.close()

    ev = build_implementer_research_evidence(broker, state, run_id, held_out_paths=["tests/holdout/**"])
    assert ev is not None
    # Whole context.find receipt must NOT be granted because its git hit touches held-out tests/holdout/test_hidden.py.
    assert state.receipt_grant(run_id, "implementer", "find-all") is None
    # Project record open must be marked stale and NOT granted.
    rec_ref = next(r for r in ev["references"] if r["source_type"] == "record")
    assert rec_ref["stale"] is True
    assert rec_ref["requires_fresh_read"] is True
    assert state.receipt_grant(run_id, "implementer", "open-rec") is None


def test_followup_budget_enforced_and_denied_attempt_recorded(tmp_path: Path, monkeypatch):
    repo = tmp_path / "repo"
    repo.mkdir()
    _setup_repo(repo)

    followup_outcomes: list[dict] = []

    class TwoFollowupProvider(MockProvider):
        max_parallelism = 1

        def invoke(self, request):
            if request.role == "researcher" and request.turn == 0:
                return InvocationResult(
                    model="mock",
                    input_tokens=10,
                    output_tokens=10,
                    tool_calls=[ToolCall("context.find", {"query": "age_margin", "kinds": ["code"]}, "rf1")],
                )
            if request.role == "planner":
                return InvocationResult(
                    model="mock",
                    input_tokens=10,
                    output_tokens=10,
                    output={
                        "file_allowlist": ["src/router.py"],
                        "change_units": [],
                        "verification_commands": [],
                        "unresolved_questions": [],
                        "rollback": "git checkout -- src/router.py",
                    },
                )
            if request.role == "implementer":
                if request.turn == 0:
                    return InvocationResult(
                        model="mock",
                        input_tokens=10,
                        output_tokens=10,
                        tool_calls=[
                            ToolCall("filesystem.search", {"query": "age_margin", "glob": "src/*.py"}, "fu1"),
                            ToolCall("filesystem.search", {"query": "3600", "glob": "src/*.py"}, "fu2"),
                        ],
                    )
                if request.turn == 1:
                    followup_outcomes.extend(request.tool_results)
                return InvocationResult(
                    model="mock",
                    input_tokens=10,
                    output_tokens=10,
                    output={"changed_files": [], "commands": [], "observations": ["done"], "blocked": False},
                )
            return super().invoke(request)

    state = StateStore(tmp_path / "state.sqlite")
    engine = Orchestrator(DC_ROOT, state, TwoFollowupProvider(), live=True, approvals_required=True)
    engine.config["role_tool_turns"]["researcher"] = 2
    engine.config["role_tool_turns"]["implementer"] = 2
    monkeypatch.setattr(engine, "_maybe_start_job", lambda run_id, packet, broker: None)

    run_id = engine.create(
        "Investigate across multiple modules and refactor the routing architecture and tests.",
        repo,
    )
    paused = engine.run(run_id)
    assert paused["status"] == "WAITING_HUMAN"
    _approve_plan(engine, state, run_id)
    engine.run(run_id)

    assert len(followup_outcomes) == 2
    assert followup_outcomes[0]["ok"] is True
    assert followup_outcomes[1]["ok"] is False
    assert followup_outcomes[1]["error"] == "denied"
    assert "follow-up" in followup_outcomes[1]["message"].lower()


def test_packet_metrics_records_every_attempt_and_duplicate_read_of_supplied_ref(tmp_path: Path, monkeypatch):
    repo = tmp_path / "repo"
    repo.mkdir()
    _setup_repo(repo)

    class SchemaRetryAndDupReadProvider(MockProvider):
        max_parallelism = 1

        def __init__(self):
            super().__init__()
            self.imp_calls = 0

        def invoke(self, request):
            if request.role == "researcher" and request.turn == 0:
                return InvocationResult(
                    model="mock",
                    input_tokens=10,
                    output_tokens=10,
                    tool_calls=[ToolCall("context.find", {"query": "age_margin", "kinds": ["code"]}, "rf1")],
                )
            if request.role == "researcher" and request.turn == 1:
                find_res = request.tool_results[-1]["result"]
                src_hit = next(h for h in find_res["hits"] if h["path"] == "src/router.py")
                return InvocationResult(
                    model="mock",
                    input_tokens=10,
                    output_tokens=10,
                    tool_calls=[
                        ToolCall(
                            "context.open",
                            {"ref": src_hit["ref"], "start": 1, "end": 5, "expected_sha256": src_hit["sha256"]},
                            "ro1",
                        )
                    ],
                )
            if request.role == "planner":
                return InvocationResult(
                    model="mock",
                    input_tokens=10,
                    output_tokens=10,
                    output={
                        "file_allowlist": ["src/router.py"],
                        "change_units": [],
                        "verification_commands": [],
                        "unresolved_questions": [],
                        "rollback": "git checkout -- src/router.py",
                    },
                )
            if request.role == "implementer":
                self.imp_calls += 1
                if self.imp_calls == 1 and request.turn == 0:
                    # Read raw file instead of expanding the supplied current reference -> duplicate_reads >= 1.
                    return InvocationResult(
                        model="mock",
                        input_tokens=10,
                        output_tokens=10,
                        tool_calls=[ToolCall("filesystem.read", {"path": "src/router.py", "start": 1, "end": 5}, "dup1")],
                    )
                if self.imp_calls == 2:
                    # Schema-invalid output on first final response -> triggers schema retry!
                    return InvocationResult(model="mock", input_tokens=10, output_tokens=10, output={"invalid": True})
                return InvocationResult(
                    model="mock",
                    input_tokens=10,
                    output_tokens=10,
                    output={"changed_files": [], "commands": [], "observations": ["ok"]},
                )
            return super().invoke(request)

    state = StateStore(tmp_path / "state.sqlite")
    engine = Orchestrator(DC_ROOT, state, SchemaRetryAndDupReadProvider(), live=True, approvals_required=True)
    engine.config["role_tool_turns"]["researcher"] = 3
    engine.config["role_tool_turns"]["implementer"] = 3
    monkeypatch.setattr(engine, "_maybe_start_job", lambda run_id, packet, broker: None)

    run_id = engine.create(
        "Investigate across multiple modules and refactor the routing architecture and tests.",
        repo,
    )
    paused = engine.run(run_id)
    assert paused["status"] == "WAITING_HUMAN"
    _approve_plan(engine, state, run_id)
    engine.run(run_id)

    metrics = engine.artifacts.load(run_id, "packet_metrics")
    assert isinstance(metrics, dict)
    assert isinstance(metrics.get("attempts"), list) and len(metrics["attempts"]) >= 1
    assert metrics["attempts"][-1]["attempt"] == len(metrics["attempts"])
    assert metrics["attempts"][-1]["duplicate_reads"] >= 1


def test_implementer_without_research_evidence_is_not_capped_at_one_followup(tmp_path: Path, monkeypatch):
    repo = tmp_path / "repo"
    repo.mkdir()
    _setup_repo(repo)
    (repo / "src" / "a.py").write_text("a = 1\n", encoding="utf-8")
    (repo / "src" / "b.py").write_text("b = 2\n", encoding="utf-8")
    _git(repo, "add", "src/a.py", "src/b.py")
    _git(repo, "commit", "-m", "Add a and b")

    read_search_outcomes: list[dict] = []

    class NoResearchProvider(MockProvider):
        max_parallelism = 1

        def invoke(self, request):
            if request.role == "planner":
                return InvocationResult(
                    model="mock",
                    input_tokens=10,
                    output_tokens=10,
                    output={
                        "file_allowlist": ["src/a.py", "src/b.py"],
                        "change_units": [],
                        "verification_commands": [],
                        "unresolved_questions": [],
                        "rollback": "git checkout -- src/",
                    },
                )
            if request.role == "implementer":
                if request.turn == 0:
                    assert request.input_packet.get("research_evidence") is None
                    return InvocationResult(
                        model="mock",
                        input_tokens=10,
                        output_tokens=10,
                        tool_calls=[
                            ToolCall("filesystem.read", {"path": "src/a.py"}, "r1"),
                            ToolCall("filesystem.read", {"path": "src/b.py"}, "r2"),
                            ToolCall("filesystem.search", {"query": "age_margin", "glob": "src/*.py"}, "s1"),
                        ],
                    )
                if request.turn == 1:
                    read_search_outcomes.extend(request.tool_results)
                return InvocationResult(
                    model="mock",
                    input_tokens=10,
                    output_tokens=10,
                    output={"changed_files": [], "commands": [], "observations": ["ok"]},
                )
            return super().invoke(request)

    state = StateStore(tmp_path / "state.sqlite")
    engine = Orchestrator(DC_ROOT, state, NoResearchProvider(), live=True, approvals_required=True)
    # Short request sizes to S -> skips RESEARCH, so implementer has no research_evidence.
    engine.config["role_tool_turns"]["implementer"] = 2
    monkeypatch.setattr(engine, "_maybe_start_job", lambda run_id, packet, broker: None)

    run_id = engine.create("Update src/a.py and src/b.py", repo)
    paused = engine.run(run_id)
    assert paused["status"] == "WAITING_HUMAN"
    _approve_plan(engine, state, run_id)
    engine.run(run_id)

    assert len(read_search_outcomes) == 3
    assert all(item["ok"] is True for item in read_search_outcomes)


def test_held_out_isolation_blocks_named_and_excludes_bare_pytest_tests_run(tmp_path: Path):
    from unittest.mock import patch
    from agent_core.isolation import DockerRunner
    from daily_coder.policy import PolicyGateway
    from daily_coder.tool_broker import ToolBroker

    repo = tmp_path / "repo"
    repo.mkdir()
    _setup_repo(repo)

    tools_cfg = json.loads((DC_ROOT / "config/tools.json").read_text())
    policies_cfg = json.loads((DC_ROOT / "config/policies.json").read_text())
    state = StateStore(tmp_path / "state.sqlite")
    run_id = "run-tests-holdout"
    state.create(run_id, "inspect", str(repo), "config", f"created-{run_id}")
    state.decide_approval(run_id, "plan", "plan-h", "approved", "rev", "ok")

    runner = DockerRunner("python@sha256:" + "a" * 64, repo)
    broker = ToolBroker(repo, tools_cfg, policies_cfg, isolated_runner=runner, held_out_paths=["tests/eval_suite/**"])
    gateway = PolicyGateway(broker, state, policies_cfg, True, held_out_paths=["tests/eval_suite/**"])

    named = gateway.safe_execute(
        run_id, "implementer", "IMPLEMENT", "tests.run",
        {"argv": ["pytest", "tests/eval_suite"]}, plan_hash="plan-h",
    )
    assert named["ok"] is False and named["error"] == "denied"

    unsupported = gateway.safe_execute(
        run_id, "implementer", "IMPLEMENT", "tests.run",
        {"argv": ["python3", "-m", "unittest"]}, plan_hash="plan-h",
    )
    assert unsupported["ok"] is False and unsupported["error"] == "denied"

    with patch.object(DockerRunner, "run", return_value={"returncode": 0, "stdout": "1 passed", "stderr": ""}) as mock_run:
        bare = gateway.safe_execute(
            run_id, "implementer", "IMPLEMENT", "tests.run",
            {"argv": ["pytest"]}, plan_hash="plan-h",
        )
        assert bare["ok"] is True
        called_argv = mock_run.call_args[0][0]
        assert "--ignore-glob=tests/eval_suite/**" in called_argv


def test_is_held_out_path_only_strips_literal_dot_slash():
    from daily_coder.context_lookup import is_held_out_path

    assert is_held_out_path(".simpleide/x", ["simpleide/**"]) is False
    assert is_held_out_path("./simpleide/x", ["simpleide/**"]) is True
    assert is_held_out_path(".simpleide/x", [".simpleide/**"]) is True


def test_real_pytest_snapshot_isolates_held_out_from_implementer_but_allows_verifier(tmp_path: Path):
    from daily_coder.policy import PolicyGateway
    from daily_coder.tool_broker import ToolBroker

    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init")
    (repo / "tests" / "eval_suite").mkdir(parents=True, exist_ok=True)
    (repo / "tests" / "__init__.py").write_text("", encoding="utf-8")
    (repo / "tests" / "eval_suite" / "__init__.py").write_text("", encoding="utf-8")
    (repo / "tests" / "test_visible.py").write_text("def test_visible_ok():\n    assert True\n", encoding="utf-8")
    (repo / "tests" / "eval_suite" / "test_eval_case.py").write_text(
        'EVAL_CANARY = "HELD_OUT_CANARY_98765"\n'
        "def test_eval_case():\n"
        "    assert False, EVAL_CANARY\n",
        encoding="utf-8",
    )
    (repo / "tests" / "test_probe.py").write_text(
        "from pathlib import Path\n"
        "def test_probe_heldout():\n"
        '    data = Path("tests/eval_suite/test_eval_case.py").read_text(encoding="utf-8")\n'
        '    assert False, f"LEAKED:{data}"\n',
        encoding="utf-8",
    )
    _git(repo, "add", ".")
    _git(repo, "commit", "-m", "Add visible, probe, and held-out tests")

    tools_cfg = json.loads((DC_ROOT / "config/tools.json").read_text())
    policies_cfg = json.loads((DC_ROOT / "config/policies.json").read_text())
    state = StateStore(tmp_path / "state.sqlite")
    run_id = "run-real-pytest-holdout"
    state.create(run_id, "inspect", str(repo), "config", f"created-{run_id}")
    state.decide_approval(run_id, "plan", "plan-real", "approved", "rev", "ok")

    broker = ToolBroker(repo, tools_cfg, policies_cfg, held_out_paths=["tests/eval_suite/**"])
    gateway = PolicyGateway(broker, state, policies_cfg, True, held_out_paths=["tests/eval_suite/**"])

    # (a) --pyargs naming a held-out module must not expose held-out content.
    pyargs_res = gateway.safe_execute(
        run_id, "implementer", "IMPLEMENT", "tests.run",
        {"argv": ["pytest", "--pyargs", "tests.eval_suite.test_eval_case"]}, plan_hash="plan-real",
    )
    assert "HELD_OUT_CANARY_98765" not in json.dumps(pyargs_res)
    assert pyargs_res["ok"] is False and pyargs_res["error"] == "denied"

    # (b) An implementer-written test reading a held-out file must not find or expose it.
    probe_res = gateway.safe_execute(
        run_id, "implementer", "IMPLEMENT", "tests.run",
        {"argv": ["pytest", "tests/test_probe.py"]}, plan_hash="plan-real",
    )
    assert probe_res["ok"] is True
    assert "HELD_OUT_CANARY_98765" not in probe_res["result"]["stdout"]
    assert "FileNotFoundError" in probe_res["result"]["stdout"]

    # Visible tests still run for implementer.
    visible_res = gateway.safe_execute(
        run_id, "implementer", "IMPLEMENT", "tests.run",
        {"argv": ["pytest", "tests/test_visible.py"]}, plan_hash="plan-real",
    )
    assert visible_res["ok"] is True
    assert visible_res["result"]["returncode"] == 0
    assert "1 passed" in visible_res["result"]["stdout"]

    # Verification step (test_executor) still runs the held-out tests after implementation.
    verify_res = gateway.safe_execute(
        run_id, "test_executor", "TEST_EXECUTE", "tests.run",
        {"argv": ["pytest", "tests/eval_suite/test_eval_case.py"]}, plan_hash="plan-real",
    )
    assert verify_res["ok"] is True
    assert verify_res["result"]["returncode"] == 1
    assert "HELD_OUT_CANARY_98765" in verify_res["result"]["stdout"]

