"""Use the sibling Nexus engine with fixed file ownership, checks and a review branch."""
import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CONFIG = tomllib.loads((ROOT / "registry/locations.toml").read_text())
ENGINE = (ROOT / CONFIG["locations"]["nexus"]).resolve()


def _source_paths(name: str) -> tuple[Path, Path]:
    """Return (component_file, unit_test_file) in their owning agent repository."""
    if name in ("extract", "filing"):
        repo = ROOT
        return repo / "components" / f"{name}.py", repo / "checks" / f"test_{name}.py"
    if name == "ai":
        repo = (ROOT / CONFIG["locations"]["ai"]).resolve()
        return repo / "components" / "ai.py", repo / "tests" / "test_ai.py"
    if name == "compact":
        repo = (ROOT / CONFIG["locations"]["ai"]).resolve()
        return repo / "components" / "compact.py", repo / "tests" / "test_compact.py"
    if name == "human":
        repo = (ROOT / CONFIG["locations"]["human"]).resolve()
        return repo / "components" / "human.py", repo / "tests" / "test_human.py"
    raise ValueError(f"Unknown job: {name}")


def _load_spec():
    raw = tomllib.loads((ROOT / "oversight/jobs.toml").read_text())
    orch = raw.pop("orchestration", {})
    defaults = dict(
        builders=["helium", "helium-cursor"],
        reviewers=["sonnet", "carbon", "luna"],
        parallel=4,
        tries=2,
        calls=18,
        minutes=25,
    )
    defaults.update(orch)
    return defaults, raw


def _build_jobs(spec, parts, from_current=False):
    jobs = []
    for name in parts or spec:
        if name not in spec:
            raise ValueError(f"Unknown job: {name}")
        jobs.append(dict(
            id=name,
            needs=[],
            tests=[],
            task=spec[name]["task"] + (" " + spec[name].get("upgrade", "") if from_current else "") + (
                " Use Python 3.12 standard library and unittest only. "
                "You own the component and its unit test. Preserve all existing tests. Never change tests/test_contract.py."
            ),
            writes=[f"components/{name}.py", f"tests/test_{name}.py"],
            check=f"python3.12 -B -m unittest tests.test_contract.Contract.test_{name} tests.test_{name}",
        ))
    return jobs


def _stage_workspace(stage: Path, job_names, from_current: bool):
    for sub in ("tests", "components"):
        (stage / sub).mkdir(parents=True, exist_ok=True)
        (stage / sub / "__init__.py").touch()
    shutil.copyfile(ROOT / "oversight/consumer.py", stage / "tests/test_contract.py")
    if from_current:
        for name in job_names:
            comp, unit = _source_paths(name)
            shutil.copyfile(comp, stage / "components" / f"{name}.py")
            shutil.copyfile(unit, stage / "tests" / f"test_{name}.py")
    (stage / ".gitignore").write_text("__pycache__/\n*.pyc\n")


def _verify(jobs):
    py = ROOT / ".venv/bin/python"
    python_bin = str(py) if py.exists() else sys.executable
    with tempfile.TemporaryDirectory(prefix="myagents-verify-") as tmp:
        stage = Path(tmp)
        _stage_workspace(stage, [j["id"] for j in jobs], from_current=True)
        results = []
        passed = True
        for job in jobs:
            cmd = [python_bin, "-B", "-m", "unittest",
                   f"tests.test_contract.Contract.test_{job['id']}",
                   f"tests.test_{job['id']}"]
            proc = subprocess.run(cmd, cwd=stage, capture_output=True, text=True)
            ok = proc.returncode == 0
            if not ok:
                passed = False
            entry = {"id": job["id"], "passed": ok, "returncode": proc.returncode}
            if not ok:
                entry["output"] = (proc.stdout + proc.stderr)[-1200:]
            results.append(entry)
        return {"verified": [j["id"] for j in jobs], "passed": passed, "results": results}


def _review_problem(reply):
    """Only an explicit, well-formed review can clear the check."""
    try:
        findings = json.loads(reply)["problems"]
        if not isinstance(findings, list):
            raise ValueError
        serious = []
        for item in findings:
            if not isinstance(item["serious"], bool) or not all(
                isinstance(item[key], str) and item[key].strip() for key in ("where", "problem")
            ):
                raise ValueError
            if item["serious"]:
                serious.append(f"{item['where']}: {item['problem']}")
        return "\n".join(serious)
    except (ValueError, TypeError, KeyError):
        return "Reviewer did not return a valid problems list"


