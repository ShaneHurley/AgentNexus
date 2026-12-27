#!/usr/bin/env python3
"""Create or check one local Nexus source checkpoint per clean Git commit.

Run from the candidate root with Python 3.12. Only local Git and the standard
library are used. This never runs project code, installs packages, or uses AI.
This is not the signed release builder. See BUNDLING.md for the full contract.
"""
import argparse
import hashlib
import io
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import tomllib
import unicodedata
import zipfile

ROOT = set("""README.md pyproject.toml requirements.lock librarian.sh .gitignore agents check-agents.sh run-agentnexus-audit.sh run-nexus-system-review.sh""".split())
TREES = set("librarian native tests scripts docs review checks engine registry oversight examples components".split())
EXTENSIONS = set(".py .sql .c .md .toml .txt .json .jsonl .csv .sh .sb .log .yaml .yml".split())
REQUIRED = ROOT | set("""
librarian/__init__.py librarian/__main__.py librarian/store.py librarian/cli.py
native/exclusive_rename.c scripts/deploy.py scripts/verify_release.py
scripts/clean_install.py scripts/trial_preflight.py scripts/package_release.py
scripts/heldout.py review/handoff/acceptance.py tests/regression/heldout.json
docs/project/DECISIONS.md docs/project/KNOWN_ISSUES.md
docs/project/NEXT_STEPS.md docs/project/BUILD_STATUS.md
docs/README.md docs/guides/QUICK_START.md docs/guides/OPERATOR.md
docs/guides/AGENT_INTEGRATION.md docs/guides/PRIVACY_AND_LIMITATIONS.md
docs/guides/TRIAL.md""".split())


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def git(root, *args, stdin=None):
    # Do not invoke a configured fsmonitor, pager or text conversion.
    return subprocess.run(["git", "--no-pager", "--no-optional-locks",
                           "-c", "core.fsmonitor=false", "-C", root, *args],
                          input=stdin, stdout=subprocess.PIPE, check=True).stdout


def clean_head(root):
    require(not git(root, "rev-parse", "--show-prefix").strip(), "Run at the Git root")
    require(not git(root, "status", "--porcelain=v1", "-z", "--untracked-files=all",
                    "--ignore-submodules=none"), "Uncommitted files. Review git status first.")
    return git(root, "rev-parse", "--verify", "HEAD").decode().strip()


def check_name(name, seen):
    parts = name.split("/")
    require(all(re.fullmatch(r"[A-Za-z0-9_. -]+", x) and x not in (".", "..")
                and x == x.strip() and not x.endswith(".") for x in parts),
            f"Unsupported path {name!r}")
    key = unicodedata.normalize("NFD", name).casefold()
    require(key not in seen, f"Path collision {name}")
    seen.add(key)
    for part in key.split("/"):
        require(not part.startswith((".env", "id_rsa", "id_ed25519"))
                and part not in {".git", ".venv", "__pycache__", ".ds_store", "state",
                                 "secrets", "credentials", "node_modules", "backups"}
                and not re.search(r"\.(sqlite\w*|db|pem|key|pfx|p12|zip|env)([.-]|$)", part),
                f"Private or generated path {name}")
    require(name in ROOT or (parts[0] in TREES and len(parts) > 1 and
            (Path(name).suffix in EXTENSIONS or parts[-1] in {"SHA256SUMS", "post-commit"})),
            f"Unclassified file {name}. Review and update the policy.")


def snapshot(root, commit):
    entries, seen = [], set()
    for line in git(root, "ls-tree", "-rz", commit).split(b"\0")[:-1]:
        meta, raw_name = line.split(b"\t", 1)
        mode, kind, oid = meta.split()
        name = raw_name.decode()
        require(kind == b"blob" and mode in (b"100644", b"100755"), f"Link or special file {name}")
        check_name(name, seen)
        entries.append((name, int(mode, 8), oid))
    # Read all files at the same commit. Git archive export-ignore and depth
    # filters cannot accidentally hide a nested fixture or migration here.
    stream = io.BytesIO(git(root, "cat-file", "--batch",
                            stdin=b"".join(oid+b"\n" for _, _, oid in entries)))
    files = {}
    for name, mode, oid in entries:
        actual, kind, size = stream.readline().split()
        raw = stream.read(int(size))
        require(actual == oid and kind == b"blob" and len(raw) == int(size)
                and stream.read(1) == b"\n", "Incomplete Git object")
        require(b"\0" not in raw and not raw.startswith(b"version https://git-lfs.github.com/spec/")
                and not re.search(rb"(?m)^-----BEGIN [A-Z ]*PRIVATE KEY-----\s*$", raw)
                and not re.search(rb"/" rb"Users/[^/\s]+/", raw), f"Review sensitive or binary input {name}")
        raw.decode("utf-8")
        files[name] = (raw, mode)
    project = tomllib.loads(files["pyproject.toml"][0].decode())["project"]
    version = project["version"]
    require(project["name"] == "nexus-librarian" and re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+(?:\.dev[0-9]+|rc[0-9]+)?", version),
            "Unexpected package identity")
    require(re.search(rb'(?m)^__version__ = "' + re.escape(version.encode()) + rb'"$',
                      files["librarian/__init__.py"][0]), "Version mismatch")
    schema = int(re.search(rb"(?m)^SCHEMA = (\d+)$", files["librarian/store.py"][0])[1])
    needed = REQUIRED | {f"librarian/migrations/{n:03}.sql" for n in range(1, schema+1)}
    require(not needed.difference(files), f"Missing required files {sorted(needed.difference(files))}")
    require(any(n.startswith("tests/test_") for n in files), "Test suite missing")
    require(files["librarian.sh"][1] == 0o100755, "Launcher lost executable bit")
    return files, version, schema


