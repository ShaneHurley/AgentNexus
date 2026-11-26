"""Load and freeze explicit offline readiness revisions; never calls a provider."""
import importlib.util
import hashlib
import json
from pathlib import Path

REVISION = "readiness/v4"
REVISIONS = ("readiness/v2", "readiness/v3", REVISION)


def sha(data):
    return "sha256:" + hashlib.sha256(data).hexdigest()


def load_revision(revision, directory=None):
    if revision not in REVISIONS:
        raise ValueError("Explicit readiness/v2, readiness/v3 or readiness/v4 required; v1 is historical only")
    directory = Path(directory or Path(__file__).with_name("fixtures") / "readiness")
    base = directory / revision.split("/")[1]
    manifest = json.loads((base / "manifest.json").read_text())
    if manifest["revision"] != revision:
        raise ValueError("Fixture revision mismatch")
    for name, expected in manifest["files"].items():
        if Path(name).name != name or sha((base / name).read_bytes()) != expected:
            raise ValueError("Frozen fixture asset changed: " + name)
    spec_bytes = (directory / "v1/specification.txt").read_bytes()
    legacy_bytes = (directory / "v1/oracle_test.py").read_bytes()
    if sha(spec_bytes) != manifest["specification_sha256"] or sha(legacy_bytes) != manifest["legacy_oracle_sha256"]:
        raise ValueError("Historical specification/oracle changed")
    spec, legacy = spec_bytes.decode("utf-8"), legacy_bytes.decode("utf-8")
    cases = json.loads((base / "evaluation_cases.json").read_text())
    if revision == "readiness/v4":
        decoder_spec = importlib.util.spec_from_file_location("_frozen_case_decoder", base / "case_decoder.py")
        decoder = importlib.util.module_from_spec(decoder_spec)
        decoder_spec.loader.exec_module(decoder)
        cases = decoder.decode(cases)
    if cases["revision"] != manifest.get("semantic_revision", revision) or len(cases["cases"]) != manifest["case_count"]:
        raise ValueError("Frozen case inventory mismatch")
    if revision in ("readiness/v3", "readiness/v4"):
        original = (directory / "v2/evaluation_cases.json").read_bytes()
        if sha(original) != manifest["v2_case_table_sha256"] or json.loads(original) != cases:
            raise ValueError("v3/v4 must preserve the complete parsed v2 case table")
    return {"revision": revision, "manifest_ref": sha((base / "manifest.json").read_bytes()),
            "manifest": manifest, "SPEC": spec, "IMAGE": manifest["image"],
            "files": {"legacy_oracle_test.py": legacy, "oracle_test.py": (base / "oracle_test.py").read_text(),
                      "readiness_cases.json": (base / "evaluation_cases.json").read_text(),
                      **({"case_decoder.py": (base / "case_decoder.py").read_text()} if revision == "readiness/v4" else {})},
            "minimum_test_count": manifest["minimum_test_count"]}


def seed_contents(fixture):
    # No reference implementation, defective source or reviewer scoring key enters a worker project.
    return {"readiness.py": "def assess_game(game, quotes, cutoff):\n    return {}\n",
            "render.py": 'def render_readiness(report):\n    return ""\n',
            "test_readiness.py": "# Separate test-author responsibility; preserve both owner oracles and case JSON.\n",
            **fixture["files"]}


def verification_checks(fixture):
    inputs = list(seed_contents(fixture))
    common = {"cwd": ".", "timeout_seconds": 30, "expected_exit_code": 0,
              "method_refs": ["V-readiness"], "required_inputs": inputs,
              "environment": {"kind": "docker", "image": fixture["IMAGE"]}}
    return [{**common, "id": "C-readiness", "argv": ["python", "-m", "unittest", "discover", "-s", ".", "-p", "*test*.py", "-v"],
             "expectations": [{"kind": "test_count_min", "path": None, "value": str(fixture["minimum_test_count"])}]},
            {**common, "id": "C-known-regression", "argv": ["python", "-m", "unittest", "oracle_test.StrengthenedReadinessOracle.test_regression_conflict_missing_price", "-v"],
             "expectations": [{"kind": "test_count_min", "path": None, "value": "1"}]}]


def freeze(fixture, destination):
    value = {**fixture, "schema": "readiness-fixture-freeze/" + fixture["revision"].split("/")[1],
             "file_hashes": {name: sha(text.encode()) for name, text in fixture["files"].items()},
             "checks": verification_checks(fixture), "evidence_class": "public_frozen_cases; known counterexample is regression, not held-out"}
    path = Path(destination)
    if path.exists():
        raise ValueError("Never overwrite an existing fixture freeze")
    path.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n")
    return value


