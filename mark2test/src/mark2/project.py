"""Repository identity, bounded discovery, and complete local content snapshots."""
from __future__ import annotations

import os
import json
from pathlib import Path
import shutil
import subprocess
import uuid

from .errors import require
from .util import atomic_write, canonical, confined, digest

PRIVATE_IGNORE = "/local.json\n/state.sqlite3*\n/artifacts/\n/cache/\n/exports/\n"
EXCLUDED = {".git", ".mark2", ".venv", "venv", "node_modules", "__pycache__", ".pytest_cache", ".mypy_cache"}
def installation_root(module_file):
    package = Path(module_file).resolve().parent
    # Source archives use src/mark2; installed wheels end at the package itself.
    # Walking two parents in site-packages would incorrectly own sibling repos.
    return package.parent.parent if package.parent.name == "src" else package


KIT_ROOT = installation_root(__file__)


def find_project_root(start=None):
    current = Path(start or ".").resolve()
    if current.is_file():
        current = current.parent
    for directory in (current, *current.parents):
        if (directory / ".mark2").is_dir():
            return directory
    for directory in (current, *current.parents):
        if (directory / ".git").is_dir() or (directory / ".git").is_file():
            return directory
    return current


def root_path(root):
    path = Path(root).resolve()
    if not (path / ".mark2").is_dir():
        detected = find_project_root(path)
        if (detected / ".mark2").is_dir():
            path = detected
    require(path.is_dir(), "PROJECT_MISSING", "Project root must exist")
    return path


def git(root, *args, check=True):
    return subprocess.run(["git", "-c", "core.fsmonitor=false", "-c", "core.hooksPath=/dev/null", *args],
                          cwd=root, capture_output=True, check=check)


def is_git(root):
    return bool(shutil.which("git") and git(root, "rev-parse", "--is-inside-work-tree", check=False).returncode == 0)


def inventory(root, *, max_files=50000, max_bytes=256_000_000):
    """Hash all nonexcluded files, including dotfiles/untracked/ignored inputs.

    Git internals and dependency/cache trees are intentionally excluded. Plans
    requiring excluded inputs fail before checks. No target code is imported.
    """
    root = root_path(root)
    rows = {}
    total = 0
    for parent, dirs, names in os.walk(root, followlinks=False):
        directory = Path(parent)
        dirs[:] = sorted(d for d in dirs if d.casefold() not in EXCLUDED and not (directory / d).is_symlink()
                         and (directory / d).resolve() != KIT_ROOT)
        for name in sorted(names):
            if name.casefold() in EXCLUDED:continue
            path = directory / name
            key = path.relative_to(root).as_posix()
            if path.is_symlink():
                rows[key] = {"symlink": os.readlink(path)}
                continue
            require(path.is_file(), "SPECIAL_FILE", "Snapshot includes an unsupported special file")
            size = path.stat().st_size
            total += size
            require(len(rows) < max_files and total <= max_bytes, "SNAPSHOT_BOUND", "Snapshot exceeds limits; narrow the project root")
            rows[key] = {"hash": digest(path.read_bytes()), "executable": bool(path.stat().st_mode & 0o111)}
        # A symlinked directory is evidence even though its content is excluded.
        for name in sorted(os.listdir(directory)):
            path = directory / name
            if path.is_symlink() and path.is_dir() and name.casefold() not in EXCLUDED:
                rows[path.relative_to(root).as_posix()] = {"symlink": os.readlink(path)}
    return rows


def snapshot(root):
    return digest(inventory(root))


def changes(before, after):
    return sorted(key for key in before.keys() | after.keys() if before.get(key) != after.get(key))


def ensure_private(root):
    root = root_path(root)
    state = confined(root, ".mark2", private=True)
    require(state.is_dir(), "NOT_INITIALIZED", "Initialize the project before writing private state")
    for name in ("local.json", "state.sqlite3", "artifacts", "cache", "exports"):
        confined(root, ".mark2/" + name, private=True)
    if is_git(root):
        tracked = git(root, "ls-files", "-z", "--", ".mark2").stdout.split(b"\0")
        forbidden = (".mark2/local.json", ".mark2/state.sqlite3", ".mark2/artifacts/", ".mark2/cache/", ".mark2/exports/")
        require(not any(p.decode(errors="replace").startswith(forbidden) for p in tracked if p),
                "PRIVATE_TRACKED", "Private Mark 2 state is tracked; select a private location before initialization")
        for name in ("local.json", "state.sqlite3", "state.sqlite3-wal", "artifacts/probe", "cache/probe", "exports/probe"):
            result = git(root, "check-ignore", "--no-index", "-q", ".mark2/" + name, check=False)
            require(result.returncode == 0, "PRIVATE_EXPOSED", "Git rules expose .mark2/" + name)
    os.chmod(state, 0o700)
    return state


def binding(root, *, _rebind_transaction=None):
    root = root_path(root)
    ensure_private(root)
    path = confined(root, ".mark2/local.json", private=True)
    require(path.is_file(), "NOT_INITIALIZED", "Missing project binding")
    value = json.loads(path.read_text())
    require(value.get("schema") == "local-binding/v1" and value.get("root") == str(root),
            "PROJECT_BINDING", "Local identity belongs to another root; initialize a new identity without importing history")
    require(not value.get("rebind_pending") or value["rebind_pending"] == _rebind_transaction, "REBIND_PENDING", "Finish the saved identity transaction before starting ordinary work")
    uuid.UUID(value["project_id"])
    return value


def discover(root):
    root = root_path(root)
    languages = []
    conventions = []
    commands = []
    for name in ("AGENTS.md", "CLAUDE.md", ".editorconfig", "ruff.toml", ".ruff.toml", "pytest.ini", "tsconfig.json"):
        path = root / name
        if path.is_file() and not path.is_symlink() and path.stat().st_size <= 100000:
            conventions.append({"rule": "Consult repository conventions in " + name + "; interpret them within current task authority",
                                "source": name, "source_hash": digest(path.read_bytes()), "confidence": "observed"})
    for name, language in (("pyproject.toml", "Python"), ("package.json", "JavaScript/TypeScript"),
                           ("Cargo.toml", "Rust"), ("go.mod", "Go"), ("pom.xml", "Java")):
        path = root / name
        if path.is_file() and not path.is_symlink():
            languages.append(language)
            if path.stat().st_size > 100000:
                continue
            conventions.append({"rule": "Follow existing " + language + " package conventions", "source": name,
                                "source_hash": digest(path.read_bytes()), "confidence": "observed"})
            if name == "package.json":
                try:
                    data = json.loads(path.read_text()[:100000])
                    commands += [{"id": "package:" + key, "source": name, "script": value, "approved": False}
                                 for key, value in data.get("scripts", {}).items() if isinstance(value, str) and len("package:" + key) <= 100 and len(value) <= 4000][:30]
                except (ValueError, AttributeError):
                    pass
    profile = {"schema": "project-profile/v1", "purpose": "Repository-specific coding", "languages": languages,
               "conventions": conventions, "roots": [name for name in ("src", "tests", "app", "packages") if (root / name).is_dir()],
               "command_refs": [row["id"] for row in commands], "restrictions": [".git", ".mark2"]}
    # Discovery constructs this fixed metadata shape from bounded inputs.
    # Runtime consumers perform full JSON Schema validation after dependency
    # setup; inspect/preview must also work under Python -S.
    return profile, commands


def repository_map(root, **options):
    """Bounded navigation; authoritative workspace inventories remain independent."""
    from .symbols import repository_map as build_map
    return build_map(root,**options)
