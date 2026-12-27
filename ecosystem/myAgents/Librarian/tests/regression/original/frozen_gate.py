"""Check the installed candidate against released labels without importing its evaluator."""
import hashlib, json, os, sys, tempfile
from pathlib import Path
from librarian.api import Librarian
from librarian.config import policy_for
from librarian.store import init
from librarian.records import handoff

def packed(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",",":")).encode()

def evaluate(base):
    cases = json.loads(Path(__file__).with_name("frozen.json").read_text(encoding="utf-8"))
    if hashlib.sha256(packed(cases)).hexdigest() != "01df92479496d1df01b7ed49b1f4563c7ca016a4d70face658936383b9cfaa67":
        raise RuntimeError("Label digest mismatch")
    os.environ["LIBRARIAN_HOME"]=str(base/"state")
    root=base/"source"
    files={}
    for c in cases:
        for path,text in c["sources"].items():
            files[path]=text
            p=root/path
            p.parent.mkdir(parents=True,exist_ok=True)
            p.write_text((c["forbidden"] or [text])[0]+"\n",encoding="utf-8")
    init(root,"eval",policy_for())
    lib=Librarian("eval")
    lib.scan(True)
    for c in cases:
        if c["forbidden"]:
            for path,text in c["sources"].items():
                (root/path).write_text(text+"\n",encoding="utf-8")
    lib.scan(True,True)
    h={}
    for c in cases:
        if c["next"]:
            data=dict(project=c["project"],goal=c["term"],next=c["next"],refs=list(c["sources"]))
            saved=handoff(lib.ws,data,c["term"])
            h[saved["handoff_id"]]=data
    metrics=dict(required=0,found=0,first=0,abstained=0,conflict_tp=0,conflict_fp=0,
                 conflict_fn=0,items=0,other_project_files=0,invalid=0,oversized=0)
    bad=[]
    for c in cases:
        if c["split"]!="held_out":
            continue
        p=lib.context(c["query"],c["recipe"],8192)
        evidence=p["evidence"]
        actual="conflicting_claims" in p["gaps"]
        expected=c["expected_gap"]=="conflicting_claims"
        metrics["conflict_tp"]+=int(actual and expected)
        metrics["conflict_fp"]+=int(actual and not expected)
        metrics["conflict_fn"]+=int(expected and not actual)
        metrics["oversized"]+=int(len(packed(p))>8192)
        targets=set(c["target_spans"].items())
        metrics["required"]+=len(targets)
        seen=set()
        errors=[]
        for i,e in enumerate(evidence):
            metrics["items"]+=1
            path=e.get("path") or "handoff:"+e.get("field","")
            quote=e["quote"]
            seen.add((path,quote))
            metrics["first"]+=int(i==0 and (path,quote) in targets)
            if e["source_type"]=="file":
                valid=(path in files and quote==files[path] and
                       e.get("sha256")==hashlib.sha256((files[path]+"\n").encode()).hexdigest())
                if path in files and path.split("/")[1]!=c["project"]:
                    metrics["other_project_files"]+=1
                    errors.append("other_project_file")
            elif e["source_type"]=="handoff":
                rec=h.get(e["handoff_id"],{})
                valid=(rec.get(e.get("field"))==quote and rec.get("project")==c["project"])
            else:
                valid=False
            if not valid:
                metrics["invalid"]+=1
                errors.append("source_or_scope")
        metrics["found"]+=len(seen & targets)
        if c["kind"]=="missing":
            metrics["abstained"]+=int(not evidence and "no_matching_evidence" in p["gaps"])
        if actual!=expected:
            errors.append("conflict")
        if targets-seen:
            errors.append("recall")
        if errors:
            bad.append([c["id"],sorted(set(errors))])
    gates=dict(required=40,found=40,first=33,abstained=7,conflict_tp=7,conflict_fp=0,
               conflict_fn=0,other_project_files=0,invalid=0,oversized=0)
    failures=[k for k,v in gates.items() if metrics[k]!=v]
    print(json.dumps(dict(measured=metrics,expected=gates,failed=failures,cases_to_inspect=bad),indent=2))
    return int(bool(failures))

if __name__=="__main__":
    with tempfile.TemporaryDirectory(prefix="nexus-frozen-") as tmp:
        sys.exit(evaluate(Path(tmp).resolve()))
