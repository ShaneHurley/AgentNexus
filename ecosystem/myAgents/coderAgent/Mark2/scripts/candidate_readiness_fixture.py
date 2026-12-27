"""Representative medium readiness fixture. Invoked only by explicit live runner."""
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import sys
import time

from mark2.candidates import initialize, authorize
from mark2.dispatch import codex_provider
from mark2.orchestration import run_serial
from mark2.resources import resource_hash
from mark2.runtime import Runtime
from mark2.state import Store
from mark2.tools import Gateway
from mark2.util import digest

IMAGE = "python@sha256:a6e34c598f2467ed0e9a8d349809fcd8b5c603269512df273a0bb1784edc11b1"
SPEC = """Implement assess_game(game, quotes, cutoff) in readiness.py and render_readiness(report) in render.py, using only the standard library.
game has id, home, away and input_time (integer or missing). Each quote has id, game_id, home, away, published_at, observed_at, home_price, away_price, home_line, away_line.
Return exactly game_id, cutoff, forecast_ready, quote_ready, ready, quote_id, reasons. ready is conjunction. reasons is sorted unique reason strings. quote_id is selected ID or None.
Forecast is ready iff input_time exists and <= cutoff; otherwise missing_input_time or future_inputs.
Ignore other game IDs. A candidate quote must match both opponents; have both timestamps present <= cutoff; age cutoff-observed_at <=10; both prices present; both lines present and summing to zero. Reject with opponent_mismatch, missing_quote_time, after_cutoff, stale_quote, missing_price, or unpaired_lines respectively. Missing eligible game quotes gives no_quote only if no more specific rejection exists.
Choose the maximum observed_at among valid quotes. If those latest quotes disagree on lines or either price, quote readiness is false with conflicting_quotes. Equivalent duplicates choose lexicographically smallest id. If a quote is selected, ignore rejection reasons from other quotes: appending after-cutoff records must leave an earlier report identical. Forecast reasons still apply independently. With no selected quote, retain sorted unique rejection reasons. Conflicts give quote_id None.
render_readiness returns deterministic compact sorted-key JSON plus a newline, without mutating the report. Preserve inputs. No invented timestamps/prices; no network, datasets or third-party imports.
"""
ORACLE = '''import copy,json,unittest
from readiness import assess_game
from render import render_readiness

class ReadinessOracle(unittest.TestCase):
    def setUp(self):
        self.g={'id':'g','home':'A','away':'B','input_time':10}
        self.q={'id':'q','game_id':'g','home':'A','away':'B','published_at':15,'observed_at':16,'home_price':-110,'away_price':-110,'home_line':-3.5,'away_line':3.5}
    def report(self, **changes): return assess_game(self.g,[dict(self.q,**changes)],20)
    def test_valid_exact(self):
        self.assertEqual(self.report(),dict(game_id='g',cutoff=20,forecast_ready=True,quote_ready=True,ready=True,quote_id='q',reasons=[]))
    def test_missing_input(self):
        self.g.pop('input_time');r=self.report();self.assertFalse(r['forecast_ready']);self.assertTrue(r['quote_ready']);self.assertEqual(r['reasons'],['missing_input_time'])
    def test_future_input(self):
        self.g['input_time']=21;self.assertEqual(self.report()['reasons'],['future_inputs'])
    def test_missing_price(self): self.assertEqual(self.report(home_price=None)['reasons'],['missing_price'])
    def test_missing_publication(self): self.assertEqual(self.report(published_at=None)['reasons'],['missing_quote_time'])
    def test_future_publication(self): self.assertEqual(self.report(published_at=21)['reasons'],['after_cutoff'])
    def test_stale(self): self.assertEqual(self.report(observed_at=9)['reasons'],['stale_quote'])
    def test_opponents(self): self.assertEqual(self.report(away='C')['reasons'],['opponent_mismatch'])
    def test_unpaired(self): self.assertEqual(self.report(away_line=4)['reasons'],['unpaired_lines'])
    def test_conflict(self):
        r=assess_game(self.g,[self.q,dict(self.q,id='q2',home_price=-120)],20);self.assertFalse(r['quote_ready']);self.assertEqual(r['reasons'],['conflicting_quotes']);self.assertIsNone(r['quote_id'])
    def test_future_append_invariance(self):
        a=assess_game(self.g,[self.q],20);b=assess_game(self.g,[self.q,dict(self.q,id='later',published_at=30,observed_at=30,home_price=None)],20);self.assertEqual(a,b)
    def test_no_quote(self): self.assertEqual(assess_game(self.g,[],20)['reasons'],['no_quote'])
    def test_render_and_immutability(self):
        before=copy.deepcopy((self.g,self.q));r=self.report();original=copy.deepcopy(r);self.assertEqual(render_readiness(r),json.dumps(original,sort_keys=True,separators=(',',':'))+'\\n');self.assertEqual(r,original);self.assertEqual((self.g,self.q),before)
'''



