from __future__ import annotations

import argparse, json
from pathlib import Path
from .budget import BudgetManager, DailyCapExceeded
from .evolution import EvolutionManager
from .jobs import JobManager
from .orchestrator import Orchestrator
from .providers.registry import PROVIDERS, build_provider, is_live
from .secrets import SecretStore
from .skills import SkillLibrary
from .state_store import StateStore
from .util import load_json
from .validation import validate_tree

def root(): return Path(__file__).resolve().parent.parent
def runtime():
    p=root()/'.daily-coder'; p.mkdir(exist_ok=True); return p

def _orchestrator(args, store):
    config=load_json(root()/'config/default.json')
    secrets=SecretStore(runtime()/'secrets.json')
    name=getattr(args,'provider','mock')
    live=is_live(name)
    if live and config.get("require_live_flag",True) and not getattr(args,'live',False):
        raise SystemExit(f"provider '{name}' spends real credits; re-run with --live to confirm")
    provider=build_provider(name,config=config,secrets=secrets,
                            command=getattr(args,'provider_command',None),
                            endpoint=getattr(args,'provider_endpoint',None))
    return Orchestrator(root(),store,provider,live=live,secrets=secrets,
                        strict_criteria=bool(getattr(args,'strict_criteria',False)))

def _provider_args(parser):
    parser.add_argument('--provider',choices=list(PROVIDERS),default='mock')
    parser.add_argument('--provider-command')
    parser.add_argument('--provider-endpoint')
    parser.add_argument('--live',action='store_true',help='confirm a credit-spending provider')

