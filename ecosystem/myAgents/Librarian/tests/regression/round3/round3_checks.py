#!/usr/bin/env python3
"""Independent read-only trial gates. Run with the candidate's Python.
Usage: python round3_checks.py /path/to/nexus-librarian [--output results.json]
No original files are modified; each test uses its own temporary workspace.
"""
import argparse, json, os, sys, tempfile, platform
from pathlib import Path
from unittest.mock import patch

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('candidate', type=Path)
parser.add_argument('--output', type=Path)
args = parser.parse_args()
sys.path.insert(0, str(args.candidate.resolve()))
from librarian.api import Librarian
from librarian.store import init
from librarian.config import policy_for
from librarian.records import handoff
from librarian.common import Error


def paths(packet):
    return [e['path'] for e in packet['evidence'] if e['source_type']=='file']

def search_paths(app, project):
    return [e['path'] for e in app.search('needle',project=project)['hits']]

def brief(packet):
    return {k:packet[k] for k in ('coverage','gaps','evidence','handoff_freshness') if k in packet}

def observe(app, deps=None):
    h=app.search('needle',authority='test_source')['hits'][0]
    return app.observe(h['document_id'],h['revision_id'],'pytest','synthetic fixture','PASS',dependencies=deps)

def has_pass(p):
    return any(e['source_type']=='outcome' and e['quote']=='PASS' for e in p['evidence'])

def collision(a,put):
    actual={p:search_paths(a,p) for p in ('alpha-beta','alpha_beta')}
    return actual == {'alpha-beta':['alpha-beta/a.md'],'alpha_beta':['alpha_beta/b.md']},actual

def alias(a,put):
    a.project_alias('beta','alpha');put('beta/b.md','needle beta');a.scan(True)
    try: actual=search_paths(a,'beta')
    except Error as e:return e.code in ('CONFLICT','INVALID'),{'code':e.code,'message':str(e)}
    return actual==['beta/b.md'],actual

def lockfile(a,put):
    observation=observe(a);before=a.context('needle','current_state',8192)
    put('requirements.lock','changed version');after=a.context('needle','current_state',8192)
    return observation['verification']=='verified' and has_pass(before) and not has_pass(after) and 'stale_test_result' in after['gaps'], {'observation':observation,'before':brief(before),'after':brief(after)}

def expansion(a,put):
    observe(a,['src/code.py']);p=a.context('needle','current_state',8192)
    put('src/code.py','modified')
    try: c=a.expand(p['packet_id'],'unrelated',8192)
    except Error as e:return has_pass(p) and e.code=='STALE',{'parent':brief(p),'code':e.code,'message':str(e)}
    return has_pass(p) and 'stale_test_result' in c['gaps'],{'parent':brief(p),'child':brief(c)}

def supersede(a,put):
    old,new,other=[a.search(t)['hits'][0]['revision_id'] for t in ('oldtoken','newtoken','othertoken')]
    a.relate(new,old,'supersedes','replacement');a.relate(other,old,'references','prior design')
    p=a.context('othertoken','current_state',8192,project='alpha')
    return 'alpha/old.md' not in paths(p),brief(p)

def intent(a,put):
    handoff(a.ws,{'project':'alpha','goal':'needle','next':'deploy to production','refs':[]},'h')
    p=a.context('resume alpha','continuation',8192)
    return p['coverage']['next']!='satisfied' and 'unverified_intent' in p['gaps'],brief(p)

def roles(a,put):
    p=a.context('needle','current_state',8192,project='alpha')
    slots={e.get('path'):e['slot'] for e in p['evidence']}
    return slots.get('alpha/src/service.py')=='implementation' and slots.get('alpha/tests/test_service.py')=='tests',brief(p)

def rare(a,put):
    p=a.context('needle architecture typo','current_state',8192,project='alpha')
    return {'alpha/spec.md','alpha/implementation.md'}<=set(paths(p)),brief(p)

def rootmap(a,put):
    a.project_root('docs/feature','alpha');m=a.map();s=Path(m['index']).read_text()
    return '[alpha](' in s and search_paths(a,'alpha')==['docs/feature/a.md'],{'index':s,'search':search_paths(a,'alpha')}

def stale_ref(a,put):
    handoff(a.ws,{'project':'alpha','goal':'needle','next':'deploy','refs':['alpha/other.md']},'h')
    put('alpha/other.md','modified')
    try:p=a.context('needle alpha','continuation',8192)
    except Error as e:return False,{'code':e.code,'message':str(e)}
    return 'handoff_references_changed' in p['gaps'] and p['coverage']['next']!='satisfied' and 'alpha/a.md' in paths(p),brief(p)

CASES=[
 ('R3-01','critical','canonical name collision',{'alpha-beta/a.md':'needle','alpha_beta/b.md':'needle'},collision),
 ('R3-02','critical','alias shadows new project',{'alpha/a.md':'needle alpha'},alias),
 ('R3-03','high','lockfile mutation',{'tests/test.py':'needle','src/code.py':'needle','requirements.lock':'old version'},lockfile),
 ('R3-04','high','stale ancestor outcome',{'tests/test.py':'needle','src/code.py':'dependency','docs/other.md':'unrelated'},expansion),
 ('R3-05','high','superseded linked evidence',{'alpha/old.md':'oldtoken obsolete','alpha/new.md':'newtoken approved replacement','alpha/other.md':'othertoken current'},supersede),
 ('R3-06','high','unverified next action',{'alpha/a.md':'needle'},intent),
 ('R3-07','high','nested source roles',{'alpha/src/service.py':'needle implementation','alpha/tests/test_service.py':'needle test','alpha/specs/req.md':'needle requirement'},roles),
 ('R3-08','high','rare term suppression',{'alpha/spec.md':'needle architecture requirements','alpha/implementation.md':'needle architecture implementation','alpha/misc.md':'typo glossary'},rare),
 ('R3-09','medium','map ignores reviewed root',{'docs/feature/a.md':'needle'},rootmap),
 ('R3-10','medium','unselected stale handoff reference',{'alpha/a.md':'needle','alpha/other.md':'old'},stale_ref),
]
results=[]
for id,severity,name,files,fn in CASES:
    with tempfile.TemporaryDirectory(prefix='nexus-r3-') as d:
        root=Path(d).resolve()/'root';root.mkdir()
        def put(p,s):
            f=root/p;f.parent.mkdir(parents=True,exist_ok=True);f.write_text(s,encoding='utf-8')
        with patch.dict(os.environ,{'LIBRARIAN_HOME':str(root.parent/'state')}):
            for p,s in files.items():put(p,s)
            try:
                init(root,'demo',policy_for());a=Librarian('demo');a.scan(True)
                ok,evidence=fn(a,put)
                status='PASS' if ok else 'FAIL'
            except Exception as e:
                status='ERROR';evidence={'type':type(e).__name__,'code':getattr(e,'code',None),'message':str(e)}
        results.append(dict(id=id,severity=severity,name=name,status=status,evidence=evidence))
        print(id,status,name)
summary={'python':platform.python_version(),'platform':platform.platform(),'candidate':str(args.candidate.resolve()),'counts':{s:sum(r['status']==s for r in results) for s in ('PASS','FAIL','ERROR')},'results':results}
if args.output:args.output.write_text(json.dumps(summary,indent=2)+'\n')
print(summary['counts'])
sys.exit(0 if all(r['status']=='PASS' for r in results) else 1)