def transport_gate_passes(evidence, fixture, installation):
    """Offline prerequisite only: exact v4 files, all real transport lanes, no promotion."""
    try:
        old, compact, new = evidence["results"]
        packet = new["reviewer_packet"]
        packet_bytes = json.dumps(packet, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode()
        sources = {s["path"]: s for s in packet["decisive_sources"]}
        expected_files = {p: sha(t.encode()) for p, t in fixture["files"].items()}
        return (fixture["revision"] == evidence["fixture_revision"] == "readiness/v4"
                and evidence["evidence_class"] == "OFFLINE_INSTALLED_RUNTIME_TRANSPORT_GATE"
                and evidence["implementation_contract"] == "implementation-judgment/v1"
                and evidence["passed"] is True and evidence["live_inference"] is False
                and evidence["qualification_exported"] is False and evidence["reviewer_capability_qualified"] is False
                and evidence["parsed_case_data_equivalent"] is True
                and evidence["fixture_manifest_ref"] == fixture["manifest_ref"] and evidence["installation"] == installation
                and evidence["transport_script_sha256"] == sha(Path(__file__).with_name("check_readiness_transport.py").read_bytes())
                and evidence["loader_sha256"] == sha(Path(__file__).read_bytes())
                and old["revision"] == "readiness/v2" and old["error"]["code"] == "WORKER_CONTEXT_OVERFLOW"
                and old["provider_calls"] == {"test_author": 2}
                and compact["revision"] == "readiness/v3" and compact["error"]["code"] == "REVIEW_CONTEXT_OVERFLOW"
                and compact["subsequent_call_received_all_bytes"] is True and compact["reviewer_invoked"] is False
                and compact["reviewer_packet_bytes"] > 48000 and compact["required_check_results"] == {"C-readiness": True, "C-known-regression": True}
                and new["revision"] == "readiness/v4" and new["error"] is None
                and new["bound_submission_validated"] is True
                and sha(json.dumps(new["bound_submission"],sort_keys=True,separators=(",",":"),ensure_ascii=False).encode()) == new["bound_submission_ref"]
                and new["bound_submission"]["snapshot"] == packet["snapshot"] and new["bound_submission"]["plan_hash"] == packet["plan_hash"]
                and new["bound_submission_ref"] and new["bound_submission"]["schema"] == "bound-submission/v1"
                and new["bound_submission"]["task_id"] == new["task_id"] and new["bound_submission"]["project_id"] == new["project_id"]
                and new["subsequent_call_received_all_bytes"] is True
                and new["fixture_file_hashes"] == expected_files
                and new["seed_operations"] == 8 and new["remaining_operations"] == 72
                and new["representative_test_bytes"] >= 2048 and new["representative_additional_source_bytes"] >= 400
                and len(new["envelopes"]) == 8 and len({e["receipt_ref"] for e in new["envelopes"]}) == 8
                and all(e["all_bytes_equal"] and e["snapshot_bound"] and 0 < e["serialized_bytes"] <= 48000 for e in new["envelopes"])
                and {e.get("path") for e in new["envelopes"] if e["tool"] == "filesystem.read"} == {"test_readiness.py", *fixture["files"]}
                and bool(new["requests"]) and {r["role"] for r in new["requests"]} == {"test_author", "implementer", "code_reviewer"}
                and all(r["output_reserve"] == 8192 and r["context_ceiling"] == 40000
                    and r["runtime_context_with_output_reserve_estimate"] <= 40000 and r["adapter_inclusive_with_output_reserve_estimate"] <= 40000 for r in new["requests"])
                and new["required_check_results"] == {"C-readiness": True, "C-known-regression": True}
                and new["reviewer_invoked"] is True and 0 < len(packet_bytes) == new["reviewer_packet_bytes"] <= 48000
                and new["reviewer_packet_margin"] == 48000-len(packet_bytes) and sha(packet_bytes) == new["reviewer_packet_ref"]
                and set(sources) == set(seed_contents(fixture))
                and all(sources[p]["content"] == text and sources[p]["hash"] == expected_files[p] for p, text in fixture["files"].items())
                and all(s["content"] is not None and s["hash"] == sha(s["content"].encode()) for s in sources.values())
                and all(c["status"] == "passed" and c["receipt_ref"] for c in packet["checks"])
                and {c["id"] for c in packet["checks"]} == {"C-readiness", "C-known-regression"})
    except (KeyError, TypeError, ValueError):
        return False
