"""Safe read-only boundary discovery preview and confirmed workspace onboarding (A04, P01)."""
from collections import Counter
from contextlib import closing
import json
import os
from pathlib import Path
import re
import stat

from .access import DIRECTORY, FILE, identity
from .common import Error, digest, fingerprint, packed, require, uid, utc
from .config import MAX_INPUT, absolute, comparison, excluded, policy_for, private_dir, relative, state_path, workspace_name
from .extract import BARE, OFFICE, TEXT
from .scope import (
    _has_table,
    _sync_intervals_and_chunks,
    ensure_project,
    project_key,
)
from .store import (
    Workspace,
    advance,
    advance_policy_epoch,
    current,
    current_policy_epoch,
    init,
    overlap,
    registry,
    transaction,
)

MODES = frozenset({"auto", "single", "components", "multi"})
ARCHIVE_SUFFIXES = frozenset({".zip", ".tar", ".gz", ".tgz", ".bz2", ".xz", ".7z", ".rar"})
MANIFEST_NAMES = frozenset({
    "pyproject.toml", "setup.py", "setup.cfg", "package.json", "cargo.toml", "go.mod",
    "pom.xml", "build.gradle", "build.gradle.kts", "package.swift", "composer.json",
    "gemfile", "makefile", "cmakelists.txt",
})
LOCKFILE_NAMES = frozenset({
    "requirements.txt", "requirements.lock", "package-lock.json", "pnpm-lock.yaml",
    "yarn.lock", "cargo.lock", "go.sum", "poetry.lock", "uv.lock", "podfile.lock",
})
ENTRY_POINT_NAMES = frozenset({
    "main.py", "__main__.py", "app.py", "cli.py", "server.py",
    "index.js", "index.ts", "main.go", "main.rs",
})
RELEASE_DIR_RE = re.compile(r"^(?:repair-\d+\.\d+\.\d+|nexus[_-]review.*|handoff|investigation.*|evidence.*)$", re.I)
VERSIONED_NAME_RE = re.compile(r"-\d+\.\d+\.\d+$")
_PY_IMPORT_RE = re.compile(r"^\s*(?:from\s+([A-Za-z0-9_.]+)\s+import|import\s+([A-Za-z0-9_.,\s]+))", re.M)
_JS_IMPORT_RE = re.compile(r"""(?:import\s+.*?\s+from\s+|require\s*\(\s*)['"]([^'"]+)['"]""")
_INSPECT_BYTE_LIMIT = 256 * 1024
_SF_DATALESS = getattr(stat, "SF_DATALESS", 0x40000000)


def _safe_project_slug(name: str) -> str:
    slug = re.sub(r"[^a-z0-9_-]+", "-", name.casefold()).strip("-_")
    if not slug or not slug[0].isalpha():
        slug = "p-" + (slug or digest(name.encode())[:8])
    return slug[:48]


def _is_cloud_placeholder(name: str, st: os.stat_result) -> bool:
    return name.endswith(".icloud") or bool(getattr(st, "st_flags", 0) & _SF_DATALESS)


def _read_bounded_text(dir_fd: int, name: str, st: os.stat_result, root_dev: int) -> str | None:
    if not stat.S_ISREG(st.st_mode) or st.st_dev != root_dev or st.st_nlink != 1:
        return None
    if st.st_size == 0 or st.st_size > _INSPECT_BYTE_LIMIT:
        return None
    try:
        fd = os.open(name, FILE, dir_fd=dir_fd)
    except OSError:
        return None
    with os.fdopen(fd, "rb") as stream:
        raw = stream.read(_INSPECT_BYTE_LIMIT + 1)
    if len(raw) > _INSPECT_BYTE_LIMIT or b"\x00" in raw:
        return None
    try:
        return raw.decode("utf-8-sig")
    except UnicodeError:
        return None


