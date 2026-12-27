"""Explicit disposable candidate evaluation; never manufacture production eligibility."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
from pathlib import Path

from .contracts import validate
from .errors import require
from .resources import resource_hash, validate_runtime
from .util import canonical, digest, now

EVIDENCE_TTL_SECONDS = 604800
_REPORT_CLOCK = lambda: datetime.now(timezone.utc)


def qualify_context(store, configuration, route, *, source):
    """Metadata/settings witness only; exports a reviewable case, never enables inference."""
    import os
    from .dispatch import codex_provider
    from .providers.account_status import STARTUP, auth_source_context, transport_pin
    from .provider_lifecycle import validate_observation, _eligible
    require(isinstance(source, str) and 0 < len(source.strip()) <= 4000, "CANDIDATE_AUTHORITY", "Explicit context qualification authority is required")
    provider = codex_provider(configuration)
    provider._pins()
    diagnostics = provider.diagnostics()
    require(diagnostics.version_matches and diagnostics.chatgpt_login, "AUTH_INTERACTIVE_REQUIRED", "Use the existing supported ChatGPT sign-in; no account changes are performed")
    observation = provider.observe(store.project_id, route)
    validate_observation(store, observation, configuration, route)
    ref = store.artifact(observation)
    with store.transaction() as db:
        store.event(db, "__project__", "candidate_context_observed", observation_ref=ref, source=source.strip(), external_dispatch=False)
    try:
        _eligible(store, observation)
    except Exception as error:
        if hasattr(error, "evidence_refs"): error.evidence_refs.append(ref)
        raise
    # Metadata inherits user config. Its actual sanitized read must confirm the
    # method forced by the inference transport under the same source environment.
    require(provider.security_settings()["forced_login_method"] == "chatgpt" and
            observation["source_context"] == auth_source_context(os.environ), "INFERENCE_CONTEXT_UNQUALIFIED", "Source contexts or authentication methods differ")
    evidence = {"schema": "account-source-equivalence/v1", "status": "verified", "recorded_at": now(), "source": source.strip(),
                "configuration": configuration, "configuration_hash": digest(configuration), "observation": observation, "observation_ref": ref,
                "proof": {"metadata_authentication_method": "chatgpt", "metadata_billing_route": "subscription", "metadata_inherits_user_config": True,
                          "inference_forced_login_method": "chatgpt", "inference_ignores_user_config": True, "same_source_context": True,
                          "credential_contents_inspected": False, "raw_account_payload_retained": False},
                "hashes": {"transport_hash": transport_pin(configuration), "security_config_sha256": provider.security_config_sha256,
                           "metadata_startup_hash": digest(STARTUP), "source_context": auth_source_context(os.environ)},
                "limitations": ["Metadata and pinned transport configuration only; no model entitlement, role qualification or accepted-task claim", "Exact environment and pin only; relocation requires new context evidence"]}
    evidence_ref = store.artifact(evidence)
    with store.transaction() as db:
        store.event(db, "__project__", "provider_context_witness", evidence_ref=evidence_ref, source=source.strip(), external_dispatch=False)
    return {"evidence_ref": evidence_ref, "evidence": evidence, "context_case": {"status": "verified", "expected_version": configuration["expected_version"], **evidence["hashes"]},
            "activation": "Review and package this exact case/evidence separately; this command does not alter an installation or any existing qualification", "provider_dispatch": False}


def initialize(root, *, source):
    from .bootstrap import preview, apply
    from .state import Store
    root = Path(root).absolute()
    require(isinstance(source, str) and 0 < len(source.strip()) <= 4000, "CANDIDATE_AUTHORITY", "Explicit human fixture authority is required")
    require(not root.is_symlink() and (not root.exists() or root.is_dir() and not any(root.iterdir())),
            "CANDIDATE_PROJECT", "Use a new empty disposable fixture directory, never a production project")
    root.mkdir(parents=True, exist_ok=True)
    transaction = preview(root, "generic")
    result = apply(root, transaction["transaction_id"], transaction["expected_hash"])
    store = Store(root)
    with store.transaction() as db:
        db.execute("INSERT INTO metadata VALUES('candidate_project',?)", (canonical({"project_id": store.project_id, "root": str(store.root), "source": source.strip()}),))
        store.event(db, "__project__", "candidate_project_initialized", source=source.strip())
    return {**result, "candidate_only": True, "production_eligible": False}


def _fixture(store):
    with store.connect() as db:
        marker = db.execute("SELECT value FROM metadata WHERE key='candidate_project'").fetchone()
    require(marker is not None and json.loads(marker[0])["project_id"] == store.project_id and
            json.loads(marker[0])["root"] == str(store.root), "CANDIDATE_PROJECT", "Candidate evaluation requires a dedicated candidate-init project")


def authorize(store, task_id, value, *, source):
    from .dispatch import codex_provider, effort_for
    from .planning import validate_plan
    from .installations import require_task_installation
    _fixture(store)
    require(isinstance(value, dict) and value.get("schema") in {"candidate-evaluation/v1", "candidate-evaluation/v2"},
            "CONTRACT_VERSION", "Unexpected candidate evaluation version")
    validate(value, value["schema"])
    require(isinstance(source, str) and 0 < len(source.strip()) <= 4000, "CANDIDATE_AUTHORITY", "Record explicit current human candidate-evaluation authority")
    with store.control(task_id):
        task = store.task(task_id); body = json.loads(task["body"])
        require_task_installation(store, body)
        require(task["status"] == "WAITING_APPROVAL" and body.get("plan_hash") == value["plan_hash"] and not body.get("candidate_evaluation_ref"),
                "CANDIDATE_STATE", "Bind one frozen candidate evaluation to its exact submitted plan before execution authorization")
        require(value["project_id"] == store.project_id and value["task_id"] == task_id, "CANDIDATE_BINDING", "Candidate proposal belongs to another fixture/task")
        expiry = datetime.fromisoformat(value["expires_at"])
        require(expiry.tzinfo is not None and 0 < (expiry-datetime.now(timezone.utc)).total_seconds() <= 7200,
                "CANDIDATE_EXPIRY", "Candidate authority must expire within two hours")
        with store.connect() as db:
            require(not db.execute("SELECT 1 FROM invocations WHERE task_id=?", (task_id,)).fetchone(), "CANDIDATE_STATE", "Never relabel prior provider/effect attempts as candidate evidence")
            plan = json.loads(db.execute("SELECT body FROM plans WHERE hash=?", (value["plan_hash"],)).fetchone()[0])
        require(bool(plan["checks"]) and all(check["environment"]["kind"] == "docker" for check in plan["checks"]),
                "CANDIDATE_REVIEW", "Candidate fixtures require independent review and pinned Docker verification")
        roles = {item["role"] for item in plan["tasks"]} | {"code_reviewer"}
        coverage = []
        routes = value["routes"]
        require(len({route["id"] for route in routes}) == len(routes) and set(value["provider_configs"]) == {route["id"] for route in routes},
                "CANDIDATE_CONFIG", "Freeze one explicit provider configuration for every candidate route")
        for route in routes:
            require("qualification" not in route and route.get("provider") == "codex_cli" and route.get("billing") == "subscription" and
                    route.get("authorized") is True and route.get("available") is True and type(route.get("context_tokens")) is int and
                    8192 < route["context_tokens"] <= 40000, "CANDIDATE_ROUTE", "Candidates have no production qualification; bounded subscription capabilities only")
            provider = codex_provider(value["provider_configs"][route["id"]])
            require(provider.model == route["model"] and route["efforts"] == [provider.reasoning_effort], "CANDIDATE_CONFIG", "Candidate model/effort must match its frozen configuration exactly")
            provider._pins()
        for role in sorted(roles):
            effort = effort_for(body, role)
            matches = [route for route in routes if route["efforts"] == [effort]]
            require(len(matches) == 1, "CANDIDATE_COVERAGE", "Freeze exactly one candidate for each required role effort; no implicit fallback")
            coverage.append({"route_id": matches[0]["id"], "role": role, "size": plan["size"], "risk": plan["risk"], "effort": effort})
        require({row["route_id"] for row in coverage} == {route["id"] for route in routes}, "CANDIDATE_COVERAGE", "Do not add unused effort or route coverage")
        frozen = {**value, "source": source.strip(), "coverage": coverage, "resource_hash": resource_hash(),
                  "base_snapshot": plan["base_snapshot"],
                  "policy_hash": digest((store.directory/"policies.json").read_bytes()), "original_request_hash": body["original_request_hash"],
                  "steering_version": body["steering_version"], "frozen_at": now()}
        ref = store.artifact(frozen)
        with store.transaction() as db:
            body["candidate_evaluation_ref"] = ref
            db.execute("UPDATE tasks SET body=?,revision=revision+1 WHERE id=? AND revision=?", (canonical(body), task_id, task["revision"]))
            require(db.execute("SELECT changes()").fetchone()[0] == 1, "STATE_RACE", "Task changed during candidate binding")
            store.event(db, task_id, "candidate_authorized", candidate_evaluation_ref=ref, source=source.strip())
        return {"candidate_evaluation_ref": ref, "coverage": coverage, "production_eligible": False}


def frozen(store, body, *, allow_expired=False):
    _fixture(store)
    value = json.loads(store.read_artifact(body["candidate_evaluation_ref"]))
    require(value["project_id"] == store.project_id and value["task_id"] == body["task_id"] and value["plan_hash"] == body["plan_hash"] and
            value["original_request_hash"] == body["original_request_hash"] and value["steering_version"] == body["steering_version"] and
            value["resource_hash"] == resource_hash() and value["policy_hash"] == digest((store.directory/"policies.json").read_bytes()),
            "CANDIDATE_STALE", "Candidate plan, intent, policy or runtime changed; preserve the attempt and prepare a separate evaluation")
    if not allow_expired:
        cand_durable = (value.get("schema") == "candidate-evaluation/v2" and
                        value.get("execution_policy") == "durable_active_budget")
        if not cand_durable:
            require(datetime.fromisoformat(value["expires_at"]) > datetime.now(timezone.utc), "CANDIDATE_EXPIRED", "Candidate authority expired; no implicit renewal")
        else:
            abs_dl = body.get("absolute_deadline")
            if abs_dl is not None:
                abs_ts = abs_dl if isinstance(abs_dl, (int, float)) else datetime.fromisoformat(abs_dl).timestamp()
                require(time.time() < abs_ts, "CANDIDATE_EXPIRED", "Candidate absolute deadline expired")
    return value


def select(store, body, routes, **intent):
    value = frozen(store, body)
    require(intent.get("allowance_usd", 0) == 0, "CANDIDATE_BILLING", "Candidate evaluation has no API allowance")
    pinned = {route["id"]: route for route in value["routes"]}
    require(all(route.get("id") in pinned and route == pinned[route["id"]] for route in routes), "CANDIDATE_ROUTE", "Candidate route changed after freeze")
    coverage = [row for row in value["coverage"] if all(row[key] == intent[key] for key in ("role", "size", "risk", "effort"))]
    eligible = [route for route in routes if any(row["route_id"] == route["id"] for row in coverage) and intent["context_tokens"] <= route["context_tokens"]]
    require(len(eligible) == 1, "NO_QUALIFIED_ROUTE", "No frozen candidate covers this exact evaluation slice/context; production routes remain ineligible")
    return {"chosen": eligible[0], "excluded": [], "identity_status": "requested_only", "candidate_only": True}


def require_provider(store, body, route, provider):
    if not body.get("candidate_evaluation_ref"):
        return
    value = frozen(store, body)
    require(not getattr(provider, "simulated", False) and callable(getattr(provider, "configuration", None)) and
            provider.configuration() == value["provider_configs"].get(route["id"]), "CANDIDATE_CONFIG", "Candidate dispatch must use the exact frozen real provider configuration")


def report(store, task_id, *, source=None, clock=None):
    """Evidence-based export; promotion requires a separate explicit operator action."""
    body = json.loads(store.task(task_id)["body"])
    require(body.get("candidate_evaluation_ref"), "CANDIDATE_BINDING", "Task has no candidate evaluation")
    value = frozen(store, body, allow_expired=source is None)
    if source is not None:
        require(datetime.fromisoformat(value["expires_at"]) > datetime.now(timezone.utc), "CANDIDATE_EXPIRED", "Candidate authority expired; no implicit renewal")
    with store.connect() as db:
        calls = [dict(row) for row in db.execute("SELECT key,state,result FROM invocations WHERE task_id=? AND key LIKE 'provider:%' ORDER BY rowid", (task_id,))]
        acceptance = [json.loads(row[0]) for row in db.execute("SELECT body FROM events WHERE task_id=? AND json_extract(body,'$.event')='acceptance' ORDER BY seq", (task_id,))]
        checks = [(row["hash"], json.loads(row["body"])) for row in db.execute("SELECT hash,body FROM tool_receipts WHERE task_id=? AND json_extract(body,'$.tool')='tests.run' ORDER BY rowid", (task_id,))]
        item_states = {row['id'].split(':',1)[1]:row['status'] for row in db.execute('SELECT id,status FROM work_items WHERE task_id=?',(task_id,))}
        completions = [json.loads(row[0]) for row in db.execute("SELECT body FROM events WHERE task_id=? AND json_extract(body,'$.event')='work_item_completed'",(task_id,))]
    accepted = json.loads(store.read_artifact(acceptance[-1]["artifact"])) if acceptance else None
    completed = [json.loads(row["result"]) for row in calls if row["state"] == "complete" and row["result"]]
    def explicit_failure(call):
        output = call.get("output") or {}
        if call.get("status") in {"REJECTED_RESULT","REJECTED_PROPOSAL","RECOVERED_RESPONSE_ONLY","REJECTED_BEFORE_REMOTE_ACCEPTANCE"}: return True
        if output.get("status") in {"PARTIAL", "FAILED", "BLOCKED", "CANCELLED"}: return True
        if any(row.get("status") in {"failed", "blocked"} for row in output.get("criterion_results", [])): return True
        if any(row.get("exit_code") not in (0, None) for row in output.get("checks", [])): return True
        if call.get("role") == "code_reviewer":
            return output.get("verdict") != "APPROVE" or (output.get("schema")=="code-review/v2" and output.get("independent") is not True) or any(not finding.get("resolved") for finding in output.get("findings", []))
        return False
    def terminal_output(call, role):
        output = call.get("output") or {}
        if explicit_failure(call): return False
        if role == "implementer":
            if output.get('schema') == 'implementation-judgment/v1':
                from .submission import verify
                from .errors import Mark2Error
                try:
                    bound, judgment = verify(store,task_id,call['handoff_ref'],allow_expired=True)
                except (Mark2Error,KeyError):return False
                return judgment['status']=='READY_FOR_VERIFICATION' and item_states.get(bound['work_item_id'])=='COMPLETE' and any(
                    event.get('work_item')==bound['work_item_id'] and event.get('output_ref')==bound['output_ref'] and
                    event.get('handoff_ref')==call['handoff_ref'] and event.get('plan_hash')==value['plan_hash'] and
                    event.get('snapshot')==bound['snapshot'] and event.get('verification_refs') for event in completions)
            if output.get('schema') == 'worker-result/v2':
                return output.get('status') == 'READY_FOR_VERIFICATION' and item_states.get(output.get('work_item_id')) == 'COMPLETE' and any(
                    event.get('work_item') == output.get('work_item_id') and event.get('output_ref') == digest(output) and
                    event.get('plan_hash') == value['plan_hash'] and event.get('handoff_ref') for event in completions)
            return output.get("schema") == "worker-result/v1" and output.get("status") == "COMPLETE"
        if role == "code_reviewer":
            if not call.get('bound_review_ref'):return False
            from .review import verify_bound_review
            from .errors import Mark2Error
            try:
                bound=json.loads(store.read_artifact(call['bound_review_ref']))
                if call != {**json.loads(store.read_artifact(bound['invocation_ref'])),'bound_review_ref':call['bound_review_ref']}:return False
                judgment=verify_bound_review(store,task_id,bound,allow_expired=True)
            except Mark2Error:return False
            return judgment['verdict']=='APPROVE' and all(f['resolved'] for f in judgment['findings'])
        return output.get("schema") == {"test_author": "test-authorship/v1", "documenter": "documentation/v1"}.get(role) and bool(output.get("changed_paths"))
    tested = [slice for slice in value["coverage"] if any(call.get("role") == slice["role"] and call.get("route_id") == slice["route_id"] and
              call.get("requested_effort") == slice["effort"] and call.get("simulated") is False and call.get("provider_observation_ref") and call.get("output_ref") and
              terminal_output(call, slice["role"]) for call in completed)]
    success = bool(accepted and accepted.get("candidate_execution_verified") and tested == value["coverage"] and all(row["state"] == "complete" for row in calls))
    failed = []
    for row in calls:
        call = json.loads(row["result"]) if row["result"] else {}
        output = call.get("output") or {}
        if row["state"] != "complete" or not call.get("output_ref") or explicit_failure(call):
            failed.append({"key": row["key"], "state": row["state"], "status": call.get("status") or output.get("status") or output.get("verdict"), "category": call.get("category")})
    retained_checks = [{"receipt_ref": ref, "operation_key": receipt["operation_key"], "snapshot": receipt["base_snapshot"],
                        "expected_negative_control": receipt["operation_key"] in value.get("negative_control_keys", []) and receipt["base_snapshot"] == value["base_snapshot"],
                        "verification": json.loads(store.read_artifact(receipt["details_ref"]))["verification"]} for ref, receipt in checks]
    failed_checks = [check["receipt_ref"] for check in retained_checks if not check["verification"]["passed"] and not check["expected_negative_control"]]
    result = {"task_id": task_id, "candidate_evaluation_ref": body["candidate_evaluation_ref"], "accepted_fixture": success,
              "tested_coverage": tested, "required_coverage": value["coverage"], "acceptance_ref": acceptance[-1]["artifact"] if acceptance else None,
              "attempts": [{"key": row["key"], "state": row["state"], "record_ref": store.artifact(json.loads(row["result"])) if row["result"] else None} for row in calls],
              "failed_or_unknown_attempts": failed,
              "verification_handoffs": [{"output_ref":digest(call['output']),"work_item_id":(json.loads(store.read_artifact(call['handoff_ref']))['work_item_id'] if call['output']['schema']=='implementation-judgment/v1' and call.get('handoff_ref') else call['output'].get('work_item_id')),
                                         "verified_work_item_complete":terminal_output(call,'implementer')} for call in completed
                                        if (call.get('output') or {}).get('schema') in {'worker-result/v2','implementation-judgment/v1'} and call['output'].get('status')=='READY_FOR_VERIFICATION'],
              "retained_checks": retained_checks, "unexpected_failed_check_refs": failed_checks,
              "production_eligible": False, "limitations": ["One bounded fixture; no general medium-task success rate or semantic dependency closure claim", "Model and effort are requested pins, not independently confirmed inference identity"]}
    if source is not None:
        require(isinstance(source, str) and 0 < len(source.strip()) <= 4000 and success, "CANDIDATE_NOT_QUALIFIED", "Promotion requires explicit human sign-off and an accepted independently reviewed fixture covering every frozen slice")
        # Unknown/failed attempts remain in the evidence even after a later success.
        require(not failed and not failed_checks, "CANDIDATE_FAILED_ATTEMPT", "A failed/unknown provider attempt or unexpected failed check requires a separate diagnosed evaluation; preserve all attempts")
        now_fn = clock or _REPORT_CLOCK
        issued_at = now_fn() if callable(now_fn) else now_fn
        require(issued_at.tzinfo is not None, "OBSERVATION_TIME", "Observation time requires a timezone")
        evidence_expires_at = issued_at + timedelta(seconds=EVIDENCE_TTL_SECONDS)
        routes = []
        for route in value["routes"]:
            slices = [row for row in tested if row["route_id"] == route["id"]]
            config = value["provider_configs"][route["id"]]
            transport_hash = None
            try:
                from .dispatch import codex_provider
                prov = codex_provider(config)
                if hasattr(prov, "transport_pin"):
                    transport_hash = prov.transport_pin() if callable(prov.transport_pin) else prov.transport_pin
            except Exception:
                pass
            if transport_hash is None:
                try:
                    from .providers.account_status import transport_pin
                    transport_hash = transport_pin(config)
                except Exception:
                    transport_hash = None
            qualification = {
                "schema": "qualification-evidence/v1",
                "roles": sorted({row["role"] for row in slices}),
                "sizes": sorted({row["size"] for row in slices}),
                "risks": sorted({row["risk"] for row in slices}),
                "evaluation_expires_at": value["expires_at"],
                "evidence_issued_at": issued_at.isoformat(),
                "evidence_expires_at": evidence_expires_at.isoformat(),
                "critical_failures": 0,
                "revoked": False,
                "candidate_evidence_ref": store.artifact(result),
                "authority_source": source.strip(),
                "runtime_hash": validate_runtime(),
                "resource_hash": resource_hash(),
                "configuration_hash": digest(config),
                "transport_hash": transport_hash,
                "model": route["model"],
                "efforts": list(route["efforts"]),
            }
            validate(qualification, "qualification-evidence/v1")
            routes.append({**route, "qualification": qualification})
        result = {**result, "production_eligible": True, "routes": routes, "provider_configs": value["provider_configs"], "source": source.strip()}
        with store.transaction() as db:
            store.event(db, task_id, "candidate_promoted", report_ref=store.artifact(result), source=source.strip())
    return result
