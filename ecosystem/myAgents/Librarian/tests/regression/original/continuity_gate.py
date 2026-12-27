"""Independent continuity checks on temporary fixtures. Run against the installed package."""
import os, json, tempfile, sys
from pathlib import Path
from librarian.api import Librarian
from librarian.config import policy_for
from librarian.store import init
from librarian.records import handoff

def run(base):
    os.environ["LIBRARIAN_HOME"]=str(base/"catalog")
    results=[]
    def check(name, passed, actual):
        results.append({"case":name,"pass":bool(passed),"measured":actual})
    def library(name,files):
        root=base/name
        for p,text in files.items():
            f=root/p
            f.parent.mkdir(parents=True,exist_ok=True)
            f.write_text(text,encoding="utf-8")
        init(root,name,policy_for())
        app=Librarian(name)
        if app.scan(True)["counts"]["indexed"]!=len(files):
            raise RuntimeError("Fixture failed to index")
        return app,root
    def actions(packet):
        return [e["quote"] for e in packet["evidence"] if e["slot"]=="next"]
    app,root=library("mixed",{"zephyr/guide.md":"Zephyr billing note.\n\nZephyr payment approval.",
                              "harbor/guide.md":"Harbor billing note.\n\nHarbor payment approval."})
    for idx,key in enumerate(("zephyr","harbor","zephyr")):
        handoff(app.ws,dict(project=key,goal=f"{key} billing",refs=[f"{key}/guide.md"],next="Review "+key),str(idx))
        if idx:
            older="zephyr" if idx==1 else "harbor"
            act=actions(app.context("Resume "+older+" billing","continuation",8192))
            check("explicit project beats recency "+older,act==["Review "+older],act)
    ambiguous=app.context("Resume billing","continuation",8192)
    check("no arbitrary tie break",not actions(ambiguous) and "choose_project" in ambiguous["gaps"],ambiguous["gaps"])
    p=app.context("billing","reuse",8192,project="zephyr")
    x=app.expand(p["packet_id"],"payment",8192)
    files=[i for i in x["evidence"] if i["source_type"]=="file"]
    check("positive scoped expansion",bool(files) and all(i["path"].startswith("zephyr/") for i in files)
          and any("payment" in i["quote"] for i in files),[i["path"] for i in files])
    (root/"zephyr/guide.md").write_text("Zephyr billing is closed.",encoding="utf-8")
    app.scan(True,True)
    p=app.context("billing","continuation",8192,project="zephyr")
    check("no obsolete actionable next step",not actions(p) and "handoff_references_changed" in p["gaps"],actions(p))
    app,root=library("multi",{"memo.md":"Kestrel first.\n\nKestrel second.\n\nKestrel third."})
    p=app.context("Kestrel","reuse",8192)
    pages=[]
    for i in range(4):
        if i:
            p=app.expand(p["packet_id"],"Kestrel",8192)
        pages.append([e["quote"] for e in p["evidence"] if e["source_type"]=="file"])
        if not pages[-1]:
            break
    found=sum(pages,[])
    check("complete, nonrepeating expansion",len(found)==3 and len(set(found))==3 and pages[1] and not pages[-1],pages)
    app,root=library("size",{f"notes/file{i}.md":f"Topic item {i}" for i in range(1000)})
    def count():
        with app.ws.database() as db:
            return db.execute("SELECT count(*) FROM members").fetchone()[0]
    before=count()
    old=app.status()["generation"]
    for i in range(20):
        handoff(app.ws,dict(project="notes",goal="Topic review",refs=["notes/file1.md"],next=f"Read item {i}"),str(i))
    after=count()
    delta=app.status()["generation"]-old
    check("same file membership after 20 handoffs",before==after==1000 and delta==20,
          {"before":before,"after":after,"generation_delta":delta})
    hit=app.search("item",limit=1)["hits"][0]
    app.review(hit["document_id"],hit["revision_id"],"approved","Fixture only")
    checks=app.search("item",authority="approved")["hits"]
    check("review without membership clone",len(checks)==1 and count()==1000,{"reviews":len(checks),"rows":count()})
    print(json.dumps(results,indent=2))
    return int(any(not x["pass"] for x in results))
if __name__=="__main__":
    with tempfile.TemporaryDirectory(prefix="nexus-continuity-") as tmp:
        sys.exit(run(Path(tmp).resolve()))
