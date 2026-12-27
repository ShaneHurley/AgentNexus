"""Read-only, deterministic repository layout preview (CLI-only, never applies moves)."""
from collections import defaultdict
import datetime
import json
import os
from pathlib import Path, PurePosixPath
import posixpath
import re
import shutil
import tempfile
import unicodedata

from . import config, plans, privacy, scope, scan
from .common import Error, digest, packed, require, uid, utc
from .search import member_rows
from .store import assert_reconciled, current

POLICY_VERSION = "layout-v1-1"

ROOT_KEEP_EXACT = frozenset({
    "readme", "readme.md", "readme.rst", "readme.txt",
    "license", "license.md", "license.txt", "copying", "notice",
    "authors", "authors.md", "changelog", "changelog.md",
    "contributing.md", "security.md", "code_of_conduct.md",
    "agents.md", "claude.md",
    "makefile", "cmakelists.txt", "justfile", "taskfile.yml", "taskfile.yaml",
    "dockerfile", "docker-compose.yml", "docker-compose.yaml",
    ".gitignore", ".gitattributes", ".editorconfig", ".env.example",
    "pyproject.toml", "setup.py", "setup.cfg",
    "package.json", "package-lock.json", "pnpm-lock.yaml", "yarn.lock",
    "bun.lock", "bun.lockb", "cargo.toml", "cargo.lock",
    "manifest.in", "manifest.txt", "requirements.txt", "constraints.txt", "requirements-dev.txt",
    "go.mod", "go.sum", "uv.lock", "poetry.lock", "pipfile", "pipfile.lock",
})

STANDARD_TOP_DIRS = frozenset({
    "src", "lib", "app", "apps", "packages", "docs", "doc",
    "tests", "test", "spec", "specs", "scripts", "tools", "bin",
    "cmd", "pkg", "internal", "native", "config", "configs",
    "assets", "public", "static", "media", "images", "data",
    "fixtures", "examples", "benchmarks", "review", "build", "dist",
    "web", "client", "server", "api", "core", "common", "shared",
    "infra", "deploy", "ops", "ci", "migrations", "schemas", "proto",
    "include", "vendor", "third_party", "hardware", "firmware",
    "cad", "pcb", "mechanics", "electronics",
})

PROJECT_DOC_TOKENS = frozenset({
    "build_status", "next_steps", "known_issues", "decisions",
    "status", "roadmap", "todo", "plan", "notes", "handoff",
    "summary", "audit", "report", "retrospective", "progress",
})

JS_IMPORT_RE = re.compile(
    r"""(?:import\s+(?:[\s\S]*?\s+from\s+)?|export\s+[\s\S]*?\s+from\s+|require\s*\(\s*)["'](\.[^"']+)["']"""
)

VERSION_DIR_RE = re.compile(r"^(.+?)[-_](v?\d+(?:\.\d+)*)$", re.IGNORECASE)
SAFE_CTRL_RE = re.compile(r"[\x00-\x1f\x7f]")


def _escape_ctrl(text: str) -> str:
    return SAFE_CTRL_RE.sub(lambda m: f"\\x{ord(m.group(0)):02x}", text)


def _norm_key(path: str) -> str:
    return unicodedata.normalize("NFD", path).casefold()


def _split_tokens(name: str) -> list[str]:
    spaced = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", name)
    parts = re.split(r"[-_\s.]+", spaced)
    return [unicodedata.normalize("NFD", p).casefold() for p in parts if p]


def _is_root_config_or_launcher(name: str, mode: int | None) -> bool:
    low = name.lower()
    if low in ROOT_KEEP_EXACT:
        return True
    if low.startswith(("readme.", "license.", "changelog.", "dockerfile.", "docker-compose.",
                       "tsconfig", "vite.config.", "vitest.config.", "jest.config.",
                       "eslint", ".eslint", "prettier", ".prettier", "babel.config.",
                       "webpack.config.", "rollup.config.", "requirements")):
        return True
    if low.endswith((".lock", ".sh", ".bat", ".cmd", ".ps1")):
        return True
    if mode is not None and (mode & 0o111):
        return True
    return False


