"""Run with the installed kit's .venv/bin/python -I on macOS. Uses disposable data only."""
from pathlib import Path
import json, os, tempfile, sys
from librarian.api import Librarian
from librarian.store import init
from librarian.config import policy_for
from librarian.records import handoff

def check(label, passed, evidence):
    global failures
    failures += int(not passed)
    print(("PASS" if passed else "FAIL"), label, json.dumps(evidence,ensure_ascii=False))
failures = 0
with tempfile.TemporaryDirectory(prefix="nexus-review-") as d:
    base=Path(d).resolve()
    os.environ["LIBRARIAN_HOME"]=str(base/"state")
    def library(name, files):
        root=base/name
        for path,body in files.items():
            p=root/path
            p.parent.mkdir(parents=True,exist_ok=True)
            p.write_text(body)
        init(root,name,policy_for())
        app=Librarian(name)
        assert app.scan(True)["counts"]["indexed"]==len(files)
        return app,root
    a,r=library("mixed",{"atlas/index.md":"Atlas retries pending.","beacon/index.md":"Beacon retries only."})
    for key in ["atlas","beacon"]:
        handoff(a.ws,dict(project=key,goal=f"{key} retries",refs=[key+"/index.md"],next=f"Resume {key}"),key)
    def nexts(result):
        return [i["quote"] for i in result["evidence"] if i["slot"]=="next"]
    answer=a.context("Resume Atlas retries","continuation",8192)
    check("named project wins over recent common word", nexts(answer)==["Resume atlas"],nexts(answer))
    scoped=a.context("Atlas","reuse",8192,project="atlas")
    extra=a.expand(scoped["packet_id"],"retries",8192)
    paths=[i.get("path") for i in extra['evidence'] if i.get("path")]
    check("expansion retains project",all(i.startswith("atlas/") for i in paths),paths)
    (r/"atlas/index.md").write_text("Atlas retries cancelled. Close issue.")
    a.scan(True,True)
    stale=a.context("Resume atlas","continuation",8192,project="atlas")
    intro=Path(a.map()["index"]).read_text().split("## Projects")[0]
    check("changed reference is flagged in packet","handoff_references_changed" in stale["gaps"],stale["gaps"])
    check("map suppresses or flags invalidated next action","Resume atlas" not in intro or "stale" in intro.lower() or "changed" in intro.lower(),[x.split("· Handoff")[0] for x in intro.splitlines() if 'atlas' in x])
    b,r=library("claims",{"specs/rate.md":"Delta proposes three retries.","drafts/rate.md":"Delta proposes nine retries."})
    for n in [8192,1024]:
        packet=b.context("Delta retries","reuse",n)
        check(f"conflict retained at {n} bytes","conflicting_claims" in packet["gaps"],{"quotes":[i['quote'] for i in packet['evidence']],"gaps":packet["gaps"]})
    c,r=library("links",{"specs/a.md":"Orchid requires offline mode.","drafts/b.md":"Orchid must use a remote connection."})
    h=c.search("orchid")["hits"]
    c.relate(h[0]["revision_id"],h[1]["revision_id"],"contradicts","Mutually exclusive mode")
    packet=c.context("Orchid","research",8192)
    check("reviewed contradiction reaches context","conflicting_claims" in packet["gaps"] or "conflicting" in packet["coverage"].values(),{"coverage":packet["coverage"],"gaps":packet["gaps"]})
    dapp,r=library("tests",{"src/lime.py":"def lime(): return 1","tests/test_lime.py":"def test_lime(): assert lime() == 1"})
    test=dapp.search("lime",authority="test_source")["hits"][0]
    dapp.observe(test["document_id"],test["revision_id"],"example test","synthetic prior generation","passed before change")
    (r/"src/lime.py").write_text("def lime(): return 2")
    dapp.scan(True,True)
    data=dapp.context("lime","current_state",8192)
    check("past result distinguished from current implementation",data["coverage"]["tests"]!="satisfied" or any("stale" in g for g in data["gaps"]),{"status":data["coverage"]["tests"],"outcomes":[i["quote"] for i in data["evidence"] if i["source_type"]=="outcome"]})
    e,r=library("longdoc",{"dossier.md":"Falcon planning notes.\n\nFalcon decision signed.\n\nFalcon implementation shipped."})
    p=e.context("Falcon","reuse",8192)
    expanded=e.expand(p["packet_id"],"Falcon",8192)
    check("same-topic expansion retrieves other passages from one document",len(expanded["evidence"])>0,{"initial":len(p["evidence"]),"additional":len(expanded["evidence"]),"gaps":expanded["gaps"]})
    f,r=library("growth",{f"notes/a{i}.md":f"Prior notes on topic {i}" for i in range(1000)})
    def count():
        with f.ws.database() as db:
            return [db.execute("SELECT count(*) FROM members").fetchone()[0],db.execute('PRAGMA page_count').fetchone()[0]*db.execute('PRAGMA page_size').fetchone()[0]]
    initial=count()
    for j in range(20):
        handoff(f.ws,dict(project="notes",goal="Record progress",next=f"Check item {j}",refs=["notes/a1.md"]),f"k{j}")
    print("MEASURE 1000 files, 20 metadata-only handoffs, [rows, db bytes]",initial,count())
print("Failed expectations:",failures)
sys.exit(int(bool(failures)))
