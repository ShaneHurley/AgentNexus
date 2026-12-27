"""Local component selection, immutable per invocation. No project-supplied imports."""
import hashlib
import inspect
import json
import os
from pathlib import Path
from functools import lru_cache
import tempfile
import tomllib
import types

from registry.releases import resolve, read_file
from librarian import meter

ROOT = Path(__file__).resolve().parents[1]
HOME = Path(os.environ.get("MYAGENTS_HOME") or ROOT / "workspace").expanduser().resolve()
SETTINGS = ROOT / "registry/locations.toml"
SIGNATURES = {"extract": ("extract", 2), "filing": ("plan", 1), "ai": ("propose", 1),
              "human": ("render", 3), "compress": ("compress", 2), "rank": ("score", 3)}


def settings():
    return tomllib.loads(SETTINGS.read_text())


def location(key):
    return (ROOT / Path(settings()["locations"][key]).expanduser()).resolve()


def digest(data):
    return hashlib.sha256(data).hexdigest()


def canonical(obj):
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def save(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, mode="w", encoding="utf8", delete=False) as f:
        json.dump(data, f, ensure_ascii=False, indent=2, sort_keys=True)
        f.write("\n")
    os.replace(f.name, path)


def active():
    path = HOME / "active.json"
    return json.loads(path.read_bytes()) if path.exists() else {}


def package(name, lock=None):
    cfg = settings()["packages"][name].copy()
    cfg["releases"] = os.path.abspath(ROOT / Path(cfg["releases"]).expanduser())
    return resolve(name, cfg, lock)


class Run:
    def __init__(self, overrides=None, lock=None, defaults=None, roles=None):
        book = settings()
        self.book = book
        self.lock = {"format": 1, "parts": {}, "packages": {}}
        self.pinned = lock
        if lock is not None:
            if overrides or not isinstance(lock, dict) or lock.get("format") != 1:
                raise ValueError("Invalid run lock or conflicting overrides")
            chosen = {k: v["name"] for k, v in lock["parts"].items()}
            if not set(roles or SIGNATURES).issubset(chosen):
                raise ValueError("Incomplete lock")
        else:
            chosen = {**book["default"], **(active() if defaults is None else defaults), **(overrides or {})}
        if set(chosen) - set(SIGNATURES):
            raise ValueError("Unknown or missing component")
        self.functions = {}
        self.files = {}
        selected = set(roles or SIGNATURES)
        if lock is not None:
            selected = set(lock["parts"])
        for role, name in chosen.items():
            if role not in selected:
                continue
            path = book["plugins"][role][name]
            owners = [a["location"] for a in book["agents"].values() if role in a["parts"]]
            if len(owners) != 1:
                raise ValueError(f"Expected exactly one agent for {role}")
            repo = location(owners[0])
            source = read_file(repo / "components", path)
            spec = {"name": name, "file": path, "sha256": digest(source)}
            if lock is not None and lock["parts"][role] != spec:
                raise ValueError(f"Changed plugin {role}. Restore its locked revision.")
            module = types.ModuleType(f"myagents_{role}")
            module.__file__ = str(repo / "components" / path)
            exec(compile(source, module.__file__, "exec"), module.__dict__)
            function, argc = SIGNATURES[role]
            fn = getattr(module, function)
            inspect.signature(fn).bind(*([None] * argc))
            self.functions[role] = fn
            self.lock["parts"][role] = spec
        for key in (lock or {}).get("packages", {}):
            self.load(key)

    def load(self, key):
        if key not in self.files:
            previous = self.pinned["packages"][key] if self.pinned is not None else None
            pin, raw = package(key, previous)
            self.lock["packages"][key] = pin
            self.files[key] = {k: data.decode() for k, data in raw.items()}
        return self.files[key]

    def __getitem__(self, key):
        return self.functions[key]

    def identity(self, *roles):
        return digest(canonical([self.lock["parts"][r] for r in roles]).encode())


@lru_cache(maxsize=1)
def _counter():
    return meter.meter_for("tokens")[1]


def size(packet):
    return _counter()(packet)
