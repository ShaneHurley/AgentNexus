"""Single docs/ renderer, topic pages, conflict preview, atomic journaled publisher, and crash recovery."""
from collections import defaultdict
import difflib
import json
import os
from pathlib import Path, PurePosixPath
import posixpath
import re
import shutil
from tempfile import mkdtemp

from . import config, history, obligations, privacy, scan, store
from .authority import authority_assessment
from .common import Error, digest, fingerprint, packed, require, uid, utc
from .eligibility import decision_summary
from .scope import canonical_projects, list_components, project_key, project_roots_at
from .tasks import heads
from .views import label

RENDERER_VERSION = 5
_PROTECTED_ROOT_FILES = ("README.md", "README", "LICENSE", "LICENSE.md", "AGENTS.md", "CLAUDE.md")
_LOCAL_MD_LINK = re.compile(r"(?<!\\)\]\(([^)\s#]+(?:\.md)?)(?:#[^)]*)?\)")
_CITE_CMD_RE = re.compile(r"`librarian get ([a-f0-9]+)\s+([a-f0-9]+)\s+--workspace\s+[^`]+`")


def _require_docs_schema(db):
    row = db.execute(
        "SELECT count(*) FROM sqlite_master WHERE type='table' AND name IN ('docs_manifests','md_publications','md_objects','md_versions','md_heads')"
    ).fetchone()
    require(bool(row and row[0] == 5), "UNAVAILABLE", "Single docs publication requires schema 10+")


def _primary_project(db, generation: int, project_id: str | None) -> str:
    if project_id:
        return project_id
    projs = sorted(canonical_projects(db, generation))
    require(len(projs) <= 1, "INVALID", "Select a project for docs")
    return projs[0] if projs else "workspace"


def _filtered_entries(db, ws, generation: int, project_id: str | None = None) -> list[dict]:
    """Load indexed entries from member_intervals (fallback visible_members) honoring privacy/grants."""
    roots = project_roots_at(db, generation)
    use_intervals = (
        store._has_table(db, "member_intervals")
        and db.execute("SELECT 1 FROM member_intervals WHERE from_g<=? LIMIT 1", (generation,)).fetchone()
    )
    if use_intervals:
        rows = db.execute(
            """SELECT path, doc, rev, sha256, status, reason, project_id
               FROM member_intervals
               WHERE from_g<=? AND (to_g IS NULL OR to_g>?) AND status='indexed'
               ORDER BY path""",
            (generation, generation),
        ).fetchall()
    else:
        rows = db.execute(
            """SELECT m.path, m.doc, m.rev, r.sha256, m.status, m.reason, '' AS project_id
               FROM visible_members m JOIN revisions r USING(rev)
               WHERE m.g=? AND m.status='indexed' ORDER BY m.path""",
            (generation,),
        ).fetchall()

    entries = []
    for row in rows:
        path = row["path"]
        owner = row["project_id"] or project_key(db, path, generation) or project_id or "workspace"
        if project_id and owner != project_id:
            continue
        if not privacy.has_active_grant(db, owner, grantee="default", scope="read"):
            continue
        if privacy.is_forgotten(db, owner, doc_id=row["doc"], rev_id=row["rev"], path=path):
            continue
        if config.is_secret_path(path):
            continue
        assessed = authority_assessment(db, row["rev"], path, generation, roots)
        safe_path, _, _ = privacy.sanitize_filename(path, policy=ws.policy)
        if safe_path.startswith("[redacted:"):
            continue
        entries.append({
            "path": path,
            "project_id": owner,
            "document_id": row["doc"],
            "revision_id": row["rev"],
            "sha256": row["sha256"],
            "authority": assessed["authority"],
            "requires_review": assessed["requires_review"],
            "twin": assessed["content_matches_superseded_revision"],
            "review": row["reason"],
        })
    return entries


def _safe_quote(text: str, *, db, ws, project_id: str, generation: int, path: str) -> str:
    wrapped = privacy.wrap_untrusted(
        text, path=path, policy=ws.policy, db=db, generation=generation, project_id=project_id, surface="docs"
    )
    return " ".join(wrapped["safe_display"].split())[:240]


def _code(text: str) -> str:
    """Sanitize untrusted text for inline Markdown code spans without backslash-escaping underscores."""
    cleaned = privacy.neutralize_injection(" ".join(str(text).split()))
    return cleaned.replace("`", "'")


def _render_page(title: str, sections: list[str], *, home_link: str, generation: int,
                 snap_time: str, ws_name: str, rel_path: str, include_gen: bool = False) -> bytes:
    lines = [f"# {title}", ""]
    lines.extend(sections)
    footer = f"[Home]({home_link})"
    if include_gen:
        footer += f" · Catalog generation {generation} · Snapshot {snap_time}"
    footer += f" · `librarian docs build --workspace {ws_name}`"
    lines.extend(["", "---", footer])
    content = "\n".join(lines).rstrip() + "\n"
    return content.encode("utf-8")


def _rel_link(from_page: str, to_page: str) -> str:
    from_dir = posixpath.dirname(from_page)
    rel = posixpath.relpath(to_page, from_dir or ".")
    return rel


def _is_human_owned_index(db, dest_root: Path, project_id: str) -> bool:
    idx = dest_root / "INDEX.md"
    if not idx.exists() and not idx.is_symlink():
        return False
    row = db.execute(
        "SELECT files_json FROM docs_manifests WHERE project_id=? AND mode='published' AND active=1 ORDER BY rowid DESC LIMIT 1",
        (project_id,),
    ).fetchone()
    if not row:
        return True
    try:
        files_map = json.loads(row["files_json"])
    except (ValueError, TypeError):
        return True
    return "INDEX.md" not in files_map