def require_available_observation(observation, route):
    """Future-run preflight mirrors the declared applicable window IDs; no auth changes."""
    assert observation["eligibility"] == "available" and observation["ordinary_usage_allowed"] is True and not observation["blockers"]
    assert observation["auth"]["authentication_method"] == "chatgpt" and observation["auth"]["billing_route"] == "subscription"
    buckets = route["quota_bucket_ids"]
    assert buckets and len(buckets) == len(set(buckets)), "Exact quota buckets required"
    coverage = route.get("quota_requirements", {bucket: ["primary", "secondary", "spend_control"] for bucket in buckets})
    assert set(coverage) == set(buckets), "Exact applicable bucket coverage required"
    assert all(kinds and "primary" in kinds and len(kinds) == len(set(kinds)) and set(kinds) <= {"primary", "secondary", "spend_control", "individual"} for kinds in coverage.values())
    required = {"account:ordinary_usage"} | {bucket + ":" + kind for bucket, kinds in coverage.items() for kind in kinds}
    windows = observation["quota_windows"]
    ids = [window["id"] for window in windows]
    assert len(ids) == len(set(ids)), "Duplicate quota windows are not complete evidence"
    by_id = {window["id"]: window for window in windows}
    assert required <= set(by_id), "Missing applicable quota windows"
    assert all(window["status"] == "available" for window in windows), "Unavailable quota window"


