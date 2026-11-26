"""Load only packaged, hash-verified assets; never search the Nexus checkout."""
from __future__ import annotations

import json
from importlib.resources import files

from .errors import require
from .util import digest, relative
from . import __version__

_PROCESS_RUNTIME_PIN = None


def manifest():
    value = json.loads(files("mark2").joinpath("resources/manifest.json").read_text(encoding="utf-8"))
    require(value.get("schema") == "manifest/v1", "RESOURCE_VERSION", "Unsupported resource manifest")
    return value


def read(name):
    relative(name)
    expected = manifest()["assets"].get(name)
    require(expected is not None, "RESOURCE_MISSING", "Asset is not in the resource manifest: " + name)
    data = files("mark2").joinpath("resources/" + name).read_bytes()
    require(digest(data) == expected, "RESOURCE_HASH", "Packaged asset hash mismatch: " + name)
    return data.decode("utf-8")


def load(name):
    return json.loads(read(name))


def resource_hash():
    validate_runtime()
    return digest(manifest())


def validate_runtime():
    """Bind resource identities to the exact packaged Python implementation.

    A source replacement cannot inherit an active process's loaded code or an
    old task's resource pin merely by leaving the display version unchanged.
    """
    global _PROCESS_RUNTIME_PIN
    declaration = load("runtime-integrity.json")
    require(set(declaration) == {"schema", "runtime_version", "files"} and declaration["schema"] == "runtime-integrity/v1" and
            declaration["runtime_version"] == __version__ and isinstance(declaration["files"], dict) and
            0 < len(declaration["files"]) <= 256, "RUNTIME_VERSION", "Invalid runtime implementation declaration")
    root = files("mark2")
    actual = {}
    def scan(directory, prefix=""):
        for entry in directory.iterdir():
            if entry.name in {"resources", "__pycache__"}:
                continue
            require(not getattr(entry, "is_symlink", lambda: False)(), "RUNTIME_PATH", "Runtime code cannot be a symlink")
            name = prefix + entry.name
            if entry.is_dir():
                scan(entry, name + "/")
            elif name.endswith(".py"):
                relative(name)
                content = entry.read_bytes()
                require(len(actual) < 256 and len(content) <= 1_000_000, "RUNTIME_BOUND", "Runtime source inventory exceeds its release bound")
                actual[name] = digest(content)
    scan(root)
    require(set(actual) == set(declaration["files"]), "RUNTIME_FILES", "Runtime module inventory differs from the packaged release")
    require(actual == declaration["files"], "RUNTIME_HASH", "Runtime source changed; validate and rebuild the versioned installation before use")
    pin = digest(declaration)
    require(_PROCESS_RUNTIME_PIN is None or _PROCESS_RUNTIME_PIN == pin, "RUNTIME_RESTART_REQUIRED", "Runtime implementation changed in an active process; use a new process for the new installation")
    _PROCESS_RUNTIME_PIN = pin
    return pin


def validate_resources():
    for name in manifest()["assets"]:
        read(name)
    return {"resource_hash": resource_hash(), "runtime_hash": validate_runtime(), "assets": len(manifest()["assets"])}
