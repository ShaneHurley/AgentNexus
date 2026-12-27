"""Owner-run local inventory followed by an isolated test of selected text copies.

Use a private JSON file mapping neutral labels to non-overlapping root directories.
No project scripts, network, agents, catalog reuse or changes to the original files.
"""
import argparse
import collections
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import sys
import tempfile
import time

from librarian import config, privacy, store
from librarian.api import Librarian
from librarian.common import Error

OMIT = {"node_modules","build","dist","target","venv","__pycache__","vendor","site-packages",
        "Library","Pods","DerivedData","coverage","out","private","secrets","credentials"}
TEXT = {".md",".txt",".rst",".py",".js",".ts",".c",".h",".cpp",".toml"}
SENSITIVE = re.compile(r"(?i)password|secret|credential|private|token|invoice|bank|tax\b|medical|patient|passport|transcript|resume|paystub|statement|\.key\b|\.pem\b")
PLANS = re.compile(r"(?i)plan|claude|gemini|agent|review|handoff|prompt|gpt|codex|roadmap")
def inventory(root, blocked):
    counts=collections.Counter()
    files=[]
    def failed(_):
        counts["unreadable"]+=1
    for here,dirs,names,fd in os.fwalk(root,follow_symlinks=False,onerror=failed):
        base=Path(here)
        dirs[:]=sorted(d for d in dirs if not d.startswith(".") and d not in OMIT and
                      base/d not in blocked and not SENSITIVE.search(d))
        for name in names:
            if name.startswith("."):
                continue
            counts["inventory"]+=1
            rel=(base/name).relative_to(root).as_posix()
            suffix=Path(name).suffix.lower()
            if suffix not in TEXT or SENSITIVE.search(rel):
                continue
            try:
                if config.is_secret_path(rel):
                    continue
                st=os.stat(name,dir_fd=fd,follow_symlinks=False)
                if not stat.S_ISREG(st.st_mode) or st.st_nlink!=1 or not 0<st.st_size<=131072:
                    continue
                counts["eligible_text"]+=1
                plan=bool(PLANS.search(name))
                counts["plan_names"]+=int(plan)
                files.append((not plan, suffix not in (".md",".rst",".txt"), st.st_mtime_ns,rel))
            except (OSError,Error):
                failed(None)
    return counts,sorted(files)


def one(root,blocked,limit,tmp,rotation=0):
    from librarian.access import Source,identity
    counts, files=inventory(root,blocked)
    copy=tmp/"sample"
    copy.mkdir(mode=0o700)
    # Include older plan files and a separate spread across the tree.
    split=limit//2
    plans=[item for item in files if not item[0]]
    offset=(rotation*split)%max(1,len(plans))
    first=(plans[offset:]+plans[:offset])[:split]
    chosen=set(first)
    rest=sorted((x for x in files if x not in chosen),
                key=lambda x:hashlib.sha256(f"{rotation}/{x[3]}".encode()).digest())
    expected={}
    with Source(root,*identity(root.stat())) as src:
        for unplanned,_,_,rel in first+rest:
            if len(expected)>=limit:break
            try:
                _,sha,raw=src.read(rel,capture=True,limit=131072)
                text=raw.decode("utf-8")
                if "\x00" in text or privacy.redact_text(text)[1]:
                    counts["sensitive_or_binary_omitted"]+=1
                    continue
                f=copy/rel
                f.parent.mkdir(parents=True,exist_ok=True)
                with f.open("xb") as out:out.write(raw)
                expected[rel]=sha
                counts["sampled_plans"]+=int(not unplanned)
            except (OSError,UnicodeError,Error):
                counts["skipped_text"]+=1
    counts["sampled"]=len(expected)
    if not expected:
        return dict(counts=counts,status="BLOCKED",reason="no eligible text")
    os.environ["LIBRARIAN_HOME"]=str(tmp/"state")
    store.init(copy,"trial",config.policy_for())
    app=Librarian("trial")
    app.scan(True)
    app.project_root(".","demo")
    app.scan(True)
    grant=app.grant_project("demo","default")
    preview=app.layout("demo",dry_run=True)
    rows=json.loads(Path(preview["rows_path"]).read_text())
    if len(rows)!=len(expected) or {r["old"] for r in rows}!=set(expected):
        raise ValueError("inventory")
    repeat=app.layout("demo",dry_run=True)
    if preview["plan_digest"]!=repeat["plan_digest"]:raise ValueError("unstable")
    with app.ws.database() as db:
        counts["indexed"]=db.execute("SELECT count(*) FROM visible_members WHERE g=? AND status='indexed'", (store.current(db),)).fetchone()[0]
    if not counts["indexed"]:raise ValueError("empty scan")
    app.revoke_project_grant(grant["grant_id"])
    try:
        app.layout("demo",dry_run=True)
    except Error as e:
        if e.code!="DENIED":raise
    else:raise ValueError("revocation")
    for rel,sha in expected.items():
        if hashlib.sha256((copy/rel).read_bytes()).hexdigest()!=sha:raise ValueError("changed source copy")
    complete=counts["indexed"]==len(expected) and not counts["unreadable"]
    return dict(counts=counts,status="PASS" if complete else "PARTIAL",
                decisions=preview["decision_counts"],checks=["inventory","repeatability","revocation","copy integrity"])