def _extract_imports(rel_path: str, text: str) -> list[str]:
    suffix = Path(rel_path).suffix.lower()
    found = []
    if suffix == ".py":
        for from_mod, imp_mods in _PY_IMPORT_RE.findall(text):
            if from_mod:
                found.append(from_mod.lstrip("."))
            if imp_mods:
                for part in imp_mods.split(","):
                    mod = part.strip().split()[0] if part.strip() else ""
                    if mod:
                        found.append(mod)
    elif suffix in {".js", ".jsx", ".ts", ".tsx", ".mjs"}:
        found.extend(_JS_IMPORT_RE.findall(text))
    return sorted(set(found))[:30]


def _discover_tree(root: Path, root_dev: int, policy: dict) -> dict:
    """Safely walk root using O_NOFOLLOW/O_DIRECTORY without executing code or hydrating placeholders."""
    exclude_prefixes = tuple(comparison(p) for p in policy.get("exclude_prefixes", ()))
    trusted_office = bool(policy.get("trusted_office", False))

    entries = []
    warnings = []
    collisions = Counter()
    path_list = []
    hints = {
        "manifests": [],
        "lockfiles": [],
        "readmes": [],
        "entry_points": [],
        "imports": {},
        "ci_files": [],
        "tests": [],
        "release_manifests": [],
    }
    top_dirs = set()
    nested_repos = set()

    def is_suppressed(rel_path: str) -> bool:
        norm = comparison(rel_path)
        return any(norm == pref or norm.startswith(pref + "/") for pref in exclude_prefixes)

    def add_entry(path: str, status: str, reason: str, kind: str, size: int = 0):
        entries.append({"path": path, "status": status, "reason": reason, "kind": kind, "size": size})

    def add_warning(code: str, path: str, detail: str):
        warnings.append({"code": code, "path": path, "detail": detail})

    def inspect_ci_dir(gh_fd: int):
        try:
            if "workflows" in os.listdir(gh_fd):
                wf_st = os.stat("workflows", dir_fd=gh_fd, follow_symlinks=False)
                if stat.S_ISDIR(wf_st.st_mode) and wf_st.st_dev == root_dev:
                    wf_fd = os.open("workflows", DIRECTORY, dir_fd=gh_fd)
                    try:
                        for wf_name in sorted(os.listdir(wf_fd)):
                            if wf_name.endswith((".yml", ".yaml")):
                                hints["ci_files"].append(f".github/workflows/{wf_name}")
                    finally:
                        os.close(wf_fd)
        except OSError:
            pass

    root_fd = os.open(root.anchor, DIRECTORY)
    try:
        for part in root.parts[1:]:
            child = os.open(part, DIRECTORY, dir_fd=root_fd)
            os.close(root_fd)
            root_fd = child
        require(os.fstat(root_fd).st_dev == root_dev, "DENIED", "Root device changed")

        def visit(dir_fd: int, prefix: str, depth: int):
            try:
                names = sorted(os.listdir(dir_fd))
            except OSError:
                target = prefix or "."
                add_entry(target, "failed", "unreadable_subtree", "dir")
                add_warning("unreadable_subtree", target, "Directory could not be listed")
                return

            if depth > 0 and ".git" in names:
                nested_repos.add(prefix)
                add_entry(prefix, "excluded", "nested_repository", "dir")
                add_warning("nested_repository", prefix, "Nested git repository excluded from automatic merge")
                return

            for name in names:
                rel_path = f"{prefix}/{name}" if prefix else name
                try:
                    relative(rel_path)
                except Error:
                    add_entry(rel_path, "excluded", "unsafe_name", "entry")
                    add_warning("unsafe_name", rel_path, "Path contains unsafe characters")
                    continue

                if depth == 0 and name not in (".git",):
                    try:
                        st0 = os.stat(name, dir_fd=dir_fd, follow_symlinks=False)
                        if stat.S_ISDIR(st0.st_mode) and not excluded(name) and not is_suppressed(rel_path):
                            top_dirs.add(name)
                    except OSError:
                        pass

                try:
                    st = os.stat(name, dir_fd=dir_fd, follow_symlinks=False)
                except OSError:
                    add_entry(rel_path, "failed", "unreadable_entry", "entry")
                    add_warning("unreadable_entry", rel_path, "Entry metadata could not be read")
                    continue

                if stat.S_ISLNK(st.st_mode):
                    add_entry(rel_path, "excluded", "symlink", "symlink")
                    add_warning("symlink_excluded", rel_path, "Symlink is excluded and never followed")
                    continue

                if st.st_dev != root_dev:
                    add_entry(rel_path, "excluded", "cross_device_mount", "mount")
                    add_warning("cross_device_mount", rel_path, "Cross-device mount excluded")
                    continue

                if _is_cloud_placeholder(name, st):
                    add_entry(rel_path, "unsupported", "cloud_placeholder", "placeholder", st.st_size)
                    add_warning("cloud_placeholder", rel_path, "Cloud placeholder left unhydrated")
                    continue

                if is_suppressed(rel_path):
                    add_entry(rel_path, "excluded", "excluded_prefix", "dir" if stat.S_ISDIR(st.st_mode) else "file")
                    continue

                if excluded(name):
                    lower = comparison(name)
                    if stat.S_ISDIR(st.st_mode):
                        if name == ".github":
                            try:
                                gh_fd = os.open(name, DIRECTORY, dir_fd=dir_fd)
                                try:
                                    inspect_ci_dir(gh_fd)
                                finally:
                                    os.close(gh_fd)
                            except OSError:
                                pass
                        reason = "generated_or_dependency_tree" if lower in {
                            "node_modules", "build", "dist", "target", "vendor", "__pycache__", "coverage"
                        } else "hidden_or_secret_subtree"
                    else:
                        reason = "hidden_or_secret_file"
                    add_entry(rel_path, "excluded", reason, "dir" if stat.S_ISDIR(st.st_mode) else "file")
                    if "secret" in reason or lower in {"secrets", "credentials"}:
                        add_warning("excluded_secret_or_hidden", rel_path, f"Excluded ({reason})")
                    continue

                if stat.S_ISDIR(st.st_mode):
                    if depth >= 64:
                        add_entry(rel_path, "excluded", "depth_limit", "dir")
                        add_warning("depth_limit", rel_path, "Directory depth exceeded 64")
                        continue
                    try:
                        child_fd = os.open(name, DIRECTORY, dir_fd=dir_fd)
                    except OSError:
                        add_entry(rel_path, "failed", "unreadable_subtree", "dir")
                        add_warning("unreadable_subtree", rel_path, "Subtree could not be opened")
                        continue
                    try:
                        if identity(os.fstat(child_fd)) == identity(st):
                            visit(child_fd, rel_path, depth + 1)
                        else:
                            add_entry(rel_path, "failed", "unreadable_subtree", "dir")
                            add_warning("unreadable_subtree", rel_path, "Subtree identity changed during walk")
                    finally:
                        os.close(child_fd)
                    continue

                if not stat.S_ISREG(st.st_mode):
                    add_entry(rel_path, "excluded", "special_file", "special")
                    add_warning("special_file_excluded", rel_path, "Non-regular file excluded")
                    continue

                if st.st_nlink != 1:
                    add_entry(rel_path, "excluded", "hardlink", "hardlink", st.st_size)
                    add_warning("hardlink_excluded", rel_path, "Hard-linked file excluded")
                    continue

                norm_path = comparison(rel_path)
                collisions[norm_path] += 1
                path_list.append(rel_path)

                suffix = Path(name).suffix.lower()
                lower_name = name.lower()

                if st.st_size == 0:
                    add_entry(rel_path, "unsupported", "zero_byte_file", "file", 0)
                    add_warning("zero_byte_file", rel_path, "Zero-byte file has no indexable content")
                    continue

                if st.st_size > MAX_INPUT:
                    add_entry(rel_path, "failed", "size_limit", "file", st.st_size)
                    add_warning("size_limit_exceeded", rel_path, f"File exceeds MAX_INPUT ({st.st_size} bytes)")
                    continue

                if suffix in ARCHIVE_SUFFIXES:
                    add_entry(rel_path, "unsupported", "unsupported_archive", "archive", st.st_size)
                    add_warning("unsupported_archive", rel_path, "Archive is accounted without extraction")
                    continue

                if suffix in OFFICE:
                    if trusted_office:
                        add_entry(rel_path, "indexed_candidate", "trusted_office_document", "office", st.st_size)
                    else:
                        add_entry(rel_path, "unsupported", "trusted_office_disabled", "office", st.st_size)
                        add_warning("trusted_office_disabled", rel_path, "Office document skipped (trusted_office=False)")
                    continue

                if lower_name in MANIFEST_NAMES:
                    hints["manifests"].append(rel_path)
                if lower_name in LOCKFILE_NAMES:
                    hints["lockfiles"].append(rel_path)

                if suffix not in TEXT and lower_name not in BARE:
                    add_entry(rel_path, "unsupported", "unsupported_format", "file", st.st_size)
                    continue

                # Supported text file — bounded read-only inspection for manifests, entry points, imports, tests.
                add_entry(rel_path, "indexed_candidate", "supported_text", "file", st.st_size)
                if lower_name.startswith("readme"):
                    hints["readmes"].append(rel_path)
                if lower_name in ENTRY_POINT_NAMES:
                    hints["entry_points"].append(rel_path)
                if lower_name in {"sha256sums", "release.md"} or rel_path.startswith(("release/", "releases/")):
                    hints["release_manifests"].append(rel_path)
                if lower_name in {".gitlab-ci.yml", "jenkinsfile"}:
                    hints["ci_files"].append(rel_path)
                if (
                    rel_path.startswith("tests/") or "/tests/" in rel_path
                    or lower_name.startswith("test_") or lower_name.endswith(("_test.py", ".test.js", ".test.ts"))
                ):
                    hints["tests"].append(rel_path)
                if suffix in {".py", ".js", ".jsx", ".ts", ".tsx", ".mjs"}:
                    body = _read_bounded_text(dir_fd, name, st, root_dev)
                    if body:
                        imps = _extract_imports(rel_path, body)
                        if imps:
                            hints["imports"][rel_path] = imps

        visit(root_fd, "", 0)
    finally:
        os.close(root_fd)

    # Flag case / Unicode collisions explicitly.
    for norm_path, count in sorted(collisions.items()):
        if count > 1:
            colliding = [p for p in path_list if comparison(p) == norm_path]
            add_warning("case_or_unicode_collision", colliding[0],
                        f"Colliding paths under NFC/casefold: {', '.join(colliding)}")

    return {
        "entries": sorted(entries, key=lambda e: e["path"]),
        "warnings": warnings,
        "hints": hints,
        "top_dirs": sorted(top_dirs),
        "nested_repos": sorted(nested_repos),
        "has_collisions": any(c > 1 for c in collisions.values()),
    }