def render_docs_tree(db, ws, *, project_id: str | None = None, generation: int | None = None,
                     home_name: str = "INDEX.md", staleness: dict | None = None) -> dict:
    """Deterministically render the canonical single docs/ tree with no wall-clock timestamps."""
    gen = store.current(db) if generation is None else generation
    proj = _primary_project(db, gen, project_id)
    gen_row = db.execute("SELECT created, counts FROM generations WHERE g=?", (gen,)).fetchone()
    snap_time = gen_row["created"] if gen_row else ""
    counts = json.loads(gen_row["counts"]) if gen_row else dict(store.EMPTY)
    if staleness is None:
        staleness = scan.check_staleness(db, ws)

    require(privacy.has_active_grant(db, proj, grantee="default", scope="read"), "DENIED", "Project read grant required")
    entries = _filtered_entries(db, ws, gen, proj)
    by_role = defaultdict(list)
    copies = defaultdict(list)
    for e in entries:
        by_role[e["authority"]].append(e)
        copies[e["sha256"]].append(e["path"])

    # Warning rows (all rows, paginated past 100 in review/)
    if store._has_table(db, "member_intervals") and db.execute(
        "SELECT 1 FROM member_intervals WHERE from_g<=? LIMIT 1", (gen,)
    ).fetchone():
        warning_rows = db.execute(
            """SELECT path, status, reason, project_id FROM member_intervals
               WHERE from_g<=? AND (to_g IS NULL OR to_g>?) AND (reason IS NOT NULL OR status!='indexed')
               ORDER BY path""",
            (gen, gen),
        ).fetchall()
    else:
        warning_rows = db.execute(
            """SELECT path, status, reason, '' AS project_id FROM visible_members
               WHERE g=? AND (reason IS NOT NULL OR status!='indexed') ORDER BY path""",
            (gen,),
        ).fetchall()
    managed_published_paths = set()
    if store._has_table(db, "docs_manifests"):
        for mrow in db.execute(
            "SELECT docs_root, files_json FROM docs_manifests WHERE active=1 AND mode='published'"
        ):
            try:
                rel_root = Path(mrow["docs_root"]).resolve().relative_to(ws.path.resolve()).as_posix()
                files_data = json.loads(mrow["files_json"])
            except (ValueError, TypeError):
                continue
            for rel_f in files_data:
                managed_published_paths.add(f"{rel_root}/{rel_f}" if rel_root and rel_root != "." else rel_f)

    warnings_filtered = []
    for r in warning_rows:
        owner = r["project_id"] or project_key(db, r["path"], gen)
        if (owner == proj and privacy.has_active_grant(db, owner, grantee="default", scope="read")
                and r["path"] not in managed_published_paths and not config.is_secret_path(r["path"])
                and not privacy.is_forgotten(db, owner, path=r["path"])):
            warnings_filtered.append(r)
    counts = {"indexed": len(entries), "unsupported": 0, "excluded": 0, "failed": 0}
    for row in warnings_filtered:
        if row["status"] in counts and row["status"] != "indexed":
            counts[row["status"]] += 1

    # Handoffs / continuity
    head_items = []
    for row, data in sorted(heads(db, gen).values(), key=lambda item: item[0]["sequence"], reverse=True):
        if data["project"] != proj:
            continue
        if privacy.is_forgotten(db, data["project"], target_type="project", target_id=data["project"]):
            continue
        summary = decision_summary(db, ws, row, data, gen, gen)
        head_items.append((row, data, summary))

    # Obligations / verification
    ob_rows = obligations.listing(db, ws, proj)["obligations"]
    test_entries = by_role.get("test_source", [])

    # Decisions: approved docs, reviewed edges, or handoff decisions
    approved_entries = by_role.get("approved", [])
    decision_handoffs = [(r, d, s) for r, d, s in head_items if d.get("decision") or d.get("rejected") or d.get("why")]

    # Components & reuse
    comps = list_components(db, proj, gen) if store._has_table(db, "components") else []
    reusable_entries = [e for e in entries if e["authority"] in ("approved", "implementation", "proposal")]

    # History versions & generations (exclude generated docs publication self-snapshots to avoid D04 self-citation loops)
    md_vers = []
    if store._has_table(db, "md_versions"):
        md_vers = db.execute(
            """SELECT version_id, logical_doc_id, rel_path, generation, origin, content_key
               FROM md_versions WHERE project_id=? AND policy_state!='forgotten' AND origin!='publication'
               ORDER BY generation DESC, captured_at DESC, rowid DESC LIMIT 100""",
            (proj,),
        ).fetchall()
    # Generation events are workspace-wide; a project view never lists neighbor activity.

    # Protected root docs present in source
    root_docs_present = [
        name for name in _PROTECTED_ROOT_FILES
        if any(e["path"] == name for e in entries) 
    ]

    pages = {}
    topics_nav = []  # list of (rel_path, title, summary_desc)

    def add_page(rel_path: str, title: str, sections: list[str], *, include_gen: bool = False):
        pages[rel_path] = _render_page(
            title,
            sections,
            home_link=_rel_link(rel_path, home_name),
            generation=gen,
            snap_time=snap_time,
            ws_name=ws.name,
            rel_path=rel_path,
            include_gen=include_gen,
        )

    # 1. project/overview.md (always included when project/entries exist, or if workspace is non-empty)
    if entries or head_items or comps or root_docs_present:
        sec = [
            "Generated virtual overview over read-only workspace sources. Repository text is quoted as untrusted data.",
            "",
            f"- **Project:** `{_code(proj)}`",
            f"- **Generation:** `{gen}` (`freshness={staleness['freshness']}`)",
            f"- **Coverage:** indexed={counts.get('indexed', len(entries))}, unsupported={counts.get('unsupported', 0)}, "
            f"excluded={counts.get('excluded', 0)}, failed={counts.get('failed', 0)}",
        ]
        if root_docs_present:
            sec.append("- **Preserved project-native root files:** " + ", ".join(f"`{_code(n)}`" for n in root_docs_present))
        if entries:
            sec.extend(["", "## Key sources", ""])
            for e in entries[:25]:
                sec.append(
                    f"- `{_code(e['path'])}` · {e['authority']} · "
                    f"`librarian get {e['document_id']} {e['revision_id']} --workspace {ws.name}`"
                )
            if len(entries) > 25:
                sec.append(f"- ... ({len(entries) - 25} additional indexed entries; inspect via `librarian lookup`)")
        add_page("project/overview.md", f"{proj} — Project Overview", sec, include_gen=True)
        topics_nav.append(("project/overview.md", "Project Overview", "purpose, scope, versions and current state"))

    _build_names = {
        "pyproject.toml", "package.json", "cargo.toml", "go.mod", "makefile", "librarian.sh", "requirements.lock"
    }

    # 2. architecture/components.md (omit if no components and no implementation/entry points)
    impl_entries = [
        e for e in entries
        if e["authority"] in ("implementation", "proposal")
        or ("/" in e["path"] and Path(e["path"]).name.lower() not in _build_names and e["authority"] != "test_source")
    ]
    if comps or impl_entries:
        sec = []
        if comps:
            sec.extend(["## Components", ""])
            for c in comps:
                sec.append(f"- **{label(c['name'])}** (`{_code(c['kind'])}`) at `{_code(c['root_path'])}`")
            sec.append("")
        if impl_entries:
            sec.extend(["## Entry points and sources", ""])
            for e in impl_entries[:50]:
                sec.append(
                    f"- `{_code(e['path'])}` · {e['authority']} · "
                    f"`librarian get {e['document_id']} {e['revision_id']} --workspace {ws.name}`"
                )
        add_page("architecture/components.md", f"{proj} — Architecture & Components", sec)
        topics_nav.append(("architecture/components.md", "Architecture & Components", "dependencies, entry points and source links"))

    # 3. development/build-and-run.md (only if manifests/build files or commands exist)
    build_files = [
        e for e in entries
        if Path(e["path"]).name.lower() in {
            "pyproject.toml", "package.json", "cargo.toml", "go.mod", "makefile", "librarian.sh", "requirements.lock"
        }
    ]
    if build_files:
        sec = [
            "Build and run references discovered in source metadata (unverified text unless attested in Verification).",
            "",
            "## Build & configuration files",
            "",
        ]
        for e in build_files:
            sec.append(
                f"- `{_code(e['path'])}` · `librarian get {e['document_id']} {e['revision_id']} --workspace {ws.name}`"
            )
        add_page("development/build-and-run.md", f"{proj} — Build & Run", sec)
        topics_nav.append(("development/build-and-run.md", "Build & Run", "prerequisites, commands and manifests"))

    # 4. decisions/INDEX.md (omit if no approved docs and no decision handoffs)
    if approved_entries or decision_handoffs:
        sec = []
        if approved_entries:
            sec.extend(["## Governing & approved documents", ""])
            for e in approved_entries:
                sec.append(
                    f"- `{_code(e['path'])}` (`approved`) · "
                    f"`librarian get {e['document_id']} {e['revision_id']} --workspace {ws.name}`"
                )
            sec.append("")
        if decision_handoffs:
            sec.extend(["## Recorded task decisions", ""])
            for row, data, _ in decision_handoffs[:20]:
                dec = _safe_quote(data.get("decision") or "", db=db, ws=ws, project_id=data["project"], generation=gen, path="")
                rej = _safe_quote(data.get("rejected") or "", db=db, ws=ws, project_id=data["project"], generation=gen, path="")
                why = _safe_quote(data.get("why") or "", db=db, ws=ws, project_id=data["project"], generation=gen, path="")
                sec.append(f"- **{label(data['goal'])}** (`{_code(row['task_id'])}`): decision={dec or 'n/a'}; rejected={rej or 'n/a'}; why={why or 'n/a'}")
        add_page("decisions/INDEX.md", f"{proj} — Decisions", sec)
        topics_nav.append(("decisions/INDEX.md", "Decisions", "active decisions, alternatives and rationale"))

    # 5. verification/status.md (omit if no test sources and no obligations)
    if ob_rows or test_entries:
        sec = ["## Test obligations", ""]
        if ob_rows:
            for ob in ob_rows:
                sec.append(
                    f"- `{_code(ob['id'])}` · suite `{_code(ob['suite'])}` · env `{_code(ob['environment'])}` · state `{ob['state']}`"
                )
        else:
            sec.append("- No failing test obligations recorded.")
        if test_entries:
            sec.extend(["", "## Test sources", ""])
            for e in test_entries[:50]:
                sec.append(
                    f"- `{_code(e['path'])}` · `librarian get {e['document_id']} {e['revision_id']} --workspace {ws.name}`"
                )
        add_page("verification/status.md", f"{proj} — Verification Status", sec)
        topics_nav.append(("verification/status.md", "Verification Status", "failures, tests, environment and limitations"))

    # 6. continuity/handoff.md (omit if no handoffs captured)
    if head_items:
        sec = ["## Task checkpoints", ""]
        for row, data, summary in head_items[:20]:
            elig = summary["eligibility"]
            if elig == "closed":
                action_text = f"Task `{row['status']}`"
            elif summary["deliver"] and not summary["next_withheld"]:
                label_txt = "Next action" if summary["validated"] else "Next action (candidate, not approved)"
                action_text = f"{label_txt}: `{_code(_safe_quote(data['next'], db=db, ws=ws, project_id=data['project'], generation=gen, path=''))}`"
            else:
                blocker = f" ({_safe_quote(data.get('blocker') or '', db=db, ws=ws, project_id=data['project'], generation=gen, path='')})" if data.get("blocker") else ""
                action_text = f"Next action withheld (`{elig}`){blocker}"
            sec.append(
                f"- **{label(data['project'])}** · `{_code(row['task_id'])}` · {_safe_quote(data['goal'], db=db, ws=ws, project_id=data['project'], generation=gen, path='')} · {action_text}"
            )
        add_page("continuity/handoff.md", f"{proj} — Continuity & Handoff", sec)
        topics_nav.append(("continuity/handoff.md", "Continuity & Handoff", "last checkpoint, blockers and proposed next action"))

    # 7. reuse/INDEX.md (omit if no reusable candidates/components)
    if len(comps) > 1 or reusable_entries:
        sec = ["## Reusable candidates", ""]
        for e in reusable_entries[:30]:
            sec.append(
                f"- `{_code(e['path'])}` · {e['authority']} · "
                f"`librarian get {e['document_id']} {e['revision_id']} --workspace {ws.name}`"
            )
        add_page("reuse/INDEX.md", f"{proj} — Reuse", sec)
        topics_nav.append(("reuse/INDEX.md", "Reuse", "components, assumptions and incompatibilities"))

    # 8. review/INDEX.md (+ paginated review/page-N.md; omit if no copies, no review items, no warnings, and fresh)
    dup_groups = [(sha, sorted(paths)) for sha, paths in sorted(copies.items()) if len(paths) > 1]
    review_items = [e for e in entries if e["requires_review"] or e["authority"] == "requires_review" or e["twin"]]
    if dup_groups or review_items or warnings_filtered or staleness["stale"]:
        total_w = len(warnings_filtered)
        page_count = max((total_w + 99) // 100, 1)
        for p_idx in range(page_count):
            rel = "review/INDEX.md" if p_idx == 0 else f"review/page-{p_idx + 1}.md"
            sec = []
            if p_idx == 0:
                if staleness["stale"]:
                    sec.extend([
                        "## Pending / stale state",
                        "",
                        f"- Freshness: `{staleness['freshness']}` (workspace inventory may be stale)",
                        "",
                    ])
                if dup_groups:
                    sec.extend(["## Exact copies", ""])
                    for sha, paths in dup_groups:
                        sec.append(f"- `{sha}` · " + ", ".join(f"`{_code(p)}`" for p in paths))
                    sec.append("")
                if review_items:
                    sec.extend(["## Items requiring review", ""])
                    for e in review_items:
                        note = f" (matches superseded `{_code(e['twin']['path'])}`)" if e["twin"] else ""
                        sec.append(
                            f"- `{_code(e['path'])}` · {e['authority']}{note} · "
                            f"`librarian get {e['document_id']} {e['revision_id']} --workspace {ws.name}`"
                        )
                    sec.append("")
            sec.extend([f"## Coverage warnings ({total_w} total)", ""])
            slice_w = warnings_filtered[p_idx * 100:(p_idx + 1) * 100]
            if slice_w:
                for w in slice_w:
                    sec.append(f"- `{_code(w['path'])}` · `{w['status']}` · `{_code(w['reason'] or 'unspecified')}`")
            else:
                sec.append("- No coverage warnings.")
            if p_idx + 1 < page_count:
                sec.extend(["", f"[Next page](page-{p_idx + 2}.md)"])
            add_page(rel, f"{proj} — Review & Coverage", sec)
        topics_nav.append(("review/INDEX.md", "Review & Coverage", "ambiguous files, missing evidence and coverage"))

    # 9. history/INDEX.md (only index of history visible; omit if only generation 0 and 0 md_versions)
    if md_vers:
        sec = [
            "Searchable version index. Prior Markdown versions remain inside the catalog; no archive/ or trash/ directory is generated.",
            "",
            f"- Search history: `librarian history search {proj} \"<query>\" --workspace {ws.name}`",
            f"- Verify integrity: `librarian history verify --project {proj} --workspace {ws.name}`",
            "",
        ]
        if md_vers:
            sec.extend(["## Managed Markdown versions", ""])
            for v in md_vers:
                sec.append(
                    f"- `{v['version_id']}` · `{_code(v['rel_path'])}` · gen `{v['generation']}` · `{v['origin']}` · "
                    f"`librarian history show {proj} {v['version_id']} --workspace {ws.name}`"
                )
            sec.append("")
        add_page("history/INDEX.md", f"{proj} — History Index", sec, include_gen=True)
        topics_nav.append(("history/INDEX.md", "History", "searchable version references and recovery commands"))

    # Home page (<= 3 starting links, topic navigation, explicit coverage notice)
    starting_links = []
    for candidate_path, start_label in (
        ("project/overview.md", "Project overview"),
        ("continuity/handoff.md", "Resume current task"),
        ("verification/status.md", "Verification & blockers"),
        ("decisions/INDEX.md", "Active decisions"),
        ("review/INDEX.md", "Review & coverage"),
    ):
        if candidate_path in pages and len(starting_links) < 3:
            starting_links.append((candidate_path, start_label))

    home_sec = [
        f"Single documentation home for workspace `{ws.name}` (project `{proj}`).",
        "",
        "## Coverage notice",
        "",
        f"- **Indexed:** {counts.get('indexed', len(entries))} · **Unsupported:** {counts.get('unsupported', 0)} · "
        f"**Excluded:** {counts.get('excluded', 0)} · **Failed:** {counts.get('failed', 0)} · "
        f"**Warnings:** {len(warnings_filtered)} · **Freshness:** `{staleness['freshness']}`",
        "",
    ]
    if starting_links:
        home_sec.extend(["## Start here", ""])
        for rel_p, title_txt in starting_links:
            home_sec.append(f"- [{title_txt}]({rel_p})")
        home_sec.append("")
    if topics_nav:
        home_sec.extend(["## Topics", ""])
        for rel_p, title_txt, desc in topics_nav:
            home_sec.append(f"- [{title_txt}]({rel_p}) — {desc}")
    else:
        home_sec.append("No indexed topics yet. Run `librarian refresh` after adding sources.")

    pages[home_name] = _render_page(
        f"{proj} — Documentation Home",
        home_sec,
        home_link=home_name,
        generation=gen,
        snap_time=snap_time,
        ws_name=ws.name,
        rel_path=home_name,
        include_gen=True,
    )

    # Validate every internal relative link and filter serialized text through privacy
    for rel_path, raw_bytes in list(pages.items()):
        text = raw_bytes.decode("utf-8")
        filtered = privacy.filter_output(
            {"rel_path": rel_path, "body": text},
            surface="docs",
            db=db,
            generation=gen,
            project_id=proj if proj != "workspace" else None,
            policy=ws.policy,
        )
        text = filtered["body"]
        for link_target in _LOCAL_MD_LINK.findall(text):
            if "://" in link_target or link_target.startswith("/"):
                continue
            resolved = posixpath.normpath(posixpath.join(posixpath.dirname(rel_path), link_target))
            require(resolved in pages, "INTERNAL", f"Broken docs internal link {link_target} in {rel_path}")
        pages[rel_path] = text.encode("utf-8")

    return {
        "project_id": proj,
        "generation": gen,
        "home_name": home_name,
        "pages": pages,
        "hashes": {rel: digest(raw) for rel, raw in sorted(pages.items())},
        "staleness": staleness,
    }


def _validate_dest_root(ws, publish: bool, project_id: str) -> Path:
    if not publish:
        root = config.private_dir(ws.directory / "docs" / digest(project_id.encode("utf-8")))
        return root
    parent = config.absolute(ws.path)
    dest = parent / "docs"
    require(not dest.is_symlink(), "DENIED", "Published docs/ destination cannot be a symlink")
    if dest.exists():
        st = dest.lstat()
        require(os.path.isdir(dest) and not dest.is_symlink() and st.st_dev == ws.binding[0],
                "DENIED", "Published docs/ must be a real directory on the source volume")
    return dest


def _safe_read_existing(root: Path, rel_path: str) -> bytes | None:
    parts = config.relative(rel_path)
    cur = root
    for part in parts[:-1]:
        cur = cur / part
        if cur.is_symlink():
            raise Error("DENIED", f"Destination contains symlink component: {rel_path}")
        if not cur.exists():
            return None
    target = cur / parts[-1]
    if target.is_symlink():
        raise Error("DENIED", f"Destination file is a symlink: {rel_path}")
    if not target.exists():
        return None
    require(target.is_file(), "CONFLICT", f"Destination path is not a regular file: {rel_path}")
    return target.read_bytes()


def preview_docs_publish(db, ws, *, project_id: str | None = None, generation: int | None = None,
                         publish: bool = False) -> dict:
    """Preview docs generation/publication: new, changed, conflict, unchanged, and untouched paths."""
    _require_docs_schema(db)
    gen = store.current(db) if generation is None else generation
    proj = _primary_project(db, gen, project_id)
    dest_root = _validate_dest_root(ws, publish, proj)
    human_index = publish and _is_human_owned_index(db, dest_root, proj)
    home_name = "LIBRARIAN.md" if human_index else "INDEX.md"
    rendered = render_docs_tree(db, ws, project_id=project_id, generation=gen, home_name=home_name)
    pages = rendered["pages"]
    new_hashes = rendered["hashes"]

    mode = "published" if publish else "private"
    manifest_row = db.execute(
        "SELECT files_json FROM docs_manifests WHERE project_id=? AND mode=? AND active=1 ORDER BY rowid DESC LIMIT 1",
        (proj, mode),
    ).fetchone()
    owned = json.loads(manifest_row["files_json"]) if manifest_row else {}

    new_paths, changed, conflicts, unchanged = [], [], [], []
    expected_old = {}
    for rel_path, new_bytes in sorted(pages.items()):
        new_h = new_hashes[rel_path]
        existing = _safe_read_existing(dest_root, rel_path) if dest_root.exists() else None
        if existing is None:
            new_paths.append(rel_path)
            expected_old[rel_path] = None
        else:
            disk_h = digest(existing)
            if rel_path in owned:
                recorded_h = owned[rel_path]
                if disk_h == new_h:
                    unchanged.append(rel_path)
                    expected_old[rel_path] = disk_h
                elif disk_h == recorded_h:
                    changed.append(rel_path)
                    expected_old[rel_path] = recorded_h
                else:
                    diff_text = "".join(difflib.unified_diff(
                        existing.decode("utf-8", errors="replace").splitlines(keepends=True),
                        new_bytes.decode("utf-8", errors="replace").splitlines(keepends=True),
                        fromfile=f"disk:{rel_path}",
                        tofile=f"generated:{rel_path}",
                    ))
                    conflicts.append({
                        "path": rel_path,
                        "reason": "human_modified_since_publication",
                        "disk_hash": disk_h,
                        "recorded_hash": recorded_h,
                        "proposed_hash": new_h,
                        "diff": diff_text,
                    })
                    expected_old[rel_path] = disk_h
            else:
                if not publish:
                    # Private output owned by librarian; still detect unexpected manual edit if manifest absent.
                    if disk_h == new_h:
                        unchanged.append(rel_path)
                    else:
                        changed.append(rel_path)
                    expected_old[rel_path] = disk_h
                else:
                    conflicts.append({
                        "path": rel_path,
                        "reason": "preexisting_unowned_path",
                        "disk_hash": disk_h,
                        "recorded_hash": None,
                        "proposed_hash": new_h,
                    })
                    expected_old[rel_path] = disk_h

    untouched = []
    if dest_root.exists():
        for file in sorted(dest_root.rglob("*")):
            if file.is_file() and not file.is_symlink():
                rel = file.relative_to(dest_root).as_posix()
                if rel.startswith(".librarian-stage-"):
                    continue
                if rel not in pages:
                    untouched.append(rel)

    preview_id = uid()
    epoch = store.current_policy_epoch(db)
    dest_identity = [dest_root.stat().st_dev, dest_root.stat().st_ino] if dest_root.exists() else None
    preview_payload = {
        "preview_id": preview_id,
        "project_id": proj,
        "generation": gen,
        "policy_hash": ws.policy_hash,
        "policy_epoch": epoch,
        "mode": mode,
        "docs_root": str(dest_root),
        "destination_identity": dest_identity,
        "home_name": home_name,
        "home_path": str(dest_root / home_name),
        "human_index_preserved": human_index,
        "new": new_paths,
        "changed": changed,
        "conflicts": conflicts,
        "unchanged": unchanged,
        "untouched": untouched,
        "new_hashes": new_hashes,
        "expected_old_hashes": expected_old,
    }
    fp = fingerprint({
        "project_id": proj,
        "generation": gen,
        "policy_hash": ws.policy_hash,
        "policy_epoch": epoch,
        "mode": mode,
        "home_name": home_name,
        "new_hashes": new_hashes,
        "expected_old_hashes": expected_old,
    })
    db.execute(
        """INSERT INTO discovery_previews
           (preview_id, root_path, device, inode, mode, fingerprint, payload, policy_hash, state, created, confirmed_g)
           VALUES(?,?,?,?,?,?,?,?,'pending',?,NULL)""",
        (preview_id, str(dest_root), ws.binding[0], ws.binding[1], f"docs_{mode}", fp, packed(preview_payload),
         ws.policy_hash, utc()),
    )
    return preview_payload


def _stage_dir_for(ws, dest_root: Path, publish: bool, op_id: str) -> Path:
    if not publish:
        base = config.private_dir(ws.directory / "staging")
        return Path(mkdtemp(prefix=f".docs-stage-{op_id[:8]}-", dir=base))
    dest_root.mkdir(parents=True, exist_ok=True, mode=0o755 if publish else 0o700)
    ws_staging = config.private_dir(ws.directory / "staging")
    if ws_staging.stat().st_dev == dest_root.stat().st_dev:
        return Path(mkdtemp(prefix=f".docs-stage-{op_id[:8]}-", dir=ws_staging))
    return Path(mkdtemp(prefix=f".librarian-stage-{op_id[:8]}-", dir=dest_root))


def _fsync_dir(path: Path):
    fd = os.open(path, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))
    try:
        os.fsync(fd)
    except OSError:
        pass
    finally:
        os.close(fd)


