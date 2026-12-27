"""Pure, zero-dependency path safety helpers for APFS and Linux.

Provides POSIX normalization, NFC + casefold comparison keys (matching APFS
case-insensitive / normalization-insensitive behavior), collision detection,
file-vs-directory prefix conflict detection, and deterministic two-step rename
planning for case-only, NFC/NFD-only, swap, and cycle moves.
"""

from __future__ import annotations

import fnmatch
import hashlib
import json
import os
import posixpath
import re
import shutil
import stat
import subprocess
import tempfile
import unicodedata

# macOS stat.SF_DATALESS flag (added to stdlib stat in Python 3.13).
APFS_SF_DATALESS: int = 0x40000000


def _normalize_rel_path(rel_path: str) -> str:
    """Validate and POSIX-normalize a relative path.

    Rejects empty paths, NUL bytes, absolute paths, and '..' traversal segments.
    """
    if not isinstance(rel_path, str):
        raise TypeError(f"path must be str, got {type(rel_path).__name__}")
    if "\x00" in rel_path:
        raise ValueError(f"path contains NUL byte: {rel_path!r}")
    if not rel_path:
        raise ValueError("path must not be empty")

    slashed = rel_path.replace("\\", "/")
    if slashed.startswith("/"):
        raise ValueError(f"absolute path not allowed: {rel_path!r}")

    raw_parts = slashed.split("/")
    if ".." in raw_parts:
        raise ValueError(f"path traversal ('..') not allowed: {rel_path!r}")

    normalized = posixpath.normpath(slashed)
    if not normalized or normalized == ".":
        raise ValueError(f"path must not resolve to empty or '.': {rel_path!r}")
    if normalized.startswith("/") or normalized == ".." or normalized.startswith("../"):
        raise ValueError(f"invalid normalized relative path: {rel_path!r}")

    return normalized


def comparison_key(rel_path: str) -> str:
    """Return an APFS-safe comparison key (POSIX + NFC + casefold).

    Rejects empty paths, absolute paths, NUL bytes, and '..' traversal segments.
    """
    normalized = _normalize_rel_path(rel_path)
    return unicodedata.normalize("NFC", normalized).casefold()


def detect_collisions(paths: list[str]) -> dict[str, list[str]]:
    """Return comparison_key -> original paths for keys with 2+ colliding paths."""
    groups: dict[str, list[str]] = {}
    for path in paths:
        key = comparison_key(path)
        groups.setdefault(key, []).append(path)
    return {key: group for key, group in groups.items() if len(group) >= 2}


def detect_prefix_conflicts(paths: list[str]) -> list[tuple[str, str]]:
    """Return (file_path, descendant_path) pairs where a path is both a file
    and a directory prefix of another path (under APFS comparison_key).
    """
    by_key: dict[str, list[str]] = {}
    normalized_entries: list[tuple[str, str]] = []
    for path in paths:
        key = comparison_key(path)
        by_key.setdefault(key, []).append(path)
        normalized_entries.append((path, key))

    conflicts: list[tuple[str, str]] = []
    seen: set[tuple[str, str]] = set()
    for descendant, desc_key in normalized_entries:
        parts = desc_key.split("/")
        for depth in range(1, len(parts)):
            prefix_key = "/".join(parts[:depth])
            for file_path in by_key.get(prefix_key, ()):
                pair = (file_path, descendant)
                if pair not in seen:
                    seen.add(pair)
                    conflicts.append(pair)
    return conflicts


def _make_temp_path(index: int, old_rel: str, new_rel: str) -> str:
    """Generate a deterministic temporary path in the same parent directory."""
    digest = hashlib.sha256(
        f"{index}:{old_rel}:{new_rel}".encode("utf-8")
    ).hexdigest()[:8]
    temp_name = f".nexus-tmp-{index}-{digest}"
    parent = posixpath.dirname(_normalize_rel_path(old_rel))
    if parent:
        return f"{parent}/{temp_name}"
    return temp_name