def _is_hidden_or_ci(rel: str) -> bool:
    top = rel.split("/", 1)[0]
    return top.startswith(".")


def _policy_digest() -> str:
    payload = {
        "policy_version": POLICY_VERSION,
        "root_keep_exact": sorted(ROOT_KEEP_EXACT),
        "standard_top_dirs": sorted(STANDARD_TOP_DIRS),
        "project_doc_tokens": sorted(PROJECT_DOC_TOKENS),
    }
    return digest(packed(payload).encode("utf-8"))


def _tree_metrics(paths: list[str]) -> dict:
    loose_files = sum(1 for p in paths if "/" not in p)
    top_dirs = sorted({p.split("/", 1)[0] for p in paths if "/" in p})
    max_depth = max((p.count("/") for p in paths), default=0)
    children_by_dir: dict[str, set[str]] = defaultdict(set)
    for p in paths:
        parts = p.split("/")
        for i in range(len(parts) - 1):
            parent = "/".join(parts[:i + 1])
            children_by_dir[parent].add(parts[i + 1])
    one_child_wrappers = sum(1 for d, kids in children_by_dir.items() if len(kids) == 1)
    return {
        "files": len(paths),
        "loose_root_files": loose_files,
        "root_folders": len(top_dirs),
        "max_depth": max_depth,
        "one_child_wrappers": one_child_wrappers,
    }


def _render_tree(paths: list[str]) -> str:
    tree: dict = {}
    for p in sorted(paths):
        cur = tree
        for part in p.split("/"):
            cur = cur.setdefault(part, {})
    lines: list[str] = []

    def walk(node: dict, prefix: str = "") -> None:
        items = sorted(node.items(), key=lambda kv: (not bool(kv[1]), kv[0].lower(), kv[0]))
        for idx, (name, child) in enumerate(items):
            last = idx == len(items) - 1
            branch = "└── " if last else "├── "
            suffix = "/" if child else ""
            lines.append(f"{prefix}{branch}{_escape_ctrl(name)}{suffix}")
            if child:
                walk(child, prefix + ("    " if last else "│   "))

    walk(tree)
    return "\n".join(lines) + ("\n" if lines else "")


def _validate_destinations(rows: list[dict]) -> None:
    """Validate whole destination tree in memory: collisions, file-vs-folder conflicts, traversal."""
    seen_dests: dict[str, str] = {}
    dir_prefixes: set[str] = set()
    file_dests: set[str] = set()
    for row in rows:
        dst = row["new"]
        if row["decision"] == "excluded" and dst == "<redacted>":
            continue
        require(dst and not dst.startswith("/") and "\\" not in dst, "INVALID",
                f"Invalid destination path: {_escape_ctrl(str(dst))}")
        parts = dst.split("/")
        require(all(p and p not in (".", "..") for p in parts), "INVALID",
                f"Unsafe destination path: {_escape_ctrl(dst)}")
        require(not SAFE_CTRL_RE.search(dst), "INVALID", "Control character in destination path")
        norm = _norm_key(dst)
        require(norm not in seen_dests, "CONFLICT",
                f"Destination collision between {_escape_ctrl(seen_dests.get(norm, ''))} and {_escape_ctrl(row['old'])}")
        seen_dests[norm] = row["old"]
        file_dests.add(norm)
        for i in range(1, len(parts)):
            dir_prefixes.add(_norm_key("/".join(parts[:i])))
    conflicts = file_dests & dir_prefixes
    require(not conflicts, "CONFLICT", f"File-versus-folder conflict in layout preview: {sorted(conflicts)[:3]}")


