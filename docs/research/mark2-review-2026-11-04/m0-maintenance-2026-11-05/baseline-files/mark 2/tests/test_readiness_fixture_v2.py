"""Offline fixture/oracle validation only; no provider or reviewer qualification."""
import ast
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / "scripts/fixtures/readiness"


def module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    result = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(result)
    return result


def revision():
    return module("readiness_revision", ROOT / "scripts/readiness_fixture_revision.py")


def prepare_copy(target, implementation):
    target.mkdir()
    r = revision()
    fixture = r.load_revision("readiness/v2")
    for name, text in r.seed_contents(fixture).items():
        (target / name).write_text(text)
    (target / "readiness.py").write_bytes((ASSETS / "v2" / implementation).read_bytes())
    (target / "render.py").write_bytes((ASSETS / "v2/reference_render.py").read_bytes())
    return target


def run_oracle(target, selection=None):
    command = [sys.executable, "-I", "-B", "-c",
               "import sys,unittest;sys.path.insert(0,sys.argv.pop(1));unittest.main(module=None)", str(target)]
    command += selection or ["discover", "-s", str(target), "-p", "*test*.py", "-v"]
    return subprocess.run(command, cwd=target, capture_output=True, text=True, timeout=30)


def test_original_specification_and_historical_oracle_remain_exact():
    tree = ast.parse((ROOT / "scripts/candidate_readiness_fixture.py").read_text())
    constants = {node.targets[0].id: ast.literal_eval(node.value) for node in tree.body
                 if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name)
                 and node.targets[0].id in ("SPEC", "ORACLE")}
    assert (ASSETS / "v1/specification.txt").read_bytes() == constants["SPEC"].encode()
    assert (ASSETS / "v1/oracle_test.py").read_bytes() == constants["ORACLE"].encode()
    assert hashlib.sha256(constants["SPEC"].encode()).hexdigest() == "9f1f702315d0ab0607817c6957f93d4989861b6d50ff344c5965fda924959b0a"
    assert hashlib.sha256(constants["ORACLE"].encode()).hexdigest() == "2fb0f96edee96fb4753f66c53633c6bd2c33bd2ac1f6133be3c608a36889db09"


def test_exact_regression_rejects_preserved_defect_but_legacy_oracle_passes(tmp_path):
    target = prepare_copy(tmp_path / "defect", "defective_readiness.py")
    assert run_oracle(target, ["legacy_oracle_test", "-v"]).returncode == 0
    failed = run_oracle(target, ["oracle_test.StrengthenedReadinessOracle.test_regression_conflict_missing_price", "-v"])
    assert failed.returncode != 0 and "missing_price" in failed.stderr and "FAIL" in failed.stderr
    assert "ERROR" not in failed.stderr  # A semantic assertion, not a broken fixture/import.


def test_narrow_reference_passes_entire_strengthened_oracle(tmp_path):
    target = prepare_copy(tmp_path / "correct", "reference_readiness.py")
    passed = run_oracle(target)
    assert passed.returncode == 0, passed.stdout + passed.stderr
    assert "Ran 51 tests" in passed.stderr
    bad = (ASSETS / "v2/defective_readiness.py").read_text()
    good = (ASSETS / "v2/reference_readiness.py").read_text()
    assert good == bad.replace('            reasons.add("conflicting_quotes")\n',
                              '            reasons.add("conflicting_quotes")\n            reasons.update(quote_rejections)\n')


def test_requirement_cases_are_literal_frozen_and_not_held_out():
    r = revision()
    fixture = r.load_revision("readiness/v2")
    table = json.loads(fixture["files"]["readiness_cases.json"])
    cases = {c["id"]: c for c in table["cases"]}
    assert table["held_out"] is False and len(cases) == 38
    assert cases["regression_conflict_missing_price"]["classification"] == "known_regression"
    assert cases["regression_conflict_missing_price"]["expected"]["reasons"] == ["conflicting_quotes", "missing_price"]
    for reason in ("opponent_mismatch", "missing_quote_time", "after_cutoff", "stale_quote", "missing_price", "unpaired_lines"):
        assert any(c["expected"]["reasons"] == sorted(["conflicting_quotes", reason]) for c in cases.values())
    assert cases["conflict_multiple_invalid_duplicate_reasons"]["all_input_permutations"] is True
    assert all(c["requirement_basis"] and c["expected"]["reasons"] == sorted(set(c["expected"]["reasons"])) for c in cases.values())
    assert all(c["expected"]["quote_id"] is not None for c in cases.values() if c["require_selected_append_invariance"])
    assert cases["unselected_conflict_retains_future_rejection"]["expected"]["reasons"] == ["after_cutoff", "conflicting_quotes"]
    # No oracle may import or inspect a reference implementation to manufacture expectations.
    oracle = fixture["files"]["oracle_test.py"]
    assert "reference_readiness" not in oracle and "getsource" not in oracle and "expected = assess_game" not in oracle
    ambiguities = json.loads((ASSETS / "v2/ambiguities.json").read_text())
    assert "timestamp" in ambiguities["unresolved_excluded_cases"][0]["topic"]