def plan_two_step_renames(moves: list[tuple[str, str]]) -> list[dict]:
    """Plan deterministic single-step or two-step renames for APFS safety.

    Given (old_rel, new_rel) pairs, detects case-only or NFC/NFD-only
    self-renames as well as swaps/cycles/chains under APFS comparison_key,
    emitting a two-step temporary rename plan with deterministic temp names
    (`.nexus-tmp-<index>-<hash8>`). Non-conflicting moves remain single-step.
    """
    validated: list[tuple[int, str, str, str, str]] = []
    old_keys: set[str] = set()
    for index, (old_rel, new_rel) in enumerate(moves):
        old_key = comparison_key(old_rel)
        new_key = comparison_key(new_rel)
        old_keys.add(old_key)
        validated.append((index, old_rel, new_rel, old_key, new_key))

    plan: list[dict] = []
    for index, old_rel, new_rel, old_key, new_key in validated:
        norm_old = _normalize_rel_path(old_rel)
        norm_new = _normalize_rel_path(new_rel)

        if old_key == new_key and norm_old != norm_new:
            temp_rel = _make_temp_path(index, old_rel, new_rel)
            plan.append(
                {
                    "index": index,
                    "src": old_rel,
                    "dst": new_rel,
                    "temp": temp_rel,
                    "two_step": True,
                    "reason": "case_or_normalization_self_rename",
                    "steps": [
                        {"src": old_rel, "dst": temp_rel, "phase": 1},
                        {"src": temp_rel, "dst": new_rel, "phase": 2},
                    ],
                }
            )
        elif old_key != new_key and new_key in old_keys:
            temp_rel = _make_temp_path(index, old_rel, new_rel)
            plan.append(
                {
                    "index": index,
                    "src": old_rel,
                    "dst": new_rel,
                    "temp": temp_rel,
                    "two_step": True,
                    "reason": "collision_or_cycle",
                    "steps": [
                        {"src": old_rel, "dst": temp_rel, "phase": 1},
                        {"src": temp_rel, "dst": new_rel, "phase": 2},
                    ],
                }
            )
        else:
            plan.append(
                {
                    "index": index,
                    "src": old_rel,
                    "dst": new_rel,
                    "temp": None,
                    "two_step": False,
                    "reason": "direct",
                    "steps": [
                        {"src": old_rel, "dst": new_rel, "phase": 1},
                    ],
                }
            )

    return plan


COPY_PROFILES = ("github-ready", "presentation-preview")
# Placeholder names in instructions are not a real person's folder. "site.com/home/x" is a web address.
_ABS_HOME_RE = re.compile(
    r"(?:/Users|(?<![\w.-])/home)/(?!(?:name|you|user|username|your[-_]?name|example|runner|shared)(?![\w.-]))"
    r"[^/\s'\"`<>$]+", re.IGNORECASE)
_PROSE = (".md", ".markdown", ".txt", ".rst")
_MARKDOWN = (".md", ".markdown")
GITHUB_FILE_LIMIT = 100 * 1024**2
_DATA_SUFFIXES = (".sqlite", ".sqlite3", ".db", ".dump", ".bak")
# What an owner may accept after looking at the lines. Credential files are never acceptable.
ACCEPTABLE = ("secret_content", "absolute_home_path")


def _is_env_or_secret(rel_path: str) -> bool:
    from . import config
    return bool(config.is_secret_path(rel_path)) and not config.copyable_path(rel_path)


def _check_file_content(db, ws, project: str, rel_path: str, raw: bytes, profile: str,
                        *, include=(), rules=None) -> list[dict]:
    """Run D03 deterministic secret, .env, and home path blockers. Never returns the secret itself."""
    from . import config, privacy
    issues: list[dict] = []
    if _is_env_or_secret(rel_path) and not config.copyable_path(rel_path, include):
        issues.append({"path": rel_path, "code": "secret_path", "profile": profile})
    if rules is None:
        rules = privacy.active_redaction_rules(db, project_id=project)
    try:
        text = raw.decode("utf-8")
        found = privacy.find_secrets(text, posixpath.splitext(rel_path)[1], policy=ws.policy, rules=rules)
    except UnicodeDecodeError:
        # Look for recognizable service tokens inside binary data. Compressed content stays opaque.
        text = raw.decode("latin-1")
        found = [{"line": 0, "kind": "service_token"}] if privacy._PREFIXED_SECRET.search(text) else []
    if found:
        issues.append({"path": rel_path, "code": "secret_content", "count": len(found), "found": found[:20]})
    if profile in COPY_PROFILES:
        line_of = privacy.line_finder(text)
        lines = sorted({line_of(m.start()) for m in _ABS_HOME_RE.finditer(text)})
        if lines:
            issues.append({"path": rel_path, "code": "absolute_home_path", "profile": profile,
                           "count": len(lines), "lines": lines[:20]})
    return issues


