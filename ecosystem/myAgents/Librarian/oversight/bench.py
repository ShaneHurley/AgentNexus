"""Evaluate the same local Nexus sources without indexing the whole working tree."""
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from engine.runtime import ROOT, Run, location, save
from engine.catalog import Catalog, ref
from engine.inspectors import evaluate

FILES = ["core/nexus.py", "core/callers.py", "orchestrations/README.md", "core/tool.py",
         "orchestrations/librarian-1-1.toml", "orchestrations/librarian-test.toml","AGENTS.md"]

with TemporaryDirectory() as folder:
    for path in FILES:
        dest=Path(folder)/path
        dest.parent.mkdir(parents=True,exist_ok=True)
        shutil.copyfile(location("nexus")/path,dest)
    if "--list" in sys.argv:
        with Catalog(folder,Run(),memory=True) as db:
            print(db.stats,db.excluded)
            for s in db.db.execute("SELECT * FROM spans WHERE symbol<>'' OR path LIKE '%.md'"):
                print(ref(s),s['title'])
    else:
        results=[]
        for rank,compress in [('plain','verbatim'),('weighted','verbatim'),('weighted','structured'),('weighted','compact')]:
            report=evaluate(folder,Run(defaults={"rank":rank,"compress":compress}),ROOT/"oversight/questions.json")
            print(rank,compress,{k:v for k,v in report.items() if k not in ('selection','results')})
            print("Missed", [r['query'] for r in report['results'] if not r['rank']])
            results.append(report)
        save(ROOT/"workspace"/"evaluation.json", results)
        if any(r["top5"] < 18 or r["omissions"] for r in results):
            raise SystemExit("Review missed sources or required facts in workspace/evaluation.json")
