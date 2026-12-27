"""Pure, filesystem-free file organization and version planning."""

from __future__ import annotations

from collections import defaultdict
import re
from typing import Any

_CATEGORIES: dict[str, str] = {
    # Docs
    ".md": "docs",
    ".markdown": "docs",
    ".txt": "docs",
    ".rst": "docs",
    ".pdf": "docs",
    ".doc": "docs",
    ".docx": "docs",
    ".odt": "docs",
    ".rtf": "docs",
    ".tex": "docs",
    ".org": "docs",
    ".adoc": "docs",
    # Code
    ".py": "code",
    ".js": "code",
    ".jsx": "code",
    ".ts": "code",
    ".tsx": "code",
    ".mjs": "code",
    ".cjs": "code",
    ".java": "code",
    ".c": "code",
    ".h": "code",
    ".cpp": "code",
    ".hpp": "code",
    ".cc": "code",
    ".go": "code",
    ".rs": "code",
    ".rb": "code",
    ".php": "code",
    ".sh": "code",
    ".bash": "code",
    ".zsh": "code",
    ".sql": "code",
    ".css": "code",
    ".scss": "code",
    ".html": "code",
    ".htm": "code",
    ".swift": "code",
    ".kt": "code",
    ".scala": "code",
    ".r": "code",
    ".lua": "code",
    ".pl": "code",
    # Data
    ".json": "data",
    ".jsonl": "data",
    ".yaml": "data",
    ".yml": "data",
    ".toml": "data",
    ".ini": "data",
    ".cfg": "data",
    ".conf": "data",
    ".xml": "data",
    ".csv": "data",
    ".tsv": "data",
    ".parquet": "data",
    ".sqlite": "data",
    ".db": "data",
    ".xlsx": "data",
    ".xls": "data",
    ".ods": "data",
    ".env": "data",
    # Media
    ".png": "media",
    ".jpg": "media",
    ".jpeg": "media",
    ".gif": "media",
    ".webp": "media",
    ".svg": "media",
    ".bmp": "media",
    ".ico": "media",
    ".tiff": "media",
    ".tif": "media",
    ".mp3": "media",
    ".wav": "media",
    ".flac": "media",
    ".ogg": "media",
    ".m4a": "media",
    ".aac": "media",
    ".mp4": "media",
    ".mov": "media",
    ".avi": "media",
    ".mkv": "media",
    ".webm": "media",
    # Archives
    ".zip": "archives",
    ".tar": "archives",
    ".gz": "archives",
    ".tgz": "archives",
    ".bz2": "archives",
    ".xz": "archives",
    ".zst": "archives",
    ".7z": "archives",
    ".rar": "archives",
}

_COMPOUND_EXTS = (".tar.gz", ".tar.bz2", ".tar.xz", ".tar.zst")
_HEX_RE = re.compile(r"^[0-9a-fA-F]+$")
_DRIVE_RE = re.compile(r"^[A-Za-z]:")
_VERSION_RE = re.compile(
    r"^(?P<base>.+?)[-_. ]"
    r"(?:[vV](?P<vnum>\d+(?:\.\d+)*)|(?P<dnum>\d+(?:\.\d+)+))"
    r"(?P<pre>(?:[-_. ]?(?:alpha|beta|rc|pre|preview|dev|snapshot)(?:[-_.]?\d+)*)|(?:(?:a|b)\d+))?"
    r"(?P<build>\+[0-9A-Za-z.-]+)?$",
    re.IGNORECASE,
)
_PRE_STAGE_RANK = {
    "dev": 0,
    "alpha": 1,
    "a": 1,
    "beta": 2,
    "b": 2,
    "pre": 3,
    "preview": 3,
    "snapshot": 4,
    "rc": 5,
}
_PRE_PARTS_RE = re.compile(r"^(alpha|beta|rc|preview|pre|dev|snapshot|a|b)(.*)$", re.IGNORECASE)


def _validate_row(row: Any) -> tuple[str, str, int]:
    if not isinstance(row, dict):
        raise ValueError("Each file entry must be a dict")
    for key in ("path", "sha256", "size"):
        if key not in row:
            raise ValueError(f"Missing required field: {key}")

    path = row["path"]
    if not isinstance(path, str) or not path:
        raise ValueError(f"Invalid path: {path!r}")
    if "\x00" in path or "\\" in path:
        raise ValueError(f"Invalid path: {path!r}")
    if path.startswith("/") or _DRIVE_RE.match(path):
        raise ValueError(f"Absolute path not allowed: {path!r}")
    parts = path.split("/")
    for part in parts:
        if part in ("", ".", ".."):
            raise ValueError(f"Invalid path segment in: {path!r}")

    sha256 = row["sha256"]
    if not isinstance(sha256, str) or not _HEX_RE.fullmatch(sha256) or len(sha256) != 64:
        raise ValueError(f"Invalid sha256: {sha256!r}")

    size = row["size"]
    if not isinstance(size, int) or isinstance(size, bool) or size < 0:
        raise ValueError(f"Invalid size: {size!r}")

    return path, sha256, size


def _split_path(path: str) -> tuple[str, str, str]:
    """Return (dir_with_slash_or_empty, stem, ext)."""
    slash = path.rfind("/")
    if slash >= 0:
        directory = path[: slash + 1]
        filename = path[slash + 1 :]
    else:
        directory = ""
        filename = path

    lower_name = filename.lower()
    for compound in _COMPOUND_EXTS:
        if lower_name.endswith(compound) and len(filename) > len(compound):
            split_at = len(filename) - len(compound)
            return directory, filename[:split_at], filename[split_at:]

    if _VERSION_RE.match(filename):
        return directory, filename, ""
    dot = filename.rfind(".")
    if dot > 0:
        return directory, filename[:dot], filename[dot:]
    return directory, filename, ""