def render_output(raw: bytes, src_rel: str, dst_rel: str, move_map: dict, *, home_paths: str = "block"):
    """Return the exact bytes the copy will hold, plus link diagnostics. Used by plan and publish alike."""
    from .copy_stage import rewrite_links
    lower = src_rel.lower()
    if not lower.endswith(_PROSE):
        return raw, []
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        return raw, []
    diagnostics = []
    if lower.endswith(_MARKDOWN):
        text, diagnostics = rewrite_links(text, src_rel, dst_rel, move_map)
    if home_paths == "shorten":
        text = _ABS_HOME_RE.sub("~", text)
    return text.encode("utf-8"), diagnostics


def _match(path: str, roots) -> str:
    """The listed path or pattern that covers this file, or "". "*.bak" matches file names at any depth."""
    for root in roots:
        if path == root or path.startswith(root + "/"):
            return root
        if "*" in root and fnmatch.fnmatchcase(path if "/" in root else path.rsplit("/", 1)[-1], root):
            return path
    return ""


def _under(path: str, roots) -> bool:
    return bool(_match(path, roots))


def _git_ignored(root) -> tuple[list[str], str]:
    """Paths the project's own .gitignore files leave out, and a warning when that is unknown.

    Those files often name local credentials that no content check would recognize. A throwaway
    empty repository is used so nothing in the project's own git folder is run or written.
    """
    git = shutil.which("git")
    if not git:
        return [], "git_not_available"
    clean = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    clean.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1", GIT_OPTIONAL_LOCKS="0")
    with tempfile.TemporaryDirectory(prefix="nexus-ignore-") as tmp:
        try:
            subprocess.run([git, "init", "-q", "--bare", "--template=", tmp], env=clean, check=True,
                           capture_output=True, timeout=30)
            done = subprocess.run([git, f"--git-dir={tmp}", f"--work-tree={root}", "ls-files", "--others", "--ignored",
                                   "--exclude-per-directory=.gitignore", "--directory", "-z"], cwd=root, env=clean,
                                  check=True, capture_output=True, timeout=300)
        except (OSError, subprocess.SubprocessError):
            return [], "gitignore_not_read"
    return sorted(p.rstrip("/") for p in done.stdout.decode("utf-8", "surrogateescape").split("\0") if p), ""


def _source_problem(path, code, detail=""):
    return {"path": path, "code": code, **({"detail": detail} if detail else {})}