def main():
    # SPEC/ORACLE above retain historical v1 bytes for compatibility/extraction.
    # Every future execution uses an explicitly frozen v4 packaging revision instead.
    from mark2.acceptance import accept
    from mark2.installations import current_installation
    bundle, output, source, configuration = Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3], Path(sys.argv[4])
    freeze_bytes = (output / "frozen-fixture.json").read_bytes()
    assert digest(freeze_bytes) == sys.argv[5], "Complete fixture freeze changed before initialization/inference"
    fixture = json.loads(freeze_bytes)
    assert fixture["revision"] == "readiness/v4" and fixture["schema"] == "readiness-fixture-freeze/v4"
    assert all(digest(text.encode()) == fixture["file_hashes"][name] for name, text in fixture["files"].items())
    assert current_installation() == json.loads((bundle / "installation.json").read_text())["installation"]
    spec, image = fixture["SPEC"], fixture["IMAGE"]
    routes = json.loads((configuration / "candidates.json").read_text())
    configs = json.loads((configuration / "provider-configs.json").read_text())
    root = output / "project"
    def save(name, value):
        path = output / (name + ".json")
        assert not path.exists(), "Never overwrite an attempt/evidence record"
        path.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n")
        path.chmod(0o600)
    save("configuration-freeze", {"routes": routes, "provider_configs": configs,
                                 "fixture_manifest_ref": fixture["manifest_ref"], "source": source})
    initialize(root, source=source)
    store = Store(root)
    runtime = Runtime(store)
    # Supported metadata checks only. No API fallback, auth refresh, or inference.
    from mark2.workers.docker import probe
    for route in routes:
        provider = codex_provider(configs[route["id"]])
        assert provider.observation_context_qualified(), "Exact configuration needs matching context evidence"
        observation = provider.observe(store.project_id, route)
        observed = {"observation_ref": store.artifact(observation), "observation": observation, "provider_dispatch": False}
        save("preflight-" + route["efforts"][0], observed)
        require_available_observation(observed["observation"], route)
    save("docker-preflight", probe(image))
    started_at = time.time()
    deadline = started_at + 1800
    contents = {"readiness.py": "def assess_game(game, quotes, cutoff):\n    return {}\n",
                "render.py": 'def render_readiness(report):\n    return ""\n',
                "test_readiness.py": "# Separate test-author responsibility; preserve owner oracle and case files.\n",
                **fixture["files"]}
    # Provision every fixture byte through Gateway in a no-inference setup task.
    seed = runtime.start("Provision exact readiness/v4 frozen fixture bytes.",
                         [{"id": "SEED-01", "statement": "All fixture bytes equal the frozen revision."}],
                         paths=list(contents), size="S", risk="low", max_operations=len(contents)+1, max_seconds=1800)
    def decision(question, rationale):
        return store.artifact({"schema":"decision/v1", "question":question,
            "considered_options":[{"id":"frozen-revision", "benefits":["Requirement-derived expected results"], "downside":["Public synthetic cases only"], "assumptions":["Frozen structural input domain"]}],
            "choice":"frozen-revision", "rationale":rationale, "invariants":["Preserve owner oracle/cases; no invented inputs"],
            "allowed_local_choices":["Private standard-library helpers"], "unresolved_decisions":[]})
    def method(start, identifier, criterion, inputs, kind):
        return {"schema":"verification-method/v1", "id":identifier, "criterion_id":criterion,
            "behavior_under_test":"Unchanged specification, including all rejection reasons when no quote is selected.", "method_kind":kind,
            "oracle_source":{"kind":"user_requirement", "ref":fixture["revision"], "hash":digest((spec+json.dumps(fixture['files'],sort_keys=True)).encode())},
            "required_inputs":inputs, "fixture_or_environment":"Existing pinned Docker; explicit frozen public cases", "expected_observation":"Exact frozen bytes or all declared case assertions pass",
            "counterexample_or_negative_control":"Empty baseline fails; preserved conflict/rejection defect fails the known regression offline",
            "coverage_limits":["Known regression is not held-out; mixed missing/future timestamp reason precedence unresolved"],
            "independence_level":"requirement_based", "snapshot_ref":start["base_snapshot"], "result_receipt_refs":[]}
    def plan(start, scope, methods, tasks, checks, rationale, size, risk):
        return {"schema":"change-plan/v2", "project_id":store.project_id, "task_id":start["task_id"],
            "original_request_hash":start["brief"]["original_request_hash"], "steering_version":0, "base_snapshot":start["base_snapshot"],
            "decision_ref":decision("Which explicit fixture revision/requirements apply?", rationale), "resource_hash":resource_hash(), "policy_version":"gateway/v1",
            "size":size, "risk":risk, "scope":scope, "required_writes":scope, "criteria":start["brief"]["criteria"], "methods":methods,
            "tasks":tasks, "checks":checks, "unresolved_decisions":[], "rollback":"Preserve every attempt/evidence; no automatic replacement"}
    seed_hashes = {name: digest(text.encode())[7:] for name, text in contents.items()}
    seed_program = "from pathlib import Path; import hashlib; expected=" + repr(seed_hashes) + "; assert all(hashlib.sha256(Path(p).read_bytes()).hexdigest()==h for p,h in expected.items()); print('FROZEN_BYTES')"
    seed_expectations = [{"kind":"stdout_contains","path":None,"value":"FROZEN_BYTES"}] + [
        {"kind":"file_sha256","path":name,"value":digest(text.encode())} for name, text in contents.items()
    ]
    seed_check = {"id":"C-seed", "argv":["python","-c",seed_program], "cwd":".", "timeout_seconds":30, "expected_exit_code":0,
                  "method_refs":["V-seed"], "required_inputs":list(contents), "environment":{"kind":"docker","image":image},
                  "expectations":seed_expectations}
    seed_plan = plan(seed, list(contents), [method(seed,"V-seed","SEED-01",list(contents),"exact_text")],
                     [{"id":"seed","role":"implementer","objective":"Copy exact frozen bytes", "ownership":list(contents),"dependencies":[],"checks":["C-seed"]}],
                     [seed_check], "Copy exact frozen readiness/v4 seed bytes.", "S", "low")
    seed_hash = runtime.submit_plan(seed_plan)["plan_hash"]
    runtime.authorize(seed["task_id"], seed_hash, source=source+":seed-only", execution_mode="docker")
    for index,(name,text) in enumerate(contents.items()):
        Gateway(store,seed["task_id"]).perform("seed:"+str(index),"implementer","seed","patch.apply",{"path":name,"before_hash":None,"content":text})
    receipt = Gateway(store,seed["task_id"]).perform("seed:check","test_executor","verification","tests.run",{"check_id":"C-seed"})
    save("seed-check", receipt)
    assert receipt["details"]["verification"]["passed"]
    runtime.complete_item(seed["task_id"],"seed")
    from mark2.alignment import alignment_packet
    seed_info = alignment_packet(store, seed["task_id"])
    seed_packet = seed_info["packet"]
    seed_qualifying = list(range(1, len(contents) + 1))
    seed_alignment = {
        "schema": "alignment/v2",
        "packet_ref": seed_info["packet_ref"],
        "original_request_hash": seed_packet["original_request_hash"],
        "steering_version": seed_packet["steering_version"],
        "verdict": "PASS",
        "unresolved_issues": [],
        "criterion_results": [{
            "id": "SEED-01",
            "status": "satisfied",
            "evidence": [{"receipt_ref": receipt["receipt"], "observation_indexes": seed_qualifying}],
            "rationale": "Exact frozen readiness/v4 seed files verified via runtime SHA-256 digests.",
            "source_refs": [seed_packet["diff_ref"]],
            "limitations": [],
        }],
    }
    save("seed-acceptance", accept(store, seed["task_id"], alignment=seed_alignment))
    with store.connect() as db:
        setup_operations = db.execute("SELECT count(*) FROM invocations").fetchone()[0]
    remaining = int(deadline-time.time())
    assert remaining > 300
    start = runtime.start("Implement explicit readiness/v4 using the unchanged frozen specification.",
        [{"id":"AC-01","statement":"Frozen readiness/v4 cases and known conflict/rejection regression pass; original intent is independently aligned."}],
        paths=["readiness.py","render.py","test_readiness.py"], size="M",risk="medium",max_operations=80-setup_operations,max_seconds=remaining)
    save("start", start)
    tasks = [{"id":"tests","role":"test_author","objective":"Add meaningful tests without changing owner oracle/case files. Known counterexample is regression evidence. "+spec,
              "ownership":["test_readiness.py"],"dependencies":[],"checks":[]},
             {"id":"implementation","role":"implementer","objective":spec,"ownership":["readiness.py","render.py"],"dependencies":["tests"],
              "checks":[check["id"] for check in fixture["checks"]]}]
    main_plan = plan(start,["readiness.py","render.py","test_readiness.py"],
                     [method(start,"V-readiness","AC-01",list(contents),"behavior")], tasks, fixture["checks"],spec,"M","medium")
    save("plan", main_plan)
    pin = runtime.submit_plan(main_plan)["plan_hash"]
    proposal = {"schema":"candidate-evaluation/v1","project_id":store.project_id,"task_id":start["task_id"],"plan_hash":pin,
        "expires_at":(datetime.now(timezone.utc)+timedelta(hours=2)-timedelta(seconds=10)).isoformat(),"routes":routes,"provider_configs":configs,
        "negative_control_keys":["negative-readiness"]}
    save("candidate", authorize(store,start["task_id"],proposal,source=source))
    runtime.authorize(start["task_id"],pin,source=source+":exact-plan",execution_mode="docker")
    negative = Gateway(store,start["task_id"]).perform("negative-readiness","test_executor","verification","tests.run",{"check_id":"C-readiness"})
    save("negative-control", negative)
    assert not negative["details"]["verification"]["passed"]
    def factory(route):
        assert time.time()+(6 if route["efforts"]==["low"] else 1)*200+300<deadline, "Reserve final five minutes for host closeout"
        return codex_provider(configs[route["id"]])
    try:
        result = run_serial(store,start["task_id"],routes,provider_factory=factory,operation_key="candidate-readiness-v4",max_items=2,max_turns=6,max_attempts=1)
        save("result",result)
        print(json.dumps({"task_id":start["task_id"],"project":str(root),"stage":result.get("stage"),"deadline":deadline,
                          "required_action":"Same-session distinct host alignment of actual sources/criterion receipts; accept/export only with explicit authority and all gates"}))
    finally:
        with store.connect() as db:
            attempts=[dict(row) for row in db.execute("SELECT key,state,result FROM invocations WHERE key LIKE 'provider:%'")]
            reservations=[dict(row) for row in db.execute("SELECT * FROM budget_reservations")]
            total=db.execute("SELECT count(*) FROM invocations").fetchone()[0]
        save("attempts",attempts);save("reservations",reservations)
        assert len(attempts)<=13 and total<=80


if __name__ == "__main__":
    main()
