"""Functional release probes. Run with the installed kit's python -IB in a disposable environment."""
import json, os, shlex, subprocess, sys, tempfile
from pathlib import Path
from librarian.api import Librarian
from librarian.config import policy_for
from librarian.store import init
from librarian.common import Error
from librarian.records import handoff

tests=[]
def case(f):
    tests.append(f)
    return f

def library(name, files, **opts):
    root=BASE/name
    for p,v in files.items():
        dst=root/p
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_text(v, encoding="utf-8")
    init(root, name, policy_for(**opts))
    app=Librarian(name)
    stats=app.scan(True)
    if stats["counts"]["indexed"]!=len(files):
        raise RuntimeError("setup did not index all fixture sources")
    return app,root

def cli(workspace,*args):
    return subprocess.run([sys.executable,"-IB","-m","librarian",*map(str,args),"--workspace",workspace],
        capture_output=True,text=True,timeout=30)

def printed_get(name, generation):
    found=cli(name,"search","Peregrine","--generation",generation)
    command=next(line.strip() for line in found.stdout.splitlines() if "librarian get " in line)
    argv=shlex.split(command)
    if argv[0:2]!=["librarian","get"]:
        raise RuntimeError("Unrecognized evidence command")
    return subprocess.run([sys.executable,"-IB","-m","librarian",*argv[1:],"--json"],
        capture_output=True,text=True,timeout=30), "--generation" in argv

@case
def historical_role():
    a,_=library("role",{"specs/plan.md":"Peregrine decision"},retain_mib=1)
    hit=a.search("Peregrine")["hits"][0]
    a.review(hit["document_id"],hit["revision_id"],"approved","later acceptance")
    old=a.search("Peregrine",generation=hit["generation"])["hits"][0]
    p,pinned=printed_get("role",hit["generation"])
    fetched=json.loads(p.stdout)["data"]
    return (fetched["authority"]==old["authority"] and fetched["generation"]==old["generation"],
        dict(historical=old["authority"],followed=fetched["authority"],generation_in_command=pinned))

@case
def historical_bytes():
    a,r=library("hist",{"specs/plan.md":"Peregrine initial"},retain_mib=1)
    g=a.status()["generation"]
    (r/"specs/plan.md").write_text("Peregrine revised")
    a.scan(True,True)
    p,pinned=printed_get("hist",g)
    got=json.loads(p.stdout)
    hit=a.search("Peregrine",generation=g)["hits"][0]
    control=a.get(hit["document_id"],hit["revision_id"],hit["chunk_id"],g)["quote"]
    return (p.returncode==0 and got["data"]["quote"]==control,
        dict(exit=p.returncode,generation_in_command=pinned,explicit_get=control,error=got["error"]))

@case
def changed_registration_reference():
    a,r=library("queue",{"notes/report.md":"Results from before","specs/inputs.md":"Revision A"})
    before=a.search("revision")["hits"][0]["revision_id"]
    job=a.register("notes/report.md",{"refs":["specs/inputs.md"],"project":"cobalt"},"key1")
    (r/"specs/inputs.md").write_text("Revision B")
    try:
        a.run_job(job["job_id"])
    except Error as e:
        return e.code in ("CONFLICT","STALE"),dict(explicit_error=e.code)
    with a.ws.database() as db:
        refs=json.loads(db.execute("SELECT refs FROM artifacts WHERE job=?",(job["job_id"],)).fetchone()[0])
    after=a.search("revision")["hits"][0]["revision_id"]
    return (refs[0]["revision_id"]==before,
        dict(recorded_original=refs[0]["revision_id"]==before,recorded_replacement=refs[0]["revision_id"]==after))

@case
def registered_project_search():
    a,r=library("projects",{"reports/experiment.md":"Meadowlark analysis"})
    job=a.register("reports/experiment.md",{"project":"cobalt","status":"draft"},"key2")
    a.run_job(job["job_id"])
    found=a.search("Meadowlark",project="cobalt")["hits"]
    return len(found)==1,dict(state=a.job_status(job["job_id"])["state"],unfiltered=len(a.search("Meadowlark")["hits"]),filtered=len(found))

@case
def aggregate_test_coverage():
    a,r=library("aggregate",{"tests/test_a.py":"# Osprey tests A","tests/test_b.py":"# Osprey tests B"})
    h=a.search("Osprey")["hits"][0]
    a.observe(h["document_id"],h["revision_id"],"test a only","fixture","passed A only")
    p=a.context("Osprey","current_state",8192)
    sources={i["path"] for i in p["evidence"] if i["source_type"]=="file"}
    return (len(sources)==2 and p["coverage"]["tests"]!="satisfied",
        dict(test_files=len(sources),runs=1,coverage=p["coverage"]["tests"],gaps=p["gaps"]))

