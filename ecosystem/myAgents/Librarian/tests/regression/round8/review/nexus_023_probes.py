import sys,os,json,tempfile,time
from pathlib import Path
from datetime import datetime,timezone
sys.path.insert(0,str(Path(sys.argv[1]).resolve()))
from librarian.api import Librarian
from librarian.store import init
from librarian.config import policy_for
from librarian.records import handoff

def put(r,p,t):
 f=r/p;f.parent.mkdir(parents=True,exist_ok=True);f.write_text(t);return f

def setup(r,files):
 for p,t in files.items():put(r,p,t)
 init(r,'demo',policy_for());a=Librarian('demo');a.scan(True);return a

def hit(a,q,p=None):return next(h for h in a.search(q)['hits'] if p is None or h['path']==p)
def pack(a,q='harrier',recipe='current_state',**kw):
 p=a.context(q,recipe,8192,**kw);return {k:p.get(k) for k in ('coverage','gaps','evidence','tasks','timeline','handoff_freshness','inventory','supersession')}
def obs(a,r,h,command='pytest',outcome='passed',skip=0,logtext='1 passed',started=None,ended=None,env='local',report_argv=None):
 now=datetime.now(timezone.utc).isoformat();log=put(r.parent,'run.log',logtext)
 report=dict(outcome=outcome,exit_code=0 if outcome=='passed' else 1,runner='pytest',started=started or now,ended=ended or now,collected=1+skip,executed=1,passed=int(outcome=='passed'),failed=int(outcome=='failed'),errors=0,skipped=skip,attested=True)
 if report_argv is not None:report['argv']=report_argv
 return a.observe(h['document_id'],h['revision_id'],command,env,logtext,report=report,log=str(log))
def hand(a,goal='harrier',n='execute old plan',refs=None,**kw):return handoff(a.ws,dict(project='p',goal=goal,next=n,refs=refs if refs is not None else ['p/old.md'],**kw),str(time.time_ns()))
def obsolete_handoff(r):
 a=setup(r,{'p/old.md':'harrier old plan','p/new.md':'harrier replacement'});hand(a);a.relate(hit(a,'replacement')['revision_id'],hit(a,'old')['revision_id'],'supersedes','reviewed');return pack(a,'resume p','continuation',project='p')
def suite_mask(r):
 a=setup(r,{'p/tests/test_a.py':'harrier test'});h=hit(a,'harrier');obs(a,r,h,'pytest integration','failed',logtext='1 failed');before=pack(a,project='p');obs(a,r,h,'pytest unit');return {'before':before,'after':pack(a,project='p')}
def all_but_one_skipped(r):
 a=setup(r,{'p/tests/test_a.py':'harrier test'});obs(a,r,hit(a,'harrier'),skip=999);return pack(a,project='p')
def contradictory_log(r):
 a=setup(r,{'p/tests/test_a.py':'harrier test'});o=obs(a,r,hit(a,'harrier'),logtext='0 tests collected; 10 failed; no tests executed',report_argv=['echo','not a test']);return {'observation':o,'packet':pack(a,project='p')}
def review_revives_later(r):
 a=setup(r,{'p/old.md':'harrier obsolete','p/new.md':'harrier replacement'});o=hit(a,'obsolete');a.relate(hit(a,'replacement')['revision_id'],o['revision_id'],'supersedes','reviewed');a.review(o['document_id'],o['revision_id'],'approved','review while replacement active');before=hit(a,'obsolete');(r/'p/new.md').unlink();a.scan(True);return {'before':before['authority'],'after':hit(a,'obsolete')['authority'],'packet':pack(a,project='p')}
def closed_task_reopens(r):
 a=setup(r,{'p/old.md':'harrier plan'});hand(a,task_id='T1',status='done',n='finished');hand(a,task_id='T1',n='repeat completed work');return pack(a,'resume p','continuation',project='p')
def same_goal_choices(r):
 a=setup(r,{'p/old.md':'harrier plan'});hand(a,task_id='T1',n='first');hand(a,task_id='T2',n='second');return pack(a,'resume p','continuation',project='p')
def no_ref_next(r):
 a=setup(r,{'p/old.md':'harrier plan'});hand(a,refs=[],n='execute unverified instruction');return pack(a,'resume p','continuation',project='p')
def blocked_task(r):
 a=setup(r,{'p/old.md':'harrier plan'});hand(a,status='blocked',blocker='waiting for approval',n='deploy anyway');return pack(a,'resume p','continuation',project='p')
def inverse_edge(r):
 a=setup(r,{'p/specs/plan.md':'harrier required','p/src/a.py':'def kestrel(): pass'});a.relate(hit(a,'kestrel')['revision_id'],hit(a,'harrier')['revision_id'],'implements','reviewed');return pack(a,project='p')
def cross_project(r):
 a=setup(r,{'p/old.md':'harrier plan','beta/plan.md':'kestrel evidence'});hand(a,refs=['beta/plan.md']);return a.search('kestrel',project='p')
def identifier(r):
 a=setup(r,{'p/src/a.py':'def calculateUserScore(): pass','p/note.md':'calculate user score unrelated'});return a.search('calculate user score')
def metadata_false_fresh(r):
 a=setup(r,{'p/specs/plan.md':'harrier proposal','p/other.md':'old invisible'});f=r/'p/other.md';s=f.stat();f.write_text('new opposing evidence with much longer content');os.utime(f,ns=(s.st_atime_ns,s.st_mtime_ns));return pack(a,project='p')
def future_run(r):
 from datetime import timedelta
 a=setup(r,{'p/tests/test_a.py':'harrier test'});future=(datetime.now(timezone.utc)+timedelta(seconds=200)).isoformat();o=obs(a,r,hit(a,'harrier'),started=future,ended=future);return {'observation':o,'packet':pack(a,project='p')}
def edited_old(r):
 a=setup(r,{'p/old.md':'harrier obsolete','p/new.md':'harrier replacement'});a.relate(hit(a,'replacement')['revision_id'],hit(a,'obsolete')['revision_id'],'supersedes','reviewed');put(r,'p/old.md','harrier obsolete\n ');a.scan(True);return {'authority':hit(a,'obsolete')['authority'],'packet':pack(a,project='p')}
CASES=[obsolete_handoff,suite_mask,all_but_one_skipped,contradictory_log,review_revives_later,closed_task_reopens,same_goal_choices,no_ref_next,blocked_task,inverse_edge,cross_project,identifier,metadata_false_fresh,future_run,edited_old]
results={}
for fn in CASES:
 with tempfile.TemporaryDirectory(prefix='nexus023-') as tmp:
  root=Path(tmp)/'root';root.mkdir();os.environ['LIBRARIAN_HOME']=str(Path(tmp)/'state')
  try:results[fn.__name__]=fn(root)
  except Exception as e:results[fn.__name__]={'error':type(e).__name__,'code':getattr(e,'code',None),'message':str(e)}
print(json.dumps(results,indent=2))
