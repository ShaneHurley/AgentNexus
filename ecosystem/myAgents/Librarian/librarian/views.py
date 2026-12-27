"""Markdown views generated outside the source tree."""
from collections import defaultdict
import html
import json
import os
from pathlib import Path
import re
import shutil
from tempfile import mkdtemp

from .authority import authority_assessment
from .common import digest, fingerprint, packed, require, utc
from .eligibility import decision_summary
from . import privacy, scan, store
from .scope import project_key, project_memberships, project_roots_at
from .search import member_rows, verify
from .store import assert_reconciled, current, transaction
from .tasks import heads


def label(text):
    return re.sub(r"([\\!()\[\]*_\x60#|])", r"\\\1", html.escape(" ".join(text.split())))


def slug(name):
    return (re.sub(r"[^a-z0-9]+", "-", name.casefold()).strip("-")[:40] or "group"
            ) + "-" + digest(name.encode())[:8]


def target(doc):
    return f"source-{doc}"


def _path_in_scope(db, path: str, generation: int, project: str | None, grantee: str | None,
                   *, doc_id: str | None = None, rev_id: str | None = None) -> bool:
    owner = project_key(db, path, generation)
    if privacy.is_forgotten(db, owner or "", doc_id=doc_id, rev_id=rev_id, path=path):
        return False
    if project is not None:
        in_project = (owner == project)
        if not in_project and store._has_table(db, "component_roots"):
            for (cr_path,) in db.execute(
                """SELECT cr.path FROM component_roots cr LEFT JOIN projects p ON p.project_id=cr.project_id
                   WHERE cr.ownership='shared' AND coalesce(p.canonical_name, cr.project_id)=?
                     AND cr.from_g<=? AND (cr.to_g IS NULL OR cr.to_g>?)""",
                (project, generation, generation),
            ):
                if cr_path in (".", "") or path == cr_path or path.startswith(cr_path + "/"):
                    in_project = True
                    break
        if not in_project:
            return False
    if grantee is not None:
        target = project if (project is not None and owner != project) else owner
        if target and not privacy.has_active_grant(db, target, grantee=grantee, scope="read"):
            return False
        if not target and store._has_table(db, "project_grants") and db.execute(
            "SELECT 1 FROM project_grants LIMIT 1"
        ).fetchone():
            return False
    return True


def _safe_display_path(path: str, policy) -> str:
    safe_path, _, _ = privacy.sanitize_filename(path, policy=policy)
    return safe_path


def _sanitize_twin(twin, policy):
    if twin and isinstance(twin, dict) and twin.get("path"):
        return dict(twin, path=_safe_display_path(twin["path"], policy))
    return twin


def _project_in_scope(db, candidate_project: str, project: str | None, grantee: str | None) -> bool:
    if project is not None and candidate_project != project:
        return False
    if privacy.is_forgotten(db, candidate_project):
        return False
    if grantee is not None and not privacy.has_active_grant(db, candidate_project, grantee=grantee, scope="read"):
        return False
    return True


def view_data(db, ws, *, project=None, grantee=None):
    generation = current(db)
    rows = [
        row for row in member_rows(db, generation)
        if _path_in_scope(db, row["path"], generation, project, grantee, doc_id=row["doc"], rev_id=row["rev"])
    ]
    roots = project_roots_at(db, generation)
    with ws.source() as source:
        for row in rows:
            verify(ws, source, row)
    entries = []
    for row in rows:
        assessed = authority_assessment(db, row["rev"], row["path"], generation, roots)
        entry = {
            "path": _safe_display_path(row["path"], ws.policy),
            "document_id": row["doc"],
            "revision_id": row["rev"],
            "authority": assessed["authority"],
            "sha256": row["sha256"],
            "review": row["reason"],
            "requires_review": assessed["requires_review"],
        }
        safe_twin = _sanitize_twin(assessed["content_matches_superseded_revision"], ws.policy)
        if safe_twin:
            entry["content_matches_superseded_revision"] = safe_twin
        entries.append(entry)
    return generation, entries


