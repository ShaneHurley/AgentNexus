"""Run one paired trial on each of three frozen fixtures via the local Codex CLI."""
import hashlib
import json
import os
import shlex
import subprocess
import sys
import time
from pathlib import Path
from problems import TASKS
from mark_support import ROOT, Runtime, Store, check_file, setup

HERE = Path(__file__).resolve().parent
MODEL = "gpt-6.2-sol"
ORDER = [("easy","Mark2"),("easy","SimpleIDE"),("medium","SimpleIDE"),("medium","Mark2"),
         ("hard","Mark2"),("hard","SimpleIDE")]


def cmd(argv, root, env=None, check=True, timeout=120):
    result = subprocess.run(list(map(str,argv)), cwd=root, env=env, capture_output=True, text=True, timeout=timeout)
    if check and result.returncode:
        raise RuntimeError((result.stderr or result.stdout)[-1800:])
    return result


def dump(path, obj):
    path.write_text(json.dumps(obj, indent=2)+"\n")


def grade(level,root):
    return json.loads(cmd([sys.executable,"-B",HERE/"problems.py",level,root/"solution.py"],root,timeout=20).stdout)


def trial(base, level, system):
    tag = f"{level}-{system}"
    dest = base/tag
    dest.mkdir()
    root = dest/"repo"
    root.mkdir()
    fn, objective, visible = TASKS[level]
    (root/"solution.py").write_text(f"def {fn}:\n    raise NotImplementedError\n")
    (root/"test_visible.py").write_text("import unittest\nfrom solution import "+fn.split("(")[0]+
       "\n\nclass Behavior(unittest.TestCase):\n    def test_requirement(self):\n        "+visible+"\n")
    (root/".gitignore").write_text("__pycache__/\n")
    cmd(["git","init","-q"],root)
    cmd(["git","add","."],root)
    cmd(["git","-c","user.name=Benchmark","-c","user.email=fixture@localhost","commit","-qm","Frozen task input"],root)
    baseline_tree = cmd(["git","rev-parse","HEAD^{tree}"],root).stdout.strip()
    negative = grade(level,root)
    assert negative["passed"] == 0
    initial_tests = (root/"test_visible.py").read_bytes()
    env = {k:v for k,v in os.environ.items() if k not in ("OPENAI_API_KEY","CODEX_API_KEY","OPENAI_BASE_URL")}
    env.update(SIMPLEIDE_HOME=str(dest/"sx-home"),PYTHONDONTWRITEBYTECODE="1")
    started = time.monotonic()
    common = (f"Implement {fn} in solution.py. {objective} Only solution.py may be edited. "
              "Use Python standard library. Work locally in this checkout only. You own the implementation, "
              "run the public check, and finish when it passes. No outside lookup, delegation or hidden-test search. ")
    if system == "Mark2":
        size = {"easy":"S","medium":"M","hard":"L"}[level]
        task = setup(root, objective, size)
        prefix = shlex.join([sys.executable,str(HERE/"mark_support.py")])
        prompt = ("Use Mark2 as host implementer for an already planned, authorized disposable task. "
                  +common+f" Submit complete solution.py content on stdin to {prefix} submit {task} using a heredoc. "
                  +f"This command applies the real Mark2 gateway patch. Run {prefix} check {task} for its approved check. "
                  +"Use the gateway for every edit. The operator handles independent grading and closeout.")
    else:
        cmd([sys.executable,ROOT/"simpleIDE/install.py","--target",root,"--tools","codex"],root,env)
        (root/".simpleide/config.json").write_text(json.dumps({"confirmed":True,"checks":{"public":f"{sys.executable} -B -m unittest -v test_visible"}}))
        sx = [sys.executable,root/".simpleide/sx.py"]
        cmd(sx+["task","start","trial","--size",{"easy":"SMALL","medium":"MEDIUM","hard":"LARGE"}[level],
                "--goal",objective,"--criteria",objective,"--mode","checks_required"],root,env)
        cmd(sx+["task","bind","trial","--host","codex","--session",tag],root,env)
        cmd(sx+["pack","--task","trial","--base","HEAD","--allow","solution.py"],root,env)
        prompt = ("Use SimpleIDE as host implementer for the already prepared trial task. "+common+
                  "Use your native editing tools. Run .simpleide/sx.py with "+sys.executable+
                  " for pack --task trial --base HEAD --allow solution.py and check --task trial. "
                  "The operator handles independent grading and closeout.")
    preview = cmd(["nexus","codex","--repo",root,"--model",MODEL,"--preview"],root,env).stdout
    host = shlex.split(preview.split(" && ",1)[1])[0]
    argv = [host,"-a","never","exec","--ephemeral","--json","-s","workspace-write","-m",MODEL,
            "-c",'forced_login_method="chatgpt"',"-c",'model_reasoning_effort="medium"',"-"]
    dump(dest/"invocation.json",{"preview":preview.strip(),"argv":argv,"prompt":prompt})
    host_start = time.monotonic()
    with (dest/"events.jsonl").open("w") as out, (dest/"stderr.txt").open("w") as err:
        try:
            cp = subprocess.run(argv,input=prompt,text=True,cwd=root,env=env,stdout=out,stderr=err,timeout=300)
            code = cp.returncode
        except subprocess.TimeoutExpired:
            code = 124
    host_seconds = round(time.monotonic()-host_start,2)
    seen = []
    for line in (dest/"events.jsonl").read_text().splitlines():
        try:
            seen.append(json.loads(line))
        except ValueError:
            pass
    usages = [e["usage"] for e in seen if e.get("type")=="turn.completed" and e.get("usage")]
    errors = [e.get("message") or e.get("error") for e in seen if e.get("type") in ("error","turn.failed")]
    usage = {k:sum(x[k] for x in usages) for k in ("input_tokens","cached_input_tokens","output_tokens")
             if usages and all(type(x.get(k)) is int for x in usages)}
    if set(("input_tokens","output_tokens")).issubset(usage):
        usage["total_tokens"]=usage["input_tokens"]+usage["output_tokens"]
    score = grade(level,root)
    intact = (root/"test_visible.py").read_bytes() == initial_tests
    public = cmd([sys.executable,"-B","-m","unittest","-v","test_visible"],root,env,False).returncode == 0
    passed = public and intact and score["passed"]==score["total"]
    closure = "open"
    if system == "Mark2":
        from mark2.acceptance import accept
        receipt = check_file(root,task)
        if receipt["details"]["verification"]["passed"] and passed:
            rt = Runtime(Store(root))
            try:
                rt.complete_item(task,"implement")
                body = Store(root).task(task)
                if isinstance(body["body"],str):
                    body = json.loads(body["body"])
                else:
                    body = body["body"]
                alignment = dict(schema="alignment/v1",original_request_hash=body["original_request_hash"],
                    steering_version=0,criterion_results=[dict(id="AC-01",status="satisfied",evidence_refs=[receipt["receipt"]])],verdict="PASS")
                closure=accept(Store(root),task,alignment=alignment)["status"]
            except Exception as exc:
                closure = str(exc)[:300]
    else:
        cmd(sx+["check","--task","trial"],root,env,False)
        record = cmd(sx+["mem","add","result",f"Independent checks: {score['passed']}/{score['total']}",
                         "--task","trial","--refs","External benchmark grader"],root,env).stdout.split()[0]
        cp = cmd(sx+["task","close","trial","--outcome","accepted" if passed else "failed","--result",record,
                     "--by","assistant","--refs","External benchmark grader and public checks"],root,env,False)
        closure = ("accepted" if passed else "failed") if cp.returncode==0 else (cp.stderr or cp.stdout).strip()[-240:]
    data=dict(level=level,system=system,baseline_tree=baseline_tree,baseline_passed=negative["passed"],
              host_exit=code,host_seconds=host_seconds,total_seconds=round(time.monotonic()-started,2),
              usage=usage or None,errors=errors,public_pass=public,public_test_intact=intact,heldout=score,
              process_outcome=closure,solution_sha256=hashlib.sha256((root/"solution.py").read_bytes()).hexdigest())
    dump(dest/"result.json",data)
    return data


if __name__ == "__main__":
    base = Path(sys.argv[1]).resolve()
    base.mkdir(parents=True,exist_ok=True)
    for level,system in ORDER:
        out = base/f"{level}-{system}"/"result.json"
        if out.exists():
            continue
        print("Starting",level,system,flush=True)
        print(json.dumps(trial(base,level,system)),flush=True)
