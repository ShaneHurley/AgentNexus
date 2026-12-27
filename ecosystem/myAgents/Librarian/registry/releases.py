"""Local release lookup for manifest-based components. Python 3.11+, no installs."""
from hashlib import sha256
from pathlib import Path
import re
import tomllib

STABLE = re.compile(r"v(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)")


def read_file(folder, relative):
    parts = relative.split("/")
    path = folder
    for part in parts:
        if part in {"", ".", ".."}:
            raise ValueError(f"Invalid path {relative!r}")
        path = path / part
        if path.is_symlink():
            raise ValueError(f"Link in release path {relative!r}")
    if not path.is_file():
        raise ValueError(f"Missing file {relative!r}")
    return path.read_bytes()


def resolve(name, config, lock=None):
    root = Path(config["releases"]).expanduser()
    if not root.is_absolute() or root.is_symlink():
        raise ValueError("Expected an absolute local release directory")
    versions = {tuple(map(int, match.groups())): p for p in root.iterdir()
                if (match := STABLE.fullmatch(p.name)) and p.is_dir() and not p.is_symlink()}
    if not versions:
        raise ValueError("No stable release directories found")
    approved = config.get("approved")
    if approved is not None:
        if not isinstance(approved, dict) or not approved or not all(
            STABLE.fullmatch(tag) and isinstance(value, str) and re.fullmatch("[0-9a-f]{64}", value)
            for tag, value in approved.items()
        ):
            raise ValueError("Expected approved stable versions and manifest hashes")
        versions = {v: folder for v, folder in versions.items() if folder.name in approved}
        if not versions:
            raise ValueError("No approved stable release installed")
    if lock is None:
        folder = versions[max(versions)]
    else:
        if not isinstance(lock, dict) or lock.get("name") != name:
            raise ValueError("Wrong dependency in lock")
        folder = next((p for p in versions.values() if p.name == lock.get("release")), None)
        if folder is None:
            raise ValueError("Locked release missing")
    manifest = read_file(folder, "RELEASE_MANIFEST.sha256")
    pin = dict(name=name, package=config["package"], release=folder.name,
               manifest_sha256=sha256(manifest).hexdigest(), files=config["files"])
    if approved is not None and approved[folder.name] != pin["manifest_sha256"]:
        raise ValueError(f"Manifest differs from approved release {folder.name}")
    if lock is not None and lock != pin:
        raise ValueError("Release or file selection changed since lock")
    needed = {"pyproject.toml", *pin["files"].values()}
    contents, seen = {}, set()
    for line in manifest.decode("utf-8").splitlines():
        expected, sep, path = line.partition("  ")
        if not sep or not re.fullmatch("[0-9a-f]{64}", expected) or path in seen:
            raise ValueError("Invalid manifest")
        seen.add(path)
        data = read_file(folder, path)
        if sha256(data).hexdigest() != expected:
            raise ValueError(f"Changed file in {folder.name}: {path}")
        if path in needed:
            contents[path] = data
    if needed - seen:
        raise ValueError(f"Required files missing from {folder.name}: {sorted(needed-seen)}")
    project = tomllib.loads(contents["pyproject.toml"].decode("utf-8"))["project"]
    if project["name"] != pin["package"] or project["version"] != folder.name[1:]:
        raise ValueError(f"Package metadata disagrees with {folder.name}")
    return pin, {key: contents[path] for key, path in pin["files"].items()}




def repository(name, root, prefix=""):
    """Describe an independent local checkout without fetching or switching branches."""
    import subprocess

    def git(*args):
        return subprocess.check_output(
            ["git", "--no-optional-locks", "-C", str(root), *args], text=True
        ).strip()

    if not (root / ".git").exists() or Path(git("rev-parse", "--show-toplevel")).resolve() != root.resolve():
        raise ValueError(f"{name} must have its own Git repository")
    tags = {}
    for tag in git("tag", "--list").splitlines():
        match = STABLE.fullmatch(tag.removeprefix(prefix)) if tag.startswith(prefix) else None
        if match:
            tags[tuple(map(int, match.groups()))] = tag
    tag = tags[max(tags)] if tags else None
    head = git("rev-parse", "HEAD")
    release = git("rev-parse", "--verify", f"refs/tags/{tag}^{{commit}}") if tag else None
    dirty = bool(git("status", "--porcelain", "--untracked-files=normal"))
    return dict(name=name, path=str(root), release=tag, release_commit=release,
                checkout=head, dirty=dirty, matches_release=head == release and not dirty)