def _analyze_layout_references(entries: list[dict], source) -> dict:
    """Analyze markdown links, python literals/dynamic refs, and JS/TS relative imports."""
    known_norm = {_norm_key(e["path"]): e["path"] for e in entries if not e["excluded"]}
    known_paths = set(known_norm.keys())
    known_names: dict[str, list[str]] = defaultdict(list)
    for orig in known_norm.values():
        known_names[_norm_key(PurePosixPath(orig).name)].append(orig)
    inbound: dict[str, list[str]] = defaultdict(list)
    outbound: dict[str, list[str]] = defaultdict(list)
    uncertain: list[dict] = []
    broken_before: list[dict] = []

    for e in entries:
        if e["excluded"]:
            continue
        rel = e["path"]
        suffix = Path(rel).suffix.lower()
        if suffix not in (".md", ".txt", ".py", ".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs"):
            if suffix in (".c", ".cc", ".cpp", ".h", ".rs", ".go", ".java", ".swift", ".rb", ".sh"):
                uncertain.append({"path": rel, "reason": "unsupported-language-refs"})
            continue
        if config.is_secret_path(rel):
            continue
        try:
            _, _, raw = source.read(rel, capture=True)
        except Exception:
            uncertain.append({"path": rel, "reason": "unreadable-for-refs"})
            continue
        base_dir = posixpath.dirname(rel)
        if suffix in (".md", ".txt"):
            for target in plans._extract_markdown_targets(raw, base_dir):
                res = target["resolved"]
                if res.startswith(".."):
                    uncertain.append({"path": rel, "target": target["raw"], "reason": "escapes-root"})
                    continue
                outbound[rel].append(res)
                actual = known_norm.get(_norm_key(res))
                if actual:
                    inbound[actual].append(rel)
                else:
                    broken_before.append({"source": rel, "target": target["raw"], "resolved": res})
        elif suffix == ".py":
            py_res = plans._analyze_python_references(raw, known_paths, known_names)
            for hit in sorted(py_res["inbound"]):
                inbound[hit].append(rel)
                outbound[rel].append(hit)
            for dyn in py_res["dynamic"]:
                uncertain.append({"path": rel, "reason": dyn["kind"], "call": dyn["call"]})
        else:
            try:
                text = raw.decode("utf-8", errors="replace")
            except Exception:
                continue
            for m in JS_IMPORT_RE.findall(text):
                res = posixpath.normpath(posixpath.join(base_dir, m))
                outbound[rel].append(res)
                matched = None
                for ext in ("", ".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs", "/index.ts", "/index.js"):
                    cand = known_norm.get(_norm_key(res + ext))
                    if cand:
                        matched = cand
                        break
                if matched:
                    inbound[matched].append(rel)
                else:
                    uncertain.append({"path": rel, "target": m, "reason": "unresolved-js-import"})

    return {
        "inbound": {k: sorted(set(v)) for k, v in sorted(inbound.items())},
        "outbound": {k: sorted(set(v)) for k, v in sorted(outbound.items())},
        "uncertain": uncertain,
        "broken_before": broken_before,
    }


def _check_broken_after(rows: list[dict], refs: dict) -> list[dict]:
    """Re-evaluate relative markdown links using proposed old->new destinations."""
    move_map = {r["old"]: r["new"] for r in rows}
    norm_new = {_norm_key(r["new"]) for r in rows}
    broken_after = []
    for old_src, targets in refs["outbound"].items():
        if Path(old_src).suffix.lower() not in (".md", ".txt"):
            continue
        new_src = move_map.get(old_src, old_src)
        new_base = posixpath.dirname(new_src)
        old_base = posixpath.dirname(old_src)
        for old_resolved in targets:
            if _norm_key(old_resolved) not in {_norm_key(r["old"]) for r in rows}:
                continue
            new_target = move_map.get(old_resolved, old_resolved)
            rel_old = posixpath.relpath(old_resolved, old_base or ".")
            re_resolved = posixpath.normpath(posixpath.join(new_base, rel_old))
            if _norm_key(re_resolved) != _norm_key(new_target) and _norm_key(re_resolved) not in norm_new:
                broken_after.append({
                    "source_old": old_src,
                    "source_new": new_src,
                    "target_old": old_resolved,
                    "target_new": new_target,
                    "reason": "relative-link-needs-update",
                })
    return broken_after


