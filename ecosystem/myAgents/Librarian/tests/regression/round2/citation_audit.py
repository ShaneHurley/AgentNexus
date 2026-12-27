"""Replay the unmodified frozen suite and independently resolve each emitted file citation.
The negative control only alters a deep copy in memory to check the scorer.
"""
import copy, contextlib, importlib.util, io, json, os, tempfile, sys
from pathlib import Path
from unittest.mock import patch
from librarian.api import Librarian

def audit(path, enforce=False):
    spec=importlib.util.spec_from_file_location("frozen_gate",path)
    gate=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(gate)
    original=Librarian.context
    def run(mode):
        count={"file_items":0,"unresolvable":0,"mismatches":0}
        def observed(self,*args,**kwargs):
            p=copy.deepcopy(original(self,*args,**kwargs))
            for item in p["evidence"]:
                if item["source_type"]!="file":
                    continue
                count["file_items"]+=1
                if mode=="bad_chunk":
                    item["chunk_id"]="0"*32
                if mode=="bad_locator":
                    item["locator"]={"kind":"lines","start":8,"end":8}
                try:
                    resolved=self.get(item["document_id"],item["revision_id"],item["chunk_id"],p["generation"])
                except Exception:
                    count["unresolvable"]+=1
                    continue
                # Frozen fixture files are all single-line UTF-8 sources.
                loc=item.get("locator",{})
                if (any(resolved.get(k)!=item.get(k) for k in ("path","sha256","quote","locator","authority"))
                    or loc.get("start")!=1 or loc.get("end")!=1 or resolved.get("generation")!=p["generation"]):
                    count["mismatches"]+=1
            return p
        out=io.StringIO()
        with tempfile.TemporaryDirectory(prefix="nexus-citations-") as root,patch.object(Librarian,"context",observed),contextlib.redirect_stdout(out):
            exit_code=gate.evaluate(Path(root).resolve())
        raw=json.loads(out.getvalue())
        return {"mode":mode,"independent":count,"kit_invalid":raw["measured"]["invalid"],
                "kit_gates_failed":raw["failed"],"kit_exit":exit_code}
    results=[run(m) for m in ("original","bad_chunk","bad_locator")]
    print(json.dumps(results,indent=2))
    base=results[0]["independent"]
    if not base["file_items"] or base["unresolvable"] or base["mismatches"]:
        return 2
    if enforce:
        ctrl1,ctrl2=[r["independent"] for r in results[1:]]
        if ctrl1["unresolvable"]!=base["file_items"] or ctrl2["mismatches"]!=base["file_items"]:
            return 2
        return int(results[0]["kit_exit"]!=0)
    return int(any(r["kit_invalid"]!=r["independent"]["file_items"] for r in results[1:]))

if __name__=="__main__":
    sys.exit(audit(Path(sys.argv[1]).resolve(), "--enforce" in sys.argv[2:]))