def logical_map(db, ws, topic=None, cursor=0, project=None, grantee="default"):
    generation = current(db)
    epoch = store.current_policy_epoch(db)
    staleness = scan.check_staleness(db, ws)
    token_scope = {
        "workspace": ws.name, "policy": ws.policy_hash, "policy_epoch": epoch,
        "generation": generation, "topic": topic, "project": project, "grantee": grantee,
    }
    offset = 0
    if cursor != 0:
        require(isinstance(cursor, str) and len(cursor) < 1024 and "." in cursor,
                "INVALID", "Invalid map cursor")
        raw_offset, token = cursor.split(".", 1)
        require(raw_offset.isascii() and raw_offset.isdecimal(), "INVALID", "Invalid map offset")
        offset = int(raw_offset)
        require(token == fingerprint(dict(token_scope, offset=offset)),
                "STALE", "Map changed. Start again from the first page.")

    # Use pure SQL metadata intervals when populated (A07: 0 eager disk reads for metadata listing).
    if store._has_table(db, "member_intervals") and db.execute(
        "SELECT 1 FROM member_intervals WHERE from_g<=? LIMIT 1", (generation,)
    ).fetchone():
        roots = project_roots_at(db, generation)
        meta = store.list_member_metadata(db, generation, status="indexed", offset=0, limit=500)
        raw_entries = meta["entries"]
        while meta["has_more"]:
            meta = store.list_member_metadata(db, generation, status="indexed", offset=meta["next_offset"], limit=500)
            raw_entries.extend(meta["entries"])
        entries = []
        for row in raw_entries:
            if not _path_in_scope(
                db, row["path"], generation, project, grantee,
                doc_id=row["doc"], rev_id=row["rev"],
            ):
                continue
            assessed = authority_assessment(db, row["rev"], row["path"], generation, roots)
            safe_twin = _sanitize_twin(assessed["content_matches_superseded_revision"], ws.policy)
            entry = {
                "path": _safe_display_path(row["path"], ws.policy),
                "document_id": row["doc"],
                "revision_id": row["rev"],
                "authority": assessed["authority"],
                "sha256": row["sha256"],
                "review": row["reason"],
                "requires_review": assessed["requires_review"],
            }
            if safe_twin:
                entry["content_matches_superseded_revision"] = safe_twin
            entries.append(entry)
    else:
        generation, entries = view_data(db, ws, project=project, grantee=grantee)

    if topic:
        entries = [entry for entry in entries if entry["authority"] == topic]
    next_offset = offset + 100
    return {
        "view_id": f"map-{generation}",
        "generation": generation,
        "freshness": staleness["freshness"],
        "stale": staleness["stale"],
        "pending_paths": staleness["pending_paths"],
        "entries": entries[offset:next_offset],
        "next_cursor": f"{next_offset}.{fingerprint(dict(token_scope, offset=next_offset))}"
        if next_offset < len(entries) else None,
    }


