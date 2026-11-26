"""Canonical content identities and confined filesystem operations."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path, PurePosixPath, PureWindowsPath
import tempfile
from datetime import datetime, timezone

from .errors import require


def now():
    return datetime.now(timezone.utc).isoformat()


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)


def digest(value):
    data = value if isinstance(value, bytes) else canonical(value).encode("utf-8")
    return "sha256:" + hashlib.sha256(data).hexdigest()


def relative(value):
    require(isinstance(value, str) and value and "\\" not in value and "\x00" not in value,
            "INVALID_PATH", "Expected a normalized relative POSIX path")
    path = PurePosixPath(value)
    require(not path.is_absolute() and not PureWindowsPath(value).drive and
            all(part not in {"", ".", ".."} for part in value.split("/")) and str(path) == value,
            "INVALID_PATH", "Path must be normalized and cannot escape the project")
    return value


def confined(root, value, *, private=False):
    relative(value)
    root = Path(root).resolve()
    path = root / value
    require(private or not any(part.casefold() in {".git", ".mark2"} for part in value.split("/")), "PROTECTED_PATH", "Runtime and Git state are protected at every depth")
    current = root
    for part in Path(value).parts:
        current /= part
        require(not current.is_symlink(), "SYMLINK_PATH", "Symlink paths are not admissible")
    require(path.resolve().is_relative_to(root), "PATH_ESCAPE", "Path escapes project root")
    if path.exists():
        require(path.is_file() or path.is_dir(), "SPECIAL_FILE", "Special filesystem inputs are unsupported")
        if path.is_file():
            require(path.stat().st_nlink == 1, "HARDLINK_PATH", "Hard-linked files are not admissible")
    return path


def atomic_write(path, data, *, mode=0o600):
    path = Path(path)
    require(not path.is_symlink(), "SYMLINK_PATH", "Refusing a symlink destination")
    path.parent.mkdir(parents=True, exist_ok=True)
    encoded = data.encode("utf-8") if isinstance(data, str) else data
    fd, name = tempfile.mkstemp(prefix=".mark2-write-", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as stream:
            os.fchmod(stream.fileno(), mode)
            stream.write(encoded)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(name, path)
        if hasattr(os, "O_DIRECTORY"):
            directory = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
            try:
                os.fsync(directory)
            finally:
                os.close(directory)
    finally:
        if os.path.exists(name):
            os.unlink(name)
