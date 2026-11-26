from pathlib import Path
import argparse,subprocess,json,os,sys,time,hashlib,runpy,datetime
p=argparse.ArgumentParser();p.add_argument('label');p.add_argument('--cwd',default='/Users/shurley/Documents/AgentNexus');p.add_argument('--timeout',type=int,default=1200);p.add_argument('command',nargs=argparse.REMAINDER);args=p.parse_args();argv=args.command
if argv and argv[0]=='--':argv=argv[1:]
root=Path('/Users/shurley/Documents/AgentNexus');out=root/'docs/research/mark2-review-2026-11-04/m0-maintenance-2026-11-05';log=out/(args.label+'.log');meta=out/(args.label+'.json')
if log.exists() or meta.exists():raise SystemExit('Preserve prior evidence: choose a fresh label')
identity=runpy.run_path(str(root/'mark 2/scripts/source_tree_hash.py'))['source_tree_hash'];before=identity(root/'mark 2')
record={'command_argv':argv,'cwd':args.cwd,'environment':{k:os.environ.get(k) for k in ['MARK2_DOCKER_IMAGE','MARK2_TRANSPORT_BUNDLE']},'source_before':before,'started_at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'timeout_seconds':args.timeout}
t=time.monotonic()
with log.open('w') as stream:
 stream.write(json.dumps(record)+'\n');stream.flush()
 try:result=subprocess.run(argv,cwd=args.cwd,stdout=stream,stderr=subprocess.STDOUT,timeout=args.timeout);code=result.returncode
 except subprocess.TimeoutExpired:code=124
record.update(exit_code=code,elapsed_seconds=time.monotonic()-t,source_after=identity(root/'mark 2'),log=str(log));meta.write_text(json.dumps(record,indent=2));print(json.dumps(record));raise SystemExit(code)