def _atomic_write_exclusive(target: Path, data: bytes):
    target.parent.mkdir(parents=True, exist_ok=True)
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0)
    fd = os.open(target, flags, 0o644)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
    except BaseException:
        target.unlink(missing_ok=True)
        raise
    _fsync_dir(target.parent)


def _atomic_replace_from_stage(stage_file: Path, target: Path, *, is_new: bool):
    target.parent.mkdir(parents=True, exist_ok=True)
    if is_new:
        os.link(stage_file, target)
    else:
        os.replace(stage_file, target)
    _fsync_dir(target.parent)


def publish_docs(ws, *, project_id: str | None = None, publish: bool = False,
                 preview_id: str | None = None, resolve_conflicts: str | None = None,
                 crash_hook=None) -> dict:
    """Render and publish the single docs/ tree via staged validation, history capture, and atomic rename."""
    require(resolve_conflicts in (None, "keep_human", "overwrite"), "INVALID", "Invalid conflict resolution mode")
    with ws.writer(), ws.database() as db:
        _require_docs_schema(db)
        store.assert_reconciled(db)
        # Reconcile any incomplete docs publication before starting a new one.
        recover_docs_publications(db, ws, action="auto")

        gen = store.current(db)
        proj = _primary_project(db, gen, project_id)
        mode = "published" if publish else "private"

        if publish:
            require(preview_id is not None, "INVALID", "A reviewed docs preview is required")
            row = db.execute(
                "SELECT * FROM discovery_previews WHERE preview_id=? AND mode='docs_published'",
                (preview_id,),
            ).fetchone()
            require(row, "NOT_FOUND", "Unknown docs publication preview")
            require(row["state"] == "pending", "STALE", "Docs preview is no longer pending")
            preview = json.loads(row["payload"])
            require(preview["project_id"] == proj and preview["generation"] == gen
                    and preview["policy_hash"] == ws.policy_hash
                    and preview["policy_epoch"] == store.current_policy_epoch(db)
                    and (row["device"], row["inode"]) == tuple(ws.binding),
                    "STALE", "Project, binding, generation or policy changed since docs preview")
            expected_root = _validate_dest_root(ws, True, proj)
            identity = [expected_root.stat().st_dev, expected_root.stat().st_ino] if expected_root.exists() else None
            require(preview["docs_root"] == str(expected_root) and preview.get("destination_identity") == identity,
                    "STALE", "Docs destination changed since preview")
        else:
            with store.transaction(db, write=True):
                preview = preview_docs_publish(db, ws, project_id=project_id, generation=gen, publish=False)

        dest_root = Path(preview["docs_root"])
        home_name = preview["home_name"]
        rendered = render_docs_tree(db, ws, project_id=project_id, generation=gen, home_name=home_name)
        pages = rendered["pages"]
        new_hashes = rendered["hashes"]
        require(new_hashes == preview["new_hashes"], "STALE", "Docs content changed since preview")

        # Recheck every reviewed destination, including unchanged files, before consuming the preview.
        for rel, expected in preview["expected_old_hashes"].items():
            current = _safe_read_existing(dest_root, rel) if dest_root.exists() else None
            require((digest(current) if current is not None else None) == expected,
                    "STALE", f"Destination changed since preview: {rel}")
        conflicts = preview["conflicts"]
        if conflicts and resolve_conflicts is None:
            raise Error(
                "CONFLICT",
                "Human edits or unowned paths conflict with publication: "
                + ", ".join(c["path"] for c in conflicts[:5]),
            )

        skip_paths = set()
        if conflicts and resolve_conflicts == "keep_human":
            skip_paths = {c["path"] for c in conflicts}

        to_write = [
            rel for rel in sorted(pages)
            if rel not in skip_paths and (
                rel in preview["new"] or rel in preview["changed"]
                or (resolve_conflicts == "overwrite" and any(c["path"] == rel for c in conflicts))
            )
        ]

        # Ordinary filesystem replacement cannot conditionally exclude concurrent human edits.
        # Leave existing in-place pages untouched until a safe conditional primitive exists.
        if publish and any(preview["expected_old_hashes"].get(rel) is not None for rel in to_write):
            raise Error("CONFLICT", "Existing published pages require a safe conditional replacement; proposal remains private")

        if publish:
            # Consume approval before filesystem mutation, including crash paths.
            with store.transaction(db, write=True):
                cur = db.execute("UPDATE discovery_previews SET state='confirmed', confirmed_g=? WHERE preview_id=? AND state='pending'", (gen, preview_id))
                require(cur.rowcount == 1, "STALE", "Docs preview is no longer pending")

        # Idempotent no-op when nothing changed on disk or in content.
        if not to_write and skip_paths:
            raise Error("CONFLICT", "Conflicting pages remain unresolved; proposal remains private")
        if not to_write:
            with store.transaction(db, write=True):
                existing_manifest = db.execute(
                    "SELECT files_json, home_path FROM docs_manifests WHERE project_id=? AND mode=? AND active=1 ORDER BY rowid DESC LIMIT 1",
                    (proj, mode),
                ).fetchone()
                if not existing_manifest or json.loads(existing_manifest["files_json"]) != new_hashes:
                    db.execute("UPDATE docs_manifests SET active=0 WHERE project_id=? AND mode=? AND active=1", (proj, mode))
                    db.execute(
                        """INSERT INTO docs_manifests
                           (manifest_id, project_id, generation, mode, docs_root, home_path, renderer_version, files_json, manifest_hash, active, created_at)
                           VALUES(?,?,?,?,?,?,?,?,?,1,?)""",
                        (uid(), proj, gen, mode, str(dest_root), str(dest_root / home_name), RENDERER_VERSION,
                         packed(new_hashes), fingerprint(new_hashes), utc()),
                    )
                db.execute(
                    "UPDATE discovery_previews SET state='confirmed', confirmed_g=? WHERE preview_id=?",
                    (gen, preview["preview_id"]),
                )
            return {
                "published": publish,
                "mode": mode,
                "noop": True,
                "changed_files": [],
                "docs_root": str(dest_root),
                "home_path": str(dest_root / home_name),
                "home_name": home_name,
                "generation": gen,
                "project_id": proj,
                "versions_created": 0,
            }

        # Publish home page LAST per HISTORY.md §3.
        ordered_write = [p for p in to_write if p != home_name] + ([home_name] if home_name in to_write else [])
        op_id = uid()
        stage_dir = _stage_dir_for(ws, dest_root, publish, op_id)

        try:
            # Step 1: Write deterministic pages to staging & validate links.
            for rel in ordered_write:
                sfile = stage_dir / rel
                sfile.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
                sfile.write_bytes(pages[rel])
                sfile.chmod(0o644 if publish else 0o600)

            pub_ids = {}
            now = utc()
            with store.transaction(db, write=True):
                for rel in ordered_write:
                    pid = uid()
                    pub_ids[rel] = pid
                    exp_old = preview["expected_old_hashes"].get(rel)
                    db.execute(
                        """INSERT INTO md_publications
                           (pub_id, project_id, generation, destination, expected_old_hash, new_hash, temp_location, operation_id, state, recovery_outcome, created_at, updated_at)
                           VALUES(?,?,?,?,?,?,?,?,'staged',NULL,?,?)""",
                        (pid, proj, gen, str(dest_root / rel), exp_old, new_hashes[rel], str(stage_dir), op_id, now, now),
                    )
            if crash_hook:
                crash_hook("after_stage", op_id)

            # Step 2: Persist & verify prior bytes + new objects BEFORE overwriting disk.
            versions_created = 0
            with store.transaction(db, write=True):
                for rel in ordered_write:
                    exp_old = preview["expected_old_hashes"].get(rel)
                    current_disk = _safe_read_existing(dest_root, rel) if dest_root.exists() else None
                    disk_hash = digest(current_disk) if current_disk is not None else None
                    if exp_old is None:
                        require(current_disk is None, "CONFLICT", f"Destination appeared unexpectedly: {rel}")
                    else:
                        require(disk_hash == exp_old, "CONFLICT", f"Destination changed before capture: {rel}")
                        cap_prev = history.capture_version(
                            db,
                            proj,
                            f"docs:{rel}",
                            f"docs/{rel}",
                            current_disk,
                            generation=gen,
                            origin="publication",
                            reason="pre-publish snapshot",
                            last_published_hash=exp_old,
                        )
                        if cap_prev["created"]:
                            versions_created += 1
                        # Verify round-trip decode of prior bytes
                        obj_row = db.execute(
                            "SELECT * FROM md_objects WHERE project_id=? AND content_key=?",
                            (proj, exp_old),
                        ).fetchone()
                        decoded = history.decode_object(obj_row)
                        require(len(decoded) == len(current_disk) and digest(decoded) == exp_old,
                                "INTERNAL", f"Failed round-trip verify of prior bytes for {rel}")

                    # Preserve new content object too
                    enc_new = history.encode_object(pages[rel])
                    db.execute(
                        """INSERT OR IGNORE INTO md_objects
                           (project_id, content_key, raw_bytes, stored_bytes, codec, codec_version, payload, integrity_meta, created_at)
                           VALUES(?,?,?,?,?,?,?,?,?)""",
                        (proj, enc_new["content_key"], enc_new["raw_bytes"], enc_new["stored_bytes"],
                         enc_new["codec"], enc_new["codec_version"], enc_new["payload"],
                         packed(enc_new["integrity_meta"]), utc()),
                    )
                    db.execute(
                        "UPDATE md_publications SET state='publishing', updated_at=? WHERE pub_id=?",
                        (utc(), pub_ids[rel]),
                    )
            if crash_hook:
                crash_hook("after_capture", op_id)

            # Step 3: Revalidate at write time and atomically replace (home page LAST).
            for rel in ordered_write:
                target = dest_root / rel
                exp_old = preview["expected_old_hashes"].get(rel)
                current_disk = _safe_read_existing(dest_root, rel) if dest_root.exists() else None
                disk_hash = digest(current_disk) if current_disk is not None else None
                if (exp_old is None and current_disk is not None) or (exp_old is not None and disk_hash != exp_old):
                    with store.transaction(db, write=True):
                        db.execute(
                            "UPDATE md_publications SET state='conflict', recovery_outcome='write_time_drift', updated_at=? WHERE operation_id=?",
                            (utc(), op_id),
                        )
                    raise Error("CONFLICT", f"Destination changed at write time: {rel}")
                _atomic_replace_from_stage(stage_dir / rel, target, is_new=(exp_old is None))
                with store.transaction(db, write=True):
                    db.execute(
                        "UPDATE md_publications SET state='written', updated_at=? WHERE pub_id=?",
                        (utc(), pub_ids[rel]),
                    )
                if crash_hook:
                    crash_hook("after_page_write", rel)

            if crash_hook:
                crash_hook("before_commit", op_id)

            # Step 4: Final commit of md_versions heads, active docs_manifests, and md_publications.
            with store.transaction(db, write=True):
                for rel in ordered_write:
                    cap_new = history.capture_version(
                        db,
                        proj,
                        f"docs:{rel}",
                        f"docs/{rel}",
                        pages[rel],
                        generation=gen,
                        origin="publication",
                        reason=f"docs {mode} build",
                        last_published_hash=new_hashes[rel],
                    )
                    if cap_new["created"]:
                        versions_created += 1
                manifest_files = dict(new_hashes)
                if skip_paths:
                    for rel in skip_paths:
                        manifest_files.pop(rel, None)
                db.execute("UPDATE docs_manifests SET active=0 WHERE project_id=? AND mode=? AND active=1", (proj, mode))
                db.execute(
                    """INSERT INTO docs_manifests
                       (manifest_id, project_id, generation, mode, docs_root, home_path, renderer_version, files_json, manifest_hash, active, created_at)
                       VALUES(?,?,?,?,?,?,?,?,?,1,?)""",
                    (uid(), proj, gen, mode, str(dest_root), str(dest_root / home_name), RENDERER_VERSION,
                     packed(manifest_files), fingerprint(manifest_files), utc()),
                )
                db.execute(
                    "UPDATE md_publications SET state='committed', recovery_outcome='committed', updated_at=? WHERE operation_id=?",
                    (utc(), op_id),
                )
                db.execute(
                    "UPDATE discovery_previews SET state='confirmed', confirmed_g=? WHERE preview_id=?",
                    (gen, preview["preview_id"]),
                )
            return {
                "published": publish,
                "mode": mode,
                "noop": False,
                "operation_id": op_id,
                "changed_files": ordered_write,
                "skipped_conflicts": sorted(skip_paths),
                "docs_root": str(dest_root),
                "home_path": str(dest_root / home_name),
                "home_name": home_name,
                "human_index_preserved": preview["human_index_preserved"],
                "generation": gen,
                "project_id": proj,
                "versions_created": versions_created,
            }
        finally:
            # Leave stage_dir on unhandled crash if md_publications hasn't settled?
            # Actually if we reach finally normally after commit, clean up stage_dir.
            with store.transaction(db):
                unfinished = db.execute(
                    "SELECT 1 FROM md_publications WHERE operation_id=? AND state NOT IN ('committed','reverted') LIMIT 1",
                    (op_id,),
                ).fetchone()
            if not unfinished and stage_dir.exists():
                shutil.rmtree(stage_dir, ignore_errors=True)