def write_pages(stage, ws, db, generation, entries, *, project=None, grantee=None):
    projects, topics, copies = defaultdict(list), defaultdict(list), defaultdict(list)
    handoffs = {}
    for row, data in sorted(heads(db, generation).values(), key=lambda item: item[0]["sequence"], reverse=True):
        if not _project_in_scope(db, data["project"], project, grantee):
            continue
        handoffs.setdefault(data["project"], (data, row))
    memberships = project_memberships(db, generation)
    for entry in entries:
        path, sha = entry["path"], entry["sha256"]
        entry_projects = memberships.get((entry["revision_id"], path))
        if entry_projects:
            for entry_proj in sorted(entry_projects):
                projects[entry_proj].append(entry)
        else:
            projects[path.split("/")[0] if "/" in path else "root"].append(entry)
        topics[entry["authority"]].append(entry)
        copies[sha].append(path)

    def page(path, body):
        file = stage / path
        file.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        file.write_text("\n".join([*body, "", f"Snapshot {utc()} · Generation {generation}",
                                    f"Refresh with librarian map --workspace {ws.name}"]).rstrip() + "\n",
                        encoding="utf-8")
        file.chmod(0o600)

    def source_list(header, entries_for_page):
        body = [header, ""]
        for entry in entries_for_page:
            doc, rev = entry["document_id"], entry["revision_id"]
            marker = entry["authority"]
            twin = entry.get("content_matches_superseded_revision")
            if entry.get("requires_review") and marker not in ("superseded", "requires_review"):
                marker = f"{marker} · requires_review"
            if twin and twin.get("same_project") and entry.get("requires_review"):
                marker += f" · matches superseded {label(twin['path'])}"
            body.append(f"- {label(entry['path'])} · {marker} · "
                        f"\x60librarian get {doc} {rev} --workspace {ws.name}\x60")
        return body

    def paginated(folder, heading, group):
        for index in range(0, max(len(group), 1), 100):
            filename = "INDEX.md" if index == 0 else f"page-{index // 100 + 1}.md"
            body = source_list(heading, group[index:index + 100])
            if index + 100 < len(group):
                body += ["", f"[Next page](page-{index // 100 + 2}.md)"]
            page(folder / filename, body)

    intro = [f"# {label(ws.name)} library", "",
             f"Generated from catalog generation {generation}. Source quotations can be opened with the listed commands.", ""]
    for handoff_proj, (data, row) in list(handoffs.items())[:5]:
        summary = decision_summary(db, ws, row, data, generation, generation)
        value, freshness = summary["eligibility"], summary["freshness"]
        if value == "closed":
            action = f"Task {row['status']}"
        elif value == "stale":
            action = "Review changed handoff references · " + ", ".join(
                label(_safe_display_path(p, ws.policy)) for p in freshness["paths"]
            )
        elif summary["deliver"]:
            marker = "Next action" if summary["validated"] else "Next action (not approved)"
            action = f"{marker} {label(data['next'])}"
        else:
            action = "Next action withheld · " + label(value.replace("_", " "))
            if value == "blocked" and data.get("blocker"):
                action += " · " + label(data["blocker"])
        intro.append(f"- **{label(handoff_proj)}** · {label(data['goal'])} · {action} · Handoff \x60{row['id']}\x60")
    if not handoffs:
        intro += ["No project handoff has been captured.", ""]
    intro += ["", "## Projects", ""]
    for name, group in sorted(projects.items()):
        path = Path("projects") / slug(name)
        intro.append(f"- [{label(name)}]({path.as_posix()}/INDEX.md)")
        paginated(path, f"# {label(name)}", group)
    intro += ["", "## Source roles", ""]
    for name, group in sorted(topics.items()):
        path = Path("topics") / slug(name)
        intro.append(f"- [{label(name)}]({path.as_posix()}/INDEX.md)")
        paginated(path, f"# {label(name)}", group)

    warning_rows = [
        item for item in db.execute(
            "SELECT path, doc, rev, reason FROM visible_members WHERE g=? AND reason IS NOT NULL ORDER BY path",
            (generation,),
        ).fetchall()
        if _path_in_scope(
            db, item["path"], generation, project, grantee,
            doc_id=item["doc"], rev_id=item["rev"],
        )
    ]
    copy_lines = [
        f"- \x60{sha}\x60 · " + ", ".join(label(_safe_display_path(path, ws.policy)) for path in paths)
        for sha, paths in sorted(copies.items()) if len(paths) > 1
    ]
    total_warnings = len(warning_rows)
    for page_idx in range(0, max(total_warnings, 1), 100):
        filename = "INDEX.md" if page_idx == 0 else f"page-{page_idx // 100 + 1}.md"
        review = ["# Review", ""]
        if page_idx == 0:
            review += ["## Exact copies", "", *copy_lines, ""]
        review += [f"## Coverage warnings ({total_warnings} total)", ""]
        for item in warning_rows[page_idx:page_idx + 100]:
            safe_wpath = _safe_display_path(item["path"], ws.policy)
            review.append(f"- {label(safe_wpath)} · {label(item['reason'])}")
        if page_idx + 100 < total_warnings:
            review += ["", f"[Next page](page-{page_idx // 100 + 2}.md)"]
        page(Path("review") / filename, review)

    history = ["# History", ""]
    for row in db.execute("SELECT * FROM generations WHERE g<=? ORDER BY g DESC LIMIT 100", (generation,)):
        history.append(f"- Generation {row['g']} · {row['kind']} · {row['created']}")
    page(Path("history/INDEX.md"), history)
    intro += ["", "[Review and coverage](review/INDEX.md) · [History](history/INDEX.md)", ""]
    if len(entries) <= 100:
        intro += source_list("## Source references", entries)
    page(Path("INDEX.md"), intro)


def hashes(directory):
    result = {}
    for file in sorted(directory.rglob("*")):
        require(not file.is_symlink(), "CONFLICT", "View contains an unexpected symlink")
        if file.is_file() and file.name != "manifest.json":
            result[file.relative_to(directory).as_posix()] = digest(file.read_bytes())
    return result


def build_view(ws):
    with ws.writer(), ws.database() as db, transaction(db):
        assert_reconciled(db)
        staleness = scan.check_staleness(db, ws)
        generation, entries = view_data(db, ws)
        base = ws.directory / "views"
        dest = base / f"v4-{generation}"
        if dest.exists():
            try:
                manifest = json.loads((dest / "manifest.json").read_text(encoding="utf-8"))
                require(not dest.is_symlink() and hashes(dest) == manifest["files"]
                        and manifest["generation"] == generation and manifest["renderer"] == 4, "CONFLICT", "View was edited")
            except (OSError, ValueError, KeyError):
                require(False, "CONFLICT", "Cannot verify the existing view")
        else:
            stage = Path(mkdtemp(prefix=".view-", dir=base))
            try:
                write_pages(stage, ws, db, generation, entries)
                for page in stage.rglob("*.md"):
                    for link in re.findall(r"(?<!\\)\]\(([a-z0-9/-]+\.md)\)", page.read_text(encoding="utf-8")):
                        require((page.parent / link).is_file(), "INTERNAL", "View link failed validation")
                manifest = stage / "manifest.json"
                manifest.write_text(packed({"generation": generation, "renderer": 4, "files": hashes(stage)}), encoding="utf-8")
                manifest.chmod(0o600)
                os.rename(stage, dest)
            finally:
                if stage.exists():
                    shutil.rmtree(stage)
        return {
            "index": str(dest / "INDEX.md"),
            "generation": generation,
            "view_id": f"map-{generation}",
            "freshness": staleness["freshness"],
            "stale": staleness["stale"],
            "pending_paths": staleness["pending_paths"],
        }
