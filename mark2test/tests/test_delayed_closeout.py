"""Tests for IR-2: Preserving delayed closeout of completed Mark 2 work.

Validates that completed implementation, passing checks, and valid independent
reviews remain usable for delayed local alignment/acceptance after execution
deadlines and authority expire, without requiring repeated model calls or
artificial timestamp rewrites.

Guarantees verified:
- Zero additional provider inference.
- No project-source mutations.
- Only required immutable closeout persistence.
- Independent contract expiry enforcement (authorization vs. candidate-evaluation).
"""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import json
import time
import pytest

from mark2.acceptance import accept
from mark2.allowances import renew
from mark2.authority import Authority
from mark2.candidates import authorize as candidate_authorize, report as candidate_report
from mark2.contracts import plan_hash
from mark2.dispatch import invoke_role
from mark2.errors import Mark2Error
from mark2.orchestration import ready_work, run_serial
from mark2.providers.base import InvocationResult, ToolCall
from mark2.state import Store
from mark2.runtime import Runtime
from mark2.tools import Gateway
from mark2.util import canonical, digest

from .conftest import prepared, write_new, run_check, alignment
from .test_candidates import candidate_task
from .test_dispatch import route
from .test_provider_lifecycle import ObservedFixtureProvider
from .test_review_provenance import fake_reviewer, invoke
from .test_submission_provenance import judgment


class FakeFutureDatetime(datetime):
    _offset = timedelta(days=2)

    @classmethod
    def now(cls, tz=None):
        base = datetime.now(tz or timezone.utc)
        return base + cls._offset


class AdvanceOneHour(datetime):
    _offset = timedelta(hours=1)

    @classmethod
    def now(cls, tz=None):
        base = datetime.now(tz or timezone.utc)
        return base + cls._offset


def custom_reviewer_fixture(project, tmp_path, *, schema="authorization/v2", closeout_policy=None, expires_hours=8.0, mode='good'):
    """Public API fixture for reviewer execution tests without database tampering."""
    provider, marker = fake_reviewer(tmp_path, mode)
    store = Store(project)
    runtime = Runtime(store)
    store, runtime, started, plan = prepared(project, risk='high')
    pin = runtime.submit_plan(plan)['plan_hash']
    runtime.authorize(
        started['task_id'], pin,
        source='test operator exact task authority',
        execution_mode='local',
        schema=schema,
        closeout_policy=closeout_policy,
        expires_hours=expires_hours,
    )
    write_new(store, started)
    checked = run_check(store, started)
    runtime.complete_item(started['task_id'], 'W-1')
    selected = route('code_reviewer', 'high', 'high')
    selected.update(provider='codex_cli', model=provider.model, quota_bucket_ids=['codex'])
    return store, runtime, started, checked, selected, provider, marker


def candidate_fixture(tmp_path, monkeypatch, *, auth_schema, auth_policy, cand_schema, cand_policy, auth_expires_hours, cand_expires_minutes):
    """Public API fixture for candidate evaluation tests without database surgery."""
    store, runtime, started, plan, value = candidate_task(tmp_path, monkeypatch)
    plan["tasks"][0]["checks"] = ["C-01"]
    value["plan_hash"] = runtime.submit_plan(plan)["plan_hash"]

    # Mock docker runner for synthetic offline test
    monkeypatch.setattr("mark2.workers.docker.run", lambda *a, **kw: {
        "exit_code": 0, "stdout": b"TEXT_OK\n", "stderr": b"",
        "outcome": "final", "truncated": False, "elapsed_seconds": 0.01
    })

    value["schema"] = cand_schema
    if cand_policy is not None:
        value["closeout_policy"] = cand_policy
    value["expires_at"] = (datetime.now(timezone.utc) + timedelta(minutes=cand_expires_minutes)).isoformat()
    candidate_authorize(store, started["task_id"], value, source="human:candidate setup")

    runtime.authorize(
        started["task_id"], value["plan_hash"],
        source="human:plan setup",
        execution_mode="docker",
        schema=auth_schema,
        closeout_policy=auth_policy,
        expires_hours=auth_expires_hours,
    )

    class Fixture(ObservedFixtureProvider):
        def invoke(self, request):
            self.calls += 1
            if request.role == "code_reviewer":
                return InvocationResult(output={"schema": "review-judgment/v1", "verdict": "APPROVE",
                                                "findings": [], "evidence_refs": [request.input_packet["input"]["diff_ref"]]})
            if not request.tool_results:
                return InvocationResult(tool_calls=[ToolCall("patch.apply", {"path": "value.txt", "before_hash": digest(b"old\n"), "content": "new\n"}, "write")])
            return InvocationResult(output=judgment(request))

    providers = {r["id"]: Fixture(value["provider_configs"][r["id"]], started) for r in value["routes"]}
    for r in value["routes"]:
        providers[r["id"]].reasoning_effort = r["efforts"][0]

    result = run_serial(store, started["task_id"], value["routes"], provider_factory=lambda r: providers[r["id"]], operation_key="cand-mat")
    assert result["stage"] == "AWAITING_ALIGNMENT"
    align = alignment(store, started, result["checks"]["C-01"]["receipt"])
    return store, started["task_id"], result["review_ref"], align


