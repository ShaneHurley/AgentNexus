"""One local entry point, with project paths relative to the caller."""
import argparse
import json
from pathlib import Path
import os
import sqlite3
import subprocess
import sys

from .runtime import HOME, Run, SIGNATURES, settings, active, package, save, canonical, size, location
from registry.releases import repository
from .catalog import Catalog, ref
from .source import preview, copy_plan, root_for
from .inspectors import smoke, evaluate, check_component
from .writing import guide, status
from .nexus_bridge import launch
from librarian.common import Error


def parser():
    top=argparse.ArgumentParser(description="Librarian, AI Documenter and Human Documenter")
    top.add_argument("--use",action="append",default=[],metavar="ROLE=PLUGIN",help="one invocation only")
    top.add_argument("--lock",type=Path,help="require the exact recorded components")
    sub=top.add_subparsers(dest="action",required=True)
    sub.add_parser("registry",help="show roles, locations and active choices")
    sub.add_parser("lock",help="print a reusable JSON lock for all active components")
    a=sub.add_parser("resolve",help="verify a package or compare an agent checkout to its latest local release")
    a.add_argument("name")
    a=sub.add_parser("switch",help="check and select a plugin for future invocations")
    a.add_argument("choice",metavar="ROLE=PLUGIN")
    a=sub.add_parser("check",help="test one registered component in isolation on a fixed source")
    a.add_argument("role", choices=sorted(SIGNATURES))
    sub.add_parser("doctor",help="run consumer checks and verify myVoice")
    a=sub.add_parser("nexus",help="pass through to Nexus with local helper lookup enabled")
    a.add_argument("args",nargs=argparse.REMAINDER)
    for name,description in (
        ("preview","preview an organized copy"),("copy","verify and create a separate copy"),
        ("index","refresh an external SQLite index"),("history","show file versions and deletions"),
        ("find","find cited sections"),("get","read one path:start-end"),
        ("lookup","accepted knowledge or exact excerpts within a token budget"),
        ("ai","generate an AI knowledge proposal"),("accept","approve one reviewed proposal"),
        ("reject","reject a proposal"),("human","create a draft, diagram, comment and writer prompt"),
        ("document","draft both documents from the same cited section without accepting either"),
        ("status","show freshness of existing human drafts"),("evaluate","score a question suite offline")):
        a=sub.add_parser(name,help=description)
        a.add_argument("folder")
        if name in ("ai","get","find","lookup","human","document"):
            a.add_argument("query")
        if name in ("index", "lookup", "find"):
            a.add_argument("--db",type=Path,help="external SQLite catalog")
        if name in ("lookup", "find"):
            a.add_argument("--no-update", action="store_true", help="open an existing index read-only")
        if name=="lookup":
            a.add_argument("--budget",type=int,default=500)
        if name in ("accept","reject"):
            a.add_argument("id")
        if name in {"human","document"}:
            a.add_argument("--audience",default="project maintainers")
            a.add_argument("--writer",metavar="NEXUS_MODEL",help="opt in to a live Nexus writer on selected evidence")
        if name=="copy":
            a.add_argument("destination")
            a.add_argument("--approve",required=True)
        if name=="evaluate":
            a.add_argument("suite")
    return top


def execute(args):
    cmd=args.action
    book=settings()
    if cmd=="registry":
        return dict(book,active={**book["default"],**active()})
    lock=json.loads(args.lock.read_bytes()) if args.lock else None
    if args.lock and not isinstance(lock,dict):
        raise ValueError("Invalid selection lock")
    if cmd=="resolve":
        if args.name in book["agents"]:
            if lock is not None:
                raise ValueError("Agent release discovery uses local tags. Use --lock with a workflow.")
            cfg = book["agents"][args.name]
            return repository(args.name, location(cfg["location"]), cfg.get("tag_prefix", ""))
        return package(args.name,lock["packages"][args.name] if lock is not None else None)[0]
    choices=dict(pair.split("=",1) for pair in args.use)
    if cmd=="switch":
        if choices or lock is not None:
            raise ValueError("Use switch on its own")
        role,name=args.choice.split("=",1)
        selected={**active(),role:name}
        run=Run(defaults=selected)
        smoke(run)
        save(HOME/"active.json",selected)
        return {"active":selected}
    # A missing documenter must never block file management or source search.
    roles={"extract","rank"}
    if cmd=="check":
        roles={args.role}
    elif cmd in {"preview","copy"}:
        roles={"filing"}
    elif cmd in {"accept","reject","ai","evaluate","lookup","nexus","document"}:
        roles.update({"ai","compress"})
        if cmd=="document":
            roles.add("human")
    elif cmd in {"doctor","lock","human"}:
        roles=None if cmd in {"doctor","lock"} else roles|{"human"}
    if roles and choices.keys()-roles:
        raise ValueError("The selected component is not used by this command")
    run=Run(choices,lock=lock,roles=roles)
    if cmd=="check":
        return check_component(run, args.role)
    if cmd in {"doctor","lock"}:
        smoke(run)
        run.load("myVoice")
        if cmd=="lock":
            return run.lock
        return {"status":"ok","meter":"cl100k_base","probe_tokens":size(["ok"]),"lock":run.lock}
    if cmd=="nexus":
        raise SystemExit(launch(run,args.args))
    root=root_for(args.folder)
    if cmd=="preview":
        return preview(run,root)
    if cmd=="copy":
        return copy_plan(run,root,args.approve,args.destination)
    if cmd=="evaluate":
        return evaluate(root,run,args.suite)
    if cmd in {"human","document"}:
        run.load("myVoice")
    with Catalog(root,run,db_path=getattr(args,"db",None),readonly=getattr(args,"no_update",False)) as db:
        if cmd=="index":
            return dict(db.stats, database=str(db.db_path),excluded_paths=db.excluded)
        if cmd=="history":
            return db.history()
        if cmd=="find":
            return [{"source":ref(s),"title":s["title"],"symbol":s["symbol"]}
                    for s in db.search(args.query, distinct_text=False)]
        if cmd=="get":
            return db.select(args.query)
        if cmd=="lookup":
            return db.lookup(args.query,args.budget)
        if cmd=="ai":
            return db.draft(db.select(args.query))
        if cmd in ("accept","reject"):
            return {"state":db.decide(args.id,cmd=="accept")}
        if cmd in {"human","document"}:
            section = db.select(args.query)
            if cmd=="human":
                return guide(db,section,args.audience,args.writer)
            proposal = db.draft(section)
            draft = guide(db,section,args.audience,args.writer,proposal_id=proposal["id"])
            return {"ai": proposal, "human": draft}
        if cmd=="status":
            return status(db)
    raise ValueError("Unrecognized operation")


def main():
    os.umask(0o077)
    args=parser().parse_args()
    try:
        result=execute(args)
        if args.action=="lookup":
            if result is None:
                print("No matching evidence within budget",file=sys.stderr)
                return 2
            sys.stdout.write(canonical(result))
        else:
            print(json.dumps(result,ensure_ascii=False,indent=2))
    except (ValueError,KeyError,TypeError,AttributeError,Error,OSError,sqlite3.Error,subprocess.SubprocessError) as err:
        print(f"myAgents: {err}",file=sys.stderr)
        return 1
    return 0