def recover_docs_publications(db, ws, *, action: str = "auto") -> dict:
    """Reconcile any unfinished md_publications journal rows safely on restart."""
    require(action in ("auto", "revert"), "INVALID", "Recovery action must be auto or revert")
    if not store._has_table(db, "md_publications"):
        return {"recovered": []}
    rows = db.execute(
        """SELECT * FROM md_publications
           WHERE state IN ('staged','capturing_prior','publishing','written')
           ORDER BY created_at, rowid"""
    ).fetchall()
    if not rows:
        return {"recovered": []}

    by_op = defaultdict(list)
    for r in rows:
        by_op[r["operation_id"]].append(r)

    recovered = []
    for op_id, op_rows in by_op.items():
        proj = op_rows[0]["project_id"]
        gen = op_rows[0]["generation"]
        temp_loc = op_rows[0]["temp_location"]
        first_dest = Path(op_rows[0]["destination"])
        priv_root = ws.directory / "docs"
        docs_root = (priv_root / digest(proj.encode("utf-8"))) if first_dest.is_relative_to(priv_root) else (ws.path / "docs")
        if not first_dest.is_relative_to(priv_root):
            # Recovery cannot safely replace or unlink concurrently edited source files.
            with store.transaction(db, write=True):
                db.execute("UPDATE md_publications SET state='conflict', recovery_outcome='manual_recovery_required', updated_at=? WHERE operation_id=?", (utc(), op_id))
            recovered.append({"operation_id": op_id, "outcome": "manual_recovery_required"})
            continue
        home_row = next(
            (r for r in reversed(op_rows) if Path(r["destination"]).parent == docs_root),
            op_rows[-1],
        )

        unknown_edits = []
        disk_states = {}
        for r in op_rows:
            dest = Path(r["destination"])
            if dest.is_symlink():
                unknown_edits.append(str(dest))
                continue
            cur_bytes = dest.read_bytes() if dest.is_file() else None
            cur_hash = digest(cur_bytes) if cur_bytes is not None else None
            disk_states[r["pub_id"]] = (cur_bytes, cur_hash)
            if cur_hash not in (None, r["expected_old_hash"], r["new_hash"]):
                unknown_edits.append(str(dest))

        if unknown_edits:
            with store.transaction(db, write=True):
                db.execute(
                    "UPDATE md_publications SET state='conflict', recovery_outcome='preserved_unknown_edit', updated_at=? WHERE operation_id=?",
                    (utc(), op_id),
                )
            recovered.append({"operation_id": op_id, "outcome": "conflict_preserved_unknown_edit", "paths": unknown_edits})
            continue

        all_new = all(disk_states[r["pub_id"]][1] == r["new_hash"] for r in op_rows)
        if action == "auto" and all_new:
            # All pages including home page reached disk; finish commit cleanly.
            with store.transaction(db, write=True):
                files_map = {}
                mode = "published" if docs_root.resolve() == (ws.path / "docs").resolve() else "private"
                prev_m = db.execute(
                    "SELECT files_json FROM docs_manifests WHERE project_id=? AND mode=? AND active=1 ORDER BY rowid DESC LIMIT 1",
                    (proj, mode),
                ).fetchone()
                if prev_m:
                    files_map.update(json.loads(prev_m["files_json"]))
                for r in op_rows:
                    rel = Path(r["destination"]).relative_to(docs_root).as_posix()
                    files_map[rel] = r["new_hash"]
                    obj = db.execute(
                        "SELECT * FROM md_objects WHERE project_id=? AND content_key=?",
                        (proj, r["new_hash"]),
                    ).fetchone()
                    if obj:
                        raw = history.decode_object(obj)
                        history.capture_version(
                            db, proj, f"docs:{rel}", f"docs/{rel}", raw,
                            generation=gen, origin="publication", reason="recovery commit",
                            last_published_hash=r["new_hash"],
                        )
                db.execute("UPDATE docs_manifests SET active=0 WHERE project_id=? AND mode=? AND active=1", (proj, mode))
                home_name = Path(home_row["destination"]).name
                db.execute(
                    """INSERT INTO docs_manifests
                       (manifest_id, project_id, generation, mode, docs_root, home_path, renderer_version, files_json, manifest_hash, active, created_at)
                       VALUES(?,?,?,?,?,?,?,?,?,1,?)""",
                    (uid(), proj, gen, mode, str(docs_root), str(docs_root / home_name), RENDERER_VERSION,
                     packed(files_map), fingerprint(files_map), utc()),
                )
                db.execute(
                    "UPDATE md_publications SET state='committed', recovery_outcome='completed_commit', updated_at=? WHERE operation_id=?",
                    (utc(), op_id),
                )
            if temp_loc and Path(temp_loc).exists():
                shutil.rmtree(temp_loc, ignore_errors=True)
            recovered.append({"operation_id": op_id, "outcome": "completed_commit"})
            continue

        # Revert any partially written pages back to exact recorded prior managed bytes.
        for r in reversed(op_rows):
            dest = Path(r["destination"])
            _, cur_hash = disk_states[r["pub_id"]]
            exp_old = r["expected_old_hash"]
            if cur_hash == exp_old:
                continue
            if cur_hash == r["new_hash"]:
                if exp_old is None:
                    dest.unlink(missing_ok=True)
                else:
                    obj = db.execute(
                        "SELECT * FROM md_objects WHERE project_id=? AND content_key=?",
                        (proj, exp_old),
                    ).fetchone()
                    require(obj, "INTERNAL", f"Missing prior md_object for recovery of {dest}")
                    prior_bytes = history.decode_object(obj)
                    require(digest(prior_bytes) == exp_old, "INTERNAL", "Prior bytes digest mismatch during recovery")
                    stage_tmp = dest.parent / f".recover-{uid()[:8]}"
                    _atomic_write_exclusive(stage_tmp, prior_bytes)
                    os.replace(stage_tmp, dest)
                    _fsync_dir(dest.parent)

        with store.transaction(db, write=True):
            db.execute(
                "UPDATE md_publications SET state='reverted', recovery_outcome='reverted_to_prior_bytes', updated_at=? WHERE operation_id=?",
                (utc(), op_id),
            )
        if temp_loc and Path(temp_loc).exists():
            shutil.rmtree(temp_loc, ignore_errors=True)
        recovered.append({"operation_id": op_id, "outcome": "reverted_to_prior_bytes"})

    return {"recovered": recovered}