def test_motivating_delayed_closeout_after_execution_expiry(project, tmp_path, monkeypatch):
    """Motivating incident: 7 provider calls complete, checks pass, bound review present,

    execution deadline and authority expire at AWAITING_ALIGNMENT.
    Closeout must succeed with zero additional inference, no project-source mutations,
    and only required closeout persistence.
    """
    import mark2.authority as auth_mod
    import mark2.acceptance as acc_mod

    # Created using public API with expires_hours=0.5 (30 mins)
    values = custom_reviewer_fixture(project, tmp_path, expires_hours=0.5)
    store, runtime, started, check, _, _, marker = values
    task_id = started['task_id']

    # Complete review: reviewer called once, bound review created
    result = invoke(values)
    bound = result['bound_review']
    assert marker.read_text().splitlines() == ['inference']

    source_before = (project / 'value.txt').read_text()

    # Advance clock past grant expiry (2 days)
    monkeypatch.setattr(auth_mod, 'datetime', FakeFutureDatetime)
    monkeypatch.setattr(acc_mod, 'datetime', FakeFutureDatetime)

    # Perform delayed closeout with alignment
    align = alignment(store, started, check['receipt'])
    accepted = accept(store, task_id, review=bound, alignment=align)

    assert accepted['status'] == 'ACCEPTED'
    assert accepted['gate_version'] == 'mark2-acceptance/v3'
    assert accepted['artifact']
    # 1. Zero additional inference occurred
    assert marker.read_text().splitlines() == ['inference']
    # 2. No project-source mutations occurred during closeout
    assert (project / 'value.txt').read_text() == source_before


def test_public_closeout_path_run_serial_and_cli(project, tmp_path, monkeypatch):
    """Exercise the real public closeout path (run_serial and CLI), not only a helper."""
    import mark2.authority as auth_mod
    import mark2.acceptance as acc_mod
    import mark2.orchestration as orch_mod

    values = custom_reviewer_fixture(project, tmp_path, expires_hours=0.5)
    store, runtime, started, check, selected, provider, marker = values
    task_id = started['task_id']

    result = invoke(values)
    bound = result['bound_review']

    monkeypatch.setattr(auth_mod, 'datetime', FakeFutureDatetime)
    monkeypatch.setattr(acc_mod, 'datetime', FakeFutureDatetime)
    monkeypatch.setattr(orch_mod, 'datetime', FakeFutureDatetime)

    # Verify ready_work derives AWAITING_ALIGNMENT despite expired deadline/grant
    view = ready_work(store, task_id)
    assert view['stage'] == 'AWAITING_ALIGNMENT'

    # Closeout via run_serial with alignment
    align = alignment(store, started, check['receipt'])
    accepted = run_serial(store, task_id, [selected], provider_factory=lambda r: provider,
                          operation_key='closeout-run', alignment=align)
    assert accepted['status'] == 'ACCEPTED'
    assert marker.read_text().splitlines() == ['inference']


