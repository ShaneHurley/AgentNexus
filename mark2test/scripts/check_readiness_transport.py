#!/usr/bin/env python3
"""Offline installed-runtime worker transport gate. Fake responses, actual Gateway/Docker.

Never invokes an account/provider executable, accepts a task, or exports coverage.
A gate report is false unless worker AND complete reviewer bounds fit.
"""
import argparse
import ast
from datetime import datetime, timedelta, timezone
import importlib.util
import json
from pathlib import Path
import sys
import traceback

spec = importlib.util.spec_from_file_location("_fixture_revision", Path(__file__).with_name("readiness_fixture_revision.py"))
revision = importlib.util.module_from_spec(spec)
spec.loader.exec_module(revision)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", type=Path, required=True)
    parser.add_argument("--workspace", type=Path, required=True, help="New disposable offline workspace, retained with receipts")
    parser.add_argument("--output", type=Path, required=True, help="New evidence report; never overwritten")
    parser.add_argument("--fixture-revision", choices=("readiness/v3", "readiness/v4"), required=True)
    args = parser.parse_args()
    if args.output.exists() or args.workspace.exists():
        parser.error("Preserve prior evidence; use new output/workspace")
    import mark2
    from mark2.bootstrap import preview, apply
    from mark2.contracts import validate
    from mark2.dispatch import context_tokens, compose_input
    from mark2.errors import Mark2Error
    from mark2.installations import current_installation
    from mark2.orchestration import run_serial
    from mark2.providers.base import InvocationResult, ToolCall, TokenUsage
    from mark2.providers.codex_subscription import CodexCLIProvider, ENVELOPE_VERSION
    from mark2.resources import resource_hash
    from mark2.runtime import Runtime
    from mark2.state import Store
    from mark2.tools import Gateway
    from mark2.util import canonical, digest
    installed = json.loads((args.bundle / "installation.json").read_text())["installation"]
    assert current_installation() == installed and Path(mark2.__file__).resolve().is_relative_to(Path(installed["package"]).resolve())
    assert not any("/mark 2/src" in p for p in sys.path), "Use the exact installed runtime, not checkout source"
    args.workspace.mkdir(parents=True, mode=0o700)
    # Count the adapter's actual serialized prompt shape without invoking its transport.
    import mark2.providers.codex_subscription as adapter
    adapter_ast = ast.parse(Path(adapter.__file__).read_text())
    instruction = next(n.value for n in ast.walk(adapter_ast) if isinstance(n, ast.Constant) and isinstance(n.value, str) and n.value.startswith("Return anx_codex_role_v2: output_json"))
    def measure(request):
        runtime_estimate = context_tokens(request.input_packet, request.role, request.tools, request.tool_results) + request.max_output_tokens
        prompt = json.dumps({"envelope_version": ENVELOPE_VERSION, "role": request.role, "instructions": request.prompt,
            "input_packet": request.input_packet, "tool_results": request.tool_results, "allowed_tool_requests": request.tools,
            "max_output_tokens_advisory": request.max_output_tokens, "output_schema": request.output_schema,
            "instructions_for_tools": instruction}, sort_keys=True)
        strict_schema = json.dumps(CodexCLIProvider._schema(None, request))
        adapter_estimate = (len(prompt.encode()) + len(strict_schema.encode()) + 3)//4 + 128 + request.max_output_tokens
        return {"role": request.role, "runtime_context_with_output_reserve_estimate": runtime_estimate,
                "runtime_context_margin_estimate": 40000-runtime_estimate, "adapter_prompt_bytes": len(prompt.encode()),
                "adapter_strict_schema_bytes": len(strict_schema.encode()), "adapter_inclusive_with_output_reserve_estimate": adapter_estimate,
                "adapter_inclusive_margin_estimate": 40000-adapter_estimate, "context_ceiling": 40000,
                "output_reserve": request.max_output_tokens, "basis": "Existing runtime byte/4+128 estimate; not confirmed tokenizer usage"}
    results = []
    for selected in (("readiness/v2", "readiness/v3", "readiness/v4") if args.fixture_revision == "readiness/v4" else ("readiness/v2", "readiness/v3")):
        fixture = revision.load_revision(selected)
        root = args.workspace / selected.split("/")[1]
        root.mkdir()
        tx = preview(root, "generic"); apply(root, tx["transaction_id"], tx["expected_hash"])
        store = Store(root); runtime = Runtime(store)
        contents = revision.seed_contents(fixture)
        def decision(rationale):
            return store.artifact({"schema":"decision/v1","question":"Which unchanged readiness requirements apply?",
                "considered_options":[{"id":"frozen","benefits":["Requirement-derived cases"],"downside":["Public synthetic fixture only"],"assumptions":["Declared input domain"]}],
                "choice":"frozen","rationale":rationale,"invariants":["Preserve all oracle/case bytes"],"allowed_local_choices":["Private standard-library helpers"],"unresolved_decisions":[]})
        def plan_for(start, scope, tasks, checks, seed=False):
            method={"schema":"verification-method/v1","id":"V-readiness","criterion_id":"AC-01","behavior_under_test":"Unchanged readiness contract including no-selection reason union",
                "method_kind":"exact_text" if seed else "behavior","oracle_source":{"kind":"user_requirement","ref":selected,"hash":digest((fixture['SPEC']+json.dumps(fixture['files'],sort_keys=True)).encode())},
                "required_inputs":list(contents),"fixture_or_environment":"Offline fixture; existing pinned Docker","expected_observation":"Exact seed or all frozen assertions pass",
                "counterexample_or_negative_control":"Unimplemented baseline fails owner tests","coverage_limits":["Public cases; mixed timestamp and out-of-domain ambiguities excluded"],
                "independence_level":"requirement_based","snapshot_ref":start['base_snapshot'],"result_receipt_refs":[]}
            return {"schema":"change-plan/v2","project_id":store.project_id,"task_id":start['task_id'],"original_request_hash":start['brief']['original_request_hash'],
                "steering_version":0,"base_snapshot":start['base_snapshot'],"decision_ref":decision("Copy exact frozen bytes" if seed else fixture['SPEC']),
                "resource_hash":resource_hash(),"policy_version":"gateway/v1","size":"S" if seed else "M","risk":"low" if seed else "medium",
                "scope":scope,"required_writes":scope,"criteria":start['brief']['criteria'],"methods":[method],"tasks":tasks,"checks":checks,"unresolved_decisions":[],"rollback":"Preserve offline evidence; no live qualification"}
        seed = runtime.start("Provision offline readiness fixture",[{"id":"AC-01","statement":"Exact frozen bytes"}],paths=list(contents),size="S",risk="low",max_operations=len(contents)+1,max_seconds=1800)
        hashes={p:digest(t.encode())[7:] for p,t in contents.items()}
        program="from pathlib import Path;import hashlib;expected="+repr(hashes)+";assert all(hashlib.sha256(Path(p).read_bytes()).hexdigest()==h for p,h in expected.items());print('EXACT')"
        seed_expectations=[{"kind":"stdout_contains","path":None,"value":"EXACT"}] + [
            {"kind":"file_sha256","path":p,"value":digest(t.encode())} for p,t in contents.items()
        ]
        seed_check={"id":"C-seed","argv":["python","-c",program],"cwd":".","timeout_seconds":30,"expected_exit_code":0,"method_refs":["V-readiness"],"required_inputs":list(contents),"environment":{"kind":"docker","image":fixture['IMAGE']},"expectations":seed_expectations}
        pin=runtime.submit_plan(plan_for(seed,list(contents),[{"id":"seed","role":"implementer","objective":"Copy frozen bytes","ownership":list(contents),"dependencies":[],"checks":["C-seed"]}],[seed_check],True))['plan_hash']
        runtime.authorize(seed['task_id'],pin,source="human:OFFLINE-transport-seed",execution_mode="docker")
        for i,(p,t) in enumerate(contents.items()):Gateway(store,seed['task_id']).perform("seed:"+str(i),"implementer","seed","patch.apply",{'path':p,'before_hash':None,'content':t})
        seed_result=Gateway(store,seed['task_id']).perform("seed:check","test_executor","verification","tests.run",{'check_id':'C-seed'})
        assert seed_result['details']['verification']['passed']
        runtime.complete_item(seed['task_id'],'seed')
        # A seed checkpoint avoids inventing fixture acceptance for this measurement.
        from mark2.continuation import checkpoint
        checkpoint(store,seed['task_id'],"Offline seed complete; transport test is separate and not qualification")
        start=runtime.start("Implement explicit readiness fixture using unchanged specification",[{"id":"AC-01","statement":"Owner cases and known regression pass; independent intent alignment remains separate"}],paths=['readiness.py','render.py','test_readiness.py'],size='M',risk='medium',max_operations=80-len(contents)-1,max_seconds=1800)
        tasks=[{'id':'tests','role':'test_author','objective':'Add meaningful tests without changing owner oracle/cases. Known regression is not held-out. '+fixture['SPEC'],'ownership':['test_readiness.py'],'dependencies':[],'checks':[]},
               {'id':'implementation','role':'implementer','objective':fixture['SPEC'],'ownership':['readiness.py','render.py'],'dependencies':['tests'],'checks':['C-readiness','C-known-regression']}]
        checks=revision.verification_checks(fixture)
        pin=runtime.submit_plan(plan_for(start,['readiness.py','render.py','test_readiness.py'],tasks,checks))['plan_hash']
        runtime.authorize(start['task_id'],pin,source='human:OFFLINE-only-deterministic-transport',execution_mode='docker')
        expiry=(datetime.now(timezone.utc)+timedelta(hours=1)).isoformat()
        routes=[{'id':'offline-low','provider':'mock','model':'offline-fixture','authorized':True,'available':True,'billing':'subscription','efforts':['low'],'context_tokens':40000,
                 'qualification':{'roles':['test_author','implementer'],'sizes':['M'],'risks':['medium'],'expires_at':expiry,'critical_failures':0},'observed_seconds_per_accepted':None},
                {'id':'offline-review','provider':'mock','model':'offline-fixture','authorized':True,'available':True,'billing':'subscription','efforts':['medium'],'context_tokens':40000,
                 'qualification':{'roles':['code_reviewer'],'sizes':['M'],'risks':['medium'],'expires_at':expiry,'critical_failures':0},'observed_seconds_per_accepted':None}]
        lane={'revision':selected,'workspace':str(root),'task_id':start['task_id'],'project_id':store.project_id,'requests':[], 'envelopes':[], 'subsequent_call_received_all_bytes':False,'reviewer_invoked':False,'live_inference':False}
        count={}
        test_source="import unittest\nfrom readiness import assess_game\nclass AdditionalCase(unittest.TestCase):\n def test_no_quote(self):\n  self.assertEqual(assess_game({'id':'g','home':'A','away':'B','input_time':1},[],2)['reasons'],['no_quote'])\n"
        if selected == 'readiness/v4':
            test_source = "import copy\nimport itertools\nimport json\nimport unittest\nfrom readiness import assess_game\nfrom render import render_readiness\n\nclass AdditionalCases(unittest.TestCase):\n    def setUp(self):\n        self.game = {'id': 'worker-game', 'home': 'A', 'away': 'B', 'input_time': 10}\n        self.quote = {'id': 'q1', 'game_id': 'worker-game', 'home': 'A', 'away': 'B',\n                      'home_line': -3.5, 'away_line': 3.5, 'home_price': -110,\n                      'away_price': -110, 'published_at': 15, 'observed_at': 16}\n\n    def test_empty_quotes(self):\n        report = assess_game(self.game, [], 20)\n        self.assertEqual(report['reasons'], ['no_quote'])\n        self.assertIsNone(report['quote_id'])\n        self.assertFalse(report['ready'])\n\n    def test_selected_suppresses_invalid_quote(self):\n        invalid = {**self.quote, 'id': 'invalid', 'home_price': None}\n        report = assess_game(self.game, [invalid, self.quote], 20)\n        self.assertEqual(report['quote_id'], 'q1')\n        self.assertEqual(report['reasons'], [])\n        self.assertTrue(report['ready'])\n\n    def test_conflict_retains_invalid_reason(self):\n        conflict = {**self.quote, 'id': 'q2', 'home_price': -120}\n        invalid = {**self.quote, 'id': 'invalid', 'home_price': None}\n        for quotes in itertools.permutations([self.quote, conflict, invalid]):\n            report = assess_game(self.game, quotes, 20)\n            self.assertIsNone(report['quote_id'])\n            self.assertEqual(report['reasons'], ['conflicting_quotes', 'missing_price'])\n\n    def test_input_immutability(self):\n        quotes = [self.quote]\n        before = copy.deepcopy((self.game, quotes))\n        assess_game(self.game, quotes, 20)\n        self.assertEqual((self.game, quotes), before)\n\n    def test_render_determinism_and_immutability(self):\n        report = assess_game(self.game, [self.quote], 20)\n        before = copy.deepcopy(report)\n        expected = json.dumps(report, sort_keys=True, separators=(',', ':')) + '\\n'\n        self.assertEqual(render_readiness(report), expected)\n        self.assertEqual(render_readiness(report), expected)\n        self.assertEqual(report, before)\n"
        assets=Path(__file__).with_name('fixtures')/'readiness'/selected.split('/')[1]
        def implementation_source(path, file):
            source = (assets/file).read_text()
            if selected == 'readiness/v4' and path == 'readiness.py':
                source += '\n\ndef describe_report(report):\n    """Return a stable diagnostic view without changing the report.\n\n    Diagnostic helpers can accompany a worker implementation. This representative\n    output measures source and diff headroom, not a new readiness requirement.\n    """\n    keys = ("game_id", "cutoff", "forecast_ready", "quote_ready", "ready", "quote_id", "reasons")\n    return {key: list(report[key]) if key == "reasons" else report[key] for key in keys}\n'
            return source
        class Fake:
            name='mock';model='offline-fixture';simulated=True
            def __init__(self,effort):self.reasoning_effort=effort
            def invoke(self,request):
                metrics=measure(request);metrics['operation_key']=request.idempotency_key;lane['requests'].append(metrics)
                for tr in request.tool_results:
                    result=tr['result'];receipt=json.loads(store.read_artifact(result['receipt']))
                    assert receipt['task_id']==start['task_id'] and receipt['project_id']==store.project_id
                    assert result['base_snapshot']==receipt['base_snapshot'] and result['result_snapshot']==receipt['result_snapshot']
                    assert result['details']==json.loads(store.read_artifact(receipt['details_ref']))
                    content=result.get('content',[])
                    if tr['tool']=='filesystem.read':assert content==[store.read_artifact(x).decode() for x in receipt['output_refs']]
                    size=len(json.dumps(result).encode());assert size<=48000
                    if not any(e['receipt_ref']==result['receipt'] for e in lane['envelopes']):
                        lane['envelopes'].append({'tool':tr['tool'],'serialized_bytes':size,'raw_bytes':sum(len(x.encode()) for x in content),
                            'limit':48000,'margin':48000-size,'receipt_ref':result['receipt'],'receipt':receipt,
                            'snapshot_bound':True,'all_bytes_equal':True})
                assert request.max_output_tokens==8192 and metrics['runtime_context_with_output_reserve_estimate']<=40000 and metrics['adapter_inclusive_with_output_reserve_estimate']<=40000
                role=request.role;n=count.get(role,0);count[role]=n+1
                def answer(output=None,tools=()):return InvocationResult(output=output,tool_calls=list(tools),model=self.model,usage=TokenUsage(input_tokens=1,output_tokens=1,evidence_status='reported'))
                if role=='test_author':
                    if n==0:return answer(tools=[ToolCall('filesystem.read',{'path':'test_readiness.py'},'read-tests')])
                    if n==1:return answer(tools=[ToolCall('filesystem.read',{'path':p},p) for p in tuple(fixture['files'])])
                    if n==2:
                        assert len(request.tool_results)==1+len(fixture['files'])
                        expected=['test_readiness.py',*fixture['files']]
                        for name,tr in zip(expected,request.tool_results):
                            result=tr['result'];receipt=json.loads(store.read_artifact(result['receipt']))
                            assert result['base_snapshot']==receipt['base_snapshot']==result['result_snapshot']==receipt['result_snapshot']==request.input_packet['snapshot']
                            assert result['content']==[contents[name]] and [store.read_artifact(x).decode() for x in receipt['output_refs']]==result['content']
                            size=len(json.dumps(result).encode());assert size<=48000
                            next(e for e in lane['envelopes'] if e['receipt_ref']==result['receipt'])['path']=name
                        lane['subsequent_call_received_all_bytes']=True
                        return answer(tools=[ToolCall('patch.apply',{'path':'test_readiness.py','before_hash':digest(contents['test_readiness.py'].encode()),'content':test_source},'write-tests')])
                    return answer(output={'schema':'test-authorship/v1','changed_paths':['test_readiness.py'],'criterion_ids':['AC-01'],'negative_control_receipts':[]})
                if role=='implementer':
                    if n==0:return answer(tools=[ToolCall('patch.apply',{'path':p,'before_hash':digest(contents[p].encode()),'content':implementation_source(p,file)},p) for p,file in (('readiness.py','reference_readiness.py'),('render.py','reference_render.py'))])
                    p=request.input_packet['input']['packet'];output={'schema':'worker-result/v2',**{k:p[k] for k in ('project_id','task_id','run_id','work_item_id','plan_hash','authorization_ref')},'status':'READY_FOR_VERIFICATION','base_snapshot':request.input_packet['snapshot'],'result_snapshot':request.input_packet['snapshot'],'changed_paths':p['ownership'],'diff_ref':None,'criterion_results':[{'id':'AC-01','status':'pending_verification','evidence_refs':[]}],'tool_receipts':[x['result']['receipt'] for x in request.tool_results],'checks':[],'deviations':[],'unknowns':[],'usage':{'tokens':None,'cash_usd':None},'next_action':'Coordinator runs approved checks; offline only'}
                    if p['return_schema']=='implementation-judgment/v1':
                        output={'schema':'implementation-judgment/v1','status':'READY_FOR_VERIFICATION','changed_paths':p['ownership'],'criterion_results':[{'id':'AC-01','status':'pending_verification'}],'unresolved_issues':[],'next_action':'Coordinator runs approved checks; offline only'}
                    validate(output,p['return_schema']);return answer(output=output)
                packet=request.input_packet['input'];lane['reviewer_invoked']=True;lane['reviewer_packet_bytes']=len(canonical(packet).encode());lane['reviewer_packet_margin']=48000-lane['reviewer_packet_bytes'];lane['reviewer_packet']=packet;assert lane['reviewer_packet_margin']>=0
                assert all(row['status']=='passed' for row in packet['checks'])
                return answer(output={'schema':'review-judgment/v1','verdict':'APPROVE','findings':[],'evidence_refs':[packet['diff_ref']]})
        try:
            outcome=run_serial(store,start['task_id'],routes,provider_factory=lambda route:Fake(route['efforts'][0]),operation_key='offline-transport',max_turns=6,max_attempts=1)
            lane['stage']=outcome['stage'];lane['error']=None
        except Mark2Error as error:
            lane['error']={'code':error.code,'message':str(error)}
            if error.code=='REVIEW_CONTEXT_OVERFLOW':
                frame=next((tb.tb_frame for tb in traceback_iter(error.__traceback__) if tb.tb_frame.f_code.co_name=='review_packet' and 'value' in tb.tb_frame.f_locals),None)
                if frame is not None:
                    packet=frame.f_locals['value'];lane['reviewer_packet_bytes']=len(canonical(packet).encode());lane['reviewer_packet_margin']=48000-lane['reviewer_packet_bytes'];lane['reviewer_packet']=packet
            if error.code=='WORKER_CONTEXT_OVERFLOW':
                with store.connect() as db:rows=db.execute("SELECT hash,body FROM tool_receipts WHERE task_id=? AND json_extract(body,'$.tool')='filesystem.read'",(start['task_id'],)).fetchall()
                for row in rows:
                    rec=json.loads(row['body']);data=[store.read_artifact(x).decode() for x in rec['output_refs']];body={'receipt':row['hash'],'base_snapshot':rec['base_snapshot'],'result_snapshot':rec['result_snapshot'],'details':json.loads(store.read_artifact(rec['details_ref'])),'content':data}
                    size=len(json.dumps(body).encode());lane['envelopes']=[e for e in lane['envelopes'] if e['receipt_ref']!=row['hash']];lane['envelopes'].append({'serialized_bytes':size,'raw_bytes':sum(len(x.encode()) for x in data),'limit':48000,'margin':48000-size,'receipt_ref':row['hash'],'receipt':rec,'snapshot_bound':rec['base_snapshot']==rec['result_snapshot'],'all_bytes_equal':data[0] in contents.values()})
        with store.connect() as db:
            lane['provider_calls']=dict(count);lane['reservations']=[dict(row) for row in db.execute('SELECT status,amount FROM budget_reservations')]
            lane['check_receipts']=[{'ref':row['hash'],'receipt':json.loads(row['body']),'details':json.loads(store.read_artifact(json.loads(row['body'])['details_ref']))} for row in db.execute("SELECT hash,body FROM tool_receipts WHERE task_id=? AND json_extract(body,'$.tool')='tests.run'",(start['task_id'],))]
        lane['seed_operations']=len(contents)+1
        lane['remaining_operations']=80-len(contents)-1
        if lane.get('reviewer_packet') is not None:lane['reviewer_packet_ref']=digest(lane['reviewer_packet'])
        with store.connect() as db:
            submitted=[json.loads(r[0]) for r in db.execute("SELECT result FROM invocations WHERE task_id=? AND state='complete' AND key LIKE 'provider:%'",(start['task_id'],)) if r[0]]
        submissions=[r for r in submitted if (r.get('output') or {}).get('schema')=='implementation-judgment/v1' and r.get('handoff_ref')]
        lane['bound_submission_ref']=submissions[-1]['handoff_ref'] if submissions else None
        lane['bound_submission']=json.loads(store.read_artifact(lane['bound_submission_ref'])) if submissions else None
        if submissions:
            from mark2.handoff import validate_saved
            validate_saved(store,start['task_id'],lane['bound_submission_ref'])
        lane['bound_submission_validated']=bool(submissions)
        lane['fixture_file_hashes']={name:digest(text.encode()) for name,text in fixture['files'].items()}
        lane['representative_test_bytes']=len(test_source.encode())
        lane['representative_additional_source_bytes']=len(implementation_source('readiness.py','reference_readiness.py').encode())-len((assets/'reference_readiness.py').read_bytes())
        lane['required_check_results']={x['details']['check_id']:x['details']['verification']['passed'] for x in lane['check_receipts']}
        assert all(r['status']=='settled' for r in lane['reservations'])
        lane['task_status']=store.task(start['task_id'])['status'];assert lane['task_status'] not in ('ACCEPTED','SIMULATED')
        checkpoint(store,start['task_id'],'Offline transport measurement only; no live qualification or automatic continuation')
        results.append(lane)
    v2,v3=results[:2]
    newest=results[-1]
    passed=(args.fixture_revision == 'readiness/v4' and (v2.get('error') or {}).get('code')=='WORKER_CONTEXT_OVERFLOW'
            and v2['provider_calls']=={'test_author':2} and (v3.get('error') or {}).get('code')=='REVIEW_CONTEXT_OVERFLOW'
            and newest['error'] is None and newest['subsequent_call_received_all_bytes'] and newest['reviewer_invoked']
            and newest.get('reviewer_packet_margin',-1)>=0 and newest['required_check_results']=={'C-readiness':True,'C-known-regression':True})
    fixture=revision.load_revision(args.fixture_revision)
    # The loader already proves the complete decoded object equals v2 before execution.
    result={'evidence_class':'OFFLINE_INSTALLED_RUNTIME_TRANSPORT_GATE','passed':bool(passed),'live_inference':False,'qualification_exported':False,'reviewer_capability_qualified':False,
            'transport_script_sha256':revision.sha(Path(__file__).read_bytes()),'loader_sha256':revision.sha(Path(revision.__file__).read_bytes()),'implementation_contract':__import__('mark2.dispatch',fromlist=['ROLE_OUTPUT']).ROLE_OUTPUT['implementer'],'fixture_revision':args.fixture_revision,'fixture_manifest_ref':fixture['manifest_ref'],'installation':installed,'installed_module':mark2.__file__,
            'context_ceiling':40000,'output_reserve':8192,'worker_envelope_limit':48000,'reviewer_packet_limit':48000,
            'parsed_case_data_equivalent':True,'reviewer_snapshot_basis':'v4 includes 5 behavior-oriented worker tests plus extra source helper; measured headroom is bounded, not unlimited future output coverage','results':results}
    if args.fixture_revision == 'readiness/v4':
        result['passed']=revision.transport_gate_passes(result,fixture,installed)
        passed=result['passed']
    args.output.parent.mkdir(parents=True,exist_ok=True);args.output.write_text(json.dumps(result,indent=2,sort_keys=True)+'\n');args.output.chmod(0o600)
    print(json.dumps({'evidence':str(args.output),'passed':passed,'lanes':[{'revision':x['revision'],'error':x['error'],'delivered':x['subsequent_call_received_all_bytes'],'reviewer_packet_bytes':x.get('reviewer_packet_bytes'),'reviewer_margin':x.get('reviewer_packet_margin'),'provider_calls':x['provider_calls']} for x in results],'live_inference':False}))
    return 0 if passed else 3


def traceback_iter(tb):
    while tb is not None:
        yield tb
        tb=tb.tb_next


if __name__=='__main__':
    raise SystemExit(main())