def _reviewed_run(nexus, folder):
    class ReviewedRun(nexus.Run):
        def review(self, step, job, base, commit, by, node):
            change = nexus.git(self.repo, "diff", "--no-ext-diff", base, commit)
            if len(change) > 120_000:
                return "Diff exceeds the review limit. Split the job before retrying."
            work = self.copy(job["id"] + "-review", commit)
            try:
                order = sorted(step["review"], key=lambda name: name == by)
                prompt = nexus.REVIEW % (job["task"], job["check"], change)
                reply, who = self.callers.ask(order, prompt, work, node + "/review")
                problem = _review_problem(reply)
                self.event(node + "/review", "failed" if problem else "done",
                           problem or "Review passed", model=who)
                return problem
            except nexus.AllOut as exc:
                self.event(node + "/review", "failed", str(exc))
                return "Review unavailable. No approval recorded."
            finally:
                self.clear(work)
    return ReviewedRun(folder)


def main(argv=None):
    ap = argparse.ArgumentParser(description="Orchestrate isolated Helium builds via Agent Nexus")
    ap.add_argument("parts", nargs="*", help="Subset of jobs: extract, filing, ai, human, compact")
    ap.add_argument("--helium-only", action="store_true", help="Use only the local Helium provider for building and a separate review call")
    ap.add_argument("--describe", action="store_true", help="Print JSON job specs and orchestration roster")
    ap.add_argument("--from-current", action="store_true", help="Seed isolated worktrees with current components and unit tests")
    ap.add_argument("--verify-only", action="store_true", help="Verify current components against shared contract offline")
    args = ap.parse_args(argv)

    orch, spec = _load_spec()
    if args.helium_only:
        orch.update(builders=["helium"], reviewers=["helium"])
    jobs = _build_jobs(spec, args.parts, args.from_current)
    if args.describe:
        print(json.dumps({"orchestration": orch, "jobs": jobs}, indent=2))
        return 0
    if args.verify_only:
        result = _verify(jobs)
        print(json.dumps(result, indent=2))
        return 0 if result["passed"] else 1
    if args.from_current:
        result = _verify(jobs)
        passed = [r["id"] for r in result["results"] if r["passed"]]
        jobs = [j for j in jobs if j["id"] not in passed]
        if not jobs:
            print(json.dumps({"already_passed": passed, "model_calls": 0}))
            return 0

    os.environ["NEXUS_HOME"] = str(ROOT / "workspace" / "oversight")
    sys.path.insert(0, str(ENGINE / "core"))
    import nexus

    book = {
        "limits": dict(
            calls=orch["calls"],
            minutes=orch["minutes"],
            parallel=orch["parallel"],
            tries=orch["tries"],
            lookups=0,
        ),
        "step": [
            dict(id="task", who=orch["builders"], makes="jobs"),
            dict(id="build", each="task", who=orch["builders"], helpers=False, review=orch["reviewers"]),
        ],
    }
    # Only send job contracts (and optional current component copies) to builders.
    work = ROOT / "workspace" / "oversight" / "projects"
    work.mkdir(parents=True, exist_ok=True)
    stage = Path(tempfile.mkdtemp(prefix="jobs-", dir=work))
    _stage_workspace(stage, [j["id"] for j in jobs], from_current=args.from_current)
    for cmd in (
        ["init", "-q"],
        ["add", "."],
        ["-c", "user.name=Nexus", "-c", "user.email=nexus@localhost", "commit", "-qm", "Shared contract"],
    ):
        subprocess.run(["git", *cmd], cwd=stage, check=True)
    base = nexus.git(stage, "rev-parse", "HEAD")
    folder = nexus.create(
        "myAgents",
        book,
        "Build tested interchangeable documentation components",
        "build",
        str(stage),
        base,
        jobs=jobs,
    )
    print(folder, flush=True)
    run = _reviewed_run(nexus, folder)
    problems = run.plan_problems({"jobs": jobs})
    if problems:
        raise SystemExit(problems)
    return run.go()


if __name__ == "__main__":
    sys.exit(main())