def _categorize(ext: str) -> str:
    lower = ext.lower()
    if lower in _CATEGORIES:
        return _CATEGORIES[lower]
    last_dot = lower.rfind(".")
    if last_dot > 0:
        return _CATEGORIES.get(lower[last_dot:], "other")
    return "other"


def _parse_version(directory: str, stem: str, ext: str) -> tuple[str | None, str | None, bool, tuple[Any, ...]]:
    """Return (version_group, version, is_prerelease, sort_key)."""
    match = _VERSION_RE.match(stem)
    if not match:
        return None, None, False, ()

    base = match.group("base")
    num_str = match.group("vnum") or match.group("dnum")
    pre = match.group("pre") or ""
    build = match.group("build") or ""

    version = f"{num_str}{pre}{build}"
    group = f"{directory}{base.lower()}{ext.lower()}"
    nums = tuple(int(p) for p in num_str.split("."))

    if pre:
        stripped = pre.lstrip("-_. ")
        pre_match = _PRE_PARTS_RE.match(stripped)
        stage_rank = _PRE_STAGE_RANK[pre_match.group(1).lower()] if pre_match else -1
        rest = pre_match.group(2) if pre_match else stripped
        pre_nums = tuple(int(n) for n in re.findall(r"\d+", rest))
        return group, version, True, (nums, 0, stage_rank, pre_nums)

    return group, version, False, (nums, 1, 0, ())


def plan(files: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Return a deterministic filing plan with one output row per input file."""
    meta: list[dict[str, Any]] = []
    for raw in files:
        path, sha256, _size = _validate_row(raw)
        directory, stem, ext = _split_path(path)
        category = _categorize(ext or stem)
        version_group, version, is_prerelease, version_key = _parse_version(directory, stem, ext)
        row = dict(raw)
        row["category"] = category
        row["version_group"] = version_group
        row["version"] = version
        meta.append(
            {
                "row": row,
                "path": path,
                "sha_key": sha256.lower(),
                "base_target": f"{category}/{path}",
                "is_prerelease": is_prerelease,
                "version_key": version_key,
            }
        )

    # Identify each version group's latest stable version before duplicate canonical selection
    # so an unversioned or superseded duplicate cannot suppress a newer stable version.
    by_vgroup: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for item in meta:
        vg = item["row"]["version_group"]
        if vg is not None:
            by_vgroup[vg].append(item)

    latest_stable_ids: set[int] = set()
    for group in by_vgroup.values():
        stable = [it for it in group if not it["is_prerelease"]]
        if stable:
            winner = max(stable, key=lambda it: (it["version_key"], it["path"]))
            latest_stable_ids.add(id(winner))

    # Exact duplicates by hash; prefer non-prerelease, latest stable version, shallower path, then lexicographical path.
    by_hash: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for item in meta:
        by_hash[item["sha_key"]].append(item)
    for group in by_hash.values():
        group.sort(
            key=lambda it: (
                1 if it["is_prerelease"] else 0,
                0 if id(it) in latest_stable_ids else 1,
                it["path"].count("/"),
                it["path"],
            )
        )
        canonical_path = group[0]["path"]
        group[0]["row"]["duplicate_of"] = None
        for dup in group[1:]:
            dup["row"]["duplicate_of"] = canonical_path

    # Recommendations; never recommend duplicates, prereleases, or superseded versions.
    for item in meta:
        if item["row"]["version_group"] is None:
            item["row"]["recommended"] = item["row"]["duplicate_of"] is None
        else:
            item["row"]["recommended"] = (
                id(item) in latest_stable_ids and item["row"]["duplicate_of"] is None
            )

    # Resolve case-insensitive target and file/directory prefix collisions while preserving unique names.
    required_dirs_lower: set[str] = set()
    for item in meta:
        parts = item["base_target"].lower().split("/")
        for i in range(1, len(parts)):
            required_dirs_lower.add("/".join(parts[:i]))

    by_target_lower: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for item in meta:
        by_target_lower[item["base_target"].lower()].append(item)

    used_lower: set[str] = set()
    to_rename: list[dict[str, Any]] = []
    for key in sorted(by_target_lower):
        group = sorted(by_target_lower[key], key=lambda it: (it["path"], it["sha_key"]))
        if key in required_dirs_lower:
            to_rename.extend(group)
        else:
            keeper = group[0]
            keeper["row"]["target"] = keeper["base_target"]
            used_lower.add(key)
            to_rename.extend(group[1:])

    to_rename.sort(key=lambda it: (it["base_target"].lower(), it["path"], it["sha_key"]))
    for item in to_rename:
        dir_part, stem_part, ext_part = _split_path(item["base_target"])
        counter = 2
        while True:
            candidate = f"{dir_part}{stem_part}__{counter}{ext_part}"
            candidate_lower = candidate.lower()
            if candidate_lower not in used_lower and candidate_lower not in required_dirs_lower:
                item["row"]["target"] = candidate
                used_lower.add(candidate_lower)
                break
            counter += 1

    meta.sort(
        key=lambda it: (
            it["row"]["category"],
            it["path"].lower(),
            it["path"],
            it["row"]["target"].lower(),
            it["row"]["target"],
        )
    )
    return [it["row"] for it in meta]