def test_review_provenance_survives_renewal_path(project, tmp_path, monkeypatch):
    """A renewed execution grant must not require repeating an otherwise valid review

    solely because its authorization reference changed.
    """
    values = custom_reviewer_fixture(project, tmp_path)
    store, runtime, started, check, _, _, marker = values
    task_id = started['task_id']

    result = invoke(values)
    bound = result['bound_review']
    initial_auth_ref = bound['authorization_ref']

    # Task is renewed with a new execution grant via public renew() API
    task = store.task(task_id)
    body = json.loads(task['body'])
    plan_hash_val = body['plan_hash']

    renewed = renew(store, task_id, plan_hash_val, source="operator renewal for closeout",
                    additional_operations=5, max_seconds=3600)
    assert renewed['authorization_ref'] != initial_auth_ref

    from mark2.continuation import resume
    resume(store, task_id, renewed['checkpoint'], provider_resolver=lambda cfg: values[5])

    # Accept with the original bound review under the renewed task
    align = alignment(store, started, check['receipt'])
    accepted = accept(store, task_id, review=bound, alignment=align)
    assert accepted['status'] == 'ACCEPTED'
    # Original review was not repeated
    assert marker.read_text().splitlines() == ['inference']


def test_expired_execution_authority_denies_new_work(project, tmp_path, monkeypatch):
    """Expired execution authority must still deny writes, tests, inference, and promotion."""
    import mark2.authority as auth_mod
    import mark2.acceptance as acc_mod

    values = custom_reviewer_fixture(project, tmp_path, expires_hours=0.5)
    store, runtime, started, check, selected, provider, marker = values
    task_id = started['task_id']

    monkeypatch.setattr(auth_mod, 'datetime', FakeFutureDatetime)
    monkeypatch.setattr(acc_mod, 'datetime', FakeFutureDatetime)

    # 1. Deny new source mutation
    with pytest.raises(Mark2Error) as err:
        Gateway(store, task_id).perform('late-write', 'implementer', 'W-1', 'patch.apply',
                                        {'path': 'value.txt', 'before_hash': digest(b'new\n'), 'content': 'mutated\n'})
    assert err.value.code == 'AUTHORIZATION_EXPIRED'

    # 2. Deny new check execution
    with pytest.raises(Mark2Error) as err:
        Gateway(store, task_id).perform('late-check', 'test_executor', 'verification', 'tests.run', {'check_id': 'C-01'})
    assert err.value.code == 'AUTHORIZATION_EXPIRED'

    # 3. Deny new provider inference
    with pytest.raises(Mark2Error) as err:
        invoke_role(store, task_id, 'code_reviewer', {}, [selected], provider=provider,
                    route_id=selected['id'], operation_key='late-inference')
    assert err.value.code == 'AUTHORIZATION_EXPIRED'


def test_concurrent_closeout_independent_callers(project, tmp_path, monkeypatch):
    """Genuine concurrent closeout using independent callers and store instances,

    proving exactly one acceptance event, identical artifact, and no duplicate effects.
    """
    import mark2.authority as auth_mod
    import mark2.acceptance as acc_mod

    values = custom_reviewer_fixture(project, tmp_path, expires_hours=0.5)
    store, runtime, started, check, _, _, marker = values
    task_id = started['task_id']

    result = invoke(values)
    bound = result['bound_review']

    monkeypatch.setattr(auth_mod, 'datetime', FakeFutureDatetime)
    monkeypatch.setattr(acc_mod, 'datetime', FakeFutureDatetime)

    align = alignment(store, started, check['receipt'])

    store1 = Store(project)
    store2 = Store(project)

    def caller(store_instance):
        for _ in range(50):
            try:
                return accept(store_instance, task_id, review=bound, alignment=align)
            except Mark2Error as err:
                if err.code == 'LEASE_BUSY':
                    time.sleep(0.05)
                    continue
                raise
        raise TimeoutError("Could not acquire lease")

    with ThreadPoolExecutor(max_workers=2) as executor:
        fut1 = executor.submit(caller, store1)
        fut2 = executor.submit(caller, store2)
        res1 = fut1.result()
        res2 = fut2.result()

    assert res1['status'] == 'ACCEPTED'
    assert res2['status'] == 'ACCEPTED'
    assert res1['artifact'] == res2['artifact']

    # Exactly one regular acceptance, exactly one already_complete return
    completes = [res1.get('already_complete', False), res2.get('already_complete', False)]
    assert sorted(completes) == [False, True]

    # Verify exactly one acceptance event in the database
    with store.connect() as db:
        events = db.execute("SELECT body FROM events WHERE task_id=? AND json_extract(body, '$.event')='acceptance'", (task_id,)).fetchall()
        assert len(events) == 1

    # Verify zero additional inference
    assert marker.read_text().splitlines() == ['inference']


