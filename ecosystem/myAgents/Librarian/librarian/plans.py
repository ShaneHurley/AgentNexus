"""Deterministic, preview-only organization plans and static reference analysis."""
from collections import defaultdict
import json
import os
from pathlib import Path, PurePosixPath
import posixpath
import re
import stat
import time
import unicodedata
from urllib.parse import unquote

from .access import identity
from .common import Error, fingerprint, packed, require, uid, utc
from .extract import python_syntax
from . import config, privacy
from .config import INBOX, comparison, relative
from .freshness import input_digest
from .graph import active_edge_sql
from .scope import project_key
from .search import member_rows, verify
from .store import assert_reconciled, current, transaction

GENERIC = {"untitled", "new", "document"}
PROTECTED_NAMES = frozenset({
    "readme.md", "readme", "license", "license.md", "agents.md",
    "pyproject.toml", "requirements.txt", "requirements.lock", "package.json",
})
MARKDOWN_LINK = re.compile(
    r"\]\(\s*<?([^ \n)>]+)|^\s*\[[^\]\n]+\]:\s*<?([^ \n>]+)|\[\[([^\]\n]+)\]\]",
    flags=re.MULTILINE,
)
DYNAMIC_IMPORT_CALLS = ("import_module", "__import__")


def _extract_markdown_targets(raw: bytes, base_dir: str) -> list[dict]:
    """Extract URL-unescaped relative Markdown links/assets resolved from base_dir."""
    targets = []
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeError:
        return targets
    for match in MARKDOWN_LINK.findall(text):
        raw_ref = next(part for part in match if part)
        cleaned = unquote(raw_ref).split("#", 1)[0].split("|", 1)[0].strip()
        if not cleaned or "://" in cleaned or cleaned.startswith(("mailto:", "data:", "/")):
            continue
        resolved = posixpath.normpath(posixpath.join(base_dir, cleaned))
        targets.append({"raw": raw_ref, "resolved": resolved, "is_asset": bool(PurePosixPath(resolved).suffix)})
    return targets


def _analyze_python_references(raw: bytes, known_paths: set[str], known_names: dict[str, list[str]]) -> dict:
    """Detect static string path literals and dynamic imports/path constructs in Python source."""
    inbound = set()
    dynamic_refs = []
    suffix_index = defaultdict(list)
    for known in known_paths:
        suffix_index[known.rsplit("/", 1)[-1]].append(known)
    found, reason = python_syntax(raw, ".pyrefs")
    if reason in ("parser-failure", "parser-timeout"):
        dynamic_refs.append({"kind": "unparsed", "call": reason, "lineno": 0})
    for kind, value, lineno in found:
        if kind == "text":
            val = value.strip().replace("\\", "/")
            if not val:
                continue
            norm = posixpath.normpath(unquote(val))
            if comparison(norm) in known_paths:
                inbound.add(norm)
            elif norm in known_names:
                inbound.update(known_names[norm])
            else:
                cmp_norm = comparison(norm)
                # Both suffix relations require an identical final path component.
                for known in suffix_index.get(cmp_norm.rsplit("/", 1)[-1], ()):
                    if known.endswith("/" + cmp_norm) or cmp_norm.endswith("/" + known):
                        inbound.add(known)
        elif value in DYNAMIC_IMPORT_CALLS:
            dynamic_refs.append({"kind": "dynamic_import", "call": value, "lineno": lineno})
        elif value == "Path" and kind == "computed-call":
            dynamic_refs.append({"kind": "dynamic_path", "call": "Path(...)", "lineno": lineno})
    return {"inbound": inbound, "dynamic": dynamic_refs}