def main(argv=None):
    ap=argparse.ArgumentParser(prog='daily-coder'); sub=ap.add_subparsers(dest='cmd',required=True)

    run=sub.add_parser('run'); run.add_argument('--request',required=True); run.add_argument('--repo',default='.'); run.add_argument('--strict-criteria',action='store_true'); _provider_args(run)
    resume=sub.add_parser('resume'); resume.add_argument('run_id'); _provider_args(resume)
    status=sub.add_parser('status'); status.add_argument('run_id')
    cancel=sub.add_parser('cancel'); cancel.add_argument('run_id')
    runs=sub.add_parser('runs'); runs.add_argument('--limit',type=int,default=20)
    sub.add_parser('validate'); sub.add_parser('doctor')

    approve=sub.add_parser('approve'); approve.add_argument('run_id')
    approve.add_argument('--kind',default='plan'); approve.add_argument('--actor',default='cli-user')
    approve.add_argument('--plan-hash',help='Exact reviewed plan hash shown by status')
    approve.add_argument('--reject',action='store_true'); approve.add_argument('--note')

    pending=sub.add_parser('pending')

    jobs=sub.add_parser('jobs'); jobs.add_argument('--run-id'); jobs.add_argument('--active',action='store_true')
    job=sub.add_parser('job'); job.add_argument('job_id'); job.add_argument('--cancel',action='store_true')

    secrets_cmd=sub.add_parser('secrets'); secrets_sub=secrets_cmd.add_subparsers(dest='secret_cmd',required=True)
    secrets_sub.add_parser('list')
    s_set=secrets_sub.add_parser('set'); s_set.add_argument('name'); s_set.add_argument('value')
    s_del=secrets_sub.add_parser('delete'); s_del.add_argument('name')

    spend=sub.add_parser('spend'); spend.add_argument('--run-id')
    benchmark=sub.add_parser('benchmark'); benchmark.add_argument('--output')
    benchmark.add_argument('--mode',choices=['mock','live'],default='mock')
    benchmark.add_argument('--baseline')
    benchmark.add_argument('--repeats',type=int,default=1)
    benchmark.add_argument('--gate',action='store_true',
                           help='exit 1 when baseline compare fails routing or >10%% cost regression')
    benchmark.add_argument('--task-dir',action='append',default=[],help='task directory for --mode live')
    benchmark.add_argument('--repo',help='target git repository for --mode live')
    benchmark.add_argument('--host',choices=['codex','agy'],default='codex')
    benchmark.add_argument('--model',default=None)
    benchmark.add_argument('--effort',default='medium')
    benchmark.add_argument('--provider',choices=['mock','command','host'],default='host')
    benchmark.add_argument('--provider-command')
    benchmark.add_argument('--direct-cli-command')
    benchmark.add_argument('--quota-command')
    benchmark.add_argument('--output-dir')
    benchmark.add_argument('--calibrate',action='store_true',help='make one minimal role call per host to record fixed launch tokens')
    benchmark.add_argument('--calibration-file',help='path to calibration JSON file')
    benchmark.add_argument('--max-tokens',type=int,help='abort live run if estimated max tokens exceed this limit')
    benchmark.add_argument('--reserve-pct',type=float,default=20.0,help='minimum remaining quota window percentage to preserve (default: 20)')
    benchmark.add_argument('--live',action='store_true',help='confirm live credit/quota-spending evaluation')
    benchmark.add_argument('--keep-worktrees',action='store_true')
    sub.add_parser('skills')

    cands=sub.add_parser('candidates'); cands.add_argument('--state')
    evaluate=sub.add_parser('evaluate'); evaluate.add_argument('candidate_id')
    evaluate.add_argument('--frozen-command',required=True); evaluate.add_argument('--holdout-command',required=True)
    evaluate.add_argument('--timeout',type=int,default=1800)
    promote=sub.add_parser('promote'); promote.add_argument('candidate_id'); promote.add_argument('--actor',default='cli-user')
    rollback=sub.add_parser('rollback'); rollback.add_argument('candidate_id'); rollback.add_argument('--actor',default='cli-user')

    serve=sub.add_parser('serve'); serve.add_argument('--host'); serve.add_argument('--port',type=int)
    serve.add_argument('--token'); _provider_args(serve)

    gh=sub.add_parser('github'); gh_sub=gh.add_subparsers(dest='github_cmd',required=True)
    gh_clone=gh_sub.add_parser('clone'); gh_clone.add_argument('url'); gh_clone.add_argument('--dest')
    gh_meta=gh_sub.add_parser('repo'); gh_meta.add_argument('url')
    gh_pulls=gh_sub.add_parser('pulls'); gh_pulls.add_argument('url'); gh_pulls.add_argument('--state',default='open')

    a=ap.parse_args(argv); store=StateStore(runtime()/'state.sqlite')
    config=load_json(root()/'config/default.json')

    if a.cmd=='github':
        from .github_remote import (
            GitHubRemoteError,
            clone_github_repo,
            list_pulls,
            parse_github_https_url,
            repo_metadata,
            resolve_github_token,
        )
        secrets=SecretStore(runtime()/'secrets.json')
        token=resolve_github_token(secrets)
        roots=[Path(p).resolve() if Path(p).is_absolute() else (root()/p).resolve()
               for p in config.get('server',{}).get('allowed_repo_roots',['.'])]
        try:
            if a.github_cmd=='clone':
                out=clone_github_repo(a.url, allowed_roots=roots, dest=Path(a.dest) if a.dest else None, token=token)
            elif a.github_cmd=='repo':
                owner,repo,_=parse_github_https_url(a.url)
                out=repo_metadata(owner,repo,token=token)
            else:
                owner,repo,_=parse_github_https_url(a.url)
                out=list_pulls(owner,repo,state=a.state,token=token)
        except GitHubRemoteError as exc:
            raise SystemExit(str(exc))
        print(json.dumps(out,indent=2)); return

    if a.cmd=='validate':
        errors=validate_tree(root()); print(json.dumps({'ok':not errors,'errors':errors},indent=2)); raise SystemExit(bool(errors))
    if a.cmd=='doctor':
        print(json.dumps({'python':'ok','tree_errors':validate_tree(root()),'runtime':str(runtime()),
                          'providers':list(PROVIDERS),'secrets':SecretStore(runtime()/'secrets.json').list()},indent=2)); return
    if a.cmd in {'cancel','status','approve','resume'}:
        try: selected_run=store.get(a.run_id)
        except KeyError:
            print(json.dumps({'ok':False,'error':'run_not_found','run_id':a.run_id,
                              'detail':'Use daily-coder runs to list actual run IDs.'}))
            return 3
    if a.cmd=='cancel':
        print(json.dumps(store.request_cancel(a.run_id),indent=2)); return 0
    if a.cmd=='status':
        row=selected_run
        row['pending_approvals']=[x for x in store.pending_approvals() if x['run_id']==a.run_id]
        row['jobs']=store.jobs(a.run_id)
        if row['status']=='WAITING_HUMAN' and row.get('plan_hash') and any(
                approval['kind']=='plan' and approval['subject_hash']==row['plan_hash']
                for approval in row['pending_approvals']):
            row['next_action']={'kind':'approve_plan','plan_hash':row['plan_hash'],
                                'command':f'daily-coder approve {a.run_id} --kind plan --plan-hash {row["plan_hash"]} --actor HUMAN_NAME'}
        elif row['status']=='RECONCILIATION_REQUIRED':
            row['next_action']={'kind':'inspect_recovery','detail':'Do not resume; inspect the unresolved operation and exposure through the supervised recovery interface.'}
        elif row['status']=='ACTIVE':
            row['next_action']={'kind':'resume','command':f'daily-coder resume {a.run_id}'}
        print(json.dumps(row,indent=2,default=str)); return
    if a.cmd=='runs':
        print(json.dumps(store.list_runs(a.limit),indent=2,default=str)); return
    if a.cmd=='pending':
        print(json.dumps(store.pending_approvals(),indent=2,default=str)); return
    if a.cmd=='approve':
        row=selected_run
        if (a.kind!='plan' or row['status']!='WAITING_HUMAN' or not row.get('plan_hash')
                or (a.plan_hash is not None and a.plan_hash!=row['plan_hash'])
                or store.approval_state(a.run_id,'plan',row.get('plan_hash'))!='pending'):
            print(json.dumps({'ok':False,'error':'approval_unavailable','run_id':a.run_id,
                              'detail':'No matching pending reviewed plan exists; inspect daily-coder status.'}))
            return 3
        ok=store.decide_approval(a.run_id,a.kind,row['plan_hash'],'rejected' if a.reject else 'approved',a.actor,a.note)
        print(json.dumps({'run_id':a.run_id,'kind':a.kind,'decided':ok,
                          'plan_hash':row['plan_hash'],
                          'state':store.approval_state(a.run_id,a.kind,row['plan_hash'])},indent=2)); return
    if a.cmd=='jobs':
        print(json.dumps(store.jobs(a.run_id,a.active),indent=2,default=str)); return
    if a.cmd=='job':
        manager=JobManager(store,runtime()/'jobs')
        result=manager.cancel(a.job_id) if a.cancel else manager.poll(a.job_id)
        print(json.dumps(result,indent=2,default=str)); return
    if a.cmd=='secrets':
        store_s=SecretStore(runtime()/'secrets.json')
        if a.secret_cmd=='list': print(json.dumps(store_s.list(),indent=2))
        elif a.secret_cmd=='set': print(json.dumps(store_s.set(a.name,a.value),indent=2))
        else: print(json.dumps({'deleted':store_s.delete(a.name)},indent=2))
        return
    if a.cmd=='spend':
        import datetime
        budget=BudgetManager(load_json(root()/'config/budgets.json'),store,
                             pricing=load_json(root()/'config/pricing.json'),limits=config.get('limits',{}))
        report=budget.report(a.run_id) if a.run_id else {'today':store.spend(datetime.date.today().isoformat()),
                                                         'limits':config.get('limits',{})}
        print(json.dumps(report,indent=2,default=str)); return
    if a.cmd=='benchmark':
        if a.calibrate:
            if config.get("require_live_flag",True) and not a.live:
                raise SystemExit("calibration makes one live minimal call per host; re-run with --live to confirm")
            from .live_benchmark import calibrate_host, default_calibration_path
            cal_path=a.calibration_file or str(default_calibration_path(root()))
            result=calibrate_host(a.host,a.model,effort=a.effort,output_path=cal_path)
            print(json.dumps(result,indent=2,default=str))
            return
        if a.mode=='live':
            if not a.task_dir:
                raise SystemExit("--mode live requires at least one --task-dir")
            if a.provider!='mock' and config.get("require_live_flag",True) and not a.live:
                raise SystemExit(f"live paired benchmark with provider '{a.provider}' spends real quota; re-run with --live to confirm")
            from .live_benchmark import default_calibration_path, run_live_benchmark
            cal_path=a.calibration_file or str(default_calibration_path(root()))
            report=run_live_benchmark(
                root(),a.task_dir,repo=a.repo,host=a.host,model=a.model,effort=a.effort,
                provider_name=a.provider,provider_command=a.provider_command,
                direct_cli_command=a.direct_cli_command,quota_command=a.quota_command,
                output_dir=a.output_dir or a.output,live=a.live,keep_worktrees=a.keep_worktrees,
                max_tokens=a.max_tokens,calibration_file=cal_path,reserve_pct=a.reserve_pct,
            )
            print(json.dumps(report,indent=2,default=str))
            return
        from .benchmark import run_benchmark, baseline_gate_failures, exit_code_for_gate
        report=run_benchmark(root(),a.output,a.baseline,a.repeats)
        print(json.dumps(report,indent=2,default=str))
        if a.gate:
            if not a.baseline:
                raise SystemExit("--gate requires --baseline")
            failures=baseline_gate_failures(report)
            if failures:
                for line in failures:
                    print(f"benchmark gate: {line}", flush=True)
                raise SystemExit(exit_code_for_gate(report))
        return
    if a.cmd=='skills':
        print(json.dumps(SkillLibrary(root()/'skills').index(),indent=2)); return
    if a.cmd=='candidates':
        print(json.dumps(store.candidates(a.state),indent=2,default=str)); return
    if a.cmd=='evaluate':
        verdict=EvolutionManager(root(),store).evaluate_commands(a.candidate_id,a.frozen_command,a.holdout_command,a.timeout)
        print(json.dumps({'candidate_id':a.candidate_id,'verdict':verdict},indent=2)); return
    if a.cmd in ('promote','rollback'):
        manager=EvolutionManager(root(),store)
        action=manager.promote if a.cmd=='promote' else manager.rollback
        print(json.dumps(action(a.candidate_id,a.actor),indent=2)); return
    if a.cmd=='serve':
        from .server import serve as run_server
        orch=_orchestrator(a,store)
        server_cfg=config.get('server',{})
        run_server(store,orch,root(),host=a.host or server_cfg.get('host','127.0.0.1'),
                   port=a.port or server_cfg.get('port',8765),token=a.token,
                   auth_required=server_cfg.get('auth_required',True)); return

    if a.cmd=='resume' and selected_run['status']=='RECONCILIATION_REQUIRED':
        print(json.dumps({'ok':False,'error':'reconciliation_required','run_id':a.run_id,
                          'detail':'Inspect recovery; ordinary resume would risk duplicate external work.'}))
        return 3
    orch=_orchestrator(a,store)
    try:
        result=orch.start(a.request,a.repo) if a.cmd=='run' else orch.run(a.run_id)
    except DailyCapExceeded as exc:
        raise SystemExit(f"daily spend cap reached: {exc}")
    result['cost']=orch.budget.report(result['run_id'])
    print(json.dumps(result,indent=2,default=str))