def _build_suggested_readme(project_name: str, metrics_before: dict, metrics_after: dict,
                            rows: list[dict], profile: str) -> str:
    """Generate a concise, honest GitHub README suggestion with no fabricated claims."""
    kept_dirs = sorted({r["new"].split("/", 1)[0] for r in rows if "/" in r["new"]})
    proposed = sum(1 for r in rows if r["decision"] == "propose")
    reviewed = sum(1 for r in rows if r["decision"] == "review")
    lines = [
        f"# {_escape_ctrl(project_name)}",
        "",
        "Read-only layout preview generated by Nexus Librarian.",
        "No files in the source repository were modified, moved, or deleted.",
        "",
        "## Overview",
        "",
        f"- Profile: `{profile}`",
        f"- Files analyzed: {metrics_before['files']}",
        f"- Loose root files: {metrics_before['loose_root_files']} -> {metrics_after['loose_root_files']}",
        f"- Root folders: {metrics_before['root_folders']} -> {metrics_after['root_folders']}",
        f"- Proposed moves: {proposed}",
        f"- Items flagged for review: {reviewed}",
        "",
        "## Suggested top-level folders",
        "",
    ]
    for d in kept_dirs[:12]:
        lines.append(f"- `{_escape_ctrl(d)}/`")
    lines.extend([
        "",
        "## Review files",
        "",
        "- `tree-before.txt` and `tree-after.txt` show the before and proposed trees.",
        "- `moves.tsv` and `rows.json` list every path decision and blocker.",
        "- `references.json` summarizes detected links, imports, and uncertain references.",
        "- `manifest.json` records the generation, policy digest, and counts.",
        "",
    ])
    return "\n".join(lines)