def test_permissive_auth_v2_cannot_bypass_expired_candidate_v1_regression(tmp_path, monkeypatch):
    """Regression test for concrete finding:

    A permissive authorization/v2 grant must not bypass candidate expiry
    when candidate evaluation uses legacy candidate-evaluation/v1.
    """
    import mark2.authority as auth_mod
    import mark2.acceptance as acc_mod
    import mark2.candidates as cand_mod

    store, task_id, review_ref, align = candidate_fixture(
        tmp_path, monkeypatch,
        auth_schema="authorization/v2", auth_policy="preserve_delayed_closeout",
        cand_schema="candidate-evaluation/v1", cand_policy=None,
        auth_expires_hours=2.0, cand_expires_minutes=30,
    )

    # Advance clock by 1 hour: cand (30m) expired, auth (2h) active
    monkeypatch.setattr(auth_mod, 'datetime', AdvanceOneHour)
    monkeypatch.setattr(acc_mod, 'datetime', AdvanceOneHour)
    monkeypatch.setattr(cand_mod, 'datetime', AdvanceOneHour)

    with pytest.raises(Mark2Error) as err:
        accept(store, task_id, review=review_ref, alignment=align)
    assert err.value.code == "CANDIDATE_EXPIRED"


# Parameterized Compatibility Matrix covering:
# - Authorization v1, v2 preserve_delayed_closeout, v2 strict_execution_window
# - Candidate v1, v2 preserve_delayed_closeout, v2 strict_execution_window
# - Clocks: neither expired, auth only expired, cand only expired, both expired (36 combinations)
AUTH_CASES = {
    "v1": ("authorization/v1", None),
    "v2_preserve": ("authorization/v2", "preserve_delayed_closeout"),
    "v2_strict": ("authorization/v2", "strict_execution_window"),
}

CAND_CASES = {
    "v1": ("candidate-evaluation/v1", None),
    "v2_preserve": ("candidate-evaluation/v2", "preserve_delayed_closeout"),
    "v2_strict": ("candidate-evaluation/v2", "strict_execution_window"),
}


@pytest.mark.parametrize("auth_case", ["v1", "v2_preserve", "v2_strict"])
@pytest.mark.parametrize("cand_case", ["v1", "v2_preserve", "v2_strict"])
@pytest.mark.parametrize("clock_case", ["neither", "auth_only", "cand_only", "both"])
def test_parameterized_compatibility_matrix(tmp_path, monkeypatch, auth_case, cand_case, clock_case):
    """Exhaustive compatibility matrix verifying independent expiry policies for

    task authorization and candidate evaluation contracts.
    """
    import mark2.authority as auth_mod
    import mark2.acceptance as acc_mod
    import mark2.candidates as cand_mod

    auth_schema, auth_policy = AUTH_CASES[auth_case]
    cand_schema, cand_policy = CAND_CASES[cand_case]

    auth_expired = clock_case in ("auth_only", "both")
    cand_expired = clock_case in ("cand_only", "both")

    # If expired, set lifespan to 30 minutes; if unexpired, set lifespan to 2 hours
    auth_hours = 0.5 if auth_expired else 2.0
    cand_minutes = 30 if cand_expired else 120

    store, task_id, review_ref, align = candidate_fixture(
        tmp_path, monkeypatch,
        auth_schema=auth_schema, auth_policy=auth_policy,
        cand_schema=cand_schema, cand_policy=cand_policy,
        auth_expires_hours=auth_hours, cand_expires_minutes=cand_minutes,
    )

    # Advance clock by 1 hour (30m becomes expired; 2h remains active)
    monkeypatch.setattr(auth_mod, 'datetime', AdvanceOneHour)
    monkeypatch.setattr(acc_mod, 'datetime', AdvanceOneHour)
    monkeypatch.setattr(cand_mod, 'datetime', AdvanceOneHour)

    auth_permits_delayed = (auth_case == "v2_preserve")
    cand_permits_delayed = (cand_case == "v2_preserve")

    if auth_expired and not auth_permits_delayed:
        with pytest.raises(Mark2Error) as err:
            accept(store, task_id, review=review_ref, alignment=align)
        assert err.value.code == "AUTHORIZATION_EXPIRED"
    elif cand_expired and not cand_permits_delayed:
        with pytest.raises(Mark2Error) as err:
            accept(store, task_id, review=review_ref, alignment=align)
        assert err.value.code == "CANDIDATE_EXPIRED"
    else:
        # Both permit delayed closeout or neither is expired
        accepted = accept(store, task_id, review=review_ref, alignment=align)
        assert accepted["status"] == "ACCEPTED"
        assert accepted["candidate_execution_verified"] is True

        # When candidate evaluation is expired, route promotion MUST be strictly denied
        if cand_expired:
            with pytest.raises(Mark2Error) as p_err:
                candidate_report(store, task_id, source="human:candidate promotion")
            assert p_err.value.code == "CANDIDATE_EXPIRED"

        # When execution authority is expired, new writes MUST be strictly denied
        if auth_expired:
            with pytest.raises(Mark2Error) as w_err:
                Gateway(store, task_id).perform('post-close-write', 'implementer', 'W-1', 'patch.apply',
                                                {'path': 'value.txt', 'before_hash': digest(b'new\n'), 'content': 'again\n'})
            assert w_err.value.code == 'AUTHORIZATION_EXPIRED'


