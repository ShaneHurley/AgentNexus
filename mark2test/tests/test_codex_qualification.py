"""Account-source qualification is pin-exact; these tests do not make live model requests."""
import hashlib
import json
import os
from mark2.acceptance import live_provider_certified
from mark2.providers.account_status import STARTUP, auth_source_context, transport_pin
from mark2.providers.codex_subscription import CodexCLIProvider
from mark2.resources import load, read
from mark2.util import digest
from .test_codex_transport import executable

VERSION = "codex-cli 0.164.0-alpha.11.1"


def _catalog(tmp_path, model="pinned-model"):
    catalog = tmp_path / "catalog.json"
    catalog.write_text(json.dumps({"models": [{"slug": model, "display_name": model, "shell_type": "disabled", "apply_patch_tool_type": None,
                                              "node_repl_disabled": True, "tool_mode": "direct", "experimental_supported_tools": [],
                                              "supports_search_tool": False, "include_skills_usage_instructions": False,
                                              "include_plugin_usage_instructions": False, "include_apps_usage_instructions": False}]}))
    return catalog


def _provider(tmp_path, *, model="pinned-model"):
    path = executable(tmp_path, "pass")
    catalog = _catalog(tmp_path, model)
    return CodexCLIProvider(executable=path, expected_version=VERSION, model=model, reasoning_effort="low",
                            expected_executable_sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
                            catalog_path=catalog, expected_catalog_sha256=hashlib.sha256(catalog.read_bytes()).hexdigest())


def test_qualified_0164_version_is_constructible(tmp_path):
    provider = _provider(tmp_path)
    assert provider.expected_version == VERSION
    assert len(provider.security_config_sha256) == 64


def test_packaged_account_source_case_has_readable_evidence():
    declaration = load("qualifications/provider-account-context.json")
    assert declaration["schema"] == "provider-context-qualification/v1"
    assert declaration["contexts"]
    case = declaration["contexts"][0]
    assert case["status"] == "verified"
    for key in ("transport_hash", "security_config_sha256", "metadata_startup_hash", "source_context", "evidence_asset"):
        assert case[key]
    evidence = json.loads(read(case["evidence_asset"]))
    assert evidence["status"] == "verified"
    assert evidence["proof"]["metadata_authentication_method"] == "chatgpt"
    assert evidence["proof"]["inference_forced_login_method"] == "chatgpt"
    assert evidence["proof"]["credential_contents_inspected"] is False


def test_observation_context_matches_only_the_exact_verified_pins(tmp_path, monkeypatch):
    provider = _provider(tmp_path)
    expected = {"status": "verified", "transport_hash": transport_pin(provider.configuration()),
                "security_config_sha256": provider.security_config_sha256, "metadata_startup_hash": digest(STARTUP),
                "source_context": auth_source_context(os.environ), "evidence_asset": "qualifications/codex-0.164-account-source.json"}
    monkeypatch.setattr("mark2.resources.load", lambda name: {"contexts": [expected]} if name.endswith("provider-account-context.json") else load(name))
    assert provider.observation_context_qualified() is True
    expected["source_context"] = "sha256:" + "0" * 64
    assert provider.observation_context_qualified() is False


def test_unmatched_transport_does_not_inherit_packaged_qualification(tmp_path):
    assert _provider(tmp_path).observation_context_qualified() is False


def test_live_provider_certified_requires_real_docker_worker_inference():
    worker = [{"role": "implementer", "simulated": False, "provider_observation_ref": "sha256:" + "ab" * 32}]
    assert live_provider_certified(status="ACCEPTED", execution_mode="docker", local_unisolated=False, provider_results=worker) is True
    assert live_provider_certified(status="ACCEPTED", execution_mode="local", local_unisolated=True, provider_results=worker) is False
    assert live_provider_certified(status="ACCEPTED", execution_mode="docker", local_unisolated=False, provider_results=[]) is False
    assert live_provider_certified(status="ACCEPTED", execution_mode="docker", local_unisolated=False,
                                   provider_results=[{"role": "implementer", "simulated": False}]) is False
    assert live_provider_certified(status="ACCEPTED", execution_mode="docker", local_unisolated=False,
                                   provider_results=[{"role": "implementer", "simulated": True, "provider_observation_ref": "sha256:" + "cd" * 32}]) is False
    assert live_provider_certified(status="SIMULATED", execution_mode="docker", local_unisolated=False, provider_results=worker) is False