def _plan_entries(entries: list[dict], refs: dict) -> list[dict]:
    """Produce deterministic keep/propose/review/excluded rows for all paths."""
    eligible = [e for e in entries if not e["excluded"]]
    eligible_paths = [e["path"] for e in eligible]
    top_files = [e for e in eligible if "/" not in e["path"]]
    top_dirs = sorted({p.split("/", 1)[0] for p in eligible_paths if "/" in p})
    has_docs_dir = any(d.lower() == "docs" for d in top_dirs)

    # Identify versioned sibling families at root (e.g., docs-v1, docs-v2).
    version_groups: dict[str, list[tuple[str, str]]] = defaultdict(list)
    for d in top_dirs:
        m = VERSION_DIR_RE.match(d)
        if m:
            base, ver = m.group(1), m.group(2)
            version_groups[base.lower()].append((d, ver))
    version_map: dict[str, tuple[str, str]] = {}
    for base_low, members in version_groups.items():
        if len(members) >= 2:
            # Prefer an existing canonical parent dir name if present.
            parent = next((d for d in top_dirs if d.lower() == base_low), base_low)
            for orig_d, ver in members:
                version_map[orig_d] = (parent, ver)

    # Identify non-standard shared-prefix sibling folders at root (excluding version families).
    prefix_groups: dict[str, list[str]] = defaultdict(list)
    for d in top_dirs:
        if d in version_map or d.lower() in STANDARD_TOP_DIRS or d.startswith("."):
            continue
        toks = _split_tokens(d)
        if len(toks) >= 2:
            prefix_groups[toks[0]].append(d)
    shared_prefix_dirs = {
        d for members in prefix_groups.values() if len(members) >= 2 for d in members
    }

    # Count loose non-discovery markdown docs at root.
    loose_non_discovery_md = [
        e["path"] for e in top_files
        if not _is_root_config_or_launcher(e["path"], e.get("mode"))
        and not _is_hidden_or_ci(e["path"])
        and Path(e["path"]).suffix.lower() in (".md", ".rst", ".txt")
    ]
    should_group_docs = len(loose_non_discovery_md) >= 2 or (has_docs_dir and len(loose_non_discovery_md) >= 1)
    small_clean_root = (
        len(top_files) <= 4 and not version_map and not shared_prefix_dirs and len(loose_non_discovery_md) <= 1
    )

    uncertain_paths = {u["path"] for u in refs.get("uncertain", [])}
    inbound = refs.get("inbound", {})

    rows: list[dict] = []
    for e in sorted(entries, key=lambda x: x["path"]):
        old = e["path"]
        if e["excluded"]:
            display = "<redacted>" if e.get("redacted") else old
            rows.append({
                "old": display,
                "new": display,
                "decision": "excluded",
                "reason": e.get("reason") or "excluded",
                "blockers": ["excluded-from-analysis"],
                "confidence": "certain",
                "evidence": ["policy-exclusion"],
            })
            continue

        if small_clean_root:
            rows.append({
                "old": old,
                "new": old,
                "decision": "keep",
                "reason": "clean-root",
                "blockers": [],
                "confidence": "high",
                "evidence": ["small-clean-root"],
            })
            continue

        top = old.split("/", 1)[0]
        is_root_file = "/" not in old

        if is_root_file:
            if _is_hidden_or_ci(old) or _is_root_config_or_launcher(old, e.get("mode")):
                rows.append({
                    "old": old,
                    "new": old,
                    "decision": "keep",
                    "reason": "root-convention",
                    "blockers": [],
                    "confidence": "high",
                    "evidence": ["root-discovery-or-config"],
                })
                continue
            ext = Path(old).suffix.lower()
            stem_low = _norm_key(Path(old).stem).replace("-", "_").replace(" ", "_")
            if should_group_docs and ext in (".md", ".rst", ".txt"):
                if stem_low.startswith("migration_"):
                    dst = f"docs/migrations/{old}"
                    reason = "migration-doc"
                elif stem_low.startswith("release_"):
                    dst = f"docs/releases/{old}"
                    reason = "release-doc"
                elif re.search(r"(?:^|_)(?:archived?|obsolete|superseded|historical)(?:_|$)", stem_low):
                    dst = f"docs/history/{old}"
                    reason = "explicit-history"
                elif re.search(r"(?:^|_)(?:plan|plans|roadmap)(?:_|$)", stem_low) and stem_low not in PROJECT_DOC_TOKENS:
                    dst = f"docs/plans/{old}"
                    reason = "planning-doc"
                elif re.search(r"(?:^|_)(?:handoff|review|audit)(?:_|$)", stem_low) and stem_low not in PROJECT_DOC_TOKENS:
                    dst = f"docs/reviews/{old}"
                    reason = "review-doc"
                elif stem_low in PROJECT_DOC_TOKENS:
                    dst = f"docs/project/{old}"
                    reason = "project-doc"
                else:
                    dst = f"docs/{old}"
                    reason = "loose-root-doc"
                blockers = []
                if inbound.get(old) or refs.get("outbound", {}).get(old):
                    blockers.append("check-relative-links")
                if old in uncertain_paths:
                    blockers.append("uncertain-references")
                decision = "review" if blockers else "propose"
                rows.append({
                    "old": old,
                    "new": dst,
                    "decision": decision,
                    "reason": reason,
                    "blockers": blockers,
                    "confidence": "medium" if blockers else "high",
                    "evidence": [reason, "loose-root-docs-group"],
                })
                continue
            rows.append({
                "old": old,
                "new": old,
                "decision": "keep",
                "reason": "unknown-root-file",
                "blockers": [],
                "confidence": "low",
                "evidence": ["preserve-unknown-path"],
            })
            continue

        # Nested paths under top-level folders
        rest = old.split("/", 1)[1]
        if top in version_map:
            parent, ver = version_map[top]
            dst = f"{parent}/{ver}/{rest}"
            blockers = ["check-relative-links"]
            if old in uncertain_paths:
                blockers.append("uncertain-references")
            rows.append({
                "old": old,
                "new": dst,
                "decision": "review",
                "reason": "version-family",
                "blockers": blockers,
                "confidence": "medium",
                "evidence": ["version-sibling-token", "shared-parent-candidate"],
            })
            continue

        if top in shared_prefix_dirs:
            parent = _split_tokens(top)[0]
            grouped = f"{parent}/{old}" if parent and parent not in (".", "..") else old
            rows.append({
                "old": old,
                "new": grouped,
                "decision": "review",
                "reason": "shared-prefix-sibling",
                "blockers": ["shared-prefix-only"],
                "confidence": "low",
                "evidence": ["shared-prefix-token"],
            })
            continue

        rows.append({
            "old": old,
            "new": old,
            "decision": "keep",
            "reason": "existing-folder",
            "blockers": [],
            "confidence": "high",
            "evidence": ["established-top-folder"],
        })

    return rows