def _infer_boundary_proposal(
    workspace: str,
    project_name: str | None,
    mode: str,
    scan_data: dict,
) -> dict:
    hints = scan_data["hints"]
    top_dirs = scan_data["top_dirs"]
    entries = scan_data["entries"]
    contradictions = []

    top_files = [e["path"] for e in entries if "/" not in e["path"] and e["status"] == "indexed_candidate"]
    has_root_readme = any("/" not in p for p in hints["readmes"])
    has_root_manifest = any("/" not in p for p in hints["manifests"])
    has_coherent_folders = bool({"src", "tests", "docs"} & set(top_dirs))

    sub_manifests = {}
    for mp in hints["manifests"]:
        if "/" in mp:
            top = mp.split("/", 1)[0]
            sub_manifests.setdefault(top, []).append(mp)

    release_siblings = [d for d in top_dirs if RELEASE_DIR_RE.match(d) or VERSIONED_NAME_RE.search(d)]
    collection_detected = len(release_siblings) >= 2

    if len(sub_manifests) > 1:
        contradictions.append({
            "kind": "multiple_subproject_manifests",
            "detail": f"Manifests found in multiple top-level folders: {', '.join(sorted(sub_manifests))}",
        })
    if scan_data["has_collisions"]:
        contradictions.append({
            "kind": "case_or_unicode_collision",
            "detail": "Colliding file paths detected under case-insensitive / NFC normalization",
        })
    if scan_data["nested_repos"]:
        contradictions.append({
            "kind": "nested_repositories",
            "detail": f"Nested .git repositories excluded: {', '.join(scan_data['nested_repos'])}",
        })

    if collection_detected:
        recommended_mode = "components"
    elif len(sub_manifests) >= 2 and not (has_root_manifest or has_root_readme or has_coherent_folders):
        recommended_mode = "multi"
    else:
        recommended_mode = "single"

    selected_mode = recommended_mode if mode == "auto" else mode
    base_name = workspace_name(project_name) if project_name else workspace

    if selected_mode == "single":
        components = [
            {"name": d, "root_path": d, "kind": "component",
             "evidence": {"manifests": sub_manifests.get(d, []), "in_coherent_root": True}}
            for d in top_dirs
        ]
        proposed_projects = [{
            "project_id": base_name,
            "canonical_name": base_name,
            "kind": "single",
            "roots": ["."],
            "top_level_files": top_files,
            "components": components,
        }]
    elif selected_mode == "components":
        components = []
        for d in top_dirs:
            kind = "release_kit" if RELEASE_DIR_RE.match(d) or VERSIONED_NAME_RE.search(d) else "component"
            components.append({
                "name": d, "root_path": d, "kind": kind,
                "evidence": {"manifests": sub_manifests.get(d, []), "release_collection": collection_detected},
            })
        proposed_projects = [{
            "project_id": base_name,
            "canonical_name": base_name,
            "kind": "component_group",
            "roots": ["."],
            "top_level_files": top_files,
            "components": components,
            "collection_name": f"{base_name}-release-collection" if collection_detected else f"{base_name}-components",
        }]
    else:
        # True multi-project root: isolate distinct top-level projects; keep root files unowned/unresolved.
        from .scope import ROLE_FOLDERS
        candidates = sorted(set(sub_manifests) | {d for d in top_dirs if d not in ROLE_FOLDERS})
        if not candidates:
            candidates = [base_name]
            roots_map = {base_name: ["."]}
        else:
            roots_map = {_safe_project_slug(d): [d] for d in candidates}
        proposed_projects = []
        for pid, rpaths in roots_map.items():
            proposed_projects.append({
                "project_id": pid,
                "canonical_name": pid,
                "kind": "multi",
                "roots": rpaths,
                "top_level_files": [],
                "components": [{"name": r, "root_path": r, "kind": "component", "evidence": {}} for r in rpaths],
            })

    return {
        "recommended_mode": recommended_mode,
        "selected_mode": selected_mode,
        "projects": proposed_projects,
        "unresolved_root_files": top_files if selected_mode == "multi" else [],
        "release_collection": collection_detected,
        "contradictions": contradictions,
    }