@case
def restored_registration_retry():
    from librarian.backup import restore
    a,r=library("replay",{"progress.md":"Wagtail log"})
    args=("progress.md",{"producer":"fixture"},"retry1")
    first=a.register(*args)
    dest=BASE/"snapshot"
    a.backup(dest)
    orig=os.environ["LIBRARIAN_HOME"]
    try:
        os.environ["LIBRARIAN_HOME"]=str(BASE/"restored")
        restore(dest,"replay",r)
        b=Librarian("replay")
        try: again=b.register(*args)
        except Error as e:
            return e.code in ("CONFLICT","STALE"),dict(explicit_error=e.code)
        st=b.job_status(again["job_id"])
        return st["state"]!="failed",dict(reused_old_job=again["job_id"]==first["job_id"],state=st["state"],error=st["error"])
    finally: os.environ["LIBRARIAN_HOME"]=orig

@case
def map_pagination():
    a,r=library("pages",{f"reports/f{i:03}.md":f"Dipper {i}" for i in range(101)})
    page=a.project_map()
    (r/"reports/a000.md").write_text("Dipper new")
    a.scan(True,True)
    try: second=a.project_map(cursor=page["next_cursor"])
    except Error as e:
        return e.code in ("STALE","CONFLICT"),dict(explicit_error=e.code)
    overlap={h["path"] for h in page["entries"]}&{h["path"] for h in second["entries"]}
    return not overlap and page["generation"]==second["generation"],dict(page_generations=[page["generation"],second["generation"]],duplicates=sorted(overlap))

@case
def filing_reviewed_link():
    a,r=library("links",{"docs/inbox/untitled.md":"# Finch notes","notes.md":"Planning cross-reference"})
    target=a.search("Finch")["hits"][0]
    source=a.search("Planning")["hits"][0]
    a.relate(source["revision_id"],target["revision_id"],"references","reviewed citation")
    plan=a.organize("docs/inbox")
    return (not plan["moves"] and bool(plan["blocked"]),
        dict(proposed=len(plan["moves"]),claimed=[i["reference_check"] for i in plan["moves"]],blocked=plan["blocked"]))

@case
def filing_changed_link():
    a,r=library("changes",{"docs/inbox/untitled.md":"# Plover notes","index.md":"Draft index"})
    (r/"index.md").write_text("[Plover](docs/inbox/untitled.md)")
    try: plan=a.organize("docs/inbox")
    except Error as e:
        return e.code=="STALE",dict(explicit_error=e.code)
    a.scan(True,True)
    after=a.organize("docs/inbox")
    return not plan["moves"] and not after["moves"],dict(before_rescan=len(plan["moves"]),after_rescan=len(after["moves"]))

@case
def superseded_current_source():
    a,r=library("versions",{"specs/old.md":"Sandpiper proposes three retries.","specs/new.md":"Sandpiper proposes five retries."})
    hits={h["path"]:h for h in a.search("Sandpiper")["hits"]}
    old,new=hits["specs/old.md"],hits["specs/new.md"]
    for h,role in [(old,"superseded"),(new,"approved")]:
        a.review(h["document_id"],h["revision_id"],role,"fixture decision")
    a.relate(new["revision_id"],old["revision_id"],"supersedes","replacement")
    p=a.context("Sandpiper retries","current_state",8192)
    return ("conflicting_claims" not in p["gaps"] and any(i.get("authority")=="approved" for i in p["evidence"]),
        dict(roles=[i.get("authority") for i in p["evidence"]],gaps=p["gaps"]))

@case
def retained_no_edit_control():
    a,r=library("control",{"specs/alpha.md":"Merlin note"},retain_mib=1)
    g=a.status()["generation"]
    handoff(a.ws,{"project":"merlin","goal":"Merlin","next":"check","refs":["specs/alpha.md"]},"control1")
    h=a.search("Merlin",generation=g)["hits"][0]
    s=a.get(h["document_id"],h["revision_id"],h["chunk_id"],g)
    return s["quote"]=="Merlin note" and s["generation"]==g,dict(quote=s["quote"],generation=s["generation"])

if __name__=="__main__":
    results=[]
    with tempfile.TemporaryDirectory(prefix="librarian-round2-") as tmp:
        BASE=Path(tmp).resolve()
        os.environ["LIBRARIAN_HOME"]=str(BASE/"state")
        for test in tests:
            try:
                ok,details=test()
                state="PASS" if ok else "FAIL"
            except Exception as e:
                state="ERROR"
                details=dict(type=type(e).__name__,message=str(e).replace(str(BASE),"<fixture>")[:200])
            results.append(dict(name=test.__name__,state=state,details=details))
    print(json.dumps(results,indent=2))
    sys.exit(2 if any(t["state"]=="ERROR" for t in results) else int(any(t["state"]=="FAIL" for t in results)))