def analyze_references(db, generation, source) -> dict:
    """Analyze inbound/outbound Markdown links, Python string paths, dynamic imports, and active edges."""
    rows = list(member_rows(db, generation))
    known_paths = {comparison(r["path"]) for r in rows}
    known_names = defaultdict(list)
    for r in rows:
        known_names[comparison(PurePosixPath(r["path"]).name)].append(r["path"])

    inbound = set()
    outbound_by_path = {}
    dynamic_references = []
    unknown_external = []

    for row in rows:
        rel_path = row["path"]
        suffix = Path(rel_path).suffix.lower()
        if suffix not in (".md", ".txt", ".py"):
            continue
        # Never read secret-looking or forgotten files for reference analysis.
        if config.is_secret_path(rel_path) or privacy.is_forgotten(
                db, project_key(db, rel_path, generation) or "", doc_id=row["doc"], rev_id=row["rev"], path=rel_path):
            continue
        _, sha, raw = source.read(rel_path, capture=True)
        require(sha == row["sha256"], "STALE", "A reference source changed")
        if suffix in (".md", ".txt"):
            base_dir = posixpath.dirname(rel_path)
            targets = _extract_markdown_targets(raw, base_dir)
            outbound_by_path[rel_path] = targets
            for t in targets:
                res = t["resolved"]
                if res.startswith(".."):
                    unknown_external.append({"source": rel_path, "target": t["raw"], "reason": "escapes-workspace"})
                else:
                    inbound.add(res)
                    if not PurePosixPath(res).suffix:
                        inbound.add(res + ".md")
        elif suffix == ".py":
            py_info = _analyze_python_references(raw, known_paths, known_names)
            inbound.update(py_info["inbound"])
            for d in py_info["dynamic"]:
                dynamic_references.append({"source": rel_path, **d})

    for row in db.execute("SELECT refs FROM handoffs WHERE g<=?", (generation,)):
        inbound.update(ref["path"] for ref in json.loads(row["refs"]))
    for row in db.execute(
        f"""SELECT target.path FROM edges e
          JOIN visible_members source ON source.rev=e.subject AND source.g=:g
          JOIN visible_members target ON target.rev=e.target AND target.g=source.g
          WHERE e.relation='references' AND {active_edge_sql("e", ":g")}
          AND source.status='indexed' AND target.status='indexed'""",
        {"g": generation},
    ):
        inbound.add(row["path"])
    for row in db.execute(
        """SELECT a.refs FROM artifacts a JOIN visible_members m ON m.rev=a.rev AND m.path=a.path
           WHERE m.g=? AND m.status='indexed'""",
        (generation,),
    ):
        inbound.update(ref["path"] for ref in json.loads(row["refs"]))

    return {
        "inbound": {comparison(path) for path in inbound},
        "outbound": outbound_by_path,
        "dynamic_references": dynamic_references,
        "unknown_external_references": unknown_external,
    }


def incoming_links(db, generation, source):
    """Return normalized set of workspace paths with inbound references (active edges enforced)."""
    return analyze_references(db, generation, source)["inbound"]


def suggest_name(path, raw):
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeError:
        return None
    if path.suffix.lower() == ".md":
        headings = re.findall(r"(?m)^#\s+([^\r\n]+)", text)
        value = headings[0] if headings else ""
    else:
        value = next((line.strip() for line in text.splitlines() if line.strip()), "")
    value = unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode()
    name = re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")[:64].rstrip("-")
    return name + path.suffix if name else None


def _symlink_in_subtree(root: Path, rel_prefix: str) -> set[str]:
    """Return relative paths of symlinks under rel_prefix without following them."""
    found = set()
    base = root / rel_prefix
    if not base.exists() or base.is_symlink():
        if base.is_symlink():
            found.add(rel_prefix)
        return found
    for current_dir, dirnames, filenames in os.walk(base, followlinks=False):
        cur = Path(current_dir)
        for name in list(dirnames) + list(filenames):
            candidate = cur / name
            if candidate.is_symlink():
                found.add(candidate.relative_to(root).as_posix())
    return found