def paginate_warnings(preview: dict, offset: int = 0, limit: int = 100) -> dict:
    """Return a paginated slice of preview warnings (supporting >100 warnings cleanly)."""
    require(type(offset) is int and offset >= 0, "INVALID", "Warning offset must be >= 0")
    require(type(limit) is int and 1 <= limit <= 500, "INVALID", "Warning limit must be 1..500")
    items = preview.get("_all_warnings") if "_all_warnings" in preview else preview.get("warnings", {}).get("items", [])
    total = len(items)
    sliced = items[offset:offset + limit]
    has_more = offset + len(sliced) < total
    return {
        "total": total,
        "offset": offset,
        "limit": limit,
        "has_more": has_more,
        "next_offset": offset + len(sliced) if has_more else None,
        "items": sliced,
    }


def _check_registry_conflict(root: Path, device: int, inode: int, workspace: str, policy_hash: str) -> dict | None:
    """Inspect registry.sqlite read-only without mutating state. Returns existing row if matching."""
    home = state_path()
    reg_path = home / "registry.sqlite"
    if not reg_path.is_file():
        return None
    with closing(registry(home)) as db:
        existing_same = None
        for entry in db.execute("SELECT * FROM roots"):
            if entry["name"] == workspace:
                if (str(root), device, inode) != (entry["path"], entry["device"], entry["inode"]):
                    raise Error(
                        "CONFLICT",
                        "Workspace root path or (device, inode) changed; silent identity transfer is refused",
                    )
                if entry["policy_hash"] != policy_hash:
                    raise Error("CONFLICT", "Workspace policy changed")
                existing_same = dict(entry)
            else:
                if overlap(root, Path(entry["path"])) or (device, inode) == (entry["device"], entry["inode"]):
                    raise Error("DENIED", "Workspace root overlaps or shares identity with an existing workspace")
        return existing_same