def payload(root, head):
    files, version, schema = snapshot(root, head)
    parents = git(root, "show", "-s", "--format=%P", head).decode().split()
    base = parents[:1] or ["--root"]
    changes = git(root, "diff-tree", "--no-commit-id", "--no-renames", "--no-ext-diff",
                  "--name-status", "-r", *base, head)
    info = {"kind": "local source checkpoint", "version": version, "schema": schema,
            "commit": head, "parents": parents, "files": len(files),
            "tests": "not run by bundler", "release_approved": False,
            "builder_sha256": digest(Path(__file__).read_bytes())}
    about = f"""# Nexus Librarian {version} · source checkpoint

Commit `{head}` · schema {schema} · {len(files)} tracked files
Start with CHANGES.txt (first parent), then nexus-librarian/KNOWN_ISSUES.md.
The source tree is exact. Its reports/ and top-level SHA256SUMS are historical.
Use the outer SHA256SUMS for this checkpoint. No test or release verdict is implied.
This local archive may contain synthetic fixtures and old logs. Review before sharing.

From the outer extracted folder on macOS, verify before running trusted code.

    shasum -a 256 -c SHA256SUMS
    cd nexus-librarian
    python3.12 scripts/deploy.py --wheelhouse /absolute/path/to/verified-wheels
    ./librarian.sh doctor
    python3.12 scripts/trial_preflight.py

Supply a compatible wheelhouse separately. No personal projects are needed.
"""
    result = {"nexus-librarian/"+n: data for n, data in files.items()}
    result["START-HERE.md"] = (about.encode(), 0o100644)
    result["CHANGES.txt"] = (changes, 0o100644)
    result["CHECKPOINT.json"] = ((json.dumps(info, indent=2, sort_keys=True)+"\n").encode(), 0o100644)
    result["SHA256SUMS"] = ("".join(f"{digest(raw)}  {name}\n"
                           for name, (raw, _) in sorted(result.items())).encode(), 0o100644)
    return result, "Nexus_Change_"+version+"_"+head[:12]


def encode(data):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as archive:
        for name, (raw, mode) in sorted(data.items()):
            entry = zipfile.ZipInfo(name, (2000, 1, 1, 0, 0, 0))
            entry.create_system = 3
            entry.external_attr = mode << 16
            archive.writestr(entry, raw, zipfile.ZIP_DEFLATED, compresslevel=9)
    return buf.getvalue()


def build(root, output, check=False):
    head = clean_head(root)
    require(not output.is_relative_to(root), "Output must be outside the checkout")
    data, label = payload(root, head)
    raw = encode(data)
    target = output / label
    name = label + ".zip"
    receipt = f"{digest(raw)}  {name}\n".encode()

    def verify(folder):
        require(not folder.is_symlink() and folder.is_dir(), "Bundle directory missing or unsafe")
        for file, expected in ((folder/name, raw), (folder/(name+".sha256"), receipt)):
            require(not file.is_symlink() and file.is_file() and file.read_bytes() == expected,
                    f"Missing or changed {file.name}. Preserve it and investigate.")
        with zipfile.ZipFile(folder/name) as archive:
            require(archive.namelist() == sorted(data), "Wrong archive membership")
            for member in archive.infolist():
                require((archive.read(member), member.external_attr >> 16) == data[member.filename],
                        f"ZIP mismatch {member.filename}")
        require(clean_head(root) == head, "Checkout changed during packaging")

    if check or target.exists() or target.is_symlink():
        verify(target)
    else:
        output.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix=".partial-", dir=output) as temp:
            stage = Path(temp) / label
            stage.mkdir()
            (stage/name).write_bytes(raw)
            (stage/(name+".sha256")).write_bytes(receipt)
            verify(stage)
            stage.rename(target)
    return {"bundle": str(target/name), "sha256": digest(raw), "commit": head,
            "tracked": len(data)-4, "status": "source verified", "tests": "not run"}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=Path.cwd(), help="candidate Git root")
    parser.add_argument("--out", type=Path, help="default is change-bundles beside the checkout")
    parser.add_argument("--check", action="store_true", help="require a matching existing bundle")
    args = parser.parse_args()
    os.umask(0o077)
    try:
        root = args.repo.resolve()
        print(json.dumps(build(root, (args.out or root.parent/"change-bundles").resolve(), args.check)))
    except (ValueError, OSError, KeyError, TypeError, subprocess.CalledProcessError,
            zipfile.BadZipFile) as exc:
        sys.exit(f"Checkpoint failed. {exc}")