def _inventory(db, ws, project: str, g: int, exclude, include):
    """Account for every file on disk under the project: copy it, or say why it is left out.

    The catalog alone is not enough. It skips images, other binaries and hidden files, and a
    repository without them is broken in ways its owner would only find after publishing.
    """
    from . import config, privacy, scan, scope
    from .access import metadata_changed

    catalog = {r["path"]: r for r in db.execute(
        """SELECT path, doc, rev, coalesce(sha256,'') AS sha256, status, reason, device, inode, mtime_ns, ctime_ns, size
           FROM member_intervals WHERE from_g<=? AND (to_g IS NULL OR to_g>?)""", (g, g))}
    roots = scope.project_roots_at(db, g)
    forgotten = privacy.forgotten_targets(db, project)
    files, left_out, problems, unowned = [], [], [], 0
    ignored, ignore_warning = _git_ignored(ws.path)
    ignored = set(ignored)
    listed = set()
    # CMake writes this file at the top of every build folder, whatever the folder is called.
    # Sorted, so an outer folder always wins and an approved plan can be repeated exactly.
    built = sorted({p.rsplit("/", 1)[0] for p in catalog if p.endswith("/CMakeCache.txt")})

    def ignored_root(path):
        parts = path.split("/")
        return next((p for i in range(1, len(parts) + 1) if (p := "/".join(parts[:i])) in ignored), "")

    def owner(path):
        for root, name in roots:
            if root in (".", "") or path == root or path.startswith(root + "/"):
                return name
        top = path.split("/", 1)[0]
        return top if "/" in path and top not in scope.ROLE_FOLDERS else ""

    with ws.source() as source:
        scan._managed_exclusions(db, ws, source)
        source.also_allow = lambda path: config.copyable_path(path, include)
        for path, st, flag in source.walk():
            if flag == "unsafe-name":
                problems.append(_source_problem(ascii(path), "unsafe_file_name"))
                continue
            if owner(path) != project:
                unowned += 1
                continue
            covered = _match(path, exclude)
            reason = "excluded_by_owner"
            if not covered and not _under(path, include):
                covered, reason = ignored_root(path), "ignored_by_gitignore"
                if not covered:
                    covered, reason = _match(path, built), "build_output_or_dependency"
            if covered:
                if covered not in listed:  # One line for a folder, not one for each file in it.
                    listed.add(covered)
                    left_out.append({"path": covered, "reason": reason})
                continue
            if flag == "unreadable-subtree":
                problems.append(_source_problem(path, "unreadable"))
                continue
            if flag == "excluded":
                if st is None:
                    left_out.append({"path": path, "reason": "excluded_by_workspace_policy"
                                     if source.suppressed(path) else config.exclusion_reason(path)})
                else:
                    kind = "hard_link" if stat.S_ISREG(st.st_mode) else (
                        "symbolic_link" if stat.S_ISLNK(st.st_mode) else "special_file")
                    problems.append(_source_problem(path, "cannot_copy_" + kind, "Replace it with a normal file "
                                                    "or leave it out with --exclude"))
                continue
            row = catalog.get(path)
            if privacy.row_is_forgotten(forgotten, project_id=project, path=path, doc=row["doc"] if row else None,
                                        rev=row["rev"] if row else None):
                left_out.append({"path": path, "reason": "forgotten"})
                continue
            if int(getattr(st, "st_flags", 0)) & APFS_SF_DATALESS:
                problems.append(_source_problem(path, "dataless_placeholder", "Download it from the cloud first"))
                continue
            if row is None or row["status"] == "excluded":
                if not config.is_secret_path(path):
                    problems.append(_source_problem(path, "not_scanned", "Run scan --wait again"))
                    continue
            elif row["status"] in ("failed", "unstable") and st.st_size > GITHUB_FILE_LIMIT:
                pass  # Reported below with the size limit.
            elif metadata_changed(row, st) and row["status"] != "indexed":
                problems.append(_source_problem(path, "source_unreadable_or_stale", "Run scan --wait again"))
                continue
            if st.st_size > GITHUB_FILE_LIMIT:
                problems.append(_source_problem(path, "too_large_for_github", f"{st.st_size} bytes"))
                continue
            files.append({"src": path, "expected": row["sha256"] if row and row["status"] == "indexed" else "",
                          "rev": (row["rev"] if row else None) or "", "mode": "0755" if st.st_mode & 0o111 else "0644"})
        on_disk = {f["src"] for f in files} | {p["path"] for p in problems} | {e["path"] for e in left_out}
        for path, row in catalog.items():
            if row["status"] == "indexed" and path not in on_disk and owner(path) == project \
                    and not _under(path, exclude) and not ignored_root(path) and not _under(path, built):
                problems.append(_source_problem(path, "missing_source", "Run scan --wait again"))
    return files, left_out, problems, unowned, ignore_warning


