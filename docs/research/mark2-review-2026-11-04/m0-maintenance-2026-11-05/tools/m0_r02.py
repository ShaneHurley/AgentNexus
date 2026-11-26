from pathlib import Path
p=Path('/Users/shurley/Documents/AgentNexus/mark 2/src/mark2/routing.py');s=p.read_text().replace('import re','import re\nimport json\nimport unicodedata',1)
a=s.index('RISK_PATTERN =');b=s.index('\n\n\ndef select_task_route',a)
s=s[:a]+'''# Whole normalized lexical tokens, including filename stems and path segments.
RISK_RULES = {
 "security": frozenset("auth authenticate authenticates authenticated authenticating authentication authentications authorize authorizes authorized authorizing authorization authorizations security credential credentials secret secrets permission permissions".split()),
 "payment": frozenset("payment payments financial".split()),
 "migration": frozenset("migrate migrates migrated migrating migration migrations".split()),
 "deletion": frozenset("delete deletes deleted deleting deletion deletions".split()),
 "concurrency": frozenset("concurrent concurrently concurrency".split()),
}
RISK_PATTERN = re.compile(r"[^\\W_]+", re.UNICODE)

def risk_evidence(interpretation, paths):
    reasons=[]
    for source,text in [("intent",interpretation),*(("path",path) for path in paths)]:
        normalized=unicodedata.normalize("NFKC",text).casefold()
        tokens=list(RISK_PATTERN.finditer(normalized))
        for index,token in enumerate(tokens):
            word=token.group();rule=next((name for name,words in RISK_RULES.items() if word in words),None)
            end=token.end()
            if index+1<len(tokens) and (word,tokens[index+1].group()) in {("public","api"),("trust","boundary"),("trust","boundaries")}:
                rule="public_api" if word=="public" else "trust_boundary";end=tokens[index+1].end()
            if rule:
                reasons.append(json.dumps({"kind":"risk_rule","rule":rule,"source":source,"source_text":text[:1500],"matched":normalized[token.start():end],"start":token.start(),"end":end,"span_encoding":"NFKC_casefold"},sort_keys=True,separators=(",",":")))
    return list(dict.fromkeys(reasons))
''' +s[b:]
s=s.replace('    if RISK_PATTERN.search(brief["interpretation"] + " " + " ".join(paths)):\n        risk = "high"','    reasons = risk_evidence(brief["interpretation"], paths)\n    if reasons:\n        risk = "high"\n    evidence = list(dict.fromkeys(evidence))\n    require(len(evidence) <= 128, "ROUTE_EVIDENCE_BOUND", "Too much supplied repository evidence")\n    evidence = (evidence + [reason for reason in reasons if reason not in evidence])[:128]')
p.write_text(s)
p=p.parents[2]/'tests/test_risk_classification.py';p.write_text('''"""Independent lexical cases for sensitive routing and historical false positives."""
import json
import pytest
from mark2.intake import brief
from mark2.routing import assess
from .conftest import prepared

def classify(text,paths=(),risk='low'):
 return assess(brief('fixture',text,[{'id':'AC-01','statement':'Requested behavior is observed'}]),paths=paths,risk=risk)

@pytest.mark.parametrize('text',['author','authored','authorship','Edit author-guide.md','Add author metadata','Copyright authority note'])
def test_benign_author_words(text):
 result=classify(text,paths=['docs/author-guide.md'])
 assert result['risk']=='low' and result['repository_evidence']==[]

@pytest.mark.parametrize('text',['auth','authenticate','authenticated','authenticating','authentication','authorize','authorized','authorizing','authorization','credentials','secrets','permissions','payment','payments','migrate','migrating','migration','delete','deleting','deletion','concurrent','concurrency','public API','public_api','trust-boundary','trust boundaries','SECURITY','ＡＵＴＨ'])
def test_explicit_risk_inflections(text):
 result=classify('One-line change to '+text)
 assert result['risk']=='high' and result['effort_intent']=='high'
 reason=json.loads(result['repository_evidence'][0]);assert reason['kind']=='risk_rule' and reason['source']=='intent'

@pytest.mark.parametrize('path',['auth.py','src/auth/login.py','src\\\\auth\\\\login.py','AUTH.py','src/authentication_test.py','payments/handler.py','db/migrations/001.py','concurrency-test.py','public-api.md','trust_boundary.py'])
def test_sensitive_paths(path):
 result=classify('Update authored note',paths=[path]);assert result['risk']=='high'
 reason=json.loads(result['repository_evidence'][0]);assert reason['source']=='path' and reason['source_text']==path

def test_mixed_and_explicit_risk_never_downgrades():
 assert classify('authored permissions guide')['risk']=='high'
 assert classify('author',risk='high')['risk']=='high'
 assert classify('author',risk='medium')['risk']=='medium'

def test_fresh_author_fixture_no_longer_hits_historical_route_downgrade(project):
 # A fresh task/plan, never a rewrite of the historical qualification record.
 from mark2.runtime import Runtime
 from mark2.state import Store
 runtime=Runtime(Store(project))
 started=runtime.start('Update authored documentation',[{'id':'AC-01','statement':'Documentation is updated'}],paths=['value.txt'],size='S',risk='low')
 assert started['route']['risk']=='low' and started['route']['selected_workflow']=='compact'
''')
