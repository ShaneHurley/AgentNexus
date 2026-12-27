"""Read-only project snapshots. Reuse Librarian path, content and Git filters."""
import contextlib
from pathlib import Path
import os
import sys
import tempfile
import shutil

from librarian import config, privacy, tidy
from .runtime import HOME, ROOT, canonical, digest, save

TEXT = set(tidy.PROSE) | tidy.CODE | {".toml", ".yaml", ".yml", ".json", ".xml", ".csv"}
HISTORY = {"archive", "_archive", "archived", "history", "reviews", "backups", "releases"}
MAX_TEXT = 2 * 1024**2


def root_for(folder):
    root = Path(folder).expanduser().resolve(strict=True)
    if not root.is_dir() or any(root.is_relative_to(state) or state.is_relative_to(root)
                                for state in (HOME, ROOT / "workspace")):
        raise ValueError("Use a project directory separate from Librarian's runtime workspace")
    return root


def read(root, path, limit=MAX_TEXT):
    candidate = root
    for part in path.split("/"):
        if part in {"", ".", ".."} or "\\" in part:
            raise ValueError("Unsafe path")
        candidate = candidate / part
        if candidate.is_symlink():
            raise ValueError("Symlink excluded")
    if not candidate.is_file() or candidate.stat().st_size > limit:
        raise ValueError("Not a readable regular file within size limits")
    with candidate.open("rb") as f:
        raw = f.read(limit + 1)
    if len(raw) > limit:
        raise ValueError("File grew past size limit")
    return raw


def inventory(root, *, include_binary=False, known_shas=None):
    with contextlib.redirect_stdout(sys.stderr):
        kept, left = tidy.survey(root, exclude=tuple(HISTORY))
    files = {}
    for name in sorted(kept):
        path = Path(name)
        suffix = path.suffix.lower()
        if (any(ord(char) < 32 for char in name) or any(part.lower() in HISTORY for part in path.parts)
                or config.is_secret_path(name)):
            left[name] = "historical or restricted"
            continue
        is_text = suffix in TEXT
        if not is_text and not include_binary:
            left[name] = "unsupported text format"
            continue
        try:
            raw = read(root, name, MAX_TEXT if is_text else tidy.BIG_FILE)
            sha = digest(raw)
            # Content filters depend on file type. A rename from .py to .txt
            # requires a fresh check even when every byte is identical.
            if is_text and (known_shas is None or known_shas.get(name) != sha):
                text = raw.decode("utf-8")
                if "\x00" in text or privacy.find_secrets(text, suffix):
                    left[name] = "binary or possible secret"
                    continue
            files[name] = {"path": name, "size": len(raw), "sha256": sha}
        except (ValueError, OSError):
            left[name] = "unreadable, too large, or invalid text"
    return files, left


def checked(root, row):
    data = read(root, row["path"], tidy.BIG_FILE)
    if digest(data) != row["sha256"]:
        raise ValueError("Source changed, refresh the project")
    return data


def preview(run, root):
    files, skipped = inventory(root, include_binary=True)
    rows = run["filing"](list(files.values()))
    if len(rows) != len(files) or {r["path"] for r in rows} != set(files):
        raise ValueError("Plan must account for every selected file")
    targets = set()
    for row in rows:
        target = row["target"]
        if ("\\" in target or any(p in ("", ".", "..") for p in target.split("/"))
                or target.casefold() in targets or row["sha256"] != files[row["path"]]["sha256"]):
            raise ValueError("Unsafe, duplicate or altered destination")
        targets.add(target.casefold())
    result = {"root":str(root), "policy":run.identity("filing"), "files":rows, "excluded":skipped}
    result["approval"] = digest(canonical(result).encode())
    return result


def copy_plan(run, root, approval, destination):
    plan = preview(run, root)
    if approval != plan["approval"]:
        raise ValueError("Preview required or files changed since preview")
    dest = Path(destination).expanduser()
    if os.path.lexists(dest):
        raise ValueError("Choose a new destination")
    dest = dest.resolve()
    if root in dest.parents or dest in root.parents or dest == root or not dest.parent.is_dir():
        raise ValueError("Choose a separate destination under an existing parent")
    stage = Path(tempfile.mkdtemp(prefix=".myagents-", dir=dest.parent))
    try:
        for item in plan["files"]:
            target = stage / item["target"]
            target.parent.mkdir(exist_ok=True, parents=True)
            data = checked(root, item)
            with target.open("xb") as file:
                file.write(data)
            if digest(target.read_bytes()) != item["sha256"]:
                raise ValueError("Copy verification failed")
        if os.path.lexists(dest) or preview(run, root)["approval"] != approval:
            raise ValueError("Source or destination changed")
        stage.rename(dest)
    finally:
        if stage.exists():
            shutil.rmtree(stage)
    save(HOME / "copies" / (approval + ".json"), dict(plan, destination=str(dest)))
    return {"verified":len(plan["files"]), "destination":str(dest), "approval":approval}