def preview_onboarding(
    root: str | Path,
    workspace: str,
    *,
    mode: str = "auto",
    policy: dict | None = None,
    project_name: str | None = None,
    warning_offset: int = 0,
    warning_limit: int = 100,
) -> dict:
    """Dry-run discovery preview with full entry accounting, boundary inference, and paginated warnings."""
    require(mode in MODES, "INVALID", f"Invalid onboarding mode: {mode!r}")
    require(type(warning_offset) is int and warning_offset >= 0, "INVALID", "Invalid warning offset")
    require(type(warning_limit) is int and 1 <= warning_limit <= 500, "INVALID", "Invalid warning limit")
    workspace = workspace_name(workspace)
    root_path = absolute(root)
    require(root_path != Path(root_path.anchor) and root_path != Path.home().resolve(),
            "DENIED", "Choose a project folder below the filesystem root or home")
    home_path = state_path()
    require(not overlap(root_path, home_path.resolve()), "DENIED", "Source and state overlap")
    effective_policy = policy if policy is not None else policy_for()
    policy_hash = fingerprint(effective_policy)
    device, inode = identity(root_path.stat())

    existing_ws = _check_registry_conflict(root_path, device, inode, workspace, policy_hash)
    scan_data = _discover_tree(root_path, device, effective_policy)
    proposal = _infer_boundary_proposal(workspace, project_name, mode, scan_data)

    counts = Counter(e["status"] for e in scan_data["entries"])
    total_bytes = sum(e["size"] for e in scan_data["entries"] if e["status"] == "indexed_candidate")
    exclusions = [e for e in scan_data["entries"] if e["status"] in ("excluded", "unsupported", "failed")]
    accounting_digest = fingerprint([
        (e["path"], e["status"], e["reason"], e["size"]) for e in scan_data["entries"]
    ])
    preview_fp = fingerprint({
        "root": str(root_path),
        "device": device,
        "inode": inode,
        "mode": proposal["selected_mode"],
        "policy_hash": policy_hash,
        "accounting_digest": accounting_digest,
        "projects": proposal["projects"],
    })
    preview_id = "prev-" + preview_fp[:24]

    projected_ws_dir = home_path / "workspaces" / workspace
    projected_state = {
        "home": str(home_path),
        "registry": str(home_path / "registry.sqlite"),
        "workspace_dir": str(projected_ws_dir),
        "catalog": str(projected_ws_dir / "catalog.sqlite"),
        "policy_file": str(projected_ws_dir / "policy.json"),
    }
    planned_writes = {
        "source_writes": [],
        "state_writes": [
            projected_state["registry"],
            projected_state["catalog"],
            projected_state["policy_file"],
        ],
    }
    estimated_cost = {
        "total_entries": len(scan_data["entries"]),
        "indexed_candidates": counts.get("indexed_candidate", 0),
        "excluded_count": counts.get("excluded", 0),
        "unsupported_count": counts.get("unsupported", 0),
        "failed_count": counts.get("failed", 0),
        "total_indexed_bytes": total_bytes,
        "estimated_chunks": max(counts.get("indexed_candidate", 0), total_bytes // 600),
        "code_executed": False,
    }
    all_warnings = scan_data["warnings"]
    paged_warnings = {
        "total": len(all_warnings),
        "offset": warning_offset,
        "limit": warning_limit,
        "has_more": warning_offset + warning_limit < len(all_warnings),
        "next_offset": warning_offset + warning_limit if warning_offset + warning_limit < len(all_warnings) else None,
        "items": all_warnings[warning_offset:warning_offset + warning_limit],
    }

    result = {
        "preview_id": preview_id,
        "workspace_id": workspace,
        "root_path": str(root_path),
        "device": device,
        "inode": inode,
        "mode": proposal["selected_mode"],
        "recommended_mode": proposal["recommended_mode"],
        "policy_hash": policy_hash,
        "fingerprint": preview_fp,
        "projected_state": projected_state,
        "planned_writes": planned_writes,
        "scope": proposal,
        "exclusions": exclusions,
        "entries": scan_data["entries"],
        "hints": scan_data["hints"],
        "estimated_cost": estimated_cost,
        "warnings": paged_warnings,
        "_all_warnings": all_warnings,
    }

    if existing_ws is not None:
        ws = Workspace(workspace)
        with ws.writer(), ws.database() as db, transaction(db, write=True):
            if _has_table(db, "discovery_previews"):
                existing_row = db.execute(
                    "SELECT state, confirmed_g FROM discovery_previews WHERE preview_id=?",
                    (preview_id,),
                ).fetchone()
                if not existing_row:
                    db.execute(
                        "INSERT INTO discovery_previews VALUES(?,?,?,?,?,?,?,?,'pending',?,NULL)",
                        (preview_id, str(root_path), device, inode, proposal["selected_mode"],
                         preview_fp, packed({k: v for k, v in result.items() if k != "_all_warnings"}),
                         policy_hash, utc()),
                    )
    return result


def confirm_onboarding(
    root: str | Path,
    workspace: str,
    *,
    preview: dict | None = None,
    preview_id: str | None = None,
    expected_fingerprint: str | None = None,
    mode: str | None = None,
    policy: dict | None = None,
    project_name: str | None = None,
    shared_paths: dict[str, list[str]] | None = None,
) -> dict:
    """Confirm and materialize onboarding boundary decisions only if source root & preview match."""
    workspace = workspace_name(workspace)
    root_path = absolute(root)
    device, inode = identity(root_path.stat())
    effective_policy = policy if policy is not None else policy_for()
    selected_mode = mode or (preview.get("mode") if preview else "auto")

    if preview is not None:
        require(
            (str(root_path), device, inode) == (preview["root_path"], preview["device"], preview["inode"]),
            "CONFLICT",
            "Source root or device/inode identity changed since preview; silent transfer refused",
        )
        expected_fingerprint = expected_fingerprint or preview["fingerprint"]
        preview_id = preview_id or preview["preview_id"]

    fresh = preview_onboarding(
        root_path,
        workspace,
        mode=selected_mode,
        policy=effective_policy,
        project_name=project_name,
    )
    if expected_fingerprint is not None:
        require(fresh["fingerprint"] == expected_fingerprint, "STALE",
                "Source root or policy changed since preview; re-run preview")
    if preview_id is not None:
        require(fresh["preview_id"] == preview_id, "STALE",
                "Preview ID no longer matches current source root; re-run preview")

    init(root_path, workspace, effective_policy)
    ws = Workspace(workspace)
    with ws.writer(), ws.database() as db, transaction(db, write=True):
        if _has_table(db, "discovery_previews"):
            already = db.execute(
                "SELECT * FROM discovery_previews WHERE preview_id=? AND state='confirmed'",
                (fresh["preview_id"],),
            ).fetchone()
            if already:
                return {
                    "workspace_id": workspace,
                    "preview_id": fresh["preview_id"],
                    "fingerprint": fresh["fingerprint"],
                    "mode": fresh["mode"],
                    "confirmed_g": already["confirmed_g"],
                    "generation": current(db),
                    "projects": fresh["scope"]["projects"],
                    "idempotent": True,
                }

        g_confirm = advance(db, ws, "onboard", copy=True)
        now = utc()
        if _has_table(db, "discovery_previews"):
            payload_json = packed({k: v for k, v in fresh.items() if k != "_all_warnings"})
            db.execute(
                """INSERT OR REPLACE INTO discovery_previews
                   (preview_id,root_path,device,inode,mode,fingerprint,payload,policy_hash,state,created,confirmed_g)
                   VALUES(?,?,?,?,?,?,?,?,'confirmed',?,?)""",
                (fresh["preview_id"], str(root_path), device, inode, fresh["mode"],
                 fresh["fingerprint"], payload_json, fresh["policy_hash"], now, g_confirm),
            )

        # Detect re-onboarding so we bump policy_epoch and invalidate prior epoch grants/packets.
        had_prior_boundaries = bool(
            (_has_table(db, "component_roots") and db.execute("SELECT 1 FROM component_roots LIMIT 1").fetchone())
            or (_has_table(db, "components") and db.execute("SELECT 1 FROM components LIMIT 1").fetchone())
            or db.execute("SELECT 1 FROM project_roots LIMIT 1").fetchone()
            or (_has_table(db, "projects") and db.execute("SELECT 1 FROM projects LIMIT 1").fetchone())
        )
        if had_prior_boundaries and _has_table(db, "policy_epochs"):
            advance_policy_epoch(db, ws, "re-onboard")
        db.execute("UPDATE packets SET expiry=0")

        # Retire any prior active roots/components on re-onboarding to prevent ghost duplicates.
        if _has_table(db, "component_roots"):
            db.execute("UPDATE component_roots SET to_g=? WHERE to_g IS NULL", (g_confirm,))
        if _has_table(db, "components"):
            db.execute("UPDATE components SET valid_to=? WHERE valid_to IS NULL", (g_confirm,))
        db.execute("DELETE FROM project_roots")

        epoch_now = current_policy_epoch(db)
        created_projects = []
        created_components = []
        created_grants = []
        for proj in fresh["scope"]["projects"]:
            pid = proj["project_id"]
            ensure_project(
                db,
                pid,
                canonical_name=proj["canonical_name"],
                kind=proj["kind"],
                generation=g_confirm,
                metadata={
                    "mode": fresh["mode"],
                    "preview_id": fresh["preview_id"],
                    "collection_name": proj.get("collection_name"),
                },
            )
            created_projects.append(pid)
            # D07: Do NOT issue implicit shared 'default' grants during onboarding.
            # Owner operations and scoped agent grants must be granted explicitly.
            for rpath in proj["roots"]:
                db.execute(
                    "INSERT INTO component_roots VALUES(?,?,NULL,?,'owned',?,NULL)",
                    (uid(), pid, rpath, g_confirm),
                )
                if rpath != ".":
                    db.execute("INSERT OR REPLACE INTO project_roots VALUES(?,?,?)",
                               (rpath, proj["canonical_name"], g_confirm))
            for comp in proj.get("components", []):
                cid = uid()
                db.execute(
                    "INSERT INTO components VALUES(?,?,?,?,?,?,?,NULL)",
                    (cid, pid, comp["name"], comp["root_path"], comp["kind"],
                     packed(comp.get("evidence", {})), g_confirm),
                )
                created_components.append(comp["root_path"])
                if comp["root_path"] != "." and fresh["mode"] in {"single", "components"}:
                    db.execute(
                        "INSERT INTO component_roots VALUES(?,?,?,?,'owned',?,NULL)",
                        (uid(), pid, cid, comp["root_path"], g_confirm),
                    )
                    db.execute("INSERT OR REPLACE INTO project_roots VALUES(?,?,?)",
                               (comp["root_path"], proj["canonical_name"], g_confirm))
            if proj.get("collection_name") and _has_table(db, "virtual_collections"):
                db.execute(
                    "INSERT OR REPLACE INTO virtual_collections VALUES(?,?,?,?,?,?,?)",
                    (uid(), pid, proj["collection_name"], "release_collection", g_confirm,
                     packed({"components": [c["root_path"] for c in proj.get("components", [])]}), now),
                )

        for spath, targets in (shared_paths or {}).items():
            relative(spath)
            for t in targets:
                tid = t
                if _has_table(db, "projects"):
                    row = db.execute(
                        "SELECT project_id FROM projects WHERE project_id=? OR canonical_name=?", (t, t)
                    ).fetchone()
                    require(row, "NOT_FOUND", f"Unknown project for shared path: {t}")
                    tid = row["project_id"]
                db.execute(
                    "INSERT INTO component_roots VALUES(?,?,NULL,?,'shared',?,NULL)",
                    (uid(), tid, spath, g_confirm),
                )

        _sync_intervals_and_chunks(db, g_confirm)
        return {
            "workspace_id": workspace,
            "preview_id": fresh["preview_id"],
            "fingerprint": fresh["fingerprint"],
            "mode": fresh["mode"],
            "confirmed_g": g_confirm,
            "generation": g_confirm,
            "projects": created_projects,
            "components": created_components,
            "idempotent": False,
        }