def _inventory(db, ws, project, generation):
    """Traverse only owned roots. Do not open nested projects or trust added paths."""
    roots = scope.project_roots_at(db, generation)
    selected = {r for r, owner in roots if owner == project}
    require(selected, "DENIED", "Bind the project root before previewing")
    boundaries = {r for r, _ in roots if r not in (".", "")}
    def owned(path):
        return next((owner for root, owner in roots if root in (".", "") or
                     path == root or path.startswith(root + "/")), None) == project
    catalog = {path: row for path, row in scan._active_catalog_snapshot(db, generation).items()
               if owned(path)}
    entries, seen = [], set()
    with ws.source() as source:
        scan._managed_exclusions(db, ws, source)
        for root in sorted(selected):
            try:
                for path, st, flag in source.walk(root=root, include=lambda p: p not in boundaries,
                                                 skip_repositories=True):
                    require(flag not in ("unreadable-subtree", "unsafe-name"), "STALE",
                            "Incomplete project inventory")
                    if path == ".git" or path.endswith("/.git"):
                        continue
                    require(owned(path), "DENIED", "Outside project")
                    row = catalog.get(path)
                    secret = config.is_secret_path(path) or flag == "excluded"
                    if not secret:
                        require(row and row["status"] not in ("failed", "unstable") and
                                not scan.metadata_changed(row, st), "STALE", "Rescan this project")
                        if scope.is_forgotten(db, project_id=project, path=path,
                                              doc=row["doc"], rev=row["rev"]):
                            secret = True
                    seen.add(path)
                    entries.append(dict(path=path, mode=None if secret else st.st_mode,
                                        size=None if secret else st.st_size,
                                        sha256=None if secret else row["sha256"],
                                        status="excluded" if secret else row["status"],
                                        excluded=secret, redacted=secret,
                                        reason="policy" if secret else None))
            except OSError as exc:
                raise Error("STALE", "Incomplete project inventory") from exc
    require(all(path in seen for path,row in catalog.items()
                if row["status"] in ("indexed","unsupported")), "STALE", "Rescan this project")
    return entries