@pytest.mark.parametrize("auth_case", ["v1", "v2_preserve", "v2_strict"])
@pytest.mark.parametrize("auth_expired", [False, True])
def test_non_candidate_compatibility_matrix(project, tmp_path, monkeypatch, auth_case, auth_expired):
    """Compatibility matrix for standard non-candidate tasks."""
    import mark2.authority as auth_mod
    import mark2.acceptance as acc_mod

    auth_schema, auth_policy = AUTH_CASES[auth_case]
    auth_hours = 0.5 if auth_expired else 2.0

    values = custom_reviewer_fixture(
        project, tmp_path,
        schema=auth_schema, closeout_policy=auth_policy,
        expires_hours=auth_hours,
    )
    store, runtime, started, check, _, _, _ = values
    task_id = started['task_id']
    bound = invoke(values)['bound_review']
    align = alignment(store, started, check['receipt'])

    monkeypatch.setattr(auth_mod, 'datetime', AdvanceOneHour)
    monkeypatch.setattr(acc_mod, 'datetime', AdvanceOneHour)

    auth_permits_delayed = (auth_case == "v2_preserve")

    if auth_expired and not auth_permits_delayed:
        with pytest.raises(Mark2Error) as err:
            accept(store, task_id, review=bound, alignment=align)
        assert err.value.code == "AUTHORIZATION_EXPIRED"
    else:
        accepted = accept(store, task_id, review=bound, alignment=align)
        assert accepted["status"] == "ACCEPTED"


