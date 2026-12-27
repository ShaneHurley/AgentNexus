"""Stage a clean, secret-filtered Git snapshot of AgentNexus + myAgents evidence (never edits AgentNexus)."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

LIB_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(LIB_ROOT))

from engine.runtime import HOME, location, digest, save
from engine.source import inventory, checked
from oversight.agentnexus_full_run import export_guide

NOISE_TOP_DIRS = {
    "AgentNexus-evidence", "AgentNexus-routing-build", "AgentNexus-sx-upgrade",
    "Claude outputs", "mark2test", "mark 2", "sxMark2", "implementing",
    "implimeting", "scratch", "five-whys",
}


def main():
    os.umask(0o077)
    nexus_root = location("nexus")
    parent = HOME / "reviews"
    parent.mkdir(parents=True, exist_ok=True)
    target = Path(tempfile.mkdtemp(prefix="review-", dir=parent)) / "target"
    target.mkdir()

    files, _excluded = inventory(nexus_root, include_binary=False)
    copied = 0
    for rel in sorted(files):
        top = rel.split("/", 1)[0]
        if top in NOISE_TOP_DIRS:
            continue
        dst = target / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_bytes(checked(nexus_root, files[rel]))
        copied += 1

    # Attach read-only myAgents audit evidence and live AgentNexus git-status snapshot
    ev_dir = target / "myagents-evidence"
    ev_dir.mkdir()
    status_txt = subprocess.check_output(
        ["git", "--no-optional-locks", "-C", str(nexus_root), "status", "--porcelain"],
        text=True,
    )
    (ev_dir / "git-status.txt").write_text(status_txt, encoding="utf-8")

    # Only include implementation code. Do not pull in workspace data, voice
    # instructions, developer environments, private prompts or provider logs.
    sources = {}
    for key, directories in (("librarian", ("engine", "components", "registry")),
                             ("ai", ("components",)), ("human", ("components",))):
        repo = location(key)
        paths = [file for name in directories for file in (repo / name).glob("*.py")]
        if key == "human":
            paths.append(repo / "page.mjs")
        for file in sorted(paths):
            if file.is_symlink() or not file.resolve().is_relative_to(repo):
                raise ValueError(f"Invalid agent file: {file}")
            rel = f"{repo.name}/{file.relative_to(repo)}"
            dst = ev_dir / "source" / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            data = file.read_bytes()
            dst.write_bytes(data)
            sources[rel] = digest(data)
    save(ev_dir / "sources.json", sources)
    latest = HOME / "audits/latest.json"
    if latest.is_file():
        audit_dir = (latest.parent / json.loads(latest.read_text())["run"]).resolve()
        if audit_dir.parent != latest.parent:
            raise ValueError("Unexpected audit path")
        shutil.copyfile(audit_dir / "report.json", ev_dir / "report.json")
        (ev_dir / "guides").mkdir()
        for guide in (audit_dir / "guides").iterdir():
            if guide.is_dir() and not guide.is_symlink():
                export_guide(guide, ev_dir / "guides" / guide.name)

    for cmd in (
        ["init", "-q", "-b", "main"],
        ["add", "-A"],
        ["-c", "user.name=myAgents", "-c", "user.email=myagents@localhost",
         "commit", "-qm", "Staged AgentNexus + myAgents evidence snapshot"],
    ):
        subprocess.run(["git", *cmd], cwd=target, check=True)
    commit = subprocess.check_output(["git", "-C", str(target), "rev-parse", "HEAD"], text=True).strip()
    info = {"target": str(target), "files": copied, "agent_files": len(sources), "commit": commit}
    save(target.parent / "staging.json", info)
    print(str(target) if "--path" in sys.argv else json.dumps(info, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