def _suggest_moves(db, ws, files, prefix):
    """Group loose root documents under docs/. Move nothing that anything but Markdown refers to."""
    from . import config, layout, scan
    from .common import Error
    local = {f["src"][len(prefix):] if f["src"].startswith(prefix) else f["src"]: f for f in files}
    texts, inbound = {}, {}
    with ws.source() as source:
        scan._managed_exclusions(db, ws, source)
        source.also_allow = lambda path: config.copyable_path(path)
        for name, entry in local.items():
            if name.lower().endswith(_MARKDOWN):
                continue
            try:
                texts[name] = source.read(entry["src"], capture=True, limit=4 * 1024**2)[2]
            except (Error, OSError):
                continue
    for name in local:
        if "/" not in name:
            needle = posixpath.basename(name).encode("utf-8")
            inbound[name] = [other for other, raw in texts.items() if other != name and needle in raw]
    entries = [{"path": name, "excluded": False, "mode": int(e["mode"], 8)} for name, e in local.items()]
    rows = layout._plan_entries(entries, {"inbound": {}, "outbound": {}, "uncertain": []})
    moves, held = {}, []
    for row in rows:
        if row["decision"] != "propose" or row["old"] == row["new"]:
            continue
        if inbound.get(row["old"]):
            held.append({"code": "kept_in_place", "path": row["old"], "detail": "named in " + inbound[row["old"]][0]})
            continue
        if row["new"] in local:
            held.append({"code": "kept_in_place", "path": row["old"], "detail": row["new"] + " already exists"})
            continue
        moves[row["old"]] = row["new"]
    return moves, held