def health(tmp):
    os.environ["LIBRARIAN_HOME"]=str(tmp/"state")
    root=tmp/"fixture"
    for name in ("alpha","beta"):
        (root/name).mkdir(parents=True)
        (root/name/"note.md").write_text("Beacon sample "+name)
    store.init(root,"check",config.policy_for())
    app=Librarian("check")
    app.scan(True)
    for name in ("alpha","beta"):app.project_root(name,name)
    app.scan(True)
    app.grant_project("alpha","default")
    preview=app.layout("alpha",dry_run=True)
    rows=json.loads(Path(preview["rows_path"]).read_text())
    if [x["old"] for x in rows]!=["alpha/note.md"]:raise ValueError("isolation")
    if not app.search("Beacon",project="alpha")["hits"]:raise ValueError("empty search")
    with app.ws.database() as db:
        if db.execute("PRAGMA integrity_check").fetchone()[0]!="ok":raise ValueError("integrity")
    return "PASS"


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--sources",type=Path,required=True)
    p.add_argument("--reports",type=Path,required=True)
    p.add_argument("--limit",type=int,default=200)
    p.add_argument("--exclude",action="append",type=Path,default=[])
    p.add_argument("--rotation",type=int,default=datetime.now(timezone.utc).date().toordinal()//7,
                   help="Change the sample each week. Supply the same integer to replay a selection on an unchanged tree.")
    a=p.parse_args()
    os.umask(0o077)
    if not 1<=a.limit<=2000:p.error("Use 1 to 2000 samples per project")
    roots={k:Path(v).expanduser().resolve() for k,v in json.loads(a.sources.read_text()).items()}
    if not roots or not all(re.fullmatch("[a-z0-9-]{1,48}",k) for k in roots):p.error("Use neutral labels")
    if any(r.is_relative_to(other) for k,r in roots.items() for h,other in roots.items() if k!=h):
        p.error("Overlapping roots are not allowed")
    reports=a.reports.resolve()
    blocked={x.resolve() for x in a.exclude}|{reports}
    if any(r==Path("/") or r==Path.home() or r.is_relative_to(reports) or reports.is_relative_to(r)
           for r in roots.values()):p.error("Choose specific roots and put reports outside them")
    reports.mkdir(parents=True,exist_ok=True)
    run=datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    output=reports/(run+".json")
    data={"run":run,"rotation":a.rotation,"limit":a.limit,"type":"local text samples","projects":{}}
    for label,root in roots.items():
        start=time.monotonic()
        try:
            with tempfile.TemporaryDirectory(prefix="librarian-sweep-") as d:
                result=one(root,blocked,a.limit,Path(d).resolve(),a.rotation)
        except Exception as exc:
            result=dict(status="FAIL",reason=type(exc).__name__,code=getattr(exc,"code",None))
        result["seconds"]=round(time.monotonic()-start,2)
        data["projects"][label]=result
        print(label,result,flush=True)
    try:
        with tempfile.TemporaryDirectory(prefix="librarian-health-") as d:
            data["health"]=health(Path(d).resolve())
    except Exception as exc:
        data["health"]="FAIL"
        data["health_error"]=type(exc).__name__
    data["passed"]=data["health"]=="PASS" and all(x["status"]=="PASS" for x in data["projects"].values())
    with output.open("x") as f:json.dump(data,f,indent=2)
    print(output,data["health"])
    return 0 if data["passed"] else 1

if __name__=="__main__":
    sys.exit(main())
