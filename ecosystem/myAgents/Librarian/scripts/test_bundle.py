"""Exercise checkpoint behavior in disposable Git repos. No hook on the real repo."""
import hashlib
from pathlib import Path
import json
import shutil
import subprocess
import sys
import tempfile
import zipfile

HERE = Path(__file__).resolve().parent
source = Path(sys.argv[1]).resolve()
tool = HERE / "bundle_change.py"


def run(*cmd, ok=True):
    p = subprocess.run(cmd, cwd=root, text=True, capture_output=True)
    if (p.returncode == 0) != ok:
        raise RuntimeError((p.returncode, p.stdout, p.stderr))
    if not ok and "Checkpoint failed" not in p.stderr:
        raise RuntimeError(p.stderr)
    return p.stdout


def git(*args):
    return run("git", "-c", "user.name=Synthetic", "-c", "user.email=fixture@example.invalid",
               "-c", "commit.gpgsign=false", "-c", "core.hooksPath=.git/hooks", *args)


def commit():
    git("add", "-A")
    git("commit", "-qm", "checkpoint test")


def bundle(*args, ok=True):
    return run(sys.executable, "-IB", tool, *args, ok=ok)


with tempfile.TemporaryDirectory(prefix="nexus checkpoint ") as temp:
    root = Path(temp) / "candidate with spaces"
    root.mkdir()
    run("git", "clone", "-q", "--no-local", "--no-hardlinks", source, ".")
    shutil.copy2(tool, root / "scripts/bundle_change.py")
    shutil.copy2(HERE / "post-commit", root / "scripts/post-commit")
    outside = Path(temp) / "second copy"
    (root / "scripts/untracked.py").write_text("# synthetic\n")
    bundle(ok=False)
    commit()
    bundle("--check", ok=False)
    first = json.loads(bundle())
    second = json.loads(bundle("--out", outside))
    assert first["sha256"] == second["sha256"]
    bundle("--check")
    print("PASS dirty, missing receipt, script self-inclusion, repeatable builds and spaces")
    zipped = Path(first["bundle"])
    with zipfile.ZipFile(zipped) as archive:
        names = {n.removeprefix("nexus-librarian/") for n in archive.namelist()
                 if n.startswith("nexus-librarian/")}
        assert names == set(git("ls-files").splitlines())
        for name in names:
            assert archive.read("nexus-librarian/"+name) == (root/name).read_bytes()
        assert archive.getinfo("nexus-librarian/librarian.sh").external_attr >> 16 == 0o100755
    zipped.write_bytes(zipped.read_bytes()[:-1])
    bundle("--check", ok=False)
    bundle(ok=False)
    print("PASS complete tracked inventory, launcher mode, tamper and no overwrite")
    hook = root / ".git/hooks/post-commit"
    shutil.copy2(HERE / "post-commit", hook)
    hook.chmod(0o755)
    deep = root / "tests/fixtures/a/b/c/d/e/example.json"
    deep.parent.mkdir(parents=True)
    deep.write_text("{}")
    commit()
    current = json.loads(bundle("--check"))
    assert current["tracked"] == first["tracked"] + 1
    assert hashlib.sha256(Path(current["bundle"]).read_bytes()).hexdigest() == current["sha256"]
    print("PASS automatic post-commit hook, nested fixture and checksum")
    hook.unlink()
    for name in ("tests/extra.weird", "tests/.env", "tests/unsafe.py"):
        f = root / name
        if f.suffix == ".py":
            f.symlink_to("../README.md")
        else:
            f.write_text("synthetic")
        commit()
        bundle(ok=False)
        f.unlink()
    (root/"librarian/migrations/006.sql").unlink()
    commit()
    bundle(ok=False)
    print("PASS unknown type, sensitive filename, link and missing migration rejected")