def organize(ws, scope):
    relative(scope)
    require(scope == INBOX, "DENIED", "Only the configured docs/inbox can be filed")
    with ws.writer(), ws.database() as db, transaction(db, write=True), ws.source() as source:
        assert_reconciled(db)
        try:
            with source.parent(scope + "/probe") as (fd, _):
                require(stat.S_ISDIR(os.fstat(fd).st_mode), "DENIED", "Inbox must be a directory")
        except OSError:
            raise Error("DENIED", "Inbox is unavailable or unsafe") from None
        generation = current(db)
        require(input_digest(db, ws, generation) is not None, "STALE",
                "Dependency inventory is stale or incomplete. Scan before previewing.")
        analysis = analyze_references(db, generation, source)
        inbound = analysis["inbound"]
        outbound = analysis["outbound"]
        symlinks = _symlink_in_subtree(ws.path, scope)

        all_rows = list(member_rows(db, generation))
        sha_groups = defaultdict(list)
        case_groups = defaultdict(list)
        for r in all_rows:
            sha_groups[r["sha256"]].append(r["path"])
            case_groups[comparison(r["path"])].append(r["path"])

        proposals, blocked = [], []
        project_refs = {}
        for handoff in db.execute("SELECT payload,refs FROM handoffs WHERE g<=? ORDER BY sequence DESC",
                                  (generation,)):
            for ref in json.loads(handoff["refs"]):
                project_refs.setdefault(ref["revision_id"], json.loads(handoff["payload"])["project"])

        for sym in sorted(symlinks):
            blocked.append({"path": sym, "reason": "symlink-blocked"})

        for row in all_rows:
            name = row["path"]
            path = PurePosixPath(name)
            if not name.startswith(scope + "/") or path.suffix.lower() not in {".md", ".txt"}:
                continue
            if path.name.casefold() in PROTECTED_NAMES:
                blocked.append({"path": name, "reason": "protected-path"})
                continue
            if len(case_groups[comparison(name)]) > 1 or row["reason"] == "ambiguous-name":
                blocked.append({"path": name, "reason": "case-collision"})
                continue
            rules = ws.policy["filing_rules"]
            project = project_refs.get(row["rev"])
            if project is None:
                # A reviewed rule can apply to inbox/<project>/… without an external reference.
                segments = name[len(scope) + 1:].split("/")
                project = segments[0] if len(segments) > 1 else None
            destination = rules.get(project, path.parent.as_posix())
            if path.stem.lower() not in GENERIC and destination == path.parent.as_posix():
                continue
            if comparison(name) in inbound:
                blocked.append({"path": name, "reason": "known-reference-or-ambiguous-name"})
                continue
            out_links = outbound.get(name, [])
            if destination != path.parent.as_posix() and any(item["is_asset"] for item in out_links):
                blocked.append({"path": name, "reason": "outbound-relative-asset"})
                continue
            try:
                st, sha, raw = source.read(name, capture=True)
                require(sha == row["sha256"], "STALE", "Source changed")
                title = suggest_name(path, raw) if path.stem.lower() in GENERIC else path.name
                if not title:
                    blocked.append({"path": name, "reason": "missing-title"})
                    continue
                target = destination + "/" + title
                if target == name:
                    continue
                with source.parent(name) as (source_fd, _), source.parent(target) as (dest_fd, final):
                    src_parent_st = os.fstat(source_fd)
                    dst_parent_st = os.fstat(dest_fd)
                    if src_parent_st.st_dev != dst_parent_st.st_dev:
                        blocked.append({"path": name, "reason": "cross-device"})
                        continue
                    if any(comparison(observed) == comparison(final) for observed in os.listdir(dest_fd)):
                        blocked.append({"path": name, "reason": "occupied-target"})
                        continue
                    parents = list(identity(src_parent_st)), list(identity(dst_parent_st))
                dup_peers = sorted(p for p in sha_groups.get(sha, ()) if p != name)
                reason = "reviewed-rule" if destination != path.parent.as_posix() else "title-or-reviewed-rule"
                confidence = "high" if not dup_peers and not analysis["dynamic_references"] else "medium"
                proposals.append({
                    "src": name,
                    "dst": target,
                    "virtual_location": target,
                    "duplicate_group": sha if dup_peers else None,
                    "duplicate_peers": dup_peers,
                    "document_id": row["doc"],
                    "revision_id": row["rev"],
                    "sha256": sha,
                    "device": st.st_dev,
                    "inode": st.st_ino,
                    "source_parent": parents[0],
                    "destination_parent": parents[1],
                    "reason": reason,
                    "confidence": confidence,
                    "outbound_links": out_links,
                    "reference_check": "no-known-inbound-links",
                    "inverse": {"src": target, "dst": name, "sha256": sha},
                })
            except (OSError, Error):
                blocked.append({"path": name, "reason": "unsafe-or-changed"})

        counts = {}
        for move in proposals:
            key = comparison(move["dst"])
            counts[key] = counts.get(key, 0) + 1
        moves = []
        for move in proposals:
            if counts[comparison(move["dst"])] > 1 or len(moves) >= 25:
                blocked.append({"path": move["src"], "reason": "duplicate-target-or-plan-limit"})
            else:
                moves.append(move)

        plan_id = uid()
        body = {
            "workspace_id": ws.name,
            "generation": generation,
            "policy_hash": ws.policy_hash,
            "plan_id": plan_id,
            "created": utc(),
            "expiry": time.time() + 1800,
            "moves": moves,
            "blocked": sorted(blocked, key=lambda item: item["path"]),
        }
        sha = fingerprint(body)
        db.execute("INSERT INTO plans VALUES(?,?,?,'draft')", (plan_id, packed(body), sha))
        db.executemany("INSERT INTO operations VALUES(?,?,'draft',NULL)",
                       ((plan_id, index) for index, _ in enumerate(moves)))
        return dict(
            body,
            plan_hash=sha,
            execution_enabled=bool(ws.policy.get("moves", False)),
            dynamic_references=analysis["dynamic_references"],
            unknown_external_references=analysis["unknown_external_references"],
            duplicate_groups={k: sorted(v) for k, v in sha_groups.items() if len(v) > 1},
            reference_warning="Unknown external references may exist.",
        )