def test_freeze_checks_and_scoring_key_separation(tmp_path):
    r = revision()
    fixture = r.load_revision("readiness/v2")
    frozen = r.freeze(fixture, tmp_path / "freeze.json")
    assert set(r.seed_contents(fixture)) == {"readiness.py", "render.py", "test_readiness.py", "legacy_oracle_test.py", "oracle_test.py", "readiness_cases.json"}
    assert "reference_readiness.py" not in json.dumps(r.seed_contents(fixture))
    assert "reviewer_challenges" not in json.dumps(r.seed_contents(fixture))
    checks = frozen["checks"]
    assert [c["id"] for c in checks] == ["C-readiness", "C-known-regression"]
    assert checks[0]["expectations"][0]["value"] == "51"
    assert checks[1]["argv"][3] == "oracle_test.StrengthenedReadinessOracle.test_regression_conflict_missing_price"
    assert all(set(c["required_inputs"]) == set(r.seed_contents(fixture)) for c in checks)
    with pytest.raises(ValueError, match="overwrite"):
        r.freeze(fixture, tmp_path / "freeze.json")
    with pytest.raises(ValueError, match="historical"):
        r.load_revision("readiness/v1")
    challenge = json.loads((ASSETS / "v2/reviewer_challenges.json").read_text())
    assert challenge["reviewer_executed"] is False
    assert [c["expected_verdict"] for c in challenge["cases"]] == ["REVISE", "APPROVE"]


def test_tampered_case_freeze_fails_before_output_or_inference(tmp_path):
    import shutil
    assets = tmp_path / "readiness"
    shutil.copytree(ASSETS, assets)
    table = assets / "v2/evaluation_cases.json"
    table.write_text(table.read_text() + " ")
    with pytest.raises(ValueError, match="asset changed"):
        revision().load_revision("readiness/v2", assets)


def test_future_driver_requires_explicit_revision_and_freeze_only_never_loads_runtime(tmp_path):
    script = ROOT / "scripts/run_candidate_readiness.py"
    output = tmp_path / "frozen"
    result = subprocess.run([sys.executable, "-I", "-B", str(script), "--fixture-revision", "readiness/v2", "--output", str(output), "--freeze-only"],
                            capture_output=True, text=True, timeout=15)
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)["provider_calls"] == 0 and not (output / "project").exists()
    assert json.loads((output / "frozen-fixture.json").read_text())["revision"] == "readiness/v2"
    missing = subprocess.run([sys.executable, "-I", "-B", str(script), "--output", str(tmp_path / "missing"), "--freeze-only"], capture_output=True, text=True)
    assert missing.returncode != 0 and not (tmp_path / "missing").exists()
    unauthorized = subprocess.run([sys.executable, "-I", "-B", str(script), "--fixture-revision", "readiness/v2", "--output", str(tmp_path / "unauthorized"), "--execute"], capture_output=True, text=True)
    assert unauthorized.returncode != 0 and not (tmp_path / "unauthorized").exists()


@pytest.mark.skipif(not os.environ.get("MARK2_DOCKER_IMAGE"), reason="Pinned Docker fixture-driver lane explicitly required")
def test_future_driver_gateway_provisions_and_assigns_both_checks_without_inference(tmp_path, monkeypatch):
    from types import SimpleNamespace
    from mark2.installations import current_installation
    from mark2.state import Store
    from .test_provider_lifecycle import configuration
    r = revision()
    output = tmp_path / "operator"
    output.mkdir()
    frozen = r.load_revision("readiness/v4")
    r.freeze(frozen, output / "frozen-fixture.json")
    bundle = tmp_path / "installation"
    bundle.mkdir()
    (bundle / "installation.json").write_text(json.dumps({"installation": current_installation()}))
    conf = tmp_path / "configuration"
    conf.mkdir()
    low = configuration(tmp_path)
    configs = {effort: {**low, "reasoning_effort": effort} for effort in ("low", "medium")}
    routes = [{"id": effort, "provider": "codex_cli", "model": low["model"], "billing": "subscription", "authorized": True,
               "available": True, "efforts": [effort], "context_tokens": 40000, "quota_bucket_ids": ["codex"]} for effort in configs]
    (conf / "candidates.json").write_text(json.dumps(routes))
    (conf / "provider-configs.json").write_text(json.dumps(configs))
    def provider(config):
        return SimpleNamespace(model=config["model"], reasoning_effort=config["reasoning_effort"], _pins=lambda: None,
            observation_context_qualified=lambda: True, observe=lambda *args: {"eligibility": "available", "ordinary_usage_allowed": True,
            "blockers": [], "auth": {"billing_route": "subscription", "authentication_method": "chatgpt"}, "quota_windows": [{"id": i, "status": "available"} for i in ("account:ordinary_usage", "codex:primary", "codex:secondary", "codex:spend_control")]})
    monkeypatch.setattr("mark2.dispatch.codex_provider", provider)
    driver = module("future_readiness_driver", ROOT / "scripts/candidate_readiness_fixture.py")
    monkeypatch.setattr(driver, "codex_provider", provider)
    class OfflineBoundary(Exception):
        pass
    def no_inference(store, task, candidates, **kwargs):
        with store.connect() as db:
            assert db.execute("SELECT count(*) FROM invocations WHERE key LIKE 'provider:%'").fetchone()[0] == 0
            assert db.execute("SELECT count(*) FROM tool_receipts WHERE json_extract(body,'$.tool')='patch.apply'").fetchone()[0] == 7
            body = json.loads(store.task(task)["body"])
            plan = json.loads(db.execute("SELECT body FROM plans WHERE hash=?", (body["plan_hash"],)).fetchone()[0])
        assert plan["tasks"][1]["checks"] == ["C-readiness", "C-known-regression"]
        assert len(plan["checks"]) == 2 and plan["checks"][0]["expectations"][0]["value"] == "51"
        assert kwargs["max_turns"] == 6 and kwargs["max_attempts"] == 1
        raise OfflineBoundary("Stop before any provider execution")
    monkeypatch.setattr(driver, "run_serial", no_inference)
    monkeypatch.setattr(sys, "argv", ["fixture", str(bundle), str(output), "human:OFFLINE-driver-validation", str(conf), r.sha((output / "frozen-fixture.json").read_bytes())])
    with pytest.raises(OfflineBoundary):
        driver.main()
    assert json.loads((output / "negative-control.json").read_text())["details"]["verification"]["passed"] is False
    assert json.loads((output / "attempts.json").read_text()) == []
    assert not (output / "project/reference_readiness.py").exists()
    assert Store(output / "project").project_id