def preview_layout(ws, project: str, *, profile: str = "github", dry_run: bool = True,
                   grantee: str | None = None, output_base: Path | None = None) -> dict:
    """Build a read-only layout preview for a registered project with an active read grant."""
    require(dry_run, "INVALID", "layout is read-only; --dry-run is required and apply is not supported")
    require(profile in ("github",), "INVALID", f"Unsupported layout profile: {profile}")
    require(project and isinstance(project, str), "INVALID", "Project name is required")

    with ws.database() as db:
        g = current(db)
        resolved = scope.explicit_project(db, g, project)
        canonical = scope.canonical_projects(db, g)
        if resolved is None:
            if project in canonical:
                resolved = project
            else:
                raise Error("NOT_FOUND", f"Unknown project: {project}")
        # Enforce active read grant BEFORE reading or returning any filenames.
        principal = grantee or "default"
        grant = scope.check_project_grant(db, resolved, grantee=principal, scope="read")
        require(grant["allowed"], "DENIED", f"Layout access denied: {grant.get('reason', 'missing_grant')}")
        assert_reconciled(db)
        entries = _inventory(db, ws, resolved, g)
        with ws.source() as source:
            scan._managed_exclusions(db, ws, source)
            refs = _analyze_layout_references(entries, source)
        roots = [r for r, owner in scope.project_roots_at(db, g) if owner == resolved]
    # A registered subproject has its own root. Preserve workspace-relative display paths.
    prefix = roots[0] + "/" if len(roots) == 1 and roots[0] not in ("", ".") else ""
    local = [dict(e, path=e["path"].removeprefix(prefix)) for e in entries]
    local_refs = {key: {name.removeprefix(prefix): value for name,value in refs[key].items()}
                  for key in ("inbound", "outbound")}
    local_refs["uncertain"] = [{"path": r["path"].removeprefix(prefix)} for r in refs["uncertain"]]
    plan_rows = _plan_entries(local, local_refs)
    for row in plan_rows:
        if row["decision"] != "excluded":
            row["old"] = prefix + row["old"]
            row["new"] = prefix + row["new"]
    _validate_destinations(plan_rows)
    broken_after = _check_broken_after(plan_rows, refs)

    before_paths = [r["old"] for r in plan_rows if r["decision"] != "excluded"]
    after_paths = [r["new"] for r in plan_rows if r["decision"] != "excluded"]
    metrics_before = _tree_metrics(before_paths)
    metrics_after = _tree_metrics(after_paths)
    metrics_before["broken_links"] = len(refs["broken_before"])
    metrics_after["broken_links"] = len(broken_after)

    pol_digest = _policy_digest()
    deterministic_payload = {
        "policy_digest": pol_digest,
        "inventory": entries,
        "project": resolved,
        "profile": profile,
        "rows": plan_rows,
        "metrics_before": metrics_before,
        "metrics_after": metrics_after,
    }
    plan_digest = digest(packed(deterministic_payload).encode("utf-8"))

    # Write review folder atomically inside private workspace state.
    base = (output_base or (ws.directory / "layout")).resolve()
    base.mkdir(parents=True, exist_ok=True)
    run_dir_name = f"{profile}-{plan_digest[:20]}"
    target = base / run_dir_name

    tsv_lines = ["old\tnew\tdecision\treason\tblockers\tconfidence"]
    for r in plan_rows:
        tsv_lines.append("\t".join([
            _escape_ctrl(r["old"]),
            _escape_ctrl(r["new"]),
            r["decision"],
            r["reason"],
            ",".join(r["blockers"]),
            r["confidence"],
        ]))

    manifest = {
        "schema": 1,
        "project": resolved,
        "profile": profile,
        "generation": g,
        "policy_version": POLICY_VERSION,
        "policy_digest": pol_digest,
        "plan_digest": plan_digest,
        "generated_at": utc(),
        "dry_run": True,
        "counts_before": metrics_before,
        "counts_after": metrics_after,
        "decision_counts": {
            k: sum(1 for r in plan_rows if r["decision"] == k)
            for k in ("keep", "propose", "review", "excluded")
        },
        "files": [
            "README.md",
            "tree-before.txt",
            "tree-after.txt",
            "moves.tsv",
            "rows.json",
            "references.json",
            "manifest.json",
        ],
    }

    refs_out = {
        "inbound": refs["inbound"],
        "outbound": refs["outbound"],
        "uncertain": refs["uncertain"],
        "broken_before": refs["broken_before"],
        "broken_after": broken_after,
    }

    with ws.database() as db:
        require(current(db) == g and scope.check_project_grant(
            db, resolved, grantee=principal, scope="read")["allowed"], "DENIED", "Layout scope changed")
        require(_inventory(db, ws, resolved, g) == entries, "STALE", "Rescan this project")
    if not target.exists():
        with tempfile.TemporaryDirectory(prefix=".partial-layout-", dir=base) as tmp:
            stage = Path(tmp) / run_dir_name
            stage.mkdir(mode=0o700)
            (stage / "README.md").write_text(
                _build_suggested_readme(resolved, metrics_before, metrics_after, plan_rows, profile),
                encoding="utf-8",
            )
            (stage / "tree-before.txt").write_text(_render_tree(before_paths), encoding="utf-8")
            (stage / "tree-after.txt").write_text(_render_tree(after_paths), encoding="utf-8")
            (stage / "moves.tsv").write_text("\n".join(tsv_lines) + "\n", encoding="utf-8")
            (stage / "rows.json").write_text(json.dumps(plan_rows, indent=2) + "\n", encoding="utf-8")
            (stage / "references.json").write_text(json.dumps(refs_out, indent=2) + "\n", encoding="utf-8")
            (stage / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
            stage.rename(target)

    return {
        "project": resolved,
        "profile": profile,
        "generation": g,
        "dry_run": True,
        "policy_digest": pol_digest,
        "plan_digest": plan_digest,
        "output_dir": str(target),
        "rows_path": str(target / "rows.json"),
        "moves_path": str(target / "moves.tsv"),
        "manifest_path": str(target / "manifest.json"),
        "counts_before": metrics_before,
        "counts_after": metrics_after,
        "decision_counts": manifest["decision_counts"],
    }
