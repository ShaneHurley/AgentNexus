"""Repeatable client checks for the selected components."""
from pathlib import Path
import math
from time import perf_counter
import json

from .catalog import Catalog, ref
from .runtime import ROOT, digest, size
from .source import preview

SAMPLE = ROOT / "examples/dispatch"


def check_component(run, role):
    """Exercise one plugin without importing the other repositories."""
    fn = run[role]
    source = (SAMPLE / "queue_policy.py").read_bytes()
    body = "\n".join(source.decode().splitlines()[3:])
    section = dict(path="queue_policy.py", start=4, end=14, symbol="reserve_questions",
                   title="reserve_questions", sha256=digest(source), body=body)
    if role == "extract":
        rows = fn(section["path"], source.decode())
        valid = any(row["symbol"] == section["symbol"] and row["body"] == body and
                    ref(dict(row, path=section["path"])) == ref(section) for row in rows)
    elif role == "filing":
        valid = len(preview(run, SAMPLE)["files"]) == 2
    elif role == "rank":
        valid = math.isfinite(fn(section["symbol"], section, 0.5))
    elif role == "ai":
        idea = fn(section.copy())
        valid = (idea["key"] == fn(dict(section, start=10, end=20))["key"] and
                 section["symbol"] in idea["aliases"] and "ValueError" in idea["answer"] and
                 bool(idea["conditions"]) and isinstance(idea["references"], list))
    elif role == "compress":
        notice = "missing (not found in section)"
        result = fn(dict(answer=body, conditions=[], references=[], aliases=[], key="example"), section)
        valid = (all(s in result for s in ("ValueError", "not available", "min(3,", "queue lock")) and
                 fn({"answer": notice}, section) == notice)
    elif role == "human":
        voice = {"instructions":"guide-A", "technical":"guide-B"}
        result = fn(section, voice, "maintainers")
        valid = (ref(section) in result["markdown"] and "-->" in result["diagram"]
                 and isinstance(result["comment"], str) and all(
                     s in result["prompt"] and s not in result["markdown"] for s in voice.values()))
    else:
        raise ValueError("Unknown role")
    if not valid:
        raise ValueError(f"Component check failed for {role}")
    return {"role": role, "status": "ok", **run.lock["parts"][role]}


def smoke(run):
    for role in run.functions:
        check_component(run, role)
    with Catalog(SAMPLE,run,memory=True) as db:
        section = db.select("reserve_questions")
        if section["symbol"] != "reserve_questions":
            raise ValueError("Exact symbol retrieval failed")
        idea = db.proposal(section)
        if "ValueError" not in idea["answer"] or "reserve_questions" not in idea["aliases"]:
            raise ValueError("Guard or alias lost")
        # A synthetic voice lets unrelated swaps run without the external release.
        guide = run["human"](section,{"instructions":"guide-A", "technical":"guide-B"},"maintainers")
        if not ("guide-A" in guide["prompt"] and "guide-B" in guide["prompt"]
                and ref(section) in guide["markdown"] and "-->" in guide["diagram"]):
            raise ValueError("Missing style, citation or diagram")
        if len(preview(run,db.root)["files"]) != 2:
            raise ValueError("Filing dropped a file")
    return {"checked":list(run.functions)}


def evaluate(folder,run,suite):
    cases=json.loads(Path(suite).read_text())
    if not isinstance(cases,list) or not cases:
        raise ValueError("Supply a nonempty array of query, source and optional required strings")
    start=perf_counter()
    outcomes=[]
    with Catalog(folder,run,memory=True) as db:
        indexed=perf_counter()
        for case in cases:
            query,expected=case["query"],case["source"]
            hits=db.search(query)
            matches=[i+1 for i,s in enumerate(hits) if ref(s)==expected]
            row={"query":query,"expected":expected,"rank":matches[0] if matches else None}
            section=db.select(expected)
            note=db.proposal(section)
            answer={k:note[k] for k in ("key","source","answer")}
            row.update(answer_tokens=size(answer),original_tokens=size({"source":expected,"excerpt":section["body"]}),
                       missing=[t for t in case.get("required",[]) if t not in note["answer"]])
            outcomes.append(row)
    return {"selection":{k:v["name"] for k,v in run.lock["parts"].items()},
            "cases":len(outcomes),"top1":sum(r["rank"]==1 for r in outcomes),
            "top5":sum(bool(r["rank"]) for r in outcomes),
            "omissions":sum(len(r["missing"]) for r in outcomes),
            "answer_tokens":sum(r["answer_tokens"] for r in outcomes),
            "original_tokens":sum(r["original_tokens"] for r in outcomes),
            "index_ms":round((indexed-start)*1000,1),
            "total_ms":round((perf_counter()-start)*1000,1),"results":outcomes}