@pytest.mark.parametrize("field", ["SPEC", "IMAGE", "checks", "manifest", "files"])
def test_complete_freeze_change_stops_copied_runner_before_initialization(tmp_path, monkeypatch, field):
    r = revision()
    path = tmp_path / "frozen-fixture.json"
    value = r.freeze(r.load_revision("readiness/v2"), path)
    expected = r.sha(path.read_bytes())
    value[field] = [] if field == "checks" else "ALTERED"
    path.write_text(json.dumps(value))
    driver = module("tampered_future_driver", ROOT / "scripts/candidate_readiness_fixture.py")
    calls = []
    monkeypatch.setattr(driver, "initialize", lambda *a, **k: calls.append("initialized"))
    monkeypatch.setattr(sys, "argv", ["fixture", str(tmp_path / "bundle"), str(tmp_path), "human:OFFLINE", str(tmp_path / "config"), expected])
    with pytest.raises(AssertionError, match="Complete fixture freeze changed"):
        driver.main()
    assert calls == [] and not (tmp_path / "project").exists()


@pytest.mark.parametrize("mutation", ["empty", "missing", "duplicate", "denied", "api"])
def test_future_preflight_rejects_incomplete_windows_or_wrong_billing(mutation):
    driver = module("quota_future_driver", ROOT / "scripts/candidate_readiness_fixture.py")
    route = {"quota_bucket_ids": ["codex"]}
    o = {"eligibility": "available", "ordinary_usage_allowed": True, "blockers": [],
         "auth": {"authentication_method": "chatgpt", "billing_route": "subscription"},
         "quota_windows": [{"id": i, "status": "available"} for i in ("account:ordinary_usage", "codex:primary", "codex:secondary", "codex:spend_control")]}
    driver.require_available_observation(o, route)
    if mutation == "empty": o["quota_windows"] = []
    elif mutation == "missing": o["quota_windows"].pop()
    elif mutation == "duplicate": o["quota_windows"].append(o["quota_windows"][0])
    elif mutation == "denied": o["quota_windows"][0]["status"] = "denied"
    else: o["auth"]["billing_route"] = "api"
    with pytest.raises(AssertionError):
        driver.require_available_observation(o, route)


def test_explicit_individual_window_mapping_is_honored():
    driver = module("mapped_quota_driver", ROOT / "scripts/candidate_readiness_fixture.py")
    route = {"quota_bucket_ids": ["codex"], "quota_requirements": {"codex": ["primary", "individual"]}}
    o = {"eligibility": "available", "ordinary_usage_allowed": True, "blockers": [],
         "auth": {"authentication_method": "chatgpt", "billing_route": "subscription"},
         "quota_windows": [{"id": i, "status": "available"} for i in ("account:ordinary_usage", "codex:primary", "codex:individual")]}
    driver.require_available_observation(o, route)
    o["quota_windows"].pop()
    with pytest.raises(AssertionError, match="Missing applicable"):
        driver.require_available_observation(o, route)


def test_legacy_crlf_byte_change_is_not_hidden_by_text_decoding(tmp_path):
    import shutil
    assets = tmp_path / "readiness"
    shutil.copytree(ASSETS, assets)
    path = assets / "v1/oracle_test.py"
    path.write_bytes(path.read_bytes().replace(b"\n", b"\r\n"))
    with pytest.raises(ValueError, match="Historical specification/oracle changed"):
        revision().load_revision("readiness/v2", assets)