def build_copy_plan(
    db,
    ws,
    project: str,
    *,
    destination: str,
    mappings: dict[str, str] | None = None,
    profile: str = "github-ready",
    exclude=(),
    include=(),
    accept=(),
    home_paths: str = "block",
    organize: bool = False,
):
    """Build a read-only CopyPlanV1 for creating an organized working copy.

    Every file on disk under the project is either planned or listed in left_out or unresolved.
    Originals and the destination are never touched here.
    """
    from pathlib import Path
    from . import config, privacy, scan, scope, store
    from .common import Error, digest, require, uid
    from .contracts import CopyPlanV1
    from urllib.parse import unquote

    require(profile in COPY_PROFILES, "INVALID", f"Unknown copy profile: {profile}")
    require(home_paths in ("block", "shorten"), "INVALID", "Home paths must be block or shorten")
    g = store.current(db)
    resolved_pid = scope._resolve_project_id(db, project)
    known = scope.canonical_projects(db, g)
    if resolved_pid not in known:
        try:
            resolved_pid = scope.explicit_project(db, g, project)
        except Error as error:
            if error.code == "CONFLICT":
                raise
            raise Error("NOT_FOUND", f"No project named {project!r}. Known projects: "
                        f"{', '.join(sorted(known)[:12]) or 'none'}. Run scan --wait after onboarding.") from None
    dest_path = Path(destination).expanduser().resolve(strict=False)
    require(not store.overlap(ws.home.resolve(), dest_path), "DENIED",
            "Copy destination overlaps application state")
    require(not store.overlap(ws.path.resolve(), dest_path), "DENIED",
            "Copy destination overlaps original project root")
    require(db.execute("SELECT 1 FROM member_intervals LIMIT 1").fetchone(), "UNAVAILABLE",
            "This workspace has not been scanned. Run scan --wait first.")

    def clean(paths, label):
        try:
            return tuple(sorted({_normalize_rel_path(p) for p in paths or ()}))
        except (TypeError, ValueError) as exc:
            raise Error("INVALID", f"Invalid {label} path: {exc}") from exc

    exclude, include, accept = clean(exclude, "exclude"), clean(include, "include"), clean(accept, "accept")
    norm_map: dict[str, str] = {}
    for k, v in (mappings or {}).items():
        try:
            nk = _normalize_rel_path(k)
            nv = _normalize_rel_path(v)
        except (TypeError, ValueError) as exc:
            raise Error("INVALID", f"Invalid copy mapping: {exc}") from exc
        norm_map[nk] = nv

    files, left_out, unresolved, unowned, ignore_warning = _inventory(db, ws, resolved_pid, g, exclude, include)
    require(files or unresolved, "NOT_FOUND", f"No files belong to project {resolved_pid!r}. "
            "Onboard the folder, or register it with project-root, then run scan --wait.")
    for path in norm_map:
        if not any(f["src"] == path for f in files):
            unresolved.append(_source_problem(path, "mapping_source_not_found"))

    # A project that lives in one subfolder becomes the root of its own repository.
    roots = [root for root, owner in scope.project_roots_at(db, g) if owner == resolved_pid]
    whole = any(root in (".", "") for root in roots) or len(roots) != 1
    prefix = "" if whole else roots[0] + "/"
    if not roots and files and all(f["src"].startswith(resolved_pid + "/") for f in files):
        prefix = resolved_pid + "/"
    warnings: list[dict] = []
    if ignore_warning:
        warnings.append({"code": ignore_warning, "detail": "Files named in .gitignore may be in this copy"})
    moves: dict[str, str] = {}
    if organize:
        moves, held = _suggest_moves(db, ws, files, prefix)
        warnings.extend(held)
    for entry in files:
        local = entry["src"][len(prefix):] if entry["src"].startswith(prefix) else entry["src"]
        entry["dst"] = norm_map.get(entry["src"], moves.get(local, local))
    move_map = link_map(files)

    dst_paths = [entry["dst"] for entry in files]
    for key, group in sorted(detect_collisions(dst_paths).items()):
        unresolved.append({"code": "destination_collision", "key": key, "paths": sorted(group)})
    for file_p, desc_p in detect_prefix_conflicts(dst_paths):
        unresolved.append({"code": "prefix_conflict", "file": file_p, "descendant": desc_p})

    rename_plan = plan_two_step_renames([(e["src"], e["dst"]) for e in files])
    inv_hasher = hashlib.sha256()
    out_hasher = hashlib.sha256()
    plan_rows: list[dict] = []
    patches: list[dict] = []
    checks: list[dict] = []
    rules = privacy.active_redaction_rules(db, project_id=resolved_pid)
    options = {"exclude": list(exclude), "include": list(include), "accept": list(accept),
               "home_paths": home_paths, "organize": bool(organize)}
    # The approval covers the choices and the omissions, not only the bytes that are copied.
    inv_hasher.update(json.dumps([options, sorted((e["path"], e["reason"]) for e in left_out)],
                                 sort_keys=True).encode("utf-8"))
    opaque = []

    with ws.source() as source:
        scan._managed_exclusions(db, ws, source)
        source.also_allow = lambda path: config.copyable_path(path, include)
        for entry, step in zip(files, rename_plan):
            src_rel, dst_rel = entry["src"], entry["dst"]
            try:
                _, actual, raw = source.read(src_rel, capture=True)
            except (Error, OSError):
                unresolved.append(_source_problem(src_rel, "source_unreadable_or_stale"))
                continue
            if entry["expected"] and entry["expected"] != actual:
                unresolved.append(_source_problem(src_rel, "source_unreadable_or_stale", "Run scan --wait again"))
                continue
            entry["sha256"] = actual
            inv_hasher.update(f"{len(src_rel)}:{src_rel}|{actual}\n".encode("utf-8"))
            out_raw, diags = render_output(raw, src_rel, dst_rel, move_map, home_paths=home_paths)
            found = _check_file_content(db, ws, resolved_pid, src_rel, out_raw, profile, include=include, rules=rules)
            if dst_rel != src_rel and _is_env_or_secret(dst_rel) and not config.copyable_path(dst_rel, include):
                found.append({"path": dst_rel, "code": "secret_path", "profile": profile})
            accepted = []
            for issue in found:
                if issue["code"] in ACCEPTABLE and _under(src_rel, accept):
                    accepted.append(issue["code"])
                    warnings.append({**issue, "code": "accepted_" + issue["code"]})
                else:
                    checks.append(issue)
            try:
                raw.decode("utf-8")
            except UnicodeDecodeError:
                opaque.append(src_rel)
            if src_rel.lower().endswith(_DATA_SUFFIXES):
                warnings.append({"code": "data_file", "path": src_rel, "detail": "May hold private records"})
            if len(raw) > 50 * 1024**2:
                warnings.append({"code": "large_file", "path": src_rel, "detail": f"{len(raw)} bytes"})
            if out_raw != raw:
                patches.append({"src": src_rel, "dst": dst_rel, "kind": "markdown_links" if diags else "home_paths",
                                "rewritten": sum(1 for d in diags if d["status"] == "rewritten"), "diagnostics": diags})
            for d in diags:
                if d["status"] in ("rewritten", "unchanged"):
                    continue
                target = unquote(d["raw_target"].split("#", 1)[0].split("?", 1)[0])
                resolved = posixpath.normpath(posixpath.join(posixpath.dirname(src_rel), target))
                outside = d["status"] == "escaped" or resolved == ".." or resolved.startswith("../") or (
                    bool(prefix) and not (resolved + "/").startswith(prefix))
                issue = {"path": src_rel, "line": d["line"], "target": d["raw_target"],
                         "code": "link_escaped" if outside else "link_unresolved"}
                if outside and _under(src_rel, accept):
                    warnings.append({**issue, "code": "accepted_link_escaped"})
                else:
                    unresolved.append(issue)
            out_sha = digest(out_raw)
            out_hasher.update(manifest_line(dst_rel, out_sha, entry["mode"]))
            plan_rows.append({
                "src": src_rel, "dst": dst_rel, "rev": entry["rev"], "src_sha256": actual, "out_sha256": out_sha,
                "bytes": len(out_raw), "mode": entry["mode"], "accepted": accepted,
                "two_step": step["two_step"], "rename_reason": step["reason"],
            })

    unresolved.extend(checks)
    names = {r["dst"].lower() for r in plan_rows}
    if profile == "github-ready":
        for stem, code in (("readme", "no_readme"), ("license", "no_license"), (".gitignore", "no_gitignore")):
            if not any("/" not in n and (n == stem or n.startswith(stem + ".")) for n in names) and not (
                    stem == "license" and any(n.startswith("copying") for n in names)):
                warnings.append({"code": code, "path": "", "detail": "Recommended at the top of a public repository"})
    if opaque:
        warnings.append({"code": "not_readable_as_text", "path": opaque[0], "count": len(opaque), "paths": opaque[:50],
                         "detail": "Copied unchanged. Look at them yourself: private content cannot be detected here"})
    if unowned:
        warnings.append({"code": "outside_project", "path": "", "count": unowned,
                         "detail": "Files in this workspace that belong to no project or to another one"})

    from .families import project_revision_digest
    rev_entries = [{"path": e["src"], "kind": "file", "mode": e["mode"], "sha256": e["sha256"],
                    "boundary_version": str(g)} for e in files if "sha256" in e]
    revision_hex = project_revision_digest(rev_entries) if rev_entries else hashlib.sha256(
        f"empty:{resolved_pid}:{g}".encode("utf-8")).hexdigest()

    return CopyPlanV1(
        id=uid(),
        project_key=f"{ws.name}:{resolved_pid}",
        revision=revision_hex,
        inventory_digest=inv_hasher.hexdigest(),
        profile=profile,
        destination=str(dest_path),
        rows=plan_rows,
        patches=patches,
        checks=checks,
        unresolved=unresolved,
        output_manifest_digest=out_hasher.hexdigest(),
        left_out=left_out,
        warnings=warnings,
        options=options,
    )


def link_map(rows) -> dict[str, str]:
    """Old path to new path for files, and for folders whose whole content moved together."""
    files = {r["src"]: r["dst"] for r in rows}
    folders: dict[str, str | None] = {}
    for src, dst in files.items():
        old, new = posixpath.dirname(src), posixpath.dirname(dst)
        if posixpath.basename(src) != posixpath.basename(dst):
            new = None
        while True:
            key = old or "."
            value = None if new is None else new or "."
            folders[key] = value if folders.get(key, value) == value else None
            if not old:
                break
            if new is not None:
                same = posixpath.basename(old) == posixpath.basename(new)
                new = posixpath.dirname(new) if new and same else None
            old = posixpath.dirname(old)
    return {**{k: v for k, v in folders.items() if v is not None}, **files}


def manifest_line(dst_rel: str, sha: str, mode: str) -> bytes:
    return f"{len(dst_rel)}:{dst_rel}|{sha}|{mode}\n".encode("utf-8")