def docs_status(db, ws, *, project_id: str | None = None) -> dict:
    """Return current private and published docs manifests, staleness, and pending publications."""
    _require_docs_schema(db)
    gen = store.current(db)
    proj = _primary_project(db, gen, project_id)
    require(privacy.has_active_grant(db, proj, grantee="default", scope="read"), "DENIED", "Project read grant required")
    staleness = scan.check_staleness(db, ws)
    manifests = {}
    for mode in ("private", "published"):
        row = db.execute(
            "SELECT * FROM docs_manifests WHERE project_id=? AND mode=? AND active=1 ORDER BY rowid DESC LIMIT 1",
            (proj, mode),
        ).fetchone()
        if row:
            manifests[mode] = {
                "manifest_id": row["manifest_id"],
                "generation": row["generation"],
                "docs_root": row["docs_root"],
                "home_path": row["home_path"],
                "renderer_version": row["renderer_version"],
                "file_count": len(json.loads(row["files_json"])),
                "manifest_hash": row["manifest_hash"],
                "created_at": row["created_at"],
            }
    pending = db.execute(
        "SELECT count(*) FROM md_publications WHERE state IN ('staged','capturing_prior','publishing','written')"
    ).fetchone()[0]
    return {
        "workspace_id": ws.name,
        "project_id": proj,
        "generation": gen,
        "staleness": staleness,
        "manifests": manifests,
        "pending_publications": pending,
    }