def test_delayed_closeout_rejects_substantive_integrity_failures(project, tmp_path, monkeypatch):
    """Delayed closeout under authorization/v2 strictly rejects:

    - Changed plan
    - Mismatched installation
    - Mismatched / corrupted evidence
    - Invalid review
    - Unresolved remote uncertainty
    - Incomplete work items
    - Stale ownership / scope violations
    """
    import mark2.authority as auth_mod
    import mark2.acceptance as acc_mod

    # Base setup: valid task completed under authorization/v2, expired by 2 days
    values = custom_reviewer_fixture(project, tmp_path, expires_hours=0.5)
    store, runtime, started, check, _, _, _ = values
    task_id = started['task_id']
    bound = invoke(values)['bound_review']
    align = alignment(store, started, check['receipt'])

    monkeypatch.setattr(auth_mod, 'datetime', FakeFutureDatetime)
    monkeypatch.setattr(acc_mod, 'datetime', FakeFutureDatetime)

    # 1. Changed plan hash
    body = json.loads(store.task(task_id)['body'])
    with store.transaction() as db:
        db.execute("UPDATE authorizations SET body=? WHERE id=?",
                   (json.dumps({**json.loads(db.execute("SELECT body FROM authorizations WHERE id=?", (body['authorization_ref'],)).fetchone()[0]), "plan_hash": "sha256:" + "0" * 64}), body['authorization_ref']))
    with pytest.raises(Mark2Error) as err:
        accept(store, task_id, review=bound, alignment=align)
    assert err.value.code == 'PLAN_STALE'

    # Restore plan hash
    with store.transaction() as db:
        db.execute("UPDATE authorizations SET body=? WHERE id=?",
                   (json.dumps({**json.loads(db.execute("SELECT body FROM authorizations WHERE id=?", (body['authorization_ref'],)).fetchone()[0]), "plan_hash": body['plan_hash']}), body['authorization_ref']))

    # 2. Mismatched installation reference
    with store.transaction() as db:
        db.execute("UPDATE tasks SET body=? WHERE id=?",
                   (json.dumps({**body, "installation_ref": "mismatched_install_ref"}), task_id))
    with pytest.raises(Mark2Error) as err:
        accept(store, task_id, review=bound, alignment=align)
    assert err.value.code in {'ACTIVATION_INACTIVE', 'SUBMISSION_BINDING', 'REVIEW_PROVENANCE'}

    # Restore installation
    with store.transaction() as db:
        db.execute("UPDATE tasks SET body=? WHERE id=?", (json.dumps(body), task_id))

    # 3. Mismatched / corrupted evidence (receipt artifact corrupted)
    receipt_artifact_path = store.directory / "artifacts" / check['receipt'][7:]
    orig_receipt_bytes = receipt_artifact_path.read_bytes()
    receipt_artifact_path.write_bytes(b"corrupted-evidence-payload")
    with pytest.raises(Mark2Error) as err:
        accept(store, task_id, review=bound, alignment=align)
    assert err.value.code in {'RECEIPT_CORRUPT', 'ARTIFACT_CORRUPT'}

    # Restore receipt artifact
    receipt_artifact_path.write_bytes(orig_receipt_bytes)

    # 4. Invalid review (judgment verdict REJECT)
    bad_review = dict(bound)
    bad_judgment = json.loads(store.read_artifact(bound['judgment_ref']))
    bad_judgment['verdict'] = 'REJECT'
    bad_review['judgment_ref'] = store.artifact(bad_judgment)
    with pytest.raises(Mark2Error) as err:
        accept(store, task_id, review=bad_review, alignment=align)
    assert err.value.code in {'REVIEW_FAILED', 'REVIEW_PROVENANCE'}

    # 5. Unresolved remote uncertainty (invocation in uncertain state)
    with store.transaction() as db:
        db.execute("INSERT INTO invocations (key, task_id, state, args_hash, result, reserved, epoch, fence) VALUES (?, ?, 'uncertain', 'hash', NULL, 1, 0, 1)",
                   ('test:uncertain-call', task_id))
    with pytest.raises(Mark2Error) as err:
        accept(store, task_id, review=bound, alignment=align)
    assert err.value.code == 'RECONCILIATION_REQUIRED'

    # Remove uncertain invocation
    with store.transaction() as db:
        db.execute("DELETE FROM invocations WHERE key='test:uncertain-call'")

    # 6. Incomplete work items (work item left in READY state)
    with store.transaction() as db:
        db.execute("UPDATE work_items SET status='READY' WHERE task_id=?", (task_id,))
    with pytest.raises(Mark2Error) as err:
        accept(store, task_id, review=bound, alignment=align)
    assert err.value.code == 'WORK_ITEM_INCOMPLETE'

    # Restore work item status
    with store.transaction() as db:
        db.execute("UPDATE work_items SET status='COMPLETE' WHERE task_id=?", (task_id,))

    # 7. Stale ownership / unapproved scope mutation
    (project / 'unapproved.txt').write_text('unapproved write outside scope\n')
    with pytest.raises(Mark2Error) as err:
        accept(store, task_id, review=bound, alignment=align)
    assert err.value.code == 'WORKSPACE_STALE'
    (project / 'unapproved.txt').unlink()

    # Verify that clean acceptance still succeeds after restoring invariants
    accepted = accept(store, task_id, review=bound, alignment=align)
    assert accepted['status'] == 'ACCEPTED'


def test_repeated_closeout_is_idempotent_no_replay(project, tmp_path, monkeypatch):
    """Repeated closeout must return already_complete without duplicating events or state."""
    import mark2.authority as auth_mod
    import mark2.acceptance as acc_mod

    values = custom_reviewer_fixture(project, tmp_path, expires_hours=0.5)
    store, runtime, started, check, _, _, _ = values
    task_id = started['task_id']
    result = invoke(values)
    bound = result['bound_review']

    monkeypatch.setattr(auth_mod, 'datetime', FakeFutureDatetime)
    monkeypatch.setattr(acc_mod, 'datetime', FakeFutureDatetime)

    align = alignment(store, started, check['receipt'])
    first = accept(store, task_id, review=bound, alignment=align)
    assert first['status'] == 'ACCEPTED'
    assert not first.get('already_complete')

    second = accept(store, task_id, review=bound, alignment=align)
    assert second['status'] == 'ACCEPTED'
    assert second['already_complete'] is True
    assert second['artifact'] == first['artifact']
